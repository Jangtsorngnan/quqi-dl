import test from 'node:test';
import assert from 'node:assert/strict';
import {
  extractYouTubeVideoUrl, collectCookies, siteOf, cookieTargets, cookieFileName, isYouTubeSite,
} from '../extension/modules/collect_cookies.mjs';
import { toNetscapeText } from '../extension/modules/cookie_format.mjs';
import { explainError } from '../extension/modules/explain_error.mjs';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

test('extractYouTubeVideoUrl accepts known YouTube hosts', () => {
  const expected = 'https://www.youtube.com/watch?v=dQw4w9WgXcQ';
  for (const url of [
    'https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10',
    'https://youtu.be/dQw4w9WgXcQ',
    'https://www.youtube.com/shorts/dQw4w9WgXcQ',
    'https://m.youtube.com/live/dQw4w9WgXcQ',
  ]) {
    assert.equal(extractYouTubeVideoUrl(url), expected);
  }
});

test('extractYouTubeVideoUrl rejects non-video and lookalike hosts', () => {
  for (const url of [
    'https://example.com/watch?v=dQw4w9WgXcQ',
    'https://evil-youtube.com/watch?v=dQw4w9WgXcQ',
    'https://www.youtube.com/',
    'https://www.youtube.com/watch?v=short',
    'chrome://extensions/',
  ]) {
    assert.throws(() => extractYouTubeVideoUrl(url));
  }
});

test('toNetscapeText produces CRLF, HttpOnly prefix and 7 columns', () => {
  const text = toNetscapeText([
    { domain: '.youtube.com', hostOnly: false, path: '/', secure: true,
      expirationDate: 1900000000, name: 'SID', value: 'abc', httpOnly: true },
    { domain: 'www.youtube.com', hostOnly: true, path: '/', secure: false,
      expirationDate: -1, name: 'VISITOR_INFO1_LIVE', value: 'xyz', httpOnly: false },
  ]);
  assert.ok(text.startsWith('# Netscape HTTP Cookie File\r\n'));
  const rows = text.split('\r\n').filter((l) => l && !(l.startsWith('#') && !l.startsWith('#HttpOnly_')));
  assert.equal(rows.length, 2);
  assert.ok(rows[0].startsWith('#HttpOnly_.youtube.com\tTRUE\t/\tTRUE\t1900000000\tSID\tabc'));
  assert.ok(rows[1].startsWith('www.youtube.com\tFALSE\t/\tFALSE\t0\tVISITOR_INFO1_LIVE\txyz'));
});

test('siteOf derives registrable site without a PSL dependency', () => {
  const cases = [
    ['https://a.b.example.co.uk/path', 'example.co.uk'],
    ['https://www.example.com/', 'example.com'],
    ['https://sub.example.com.cn/x', 'example.com.cn'],
    ['http://localhost:8080/x', 'localhost'],
    ['http://127.0.0.1:3000/x', '127.0.0.1'],
    ['http://[::1]:3000/x', '::1'],
    ['https://例子.测试/', 'xn--fsqu00a.xn--0zwm56d'],
    ['https://alice.github.io/', 'alice.github.io'],
    ['https://shop.com.ng/', 'shop.com.ng'],
    ['https://my.s3.amazonaws.com/k', 'my.s3.amazonaws.com'],
    ['https://example.com./', 'example.com'],
    ['https://foo.bar..com/', ''],
    ['https://.example.com/', ''],
    ['chrome://extensions/', ''],
    ['file:///C:/a.txt', ''],
    ['', ''],
  ];
  for (const [url, expected] of cases) assert.equal(siteOf(url), expected, url);
});

