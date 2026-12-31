/**
 * 与本地直写组件（Native Messaging host: com.quqi.cookies）通信。
 * 用于把 Cookie 文件静默覆盖写入任意固定绝对路径。
 */

export const NATIVE_HOST_NAME = 'com.quqi.cookies';

export class NativeHostError extends Error {
  constructor(code, message) {
    super(message);
    this.name = 'NativeHostError';
    this.code = code;
  }
}

const classifyError = (raw) => {
  const msg = String(raw || '');
  if (/not found|no such host|forbidden|not registered/i.test(msg)) {
    return new NativeHostError('NOT_INSTALLED', '本地直写组件未安装或扩展 ID 不匹配');
  }
  return new NativeHostError('HOST_FAILED', `本地直写组件异常：${msg || '连接中断'}`);
};

export function callNative(message, timeoutMs = 10000) {
  return new Promise((resolve, reject) => {
    let port;
    try {
      port = chrome.runtime.connectNative(NATIVE_HOST_NAME);
    } catch (err) {
      reject(classifyError(chrome.runtime.lastError?.message || err?.message));
      return;
    }

    let settled = false;
    const finish = (fn, value) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      try { port.disconnect(); } catch { /* ignore */ }
      fn(value);
    };

    const timer = setTimeout(() => {
      finish(reject, new NativeHostError('TIMEOUT', '本地直写组件响应超时'));
    }, timeoutMs);

    port.onMessage.addListener((response) => {
      if (!response || typeof response !== 'object') {
        finish(reject, new NativeHostError('BAD_RESPONSE', '本地直写组件返回了无效数据'));
        return;
      }
      if (response.ok) {
        finish(resolve, response);
      } else {
        finish(reject, new NativeHostError('WRITE_FAILED', response.error || '写入失败'));
      }
    });

    port.onDisconnect.addListener(() => {
      const err = classifyError(chrome.runtime.lastError?.message);
      finish(reject, err);
    });

    try {
      port.postMessage(message);
    } catch (err) {
      finish(reject, classifyError(err?.message));
    }
  });
}

export const writeCookieNative = (text, cookieDir = '', fileName = '') =>
  callNative({ action: 'write', text, cookieDir, fileName });
export const getInfoNative = () => callNative({ action: 'info' }, 5000);
export const revealNative = (target = 'download', downloadDir = '') =>
  callNative({ action: 'reveal', target, downloadDir }, 5000);
export const startDownloadNative = (payload) => callNative({ action: 'download', ...payload }, 8000);
export const cancelDownloadNative = (payload = {}) => callNative({ action: 'cancel', ...payload }, 8000);
export const checkDownloadStatus = () => callNative({ action: 'status' }, 5000);
export const getHistoryNative = () => callNative({ action: 'history' }, 5000);
export const probeNative = (payload) => callNative({ action: 'probe', ...payload }, 10000);
export const probeStatusNative = (payload = {}) => callNative({ action: 'probe_status', ...payload }, 5000);
export const probeCancelNative = () => callNative({ action: 'probe_cancel' }, 5000);
