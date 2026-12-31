import {
  checkDownloadStatus,
  getHistoryNative,
  revealNative,
} from './modules/native_bridge.mjs';
import { explainError } from './modules/explain_error.mjs';

const $ = (id) => document.getElementById(id);
let timer = null;
let pollEpoch = 0;
let pollInFlight = false;
let canceling = false;
let probeTimer = null;
let probeEpoch = 0;
let currentDir = '';
let activeState = 'idle';

const videoIdFrom = (text) => {
  const m = String(text || '').match(/(?:[?&]v=|youtu\.be\/|\/(?:shorts|live|embed)\/)([A-Za-z0-9_-]{11})/);
  return m ? m[1] : '';
};

const isVideoPage = (url) => {
  try {
    const u = new URL(url);
    const h = u.hostname.toLowerCase();
    if (!/^(youtube\.com|www\.youtube\.com|m\.youtube\.com|youtu\.be)$/.test(h)) return false;
    return Boolean(videoIdFrom(url));
  } catch { return false; }
};

const isCookiePage = (url) => /^https?:\/\//i.test(url);

const prettyTime = (ts) => (ts ? new Date(ts * 1000).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' }) : '');

const prettyDuration = (sec) => {
  const s = Math.max(0, Math.floor(sec || 0));
  if (!s) return '';
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  const pad = (n) => String(n).padStart(2, '0');
  return h ? `${h}:${pad(m)}:${pad(r)}` : `${m}:${pad(r)}`;
};

const uiError = (msg) => (/[\u4e00-\u9fa5]/.test(String(msg || '')) ? String(msg).slice(0, 36) : explainError(msg));

const historyTitle = (item) => {
  let t = String(item.title || '').trim()
    .replace(/\.[a-z0-9]{2,5}$/i, '')
    .replace(/_/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
  if (!t || t.length < 2 || t.length > 80 || /未命名视频|untitled|unknown_video|^\[youtube\]|ERROR:|Traceback|QUQI\|/i.test(t)) {
    const vid = videoIdFrom(item.url) || videoIdFrom(item.tail);
    t = vid ? `YouTube 视频 · ${vid}` : (prettyTime(item.end || item.start) ? `${prettyTime(item.end || item.start)} 的下载` : '上次下载');
  }
  return t;
};

const renderStatus = ({ state, text, sub = '', meta = '', percent = 0, indeterminate = false, error = false }) => {
  activeState = state;
  $('status').textContent = text;
  $('dot').className = 'dot' + (state === 'failed' ? ' failed'
    : (state === 'ok' ? ' ok'
      : (state === 'running' || state === 'probing' ? ' busy' : '')));
  $('meta').textContent = meta;
  const bar = $('bar');
  const sliding = indeterminate || state === 'probing';
  // warn 用于「受限但可试」：不闪、不标红、不禁用按钮
  bar.className = 'bar'
    + (sliding ? ' indeterminate' : '')
    + (state === 'probing' ? ' probing' : '')
    + (state === 'ok' ? ' ok' : '')
    + (error ? ' failed' : '');
  bar.style.width = sliding ? '' : `${Math.max(0, Math.min(100, percent))}%`;
  const el = $('sub');
  el.textContent = sub;
  el.className = error ? 'err' : 'subtitle';
};

const setButtons = ({ downloadText = '一键下载', downloadDisabled = false, cookiesDisabled = false }) => {
  $('download').textContent = downloadText;
  $('download').classList.toggle('cancel', downloadText === '取消下载');
  $('download').title = downloadText === '取消下载' ? '取消当前下载，保留进度可继续' : '仅 YouTube 视频页可下载';
  $('download').disabled = downloadDisabled;
  $('cookies').disabled = cookiesDisabled;
};

const resetButtons = (text = '一键下载', downloadDisabled = !isVideoPage(pageUrl)) =>
  setButtons({ downloadText: text, downloadDisabled, cookiesDisabled: !isCookiePage(pageUrl) });

const showNotReady = () => {
  renderStatus({ state: 'failed', text: '组件未就绪', sub: '请双击「一键安装.bat」', error: true });
  setButtons({ downloadText: '一键下载', downloadDisabled: true, cookiesDisabled: true });
};

const sameVideo = (a, b) => Boolean(videoIdFrom(a) && videoIdFrom(a) === videoIdFrom(b));

const render = (st, pageUrl) => {
  if (st.state === 'running') {
    currentDir = st.downloadDir || currentDir;
    const indeterminate = !(st.percent > 0);
    const meta = [
      !indeterminate ? `${Math.round(st.percent)}%` : '',
      st.speed,
      st.eta && st.eta !== 'NA' ? `剩 ${st.eta}` : '',
    ].filter(Boolean).join(' · ');
    const merging = st.stage === 'postprocessing' || st.stage === 'postprocess';
    const bits = [
      st.title,
      merging ? '正在合并处理' : '',
      st.resumed ? `已自动续连 ${st.resumed} 次` : '',
    ].filter(Boolean);
    renderStatus({ state: 'running', text: '正在下载', sub: bits.join(' · ') || '正在获取视频信息…', meta, percent: st.percent || 0, indeterminate });
    setButtons({ downloadText: merging ? '合并中…' : '取消下载', downloadDisabled: merging, cookiesDisabled: true });
    return;
  }
  if (st.state === 'done') {
    currentDir = st.downloadDir || currentDir;
    renderStatus({ state: 'done', text: '下载完成', sub: st.title || '视频已保存', meta: '100%', percent: 100 });
    resetButtons();
    return;
  }
  if (st.state === 'failed') {
    currentDir = st.downloadDir || currentDir;
    const same = sameVideo(st.url, pageUrl);
    renderStatus({
      state: 'failed', text: st.canceled ? '已取消' : '下载失败',
      sub: st.canceled ? (same ? '已取消 · 可继续下载' : '已取消（非当前页视频）') : uiError(st.tail),
      percent: st.percent || 0, error: !st.canceled,
    });
    resetButtons(same ? '继续下载' : '一键下载');
    return;
  }
  renderStatus({
    state: 'idle',
    text: isVideoPage(pageUrl) ? '等待下载' : '可获取曲奇',
    sub: isVideoPage(pageUrl) ? '点「一键下载」开始' : (isCookiePage(pageUrl) ? '仅 YouTube 视频可下载 · 点「获取曲奇」' : '当前页面不支持读取 Cookie'),
  });
  resetButtons();
};

const stopTimer = () => {
  if (timer) { clearTimeout(timer); timer = null; }
  pollEpoch++;
};

const schedule = () => {
  if (timer || pollInFlight) return;
  const epoch = pollEpoch;
  const tick = async () => {
    timer = null;
    pollInFlight = true;
    try {
      const st = await checkDownloadStatus();
      if (epoch !== pollEpoch || canceling) return;
      render(st, pageUrl);
      if (st.state === 'running') timer = setTimeout(tick, 1000);
      else refreshHistory();
    } catch {
      if (epoch !== pollEpoch || canceling) return;
      showNotReady();
    } finally {
      pollInFlight = false;
    }
  };
  timer = setTimeout(tick, 80);
};

const HARD_FAIL = new Set(['PRIVATE', 'MEMBERS_ONLY']);

const renderProbe = (res) => {
  if (res.videoId && res.videoId !== videoIdFrom(pageUrl)) return; // 绝不显示上一个视频的结论
  if (res.code === 'OK') {
    const meta = [res.bestQuality, prettyDuration(res.duration)].filter(Boolean).join(' · ');
    renderStatus({ state: 'ok', text: '可下载', sub: res.title || '当前视频可下载', meta, percent: 100 });
    resetButtons();
    return;
  }
  const hard = HARD_FAIL.has(res.code);
  renderStatus({
    state: hard ? 'failed' : 'warn',
    text: hard ? '不可下载' : '受限·可试',
    sub: res.reason || '当前视频暂不可下载',
    meta: hard ? '' : '可强行下载',
    percent: 100, error: hard,
  });
  resetButtons('一键下载', hard ? true : !isVideoPage(pageUrl));
};

const stopProbe = () => {
  if (probeTimer) { clearTimeout(probeTimer); probeTimer = null; }
  probeEpoch++;
};

// 每次点图标打开面板都重新激活一次真实探测，不缓存、不写 Cookie、不碰下载任务
const startProbe = async (retry = 2, force = false) => {
  stopProbe();
  const epoch = probeEpoch;
  renderStatus({ state: 'probing', text: '检测中…', sub: '正在抓取当前视频信息…', indeterminate: true });
  resetButtons('一键下载', !isVideoPage(pageUrl));
  let res;
  try {
    res = await chrome.runtime.sendMessage({ type: 'probe', force });
  } catch {
    showNotReady();
    return;
  }
  if (epoch !== probeEpoch) return;
  if (!res?.ok) {
    renderStatus({ state: 'failed', text: '检测失败', sub: uiError(res?.error) || '请稍后重试', error: true });
    return;
  }
  if (res.state === 'downloading') { schedule(); return; }
  if (res.state === 'stale') {
    if (retry > 0) { probeTimer = setTimeout(() => startProbe(retry - 1), 400); return; }
    renderStatus({ state: 'warn', text: '检测中…', sub: '稍后点图标重试', percent: 100 });
    return;
  }
  if (res.state === 'result') { renderProbe(res); return; }
  const poll = async () => {
    probeTimer = null;
    if (epoch !== probeEpoch) return;
    let st;
    try {
      st = await chrome.runtime.sendMessage({
        type: 'probe_status', probeId: res.probeId || '', videoId: res.videoId || '',
      });
    } catch { return; }
    if (epoch !== probeEpoch || !st?.ok) return;
    if (st.state === 'probing') { probeTimer = setTimeout(poll, 600); return; }
    if (st.state === 'result') { renderProbe(st); return; }
    render({ state: 'idle' }, pageUrl);
  };
  probeTimer = setTimeout(poll, 600);
};

const refreshHistory = async () => {
  try {
    const res = await getHistoryNative();
    const items = (res.items || []).slice(0, 3);
    const ul = $('list');
    ul.innerHTML = '';
    if (!items.length) {
      const li = document.createElement('li');
      li.className = 'empty';
      li.textContent = '暂无记录';
      ul.appendChild(li);
      return;
    }
    for (const item of items) {
      const li = document.createElement('li');
      if (item.state === 'failed' && !item.canceled) li.className = 'bad';
      li.title = item.state === 'done' ? '点击打开下载目录' : (item.canceled ? '点击查看已取消任务' : '点击查看失败原因');
      const chip = document.createElement('span');
      chip.className = 'chip';
      chip.textContent = item.state === 'done' ? '完成' : (item.canceled ? '已取消' : '失败');
      const name = document.createElement('span');
      name.className = 'name';
      name.textContent = historyTitle(item);
      const time = document.createElement('span');
      time.className = 'time';
      time.textContent = prettyTime(item.end || item.start);
      li.append(chip, name, time);
      li.addEventListener('click', () => {
        if (item.state === 'done') {
          revealNative('download', item.downloadDir).catch(() => {});
        } else {
          const same = sameVideo(item.url, pageUrl);
          renderStatus({
            state: 'failed', text: item.canceled ? '已取消' : '下载失败',
            sub: item.canceled ? (same ? '已取消 · 可继续下载' : '已取消（非当前页视频）') : uiError(item.tail),
            percent: 0, error: !item.canceled,
          });
          resetButtons(same ? '继续下载' : '一键下载');
        }
      });
      ul.appendChild(li);
    }
  } catch { /* 历史不影响主流程 */ }
};

let pageUrl = '';

const refreshPageUrl = async () => {
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    pageUrl = tab?.url || '';
  } catch { /* 忽略 */ }
};

const recheck = async () => {
  if (canceling) return;
  try {
    const st = await checkDownloadStatus();
    if (st.state === 'running') {
      render(st, pageUrl);
      stopProbe();
      schedule();
      return;
    }
  } catch { /* 组件未就绪时由 startProbe 统一提示 */ }
  if (isVideoPage(pageUrl)) await startProbe();
  else { stopProbe(); render({ state: 'idle' }, pageUrl); }
};

const init = async () => {
  await refreshPageUrl();
  try {
    const infoRes = await chrome.runtime.sendMessage({ type: 'info' });
    if (!infoRes?.ok || !infoRes.info?.ready) { showNotReady(); return; }
  } catch {
    showNotReady();
    return;
  }
  await recheck();
  refreshHistory();
};

chrome.tabs.onActivated.addListener(async () => {
  await refreshPageUrl();
  await recheck();
});

chrome.tabs.onUpdated.addListener(async (tabId, change) => {
  if (!change.url || canceling) return;
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (tab?.id === tabId) { await refreshPageUrl(); await recheck(); }
});

$('settings').addEventListener('click', () => chrome.runtime.openOptionsPage());
$('openFolder').addEventListener('click', () => revealNative('download', currentDir).catch(() => {}));

$('download').addEventListener('click', async () => {
  stopTimer();
  if (activeState === 'running') {
    stopProbe();
    canceling = true;
    setButtons({ downloadText: '取消中…', downloadDisabled: true, cookiesDisabled: true });
    try {
      const res = await chrome.runtime.sendMessage({ type: 'cancel_download' });
      if (!res?.ok) throw new Error(res?.error || '请稍后重试');
      if (res.state === 'done' || res.state === 'idle') {
        schedule();
      } else {
        render({ state: 'failed', canceled: true, url: res.url, percent: res.percent }, pageUrl);
        refreshHistory();
      }
    } catch (err) {
      renderStatus({ state: 'failed', text: '取消失败', sub: uiError(err.message), error: true });
      schedule();
    } finally {
      canceling = false;
    }
    return;
  }
  stopProbe();
  setButtons({ downloadText: '下载中…', downloadDisabled: true, cookiesDisabled: true });
  renderStatus({ state: 'running', text: '正在下载', sub: '正在获取视频信息…', indeterminate: true });
  try {
    // 永远以当前打开的标签页为准，绝不复用上次失败/历史任务的 URL
    const res = await chrome.runtime.sendMessage({ type: 'startDownload' });
    if (!res?.ok) {
      renderStatus({ state: 'failed', text: '下载失败', sub: uiError(res?.error) || '请重试', error: true });
      resetButtons();
      return;
    }
    if (res.state === 'cookies') return;
    if (res.already) {
      renderStatus({ state: 'running', text: '正在下载', sub: res.title || '上一个视频仍在下载中', indeterminate: true });
      schedule();
      return;
    }
    schedule();
  } catch (err) {
    renderStatus({ state: 'failed', text: '下载失败', sub: uiError(err.message), error: true });
    resetButtons();
  }
});

$('cookies').addEventListener('click', async () => {
  stopTimer();
  stopProbe();
  let gotCookies = false;
  setButtons({ downloadText: '一键下载', downloadDisabled: true, cookiesDisabled: true });
  renderStatus({ state: 'cookies', text: '获取中…', sub: '正在读取当前站点 Cookie…' });
  try {
    const res = await chrome.runtime.sendMessage({ type: 'cookies' });
    if (!res?.ok) {
      renderStatus({ state: 'failed', text: '获取失败', sub: uiError(res?.error) || '当前站点没有可读取的 Cookie', error: true });
    } else {
      const name = (res.path || '').split(/[\\/]/).pop() || 'cookies.txt';
      renderStatus({ state: 'cookies', text: '曲奇已获取', sub: `已写入 ${name} · ${res.count} 条` });
      gotCookies = true;
    }
  } catch (err) {
    renderStatus({ state: 'failed', text: '获取失败', sub: uiError(err.message), error: true });
  }
  resetButtons();
  if (gotCookies && isVideoPage(pageUrl)) startProbe(2, true);
});

init();