test('collectCookies scopes to current site, dedupes partitions and rejects foreign domains', async () => {
  const own = (name, extra = {}) => ({
    domain: 'www.example.com', hostOnly: true, path: '/', secure: false,
    expirationDate: 1900000000, name, value: 'xyz', httpOnly: false,
    partitionKey: { topLevelSite: 'https://example.com' }, ...extra,
  });
  const calls = [];
  globalThis.chrome = {
    cookies: {
      getAllCookieStores: async () => [{ id: '0', tabIds: [7] }],
      getAll: async (details) => {
        calls.push(details);
        return [
          own('SID'), own('SID'), own('OLD', { expirationDate: 1 }),
          own('LEAK', { domain: 'other.com' }),
          own('OTHER_PART', { domain: 'other.com', partitionKey: { topLevelSite: 'https://other.com' } }),
        ];
      },
    },
  };
  try {
    const list = await collectCookies(7, ['example.com'], 'https://example.com');
    assert.equal(list.length, 1, 'only current-site non-expired deduped cookie should be exported');
    assert.equal(list[0].name, 'SID');
    assert.equal(calls.length, 2, 'unpartitioned + CHIPS partitioned lookup');
    assert.equal(calls[0].storeId, '0');
    assert.equal(calls[0].domain, 'example.com');
    assert.equal(calls[1].partitionKey.topLevelSite, 'https://example.com');
    assert.ok(calls.some((c) => c.partitionKey === undefined), 'unpartitioned lookup required');
  } finally {
    delete globalThis.chrome;
  }
});

test('site cookie file names match host whitelist and never collide with YouTube', () => {
  assert.ok(isYouTubeSite('youtube.com') && isYouTubeSite('youtu.be') && isYouTubeSite('www.youtube.com'));
  assert.ok(!isYouTubeSite('notyoutube.com') && !isYouTubeSite('youtube'));
  assert.deepEqual(cookieTargets('youtu.be'), ['youtube.com', 'google.com']);
  assert.deepEqual(cookieTargets('example.com'), ['example.com']);
  assert.equal(cookieFileName('youtube.com'), 'youtube_cookies.txt');
  assert.equal(cookieFileName('youtu.be'), 'youtube_cookies.txt');
  assert.equal(cookieFileName('example.com'), 'example.com_cookies.txt');
  assert.equal(cookieFileName('::1'), 'ip_1_cookies.txt');
  assert.equal(cookieFileName('youtube'), 'site_youtube_cookies.txt');
  for (const site of ['example.com', '::1', 'youtube', 'a'.repeat(200), '1.2.3.4']) {
    assert.match(cookieFileName(site), /^[a-z0-9][a-z0-9._-]{0,110}_cookies\.txt$/);
  }
});

test('collectCookies fails closed without store and ignores foreign partitions', async () => {
  globalThis.chrome = { cookies: { getAllCookieStores: async () => [], getAll: async () => [] } };
  try {
    assert.deepEqual(await collectCookies(7, ['example.com'], 'https://example.com'), []);
  } finally {
    delete globalThis.chrome;
  }
  globalThis.chrome = {
    cookies: {
      getAllCookieStores: async () => [{ id: '0', tabIds: [7] }],
      getAll: async () => [
        { domain: 'example.com', hostOnly: true, path: '/', secure: false,
          expirationDate: 1900000000, name: 'A', value: 'v',
          partitionKey: { topLevelSite: 'https://other.com' } },
        { domain: 'example.com', hostOnly: true, path: '/', secure: false,
          expirationDate: 1900000000, name: 'B', value: 'v',
          partitionKey: { topLevelSite: 'https://example.com' } },
      ],
    },
  };
  try {
    const list = await collectCookies(7, ['example.com'], 'https://example.com');
    assert.deepEqual(list.map((c) => c.name), ['B']);
  } finally {
    delete globalThis.chrome;
  }
});

test('collectCookies keeps YouTube + Google domains for video download', async () => {
  const calls = [];
  globalThis.chrome = {
    cookies: {
      getAllCookieStores: async () => [{ id: '0', tabIds: [1] }],
      getAll: async (details) => {
        calls.push(details);
        return [{ domain: details.domain, hostOnly: false, path: '/', secure: true,
          expirationDate: 1900000000, name: 'LOGIN', value: 'v' }];
      },
    },
  };
  try {
    const list = await collectCookies(1, ['youtube.com', 'google.com'], 'https://youtube.com');
    assert.equal(list.length, 2, 'one per site; duplicate partitioned entries folded');
    assert.deepEqual([...new Set(calls.map((c) => c.domain))], ['youtube.com', 'google.com']);
  } finally {
    delete globalThis.chrome;
  }
});

