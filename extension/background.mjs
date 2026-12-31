import {
  extractYouTubeVideoUrl, collectCookies, siteOf, cookieTargets, cookieFileName, isYouTubeSite,
} from './modules/collect_cookies.mjs';
import { toNetscapeText } from './modules/cookie_format.mjs';
import { explainError } from './modules/explain_error.mjs';
import {
  writeCookieNative,
  getInfoNative,
  revealNative,
  startDownloadNative,
  cancelDownloadNative,
  checkDownloadStatus,
  probeNative,
  probeStatusNative,
  probeCancelNative,
} from './modules/native_bridge.mjs';

const DEFAULT_SETTINGS = {
  downloadDir: '',   // 留空 = 跟随 OVD；无 OVD 时用系统「下载」文件夹
  cookieDir: '',     // 留空 = 程序根目录
  audioOnly: false,
  quality: '',       // '' 最高画质 | '1440' | '1080' | '720' | '480'
  notify: true,
};

const MENU_SETTINGS = 'quqi-settings';
const MENU_FOLDER = 'quqi-open-folder';
const ALARM_POLL = 'quqi-download-poll';

let runningPromise = null;
let probePromise = null;
let probeEpoch = 0;
const getSettings = async () => ({ ...DEFAULT_SETTINGS, ...(await chrome.storage.local.get(null)) });

const setBadge = async (text, color) => {
  try {
    await chrome.action.setBadgeText({ text });
    if (color) await chrome.action.setBadgeBackgroundColor({ color });
  } catch { /* 忽略 */ }
};

const notify = async (settings, title, message, notificationId = 'quqi-default') => {
  if (!settings.notify) return;
  try {
    await chrome.notifications.create(notificationId, { type: 'basic', iconUrl: 'icons/icon48.png', title, message });
  } catch { /* 忽略 */ }
};

const fail = async (settings, message, downloadDir = '', title = '下载失败') => {
  await setBadge('!', '#dc2626');
  await chrome.storage.local.set({ lastResult: { state: 'failed', message, downloadDir } });
  await notify(settings, title, message, 'quqi-failed');
};

const ensurePollAlarm = async () => {
  const { activeJob } = await chrome.storage.local.get('activeJob');
  if (activeJob && !(await chrome.alarms.get(ALARM_POLL))) {
    await chrome.alarms.create(ALARM_POLL, { periodInMinutes: 0.5, persistAcrossSessions: true });
  }
};

async function writeCookies(settings, tab, site) {
  let cookies;
  try {
    const u = new URL(tab?.url);
    const host = site.includes(':') ? `[${site}]` : site;
    const origin = isYouTubeSite(site) ? 'https://youtube.com' : `${u.protocol}//${host}`;
    cookies = await collectCookies(tab?.id, cookieTargets(site), origin);
  } catch {
    cookies = [];
  }
  if (!cookies.length) {
    throw new Error(isYouTubeSite(site)
      ? '未读到 YouTube Cookie，请先在 Chrome 登录 YouTube'
      : '当前站点没有可读取的 Cookie');
  }
  try {
    const info = await getInfoNative();
    if (info?.version !== chrome.runtime.getManifest().version) {
      throw new Error('本地组件版本过旧，请重跑「一键安装.bat」');
    }
    const res = await writeCookieNative(toNetscapeText(cookies), settings.cookieDir, cookieFileName(site));
    return { ok: true, state: 'cookies', path: res?.path || '', count: cookies.length };
  } catch (err) {
    throw new Error(/install\.bat|not found|not registered/i.test(err.message)
      ? '本地组件未就绪，请运行一次「一键安装.bat」'
      : err.message);
  }
}

