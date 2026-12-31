/**
 * 从当前标签页提取站点并采集「该站点」Cookie（含 CHIPS 分区）。
 * 视频下载仍限定 YouTube 具体视频页；只按当前活动标签页现算，绝不缓存旧 URL。
 */

// 无 Public Suffix List 依赖时的保守多段后缀集：宁窄勿宽，绝不把 co.uk 当独立站点
const MULTI_PART_TLDS = new Set([
  'co.uk', 'org.uk', 'ac.uk', 'gov.uk', 'me.uk', 'ltd.uk',
  'com.cn', 'net.cn', 'org.cn', 'gov.cn', 'edu.cn', 'ac.cn',
  'com.au', 'net.au', 'org.au', 'edu.au', 'gov.au',
  'co.jp', 'ne.jp', 'or.jp', 'ac.jp', 'go.jp',
  'co.in', 'net.in', 'org.in', 'ac.in', 'gov.in',
  'com.br', 'net.br', 'org.br', 'gov.br',
  'com.tw', 'org.tw', 'gov.tw', 'edu.tw',
  'com.hk', 'org.hk', 'gov.hk', 'edu.hk',
  'co.kr', 'or.kr', 'go.kr', 'ac.kr',
  'com.sg', 'org.sg', 'gov.sg', 'edu.sg',
  'co.nz', 'org.nz', 'govt.nz', 'ac.nz',
  'co.za', 'org.za', 'gov.za', 'ac.za',
  'com.id', 'co.id', 'or.id', 'go.id',
  'co.il', 'org.il', 'gov.il', 'ac.il',
  'com.mx', 'com.ar', 'com.tr', 'com.pl', 'com.ua', 'com.vn', 'com.my', 'com.ph',
  'com.ng', 'co.th', 'com.es', 'com.co', 'com.pe', 'com.eg', 'com.pk', 'com.bd',
]);

// 共享托管/公共后缀：命中则回退完整 host，绝不让不同租户共享 Cookie 文件
const SHARED_SUFFIXES = new Set([
  'github.io', 'gitlab.io', 'pages.dev', 'netlify.app', 'vercel.app', 'web.app',
  'azurewebsites.net', 'cloudfront.net', 's3.amazonaws.com', 'amazonaws.com',
  'herokuapp.com', 'firebaseapp.com', 'appspot.com', 'workers.dev', 'trycloudflare.com',
]);