test('explainError turns yt-dlp failures into short Chinese messages', () => {
  assert.equal(
    explainError('ERROR: [youtube] LCTO6hd1odE: The page needs to be reloaded.'),
    'YouTube 验证失败，内核过旧',
  );
  assert.equal(explainError("TypeError: a.addOnDisposeCallback is not a function"), 'YouTube 验证失败，内核过旧');
  assert.ok(!explainError('ERROR: [youtube] LCTO6hd1odE: The page needs to be reloaded.').includes('ERROR:'));
  assert.equal(explainError('ERROR: Sign in to confirm you are not a bot'), '登录已过期，请重新获取曲奇');
  // 正常 JS 求解日志 + 文件占用错误，不能再误判成「内核过旧」
  const locked = '[youtube] [jsc:deno] Solving JS challenges using deno\n[Metadata] Adding metadata\nERROR: [WinError 5] 拒绝访问。: ...temp.mp4 -> ...mp4';
  assert.equal(explainError(locked), '文件被占用，关闭播放或扫描该视频的程序后重试');
});

test('popup starts read-only and exposes explicit download and cookie buttons', () => {
  const dir = path.dirname(fileURLToPath(import.meta.url));
  const html = fs.readFileSync(path.join(dir, '../extension/popup.html'), 'utf8');
  const js = fs.readFileSync(path.join(dir, '../extension/popup.mjs'), 'utf8');
  assert.ok(html.includes('id="download"') && html.includes('一键下载'));
  assert.ok(html.includes('id="cookies"') && html.includes('获取曲奇'));
  assert.ok(html.includes('id="settings"'));
  assert.ok(!js.includes("type: 'run'"), 'popup must not auto-start downloads');
  assert.ok(js.includes("type: 'startDownload'") && js.includes("type: 'cookies'"));
  assert.ok(js.includes('name.textContent = historyTitle(item)'));
  assert.ok(html.includes('id="meta"') && js.includes('st.speed') && js.includes('st.eta'), 'popup must show speed and ETA');
  assert.ok(js.includes('st.resumed'), 'popup must show auto-resume state');
});