async function execute(action) {
  const settings = await getSettings();
  let tab;
  try {
    [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  } catch { /* 忽略 */ }

  if (action === 'cookies') {
    const site = siteOf(tab?.url);
    if (!site) {
      const msg = '当前页面不支持读取 Cookie';
      await fail(settings, msg, '', '曲奇获取失败');
      return { ok: false, error: msg };
    }
    try {
      const res = await writeCookies(settings, tab, site);
      await setBadge('✓', '#16a34a');
      setTimeout(() => setBadge('', ''), 2500);
      await notify(settings, '曲奇已获取', `已写入 ${res.path.split(/[\\/]/).pop() || 'cookies.txt'} · ${res.count} 条`, 'quqi-cookie');
      return res;
    } catch (err) {
      await fail(settings, err.message, '', '曲奇获取失败');
      return { ok: false, error: err.message };
    }
  }

  let videoUrl;
  let videoId = '';
  try {
    // 唯一事实来源：当前活动标签页，绝不接受外部传入的旧 URL
    videoUrl = extractYouTubeVideoUrl(tab?.url);
    videoId = new URL(videoUrl).searchParams.get('v') || '';
  } catch (err) {
    await fail(settings, err.message);
    return { ok: false, error: err.message };
  }

  try {
    const st = await checkDownloadStatus();
    if (st.state === 'running') {
      if (st.url && st.url !== videoUrl) {
        const msg = '上一个视频还在下载中，等它完成后再下载当前视频';
        await fail(settings, msg, st.downloadDir || '');
        return { ok: false, error: msg };
      }
      await setBadge('…', '#2563eb');
      await chrome.storage.local.set({ activeJob: true });
      await ensurePollAlarm();
      return { ok: true, state: 'running', already: true, url: st.url, title: st.title, downloadDir: st.downloadDir };
    }
  } catch { /* 组件未就绪时继续走下方报错 */ }

  try {
    await writeCookies(settings, tab, 'youtube.com');
  } catch (err) {
    await fail(settings, err.message);
    return { ok: false, error: err.message };
  }

  try {
    const res = await startDownloadNative({
      url: videoUrl,
      quality: settings.quality,
      audioOnly: settings.audioOnly,
      downloadDir: settings.downloadDir,
      cookieDir: settings.cookieDir,
      tabTitle: tab?.title || '',
      videoId,
    });
    await setBadge('…', '#2563eb');
    await chrome.storage.local.set({ activeJob: true, lastResult: null });
    await chrome.alarms.create(ALARM_POLL, { periodInMinutes: 0.5, persistAcrossSessions: true });
    return { ok: true, state: 'running', url: videoUrl, downloadDir: res?.downloadDir || '', title: res?.title || '' };
  } catch (err) {
    const msg = /install\.bat|not found/i.test(err.message)
      ? '本地组件未就绪，请运行一次「一键安装.bat」'
      : err.message;
    await fail(settings, msg);
    return { ok: false, error: msg };
  }
}

function run(action = 'download') {
  if (action === 'download') probeEpoch++;
  if (runningPromise) return runningPromise;
  runningPromise = execute(action).finally(() => { runningPromise = null; });
  return runningPromise;
}

// 排在在途 download 启动之后执行，避免「取消先于启动」时任务又被拉起
const cancelDownload = () => (runningPromise || Promise.resolve()).then(() => cancelDownloadNative());

// 只读探测：每次点图标都从当前活动标签页现取 URL 并真实抓取验证，不缓存、不写 Cookie、不改下载状态
function startProbe(force = false) {
  if (!force && probePromise) return probePromise;
  probePromise = doProbe().finally(() => { probePromise = null; });
  return probePromise;
}

async function doProbe() {
  const settings = await getSettings();
  let tab;
  try {
    [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  } catch { /* 忽略 */ }
  const epoch = ++probeEpoch;
  const tabId = tab?.id ?? null;
  let videoUrl;
  try {
    videoUrl = extractYouTubeVideoUrl(tab?.url);
  } catch {
    return { ok: true, state: 'idle', epoch, tabId };
  }
  try {
    const st = await checkDownloadStatus();
    if (st.state === 'running') {
      return { ok: true, state: 'downloading', videoId: new URL(videoUrl).searchParams.get('v') || '', epoch, tabId, probeId: '' };
    }
    const res = await probeNative({
      url: videoUrl,
      quality: settings.quality,
      audioOnly: settings.audioOnly,
      downloadDir: settings.downloadDir,
      cookieDir: settings.cookieDir,
    });
    return { ok: true, ...res, epoch, tabId };
  } catch (err) {
    return { ok: false, error: err.message, epoch, tabId };
  }
}

chrome.alarms.onAlarm.addListener(async (alarm) => {
  if (alarm.name !== ALARM_POLL) return;
  const settings = await getSettings();
  let status;
  try {
    status = await checkDownloadStatus();
  } catch {
    return;
  }
  if (status.state === 'running') return;
  await chrome.alarms.clear(ALARM_POLL);
  await chrome.storage.local.set({ activeJob: false });
  if (status.state === 'idle' || status.canceled) {
    await setBadge('', '');
    await chrome.storage.local.set({ lastResult: null });
    return;
  }
  if (status.state === 'done') {
    await setBadge('✓', '#16a34a');
    await chrome.storage.local.set({
      lastResult: {
        state: 'done',
        title: status.title || '',
        url: status.url || '',
        downloadDir: status.downloadDir || '',
        time: Date.now(),
      },
    });
    setTimeout(() => setBadge('', ''), 3500);
    await notify(settings, '下载完成', status.title ? `已下载：${status.title}` : '视频已保存', 'quqi-done');
  } else {
    await fail(settings, explainError(status.tail), status.downloadDir || '');
  }
});

chrome.notifications.onClicked.addListener(async (id) => {
  const { lastResult } = await chrome.storage.local.get('lastResult');
  if (id === 'quqi-failed') return;
  if (id === 'quqi-cookie') {
    try { await revealNative('cookie'); } catch { /* 忽略 */ }
    return;
  }
  const settings = await getSettings();
  const dir = (lastResult && lastResult.downloadDir) || settings.downloadDir;
  try {
    await revealNative('download', dir);
  } catch { /* 忽略 */ }
});

chrome.runtime.onStartup.addListener(ensurePollAlarm);
ensurePollAlarm();

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({ id: MENU_SETTINGS, title: '设置', contexts: ['action'] });
    chrome.contextMenus.create({ id: MENU_FOLDER, title: '打开下载文件夹', contexts: ['action'] });
  });
});