/** 返回当前页面的可注册站点域名（eTLD+1 近似）；非 http(s) 返回空串 */
export function siteOf(urlString) {
  if (!urlString || !/^https?:\/\//i.test(urlString)) return '';
  let u;
  try { u = new URL(urlString); } catch { return ''; }
  const host = u.hostname.toLowerCase().replace(/^\[|\]$/g, '').replace(/\.$/, '');
  if (!host || host.startsWith('.') || /[^a-z0-9._:-]/.test(host) || host.includes('..')) return '';
  if (host === 'localhost' || /^\d+\.\d+\.\d+\.\d+$/.test(host) || host.includes(':')) return host;
  const p = host.split('.');
  if (p.length < 3) return host;
  const last2 = p.slice(-2).join('.');
  const last3 = p.slice(-3).join('.');
  if (SHARED_SUFFIXES.has(last3) || SHARED_SUFFIXES.has(last2)) return host;
  return MULTI_PART_TLDS.has(last2) ? last3 : last2;
}

// YouTube 家族共用下载凭证 youtube_cookies.txt；其他站点各自独立文件，绝不互相污染
export const isYouTubeSite = (site) => site === 'youtube.com' || site.endsWith('.youtube.com')
  || site === 'youtu.be' || site === 'youtube-nocookie.com' || site.endsWith('.youtube-nocookie.com');
export const cookieTargets = (site) => (isYouTubeSite(site) ? ['youtube.com', 'google.com'] : [site]);
export const cookieFileName = (site) => {
  if (isYouTubeSite(site)) return 'youtube_cookies.txt';
  const base = site.replace(/[^a-z0-9._-]/g, '_').replace(/^[^a-z0-9]+/, 'ip_').slice(0, 96);
  const name = `${base}_cookies.txt`;
  return name === 'youtube_cookies.txt' ? `site_${name}` : name;
};

const dedupeKey = (c) => [c.domain, !!c.hostOnly, c.path, c.name, !!c.secure].join('|');

const dedupe = (list) => {
  const seen = new Set();
  const out = [];
  for (const c of list) {
    const key = dedupeKey(c);
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(c);
  }
  return out;
};

const safeGetAll = async (details) => {
  try {
    return (await chrome.cookies.getAll(details)) || [];
  } catch {
    return [];
  }
};

const resolveStoreId = async (tabId) => {
  try {
    const stores = await chrome.cookies.getAllCookieStores();
    return stores.find((s) => s.tabIds?.includes(tabId))?.id ?? null;
  } catch {
    return null;
  }
};

/** 仅接受 YouTube 具体视频页，返回规范化 watch URL */
export function extractYouTubeVideoUrl(urlString) {
  if (!urlString || !/^https?:\/\//i.test(urlString)) {
    throw new Error('请打开 YouTube 视频页再点');
  }
  let url;
  try {
    url = new URL(urlString);
  } catch {
    throw new Error('请打开 YouTube 视频页再点');
  }
  const host = url.hostname.toLowerCase().replace(/^\./, '');
  let vid = '';
  if (host === 'youtu.be') {
    vid = url.pathname.replace(/^\//, '').split('/')[0];
  } else if (host === 'youtube.com' || host.endsWith('.youtube.com') || host === 'youtube-nocookie.com' || host.endsWith('.youtube-nocookie.com')) {
    if (url.pathname === '/watch') {
      vid = url.searchParams.get('v') || '';
    } else {
      const m = url.pathname.match(/^\/(?:shorts|live|embed)\/([^/?#]+)/);
      vid = m ? m[1] : '';
    }
  } else {
    throw new Error('请打开 YouTube 视频页再点');
  }
  if (!/^[A-Za-z0-9_-]{11}$/.test(vid)) {
    throw new Error('当前不是具体的 YouTube 视频页，请打开要下载的视频再点');
  }
  return `https://www.youtube.com/watch?v=${vid}`;
}

/**
 * 采集指定站点（含全部子域、全路径、Secure 与非 Secure）的 Cookie。
 * Chrome 的 domain 过滤不区分 hostOnly，故只需未分区 + CHIPS 分区各一次 getAll。
 * 绝不使用 partitionKey: {}，避免混入该域在其他顶级站点下的分区 Cookie。
 */
export async function collectCookies(tabId, sites, topLevelOrigin = 'https://youtube.com') {
  const targets = (Array.isArray(sites) ? sites : [])
    .map((s) => String(s || '').toLowerCase().replace(/^\.+/, ''))
    .filter((s) => s && !s.includes('/') && !s.includes(' '));
  if (!targets.length) return [];
  const storeId = await resolveStoreId(tabId);
  if (storeId === null) return []; // 无法定位 Cookie 存储时宁可不导出，绝不跨 store 读取
  const base = { storeId };
  let cookies = [];
  for (const site of targets) {
    cookies.push(...(await safeGetAll({ ...base, domain: site })));
    cookies.push(...(await safeGetAll({
      ...base, domain: site, partitionKey: { topLevelSite: topLevelOrigin },
    })));
  }
  cookies = dedupe(cookies);
  const nowSec = Date.now() / 1000;
  return cookies.filter((c) => {
    if (!c || !c.name) return false;
    if (Number.isFinite(c.expirationDate) && c.expirationDate <= nowSec) return false;
    if (c.partitionKey?.topLevelSite && c.partitionKey.topLevelSite !== topLevelOrigin) return false;
    const d = String(c.domain || '').toLowerCase().replace(/^\.+/, '');
    return targets.some((s) => d === s || d.endsWith('.' + s));
  });
}
