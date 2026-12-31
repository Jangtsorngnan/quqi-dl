import { revealNative } from './modules/native_bridge.mjs';

const $ = (id) => document.getElementById(id);

const DEFAULTS = {
  downloadDir: '',
  cookieDir: '',
  audioOnly: false,
  quality: '',
  notify: true,
};

let info = null;

const save = async () => {
  const content = document.querySelector('input[name="content"]:checked')?.value || 'video';
  await chrome.storage.local.set({
    cookieDir: $('cookieDir').value.trim(),
    downloadDir: $('downloadDir').value.trim(),
    audioOnly: content === 'audio',
    quality: $('quality').value,
    notify: $('notify').checked,
  });
};

const load = async () => {
  const s = { ...DEFAULTS, ...(await chrome.storage.local.get(null)) };
  document.querySelector(`input[name="content"][value="${s.audioOnly ? 'audio' : 'video'}"]`).checked = true;
  $('cookieDir').value = s.cookieDir || '';
  $('downloadDir').value = s.downloadDir || '';
  $('quality').value = s.quality || '';
  $('notify').checked = s.notify !== false;
};

const refreshInfo = async () => {
  const status = $('status');
  try {
    const res = await chrome.runtime.sendMessage({ type: 'info' });
    if (!res?.ok) throw new Error(res?.error || '未连接');
    info = res.info;
    $('cookieFile').textContent = info.cookieFile || '未绑定';
    $('cookieFile').title = info.cookieFile || '';
    if (!info.ready) {
      status.className = 'hint bad';
      status.textContent = '下载内核缺失，请双击「一键安装.bat」';
    } else if (info.rootMissing) {
      status.className = 'hint bad';
      status.textContent = '程序根目录未找到，请双击「一键安装.bat」重新绑定';
    } else {
      status.className = 'hint ok';
      status.textContent = `已就绪 · yt-dlp ${info.ytdlpVersion || '已安装'}${info.ffmpeg ? '' : ' · 缺 ffmpeg（仅音频/合并需要）'}`;
    }
    $('cookieDir').placeholder = `默认：${info.root || '程序根目录'}`;
    $('downloadDir').placeholder = info.downloadDir ? `默认：${info.downloadDir}` : '使用默认下载目录';
  } catch (err) {
    status.className = 'hint bad';
    status.textContent = `本地组件未就绪：${err.message}。请双击「一键安装.bat」`;
  }
};

const showError = (err) => {
  $('status').className = 'hint bad';
  $('status').textContent = err.message;
};

document.querySelectorAll('input, select').forEach((el) => el.addEventListener('change', save));
$('cookieDir').addEventListener('blur', save);
$('downloadDir').addEventListener('blur', save);
$('openCookie').addEventListener('click', async () => {
  await save();
  revealNative('cookie').catch(showError);
});
$('openFolder').addEventListener('click', async () => {
  await save();
  revealNative('download', $('downloadDir').value.trim()).catch(showError);
});

load().then(refreshInfo);