chrome.contextMenus.onClicked.addListener(async (item) => {
  if (item.menuItemId === MENU_SETTINGS) {
    await chrome.runtime.openOptionsPage();
  } else if (item.menuItemId === MENU_FOLDER) {
    const settings = await getSettings();
    try {
      await revealNative('download', settings.downloadDir);
    } catch (err) {
      await notify(settings, '无法打开文件夹', err.message);
    }
  }
});

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (!message || typeof message !== 'object') return false;
  if (message.type === 'info') {
    getInfoNative()
      .then((r) => sendResponse({ ok: true, info: r }))
      .catch((e) => sendResponse({ ok: false, error: e.message }));
    return true;
  }
  if (message.type === 'cookies' || message.type === 'startDownload' || message.type === 'run') {
    const action = message.type === 'cookies' ? 'cookies' : 'download';
    run(action)
      .then((r) => sendResponse(r || { ok: true }))
      .catch((e) => sendResponse({ ok: false, error: e.message }));
    return true;
  }
  if (message.type === 'cancel_download') {
    cancelDownload()
      .then((r) => sendResponse({ ok: true, ...r }))
      .catch((e) => sendResponse({ ok: false, error: e.message }));
    return true;
  }
  if (message.type === 'probe') {
    startProbe(message.force === true).then(sendResponse);
    return true;
  }
  if (message.type === 'probe_status') {
    probeStatusNative({ probeId: message.probeId || '', videoId: message.videoId || '' })
      .then((r) => sendResponse({ ok: true, ...r }))
      .catch((e) => sendResponse({ ok: false, error: e.message }));
    return true;
  }
  if (message.type === 'probe_cancel') {
    probeCancelNative()
      .then(() => sendResponse({ ok: true }))
      .catch((e) => sendResponse({ ok: false, error: e.message }));
    return true;
  }
  return false;
});
