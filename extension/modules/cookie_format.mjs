/**
 * 将 chrome.cookies.Cookie[] 序列化为 yt-dlp / curl 兼容的 Netscape cookies.txt
 *
 * 关键修正（相对原插件 Get cookies.txt LOCALLY 0.7.2）：
 * - 以 hostOnly 而非前导点判断第 2 列，并规范化域名前导点，避免 Python assert 失败
 * - 过滤过期 cookie 与控制字符，防止整文件解析失败
 * - HttpOnly cookie 加 #HttpOnly_ 前缀
 * - Windows 使用 CRLF 行尾（yt-dlp FAQ 推荐）
 */

const CONTROL_CHARS = /[\x00-\x1f\x7f\u0085\u2028\u2029]/g;

const sanitize = (value) => String(value ?? '').replace(CONTROL_CHARS, '');

const normalizeDomain = (domain, hostOnly) => {
  let d = sanitize(domain).replace(/^\.+/, '').toLowerCase();
  if (!d) return '';
  return hostOnly ? d : `.${d}`;
};

const toNetscapeRow = (cookie) => {
  const domain = normalizeDomain(cookie.domain, cookie.hostOnly);
  if (!domain || !cookie.name) return null;

  const includeSubdomains = !cookie.hostOnly ? 'TRUE' : 'FALSE';
  const secure = cookie.secure ? 'TRUE' : 'FALSE';
  const expiry =
    Number.isFinite(cookie.expirationDate) && cookie.expirationDate > 0
      ? Math.floor(cookie.expirationDate).toString()
      : '0';
  const name = sanitize(cookie.name);
  const value = sanitize(cookie.value);
  const prefix = cookie.httpOnly ? '#HttpOnly_' : '';

  return [
    `${prefix}${domain}`,
    includeSubdomains,
    sanitize(cookie.path || '/'),
    secure,
    expiry,
    name,
    value,
  ].join('\t');
};

export const toNetscapeText = (cookies) => {
  const rows = [];
  for (const cookie of cookies) {
    const row = toNetscapeRow(cookie);
    if (row) rows.push(row);
  }
  return [
    '# Netscape HTTP Cookie File',
    '# Generated locally by 曲奇获取 - do not edit',
    '',
    ...rows,
    '',
  ].join('\r\n');
};
