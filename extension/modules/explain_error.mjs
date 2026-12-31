/** 把 yt-dlp 原文转成一句中文人话，永不把英文堆栈直接铺给用户。 */
export const explainError = (tail = '') => {
  const t = String(tail);
  // 只从真正的 ERROR / Traceback 行判断，避免正常 "Solving JS challenges using deno" 日志误判
  const errLines = t.split(/\r?\n/).filter((l) => /^\s*(?:ERROR:|Traceback|\[WinError|PermissionError|\[Errno)/i.test(l));
  const e = errLines.length ? errLines.join('\n') : t;
  if (/\[WinError (?:5|32|33)\]|Access is denied|Permission denied|being used by another process|拒绝访问/i.test(e)) {
    return '文件被占用，关闭播放或扫描该视频的程序后重试';
  }
  if (/\[WinError 112\]|No space left|disk full/i.test(e)) {
    return '磁盘空间不足，请清理后重试';
  }
  if (/\[WinError (?:17|123|183|206)\]/i.test(e)) {
    return '路径不可用或过长，请换一个下载目录';
  }
  if (/Sign in to confirm|not logged in|Login required|HTTP Error 403/i.test(e)) {
    return '登录已过期，请重新获取曲奇';
  }
  if (/Private video|Members-only|age-restricted/i.test(e)) {
    return '视频需要权限或年龄验证';
  }
  if (/Requested format is not available/i.test(e)) {
    return '该清晰度不可用，请调高画质上限';
  }
  if (/The page needs to be reloaded|n challenge solving failed|addOnDisposeCallback|No module named/i.test(e)) {
    return 'YouTube 验证失败，内核过旧';
  }
  if (/ffmpeg.*(?:not found|not installed|Unable to)|ERROR:.*ffmpeg/i.test(e)) {
    return '缺少 ffmpeg，无法合并视频';
  }
  if (/bytes read.*more expected|Giving up after|IncompleteRead/i.test(e)) {
    return '网络多次中断，点重试可续传';
  }
  if (/Timed out|Connection reset|Unable to download|HTTP Error 50[023]/i.test(e)) {
    return '网络超时，请稍后重试';
  }
  if (/Unsupported URL|No video formats found|\[generic\]/i.test(e)) {
    return '当前页不是可下载的视频';
  }
  if (/ERROR:|Traceback/i.test(e)) {
    return '下载失败，点获取曲奇后重试';
  }
  return '下载失败，请重试';
};