test('download always uses the current tab, never a cached previous URL', () => {
  const dir = path.dirname(fileURLToPath(import.meta.url));
  const popup = fs.readFileSync(path.join(dir, '../extension/popup.mjs'), 'utf8');
  const bg = fs.readFileSync(path.join(dir, '../extension/background.mjs'), 'utf8');
  assert.ok(!popup.includes('retryUrl'), 'popup must not cache a previous video URL');
  assert.ok(!/sendMessage\(\{ type: 'startDownload', url:/.test(popup), 'popup must not pass an override URL');
  assert.ok(/extractYouTubeVideoUrl\(tab\?\.url\)/.test(bg), 'background must use the active tab only');
  assert.ok(!bg.includes('overrideUrl'), 'background must not accept an override URL');
  assert.ok(bg.includes('st.url && st.url !== videoUrl'), 'background must reject a conflicting running job');
});

test('popup probes the current tab on every open and stays URL-strict', () => {
  const dir = path.dirname(fileURLToPath(import.meta.url));
  const popup = fs.readFileSync(path.join(dir, '../extension/popup.mjs'), 'utf8');
  const bg = fs.readFileSync(path.join(dir, '../extension/background.mjs'), 'utf8');
  const bridge = fs.readFileSync(path.join(dir, '../extension/modules/native_bridge.mjs'), 'utf8');
  assert.ok(popup.includes("type: 'probe'") && popup.includes("type: 'probe_status'"), 'popup must trigger and poll probe');
  assert.ok(popup.includes("chrome.tabs.onActivated.addListener") && popup.includes("chrome.tabs.onUpdated.addListener"), 'popup must re-probe on tab switch and navigation');
  assert.ok(popup.includes('renderProbe') && popup.includes('可下载') && popup.includes('不可下载'));
  assert.ok(popup.includes('res.videoId !== videoIdFrom(pageUrl)'), 'must discard stale probe results');
  assert.ok(popup.includes("HARD_FAIL = new Set(['PRIVATE', 'MEMBERS_ONLY'])"), 'only deterministic failures disable download');
  assert.ok(bg.includes('function startProbe(force = false)') && bg.includes('async function doProbe()') && bg.includes('extractYouTubeVideoUrl(tab?.url)'));
  assert.ok(!popup.includes('retryUrl'), 'still no cached retry URL');
  assert.ok(bridge.includes("action: 'probe'") && bridge.includes("action: 'probe_status'") && bridge.includes("action: 'probe_cancel'"));
});

test('failed download resumes partial and running download can be cancelled', () => {
  const dir = path.dirname(fileURLToPath(import.meta.url));
  const popup = fs.readFileSync(path.join(dir, '../extension/popup.mjs'), 'utf8');
  const bg = fs.readFileSync(path.join(dir, '../extension/background.mjs'), 'utf8');
  const bridge = fs.readFileSync(path.join(dir, '../extension/modules/native_bridge.mjs'), 'utf8');
  assert.ok(popup.includes("downloadText: merging ? '合并中…' : '取消下载'"), 'running state exposes cancel');
  assert.ok(popup.includes("type: 'cancel_download'") && popup.includes("activeState === 'running'"));
  assert.ok(popup.includes('继续下载') && popup.includes('已取消 · 可继续下载'), 'failed/cancelled offers resume');
  assert.ok(!popup.includes('重试下载'), 'no misleading retry label');
  assert.ok(bridge.includes("action: 'cancel'"), 'native bridge exposes cancel action');
  assert.ok(bg.includes('cancelDownloadNative') && bg.includes('runningPromise || Promise.resolve()'), 'cancel waits for in-flight start');
  assert.ok(bg.includes('status.canceled'), 'alarm must not report cancelled as failed');
});

test('cookies work for any http(s) site while download stays YouTube-only', () => {
  const dir = path.dirname(fileURLToPath(import.meta.url));
  const read = (rel) => fs.readFileSync(path.join(dir, rel), 'utf8');
  const popup = read('../extension/popup.mjs');
  const bg = read('../extension/background.mjs');
  const html = read('../extension/popup.html');
  const manifest = JSON.parse(read('../extension/manifest.json'));
  const host = read('../native-host/quqi_host.py');

  assert.deepEqual([...manifest.host_permissions].sort(), ['http://*/*', 'https://*/*']);
  assert.ok(!manifest.permissions.includes('tabs'), 'host permissions already expose tab.url');
  assert.ok(popup.includes("isCookiePage = (url) => /^https?:\\/\\//i.test(url)"));
  assert.ok(bg.includes('siteOf(tab?.url)') && bg.includes('cookieTargets(site)') && bg.includes('cookieFileName(site)'));
  assert.ok(bg.includes('getInfoNative()') && bg.includes('info?.version !== chrome.runtime.getManifest().version'), 'host version must match');
  assert.ok(bg.includes("await writeCookies(settings, tab, 'youtube.com')"), 'download refreshes YouTube/Google cookies');
  assert.ok(bg.includes("state: 'idle'"), 'non-YouTube probe returns idle without errors');
  assert.ok(bg.includes('startProbe(message.force === true)'), 'probe supports force refresh');
  assert.ok(popup.includes('if (isVideoPage(pageUrl)) await startProbe();'), 'non-YouTube page must not probe');
  assert.ok(popup.includes('else { stopProbe(); render({ state: \'idle\' }, pageUrl); }'), 'tab switch clears stale probe');
  assert.ok(popup.includes('if (gotCookies && isVideoPage(pageUrl)) startProbe(2, true);'));
  assert.ok(html.includes('只导出当前站点 Cookie，不下载视频'));
  assert.ok(host.includes('def canonical_cookie_path(settings, filename=None)') && host.includes('COOKIE_FILE = '));
  assert.ok(host.includes('canonical_cookie_path(settings, msg.get("fileName"))'));
});

test('popup is compact and options default to highest quality', () => {
  const dir = path.dirname(fileURLToPath(import.meta.url));
  const css = fs.readFileSync(path.join(dir, '../extension/popup.css'), 'utf8');
  const options = fs.readFileSync(path.join(dir, '../extension/options.html'), 'utf8');
  assert.ok(css.includes('width: 320px'));
  assert.ok(css.includes('flex: 1'), 'actions must be a single row');
  assert.ok(options.includes('最高画质（默认）') && options.includes('value="1440"'));
});
