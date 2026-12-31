# -*- coding: utf-8 -*-
"""曲奇下载 - 本地直写与 yt-dlp 下载组件（Chrome Native Messaging host: com.quqi.cookies）

协议：4 字节小端长度 + UTF-8 JSON；stdout 只允许输出协议帧，日志一律写 stderr。
- Cookie 默认写入「程序根目录」的 youtube_cookies.txt（YouTube 家族）或 <site>_cookies.txt（其他站点）
- 视频下载沿用 Open Video Downloader 的目录/模板/格式设置；没有 OVD 时独立可用
- write：原子覆盖 Cookie 文件（扩展只传站点文件名，禁止传路径）
- download：原子单飞锁 + cookie 副本隔离 + 分离进程
- status / history / info / reveal：进度、记录、环境与打开目录
"""
import ctypes
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import traceback
import urllib.parse

HOST_VERSION = "4.5.0"
EXT_ID = "cclelndahbckbenkjhflpdbgdldlbecc"
EXPECTED_ORIGIN = "chrome-extension://%s/" % EXT_ID
MAX_MESSAGE = 1024 * 1024
MAX_COOKIE_TEXT = 512 * 1024
COOKIE_NAME = "youtube_cookies.txt"
COOKIE_FILE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,110}_cookies\.txt$")
MAX_RESUMES = 3

APPDATA = os.environ.get("APPDATA", "")
LOCALAPPDATA = os.environ.get("LOCALAPPDATA", "")
HERE = os.path.dirname(os.path.abspath(__file__))
OVD_DIR = os.path.join(APPDATA, "com.jelleglebbeek.youtube-dl-gui") if APPDATA else ""
OVD_CONFIG = os.path.join(OVD_DIR, "config.store.json") if OVD_DIR else ""
OVD_PREFS = os.path.join(OVD_DIR, "preferences.store.json") if OVD_DIR else ""
OVD_BIN = os.path.join(OVD_DIR, "bin") if OVD_DIR else ""
# 运行目录用纯 ASCII 名称，规避 bat / 非 ASCII 路径的编码兼容问题
WORK_DIR = os.path.join(LOCALAPPDATA, "QuqiGet") if LOCALAPPDATA else ""
CONFIG_FILE = os.path.join(HERE, "config.json")
JOBS_DIR = os.path.join(WORK_DIR, "jobs") if WORK_DIR else ""
CURRENT_JOB = os.path.join(JOBS_DIR, "current.json") if JOBS_DIR else ""
LOCK_FILE = os.path.join(WORK_DIR, "download.lock") if WORK_DIR else ""
# 可下载性探测与下载完全隔离：独立目录、独立锁，绝不进入 JOBS_DIR / download.lock
PROBES_DIR = os.path.join(WORK_DIR, "probes") if WORK_DIR else ""
PROBE_CURRENT = os.path.join(PROBES_DIR, "current.json") if PROBES_DIR else ""
PROBE_LOCK = os.path.join(WORK_DIR, "probe.lock") if WORK_DIR else ""
PROBE_TIMEOUT = 25
TMP_DIR = os.path.join(WORK_DIR, "tmp") if WORK_DIR else ""
VERSION_CACHE = os.path.join(WORK_DIR, "ytdlp_versions.json") if WORK_DIR else ""
DEFAULT_DOWNLOAD = os.path.join(os.path.expanduser("~"), "Downloads")
LOCK_TTL = 2 * 3600

VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
JOB_ID = re.compile(r"^\d{13}$")
PROBE_ID = JOB_ID
BAD_CHARS = re.compile(r'[<>"|?*\x00-\x1f]')
RESERVED = re.compile(r"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\.|$)|(\.|\s)$", re.IGNORECASE)
VERSION_RE = re.compile(r"^(\d{4})\.(\d{2})\.(\d{2})")
EXTRACTOR_ARGS_OK = re.compile(r"^[A-Za-z0-9_:\- .,=/]{0,200}$")
# 这些是确定性失败，自动续连只会重复报错，不应循环重试
# 注：WinError 17（跨卷）/112（磁盘满）不在此列，属于可恢复或环境问题
FATAL_ERROR_RE = re.compile(
    r"\[WinError (?:5|32|33|123|183|206)\]|Access is denied|Permission denied"
    r"|being used by another process|拒绝访问|Sign in to confirm"
    r"|Private video|Members-only|Unsupported URL|Requested format is not available",
    re.IGNORECASE,
)
EXIT_SENTINEL = re.compile(r"^QUQI\|EXIT\|(-?\d+)\s*$", re.M)
# 由独立 pythonw 包装进程启动 yt-dlp，结束后向日志写入精确退出码哨兵
LAUNCH_WRAPPER = (
    "import subprocess,sys\n"
    "log,mode,cwd,cmd=sys.argv[1],sys.argv[2],sys.argv[3],sys.argv[4:]\n"
    "f=open(log,'ab' if mode=='1' else 'wb')\n"
    "p=subprocess.Popen(cmd,cwd=cwd,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,"
    "creationflags=0x8|0x200|0x08000000)\n"
    "rc=p.wait()\n"
    "f.write(('\\nQUQI|EXIT|%d\\n'%rc).encode('ascii'));f.flush();f.close()\n"
    "sys.exit(rc)\n"
)
IMPERSONATE_OK = {
    "", "none", "any", "chrome", "firefox", "safari", "edge",
    "chrome_android", "firefox_android", "safari_ios",
}


def as_dict(value):
    return value if isinstance(value, dict) else {}


def as_str(value, default=""):
    return value if isinstance(value, str) else default


def read_message():
    raw_len = sys.stdin.buffer.read(4)
    if len(raw_len) < 4:
        return None
    length = struct.unpack("<I", raw_len)[0]
    if length > MAX_MESSAGE:
        raise ValueError("消息超过 1MB 协议上限")
    chunks = []
    remaining = length
    while remaining > 0:
        chunk = sys.stdin.buffer.read(remaining)
        if not chunk:
            raise EOFError("消息读取中断")
        chunks.append(chunk)
        remaining -= len(chunk)
    return json.loads(b"".join(chunks).decode("utf-8"))


def write_message(obj):
    data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    if len(data) > MAX_MESSAGE:
        raise ValueError("响应超过 1MB 协议上限")
    sys.stdout.buffer.write(struct.pack("<I", len(data)))
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default if default is not None else {}


def remove_quiet(path):
    try:
        os.remove(path)
    except OSError:
        pass


def atomic_write_bytes(path, raw):
    """原子写文件：先写同目录临时文件再 os.replace，杜绝半写与副本残留。"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".%d.tmp" % os.getpid()
    try:
        with open(tmp, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            remove_quiet(tmp)


def copy_cookie_for_task(cookie_file, dest):
    """为下载或探测复制一份独立 Cookie 副本，避免 yt-dlp 回写污染主文件。"""
    with open(cookie_file, "rb") as src:
        atomic_write_bytes(dest, src.read())


def atomic_write_json(path, obj):
    atomic_write_bytes(path, json.dumps(obj, ensure_ascii=False).encode("utf-8"))


def real_in_root(path, root):
    """返回位于 root 内的普通文件真实路径（拒绝链接/重解析点），否则空串。"""
    if not path or not root:
        return ""
    try:
        real = os.path.realpath(path)
        if (os.path.dirname(real) != os.path.realpath(root)
                or os.path.islink(path) or has_reparse(path) or not os.path.isfile(real)):
            return ""
        return real
    except OSError:
        return ""


def is_job_file(path, *extensions):
    real = real_in_root(path, JOBS_DIR)
    return bool(real and (not extensions or os.path.splitext(real)[1].lower() in extensions))


def safe_remove_in(path, root):
    remove_quiet(real_in_root(path, root))


def install_config():
    """读取安装器写入的 config.json，获得程序根目录与可选 Cookie 覆写路径。"""
    return as_dict(load_json(CONFIG_FILE))


def program_root():
    """程序根目录：用户双击「一键安装.bat」所在的那个文件夹。"""
    root = as_str(install_config().get("root")).strip()
    return os.path.realpath(root) if root else ""


def system_roots():
    roots = []
    system_root = os.environ.get("SystemRoot", r"C:\Windows")
    if system_root:
        roots.append(os.path.realpath(system_root))
    for key in ("ProgramFiles", "ProgramFiles(x86)", "ProgramData"):
        p = os.environ.get(key)
        if p:
            roots.append(os.path.realpath(p))
    return roots


def is_within(path, root):
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:
        return False


def has_reparse(path):
    try:
        st = os.stat(path)
        return bool(getattr(st, "st_file_attributes", 0) & 0x400)
    except OSError:
        return False


def validate_dir(path):
    """校验写入/读取目录：拒绝系统目录、他人目录、重解析点与非法路径。"""
    if not isinstance(path, str) or not path.strip():
        raise ValueError("目录为空")
    path = path.strip()
    if path.startswith("\\\\") or path.startswith("//"):
        raise ValueError("不允许网络共享路径")
    drive, rest = os.path.splitdrive(path)
    if not drive or not rest or len(rest) <= 1:
        raise ValueError("不允许使用盘符根目录")
    if BAD_CHARS.search(rest) or ":" in rest or rest.startswith((" ", ".")):
        raise ValueError("目录包含非法字符")
    for part in rest.replace("/", "\\").split("\\"):
        if part and RESERVED.search(part):
            raise ValueError("目录包含保留名或尾空格/尾点")
    real = os.path.realpath(os.path.abspath(path))
    if os.path.islink(path) or has_reparse(path):
        raise ValueError("不允许符号链接或 junction")
    # 逐级检查已存在祖先是否有重解析点（防止 junction 藏在中间层）
    base = os.path.splitdrive(real)[0] + os.sep
    cur = base
    for part in os.path.relpath(real, base).split(os.sep):
        cur = os.path.join(cur, part)
        if has_reparse(cur):
            raise ValueError("路径中包含 junction 或符号链接")
        if not os.path.isdir(cur) and os.path.exists(cur):
            break
    for root in system_roots():
        if is_within(real, root):
            raise ValueError("不允许访问系统目录")
    here = os.path.realpath(HERE)
    if real == here or is_within(real, here):
        raise ValueError("不允许访问组件自身目录")
    users_root = os.path.realpath(os.path.dirname(os.path.expanduser("~")))
    home = os.path.realpath(os.path.expanduser("~"))
    if is_within(real, users_root) and not is_within(real, home):
        raise ValueError("不允许访问其他用户目录")
    return real


def safe_template(value, default, allow_subdir=False):
    t = as_str(value, "").strip()
    if not t or t.startswith(("/", "\\", "-")):
        return default
    if ".." in t.replace("\\", "/").split("/") or ":" in t or "\x00" in t or "\\" in t:
        return default
    if not allow_subdir and "/" in t:
        return default
    return t


def safe_proxy(value):
    p = as_str(value, "").strip()
    if not p:
        return ""
    try:
        u = urllib.parse.urlsplit(p)
        if u.scheme.lower() not in ("http", "https", "socks5", "socks5h") or not u.hostname:
            return ""
    except ValueError:
        return ""
    return p


def ovd_settings():
    cfg = as_dict(load_json(OVD_CONFIG).get("config"))
    prefs = as_dict(load_json(OVD_PREFS).get("preferences"))
    auth = as_dict(cfg.get("auth"))
    output = as_dict(cfg.get("output"))
    paths = as_dict(prefs.get("paths"))
    network = as_dict(cfg.get("network"))
    try:
        concurrency = int(as_dict(cfg.get("performance")).get("maxConcurrency") or 4)
    except (TypeError, ValueError):
        concurrency = 4
    return {
        "maxConcurrency": max(1, min(8, concurrency)),
        "cookieFile": as_str(auth.get("cookieFile")),
        "cookieBrowser": as_str(auth.get("cookieBrowser"), "none"),
        "downloadDir": as_str(output.get("downloadDir")),
        "dirTemplate": safe_template(paths.get("videoDirectoryTemplate"), "", allow_subdir=True),
        "fileNameTemplate": safe_template(output.get("fileNameTemplate"), "%(title).200s-(%(height)sp%(fps).0d).%(ext)s"),
        "audioFileNameTemplate": safe_template(output.get("audioFileNameTemplate"), "%(title).200s-(%(abr)dk).%(ext)s"),
        "container": as_str(as_dict(output.get("video")).get("container"), "mp4"),
        "videoPolicy": as_str(as_dict(output.get("video")).get("policy"), "allowReencode"),
        "audioFormat": as_str(as_dict(output.get("audio")).get("format"), "mp3"),
        "addMetadata": output.get("addMetadata"),
        "addThumbnail": output.get("addThumbnail"),
        "restrictFilenames": output.get("restrictFilenames"),
        "proxy": safe_proxy(network.get("proxy")),
        "useProxy": bool(network.get("enableProxy")),
        "extractorArgs": as_str(network.get("extractorArgs")),
        "impersonate": as_str(network.get("impersonate"), "none"),
    }


def effective_settings(cookie_dir=""):
    """Cookie 固定写程序根目录；视频下载等选项跟随 OVD（有则跟随，无则默认）。"""
    s = ovd_settings()
    ovd = bool(OVD_CONFIG and os.path.isfile(OVD_CONFIG))
    cfg = install_config()
    root = program_root()
    s["ovd"] = ovd
    s["root"] = root
    s["rootMissing"] = not os.path.isdir(root)
    s["ovdCookieFile"] = s["cookieFile"]
    s["cookieDir"] = as_str(cookie_dir).strip() or as_str(cfg.get("cookieFile")).strip()
    default_cookie_dir = s["cookieDir"] or root or WORK_DIR
    s["cookieFile"] = os.path.join(default_cookie_dir, COOKIE_NAME) if default_cookie_dir else ""
    s["cookieSharedWithOvd"] = bool(
        s["ovdCookieFile"] and os.path.normcase(os.path.abspath(s["ovdCookieFile"]))
        == os.path.normcase(os.path.abspath(s["cookieFile"]))
    )
    s["cookieBrowser"] = "none"
    s["downloadDir"] = s["downloadDir"] or DEFAULT_DOWNLOAD
    s["addMetadata"] = bool(s["addMetadata"]) if ovd else True
    s["addThumbnail"] = bool(s["addThumbnail"]) if ovd else True
    s["restrictFilenames"] = bool(s["restrictFilenames"]) if ovd else False
    s["container"] = s["container"] if s["container"] in ("mp4", "mkv", "webm", "mov") else "mp4"
    s["audioFormat"] = s["audioFormat"] if s["audioFormat"] in ("mp3", "m4a", "opus", "flac", "wav") else "mp3"
    s["impersonate"] = s["impersonate"] if s["impersonate"] in IMPERSONATE_OK else "none"
    return s


def canonical_cookie_path(settings, filename=None):
    """Cookie 目标固定为 <程序根目录 或 显式目录>\\<youtube_cookies.txt 或 <site>_cookies.txt>。"""
    directory = as_str(settings.get("cookieDir")).strip()
    if not directory:
        root = as_str(settings.get("root")).strip()
        if not root:
            raise ValueError("程序根目录未绑定，请重新双击「一键安装.bat」")
        directory = root
    folder = validate_dir(directory)
    here = os.path.realpath(HERE)
    if is_within(folder, here):
        raise ValueError("不允许把 Cookie 写入组件自身目录")
    name = COOKIE_NAME if not filename else as_str(filename).lower()
    if name != COOKIE_NAME and (not name.isascii() or not COOKIE_FILE.fullmatch(name)):
        raise ValueError("Cookie 文件名无效")
    raw = os.path.join(folder, name)
    target = os.path.realpath(raw)
    if os.path.dirname(target) != folder or os.path.basename(target).lower() != name:
        raise ValueError("Cookie 目标路径无效")
    if os.path.islink(raw) or os.path.islink(target) or has_reparse(raw) or has_reparse(target) or os.path.isdir(target):
        raise ValueError("Cookie 目标不是普通文件")
    return target


def canonical_video_dir(settings, override=None):
    return validate_dir(override if override else settings["downloadDir"])


def validate_youtube_url(url):
    if not isinstance(url, str):
        raise ValueError("网址无效")
    url = url.strip()
    if not url or len(url) > 2048 or any(ord(c) < 32 or ord(c) == 127 for c in url):
        raise ValueError("网址无效")
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme.lower() != "https" or parts.username or parts.password:
        raise ValueError("只支持普通 YouTube 网页")
    allowed = (
        host in ("youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be",
                 "youtube-nocookie.com", "www.youtube-nocookie.com")
        or host.endswith((".youtube.com", ".youtube-nocookie.com"))
    )
    if not allowed:
        raise ValueError("请打开 YouTube 视频页再点")
    if host == "youtu.be":
        vid = parts.path.strip("/").split("/")[0]
    elif parts.path == "/watch":
        vid = urllib.parse.parse_qs(parts.query).get("v", [""])[0]
    else:
        m = re.match(r"^/(?:shorts|live|embed)/([^/?#]+)", parts.path)
        vid = m.group(1) if m else ""
    if not VIDEO_ID.match(vid):
        raise ValueError("当前不是具体的 YouTube 视频页，请打开要下载的视频再点")
    return "https://www.youtube.com/watch?v=" + vid


def video_id_from_url(url):
    m = re.search(r"(?:[?&]v=|youtu\.be/|/(?:shorts|live|embed)/)([A-Za-z0-9_-]{11})", as_str(url))
    return m.group(1) if m else ""


def clean_tab_title(title):
    t = as_str(title, "").strip()
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"\s*[-–—|]\s*YouTube\s*$", "", t, flags=re.IGNORECASE)
    t = "".join(c for c in t if ord(c) >= 32 and c not in '<>:"|?*')
    return t.strip()[:120]


def ytdlp_version(path):
    """解析 yt-dlp 版本号 (YYYY,MM,DD)，带 mtime 缓存避免反复启动进程。"""
    if not path or not os.path.isfile(path):
        return (0, 0, 0)
    try:
        st = os.stat(path)
    except OSError:
        return (0, 0, 0)
    key = os.path.normcase(os.path.abspath(path))
    cache = load_json(VERSION_CACHE)
    rec = cache.get(key)
    if isinstance(rec, dict) and rec.get("mtime") == st.st_mtime and isinstance(rec.get("ver"), list):
        try:
            return tuple(int(x) for x in rec["ver"])
        except (TypeError, ValueError):
            pass
    try:
        out = subprocess.check_output(
            [path, "--version"], text=True, timeout=8, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return (0, 0, 0)
    m = VERSION_RE.match(out)
    if not m:
        return (0, 0, 0)
    ver = tuple(int(x) for x in m.groups())
    cache[key] = {"mtime": st.st_mtime, "ver": list(ver)}
    try:
        atomic_write_json(VERSION_CACHE, cache)
    except OSError:
        pass
    return ver


def binary_candidates(name, extra=()):
    """工具候选：运行目录 / 程序目录 / OVD / 额外目录 / PATH，去重且只返存在文件。"""
    exe = name if name.endswith(".exe") else name + ".exe"
    paths = [
        os.path.join(WORK_DIR, "bin", exe) if WORK_DIR else "",
        os.path.join(HERE, "bin", exe),
        os.path.join(OVD_BIN, exe) if OVD_BIN else "",
        *(maker(exe) for maker in extra),
        shutil.which(name),
        shutil.which(exe),
    ]
    seen, out = set(), []
    for p in paths:
        if p and os.path.isfile(p):
            key = os.path.normcase(os.path.abspath(p))
            if key not in seen:
                seen.add(key)
                out.append(p)
    return out


def ytdlp_candidates():
    extra = (
        lambda exe: os.path.join(LOCALAPPDATA, exe) if LOCALAPPDATA else "",
        lambda exe: os.path.join(APPDATA, "media-downloader", "bin", exe) if APPDATA else "",
    )
    return binary_candidates("yt-dlp", extra)


def find_ytdlp():
    """在全部候选中挑选版本最新的 yt-dlp，避免旧版 EJS 求解器触发 YouTube 报错。"""
    best, best_ver = None, (0, 0, 0)
    for path in ytdlp_candidates():
        ver = ytdlp_version(path)
        if ver > best_ver:
            best, best_ver = path, ver
    return best


def find_ffmpeg():
    extra = (lambda exe: os.path.join(LOCALAPPDATA, "Microsoft", "WinGet", "Links", exe)
             if LOCALAPPDATA else "",)
    return (binary_candidates("ffmpeg", extra) or [None])[0]


def find_deno():
    """OVD 或 PATH 中的 deno 可供 yt-dlp 求解 YouTube 的 JS 挑战。"""
    return (binary_candidates("deno") or [None])[0]


def validate_cookie_text(text):
    if not isinstance(text, str):
        raise ValueError("Cookie 内容无效")
    raw = text.encode("utf-8")
    if len(raw) > MAX_COOKIE_TEXT:
        raise ValueError("Cookie 内容过大")
    if not text.startswith("# Netscape HTTP Cookie File"):
        raise ValueError("Cookie 格式无效")
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        if len(line.split("\t")) != 7:
            raise ValueError("Cookie 格式无效")
    return raw


def handle_write(msg):
    settings = effective_settings(msg.get("cookieDir"))
    path = canonical_cookie_path(settings, msg.get("fileName"))
    raw = validate_cookie_text(msg.get("text"))
    if os.path.basename(path).lower() == COOKIE_NAME:
        cancel_probe()  # 仅 YouTube 曲奇更新时作废旧探测结论
    atomic_write_bytes(path, raw)
    return {"ok": True, "path": path, "bytes": os.path.getsize(path)}


def format_selection(settings, quality, audio_only):
    """下载与探测共用的格式选择：默认最高画质，同画质优先 H.264/AAC/mp4。"""
    ffmpeg = find_ffmpeg()
    bound = "[height<={q}]".format(q=quality) if quality else ""
    if audio_only:
        if not ffmpeg:
            raise ValueError("缺少 ffmpeg，无法提取音频。请运行：winget install Gyan.FFmpeg")
        return ["-x", "--audio-format", settings["audioFormat"], "--audio-quality", "0"], ffmpeg
    if ffmpeg:
        args = ["-f", "bv*{b}+ba/b{b}".format(b=bound)]
        sort = "lang,quality,res,fps,hdr:12,channels,abr,vcodec:avc1,acodec:aac"
        if settings["container"] == "mp4":
            sort += ",vext:mp4,vext:m4a"
        return args + ["-S", sort], ffmpeg
    # 没有 ffmpeg 时回退到自带音频的单文件
    return ["-f", "b{b}/best".format(b=bound)], ffmpeg


def common_ytdlp_options(settings, ffmpeg):
    """探测与下载共用的环境选项：deno / 代理 / extractorArgs / impersonate / ffmpeg。"""
    cmd = []
    if find_deno():
        cmd += ["--js-runtimes", "deno"]
    if settings["useProxy"] and settings["proxy"]:
        cmd += ["--proxy", settings["proxy"]]
    for line in settings["extractorArgs"].splitlines():
        arg = line.strip()
        if arg:
            if not EXTRACTOR_ARGS_OK.match(arg):
                raise ValueError("OVD 的 extractorArgs 配置含非法字符")
            cmd += ["--extractor-args", arg]
    if settings["impersonate"] and settings["impersonate"] != "none":
        cmd += ["--impersonate", "" if settings["impersonate"] == "any" else settings["impersonate"]]
    if ffmpeg:
        cmd += ["--ffmpeg-location", ffmpeg]
    return cmd


def build_probe_cmd(settings, url, cookie_copy, quality="", audio_only=False):
    """纯元数据探测：不下载、不写盘、不重试放大，格式选择与真实下载完全一致。"""
    ytdlp = find_ytdlp()
    if not ytdlp:
        raise ValueError("找不到 yt-dlp.exe，请运行一次「一键安装.bat」")
    ffmpeg = find_ffmpeg()
    if audio_only:
        format_selection(settings, "", True)  # 缺少 ffmpeg 时与真实下载一致报错
        fmt_args = ["-f", "bestaudio/best"]
    else:
        fmt_args = format_selection(settings, quality, False)[0]
    cmd = [
        ytdlp, "--encoding", "utf-8", "--cookies", cookie_copy,
        "--ignore-config", "--no-playlist", "--no-warnings", "--no-progress",
        "--simulate", "-J", "--socket-timeout", "8",
        "--extractor-retries", "0", "--retries", "0", "--fragment-retries", "0",
    ] + fmt_args + common_ytdlp_options(settings, ffmpeg) + ["--", url]
    return cmd


def build_ytdlp_cmd(settings, url, cookie_copy, output_dir, mode, quality, audio_only, temp_dir=None):
    ytdlp = find_ytdlp()
    if not ytdlp:
        raise ValueError("找不到 yt-dlp.exe，请运行一次「一键安装.bat」")
    ffmpeg = find_ffmpeg()
    prefix = (settings["dirTemplate"].strip("/\\") + "/") if settings["dirTemplate"] else ""
    template = settings["audioFileNameTemplate"] if audio_only else settings["fileNameTemplate"]
    temp_dir = os.path.abspath(temp_dir or TMP_DIR or output_dir)
    os.makedirs(temp_dir, exist_ok=True)

    cmd = [
        ytdlp,
        "--encoding", "utf-8",
        "--cookies", cookie_copy,
        "-P", "home:" + output_dir,
        "-P", "temp:" + temp_dir,
        "--ignore-config",
        "-o", prefix + template,
        "--output-na-placeholder", "",
        "--no-playlist",
        "--windows-filenames",
        # 断点续传与自动重连（参考 OVD 的 yt-dlp + deno 及 yt-dlp 官方抗限速方案）
        "-c",
        # 合并后自动删除分离的音视频临时文件；.part 保留给 -c 续传，完成后 yt-dlp 自动改名
        "--no-keep-video",
        "--retries", "10",
        "--fragment-retries", "30",
        "--extractor-retries", "3",
        "--retry-sleep", "2",
        "--retry-sleep", "fragment:exp=1:20",
        "--socket-timeout", "30",
        "--throttled-rate", "100K",
        "--http-chunk-size", "2M",
        "-N", str(min(4, settings.get("maxConcurrency", 4))),
        "--newline",
        "--progress",
        "--progress-template", "QUQI|%(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s|%(progress.status)s",
        "--progress-template", "postprocess:QUQI|NA|NA|NA|postprocessing",
    ]
    fmt_args, ffmpeg = format_selection(settings, quality, audio_only)
    cmd += fmt_args
    if audio_only:
        if settings["addThumbnail"]:
            cmd += ["--embed-thumbnail"]
    else:
        if ffmpeg:
            if settings["videoPolicy"] == "allowReencode":
                cmd += ["--merge-output-format", settings["container"], "--remux-video", settings["container"]]
            if settings["addThumbnail"]:
                cmd += ["--embed-thumbnail"]
        if settings["addMetadata"]:
            cmd += ["--add-metadata"]
    if settings["restrictFilenames"]:
        cmd += ["--restrict-filenames"]
    cmd += common_ytdlp_options(settings, ffmpeg) + ["--", url]
    return cmd


def process_times(pid):
    """返回 (state, create_time_epoch, exit_code)；state: running | exited | unknown。"""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    k32.GetExitCodeProcess.restype = ctypes.c_int
    k32.GetProcessTimes.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint64),
                                    ctypes.POINTER(ctypes.c_uint64), ctypes.POINTER(ctypes.c_uint64),
                                    ctypes.POINTER(ctypes.c_uint64)]
    k32.GetProcessTimes.restype = ctypes.c_int
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = k32.OpenProcess(0x1000, False, int(pid))
    if not handle:
        return "unknown", None, None
    try:
        code = ctypes.c_uint32(0)
        if not k32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return "unknown", None, None
        state = "running" if code.value == 259 else "exited"
        exit_code = None if state == "running" else code.value
        create, exit_, kernel, user = (ctypes.c_uint64(0) for _ in range(4))
        if k32.GetProcessTimes(handle, ctypes.byref(create), ctypes.byref(exit_),
                               ctypes.byref(kernel), ctypes.byref(user)):
            return state, create.value / 1e7 - 11644473600, exit_code
        return state, None, exit_code
    finally:
        k32.CloseHandle(handle)


def acquire_file_lock(lock_file, wait=2.0, ttl=LOCK_TTL, holder_pid=None):
    """原子文件锁：过期且持有进程已死时回收，下载与探测共用。"""
    if not lock_file:
        return False
    os.makedirs(os.path.dirname(lock_file), exist_ok=True)
    deadline = time.time() + wait
    while True:
        try:
            fd = os.open(lock_file, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(holder_pid or os.getpid()).encode("ascii"))
            os.close(fd)
            return True
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(lock_file) > ttl:
                    try:
                        with open(lock_file, encoding="ascii") as f:
                            pid = int(f.read().strip() or "0")
                    except (OSError, ValueError):
                        pid = 0
                    st, _, _ = process_times(pid) if pid else ("unknown", None, None)
                    if st != "running":
                        os.remove(lock_file)
                        continue
            except OSError:
                pass
            if time.time() >= deadline:
                return False
            time.sleep(0.05)


def release_file_lock(lock_file, expected_pid=None):
    """仅释放属于本进程或指定探测进程的锁，避免误删他实例刚拿到的锁。"""
    want = expected_pid if expected_pid is not None else os.getpid()
    try:
        with open(lock_file, encoding="ascii") as f:
            if int(f.read().strip() or "0") != want:
                return
        os.remove(lock_file)
    except (OSError, ValueError):
        pass


def acquire_lock():
    return acquire_file_lock(LOCK_FILE)


def release_lock():
    release_file_lock(LOCK_FILE)


def same_process(job, state=None, created=None):
    """严格核对 PID 与创建时间，避免 PID 复用把无关进程当成原任务。"""
    if state is None:
        state, created, _ = process_times(job.get("pid", 0))
    if state != "running":
        return False
    ct = job.get("createTime")
    if ct is None or created is None:
        return True
    return abs(created - ct) < 0.01


def current_job():
    current = load_json(CURRENT_JOB)
    job_id = str(current.get("jobId", ""))
    if not JOB_ID.match(job_id):
        return None, None
    job_path = os.path.join(JOBS_DIR, job_id + ".json")
    return job_path, load_json(job_path)


def active_job_ids():
    """返回仍有存活进程的 running 任务 ID，清理时一律保护。"""
    ids = set()
    _, job = current_job()
    if job and job.get("state") == "running" and same_process(job):
        ids.add(str(job.get("jobId", "")))
    if os.path.isdir(JOBS_DIR):
        for name in os.listdir(JOBS_DIR):
            if not name.endswith(".json") or name == "current.json":
                continue
            j = load_json(os.path.join(JOBS_DIR, name))
            if j and j.get("state") == "running" and same_process(j):
                ids.add(str(j.get("jobId", "")))
    return {i for i in ids if JOB_ID.match(i)}


def job_temp_dir(output_dir, job_id):
    r"""同卷优先：同卷用宿主 tmp\<jobId>，跨卷用下载目录下隐藏 .quqi-tmp\<jobId>，保证最终搬运是原子 rename。"""
    if not TMP_DIR or not JOB_ID.match(str(job_id)):
        return ""
    out_drive = os.path.splitdrive(os.path.abspath(output_dir))[0].lower()
    tmp_drive = os.path.splitdrive(os.path.abspath(TMP_DIR))[0].lower()
    base = TMP_DIR if out_drive == tmp_drive else os.path.join(output_dir, ".quqi-tmp")
    d = os.path.join(base, str(job_id))
    os.makedirs(d, exist_ok=True)
    return d


def cleanup_job_files(job, terminal=False):
    """删本任务 Cookie 副本；仅成功或超过 24h 的终态任务才删独占临时目录，失败/取消保留 .part 供继续下载。"""
    safe_remove_in(job.get("cookieCopy", ""), JOBS_DIR)
    if not terminal:
        return
    if job.get("state") != "done":
        try:
            if time.time() - float(job.get("end") or 0) < 86400:
                return
        except (TypeError, ValueError):
            return
    d = job.get("tempDir", "")
    jid = str(job.get("jobId", ""))
    if not d or not JOB_ID.match(jid) or os.path.basename(d) != jid or has_reparse(d):
        return
    roots = [os.path.realpath(TMP_DIR)] if TMP_DIR else []
    if job.get("downloadDir"):
        roots.append(os.path.realpath(os.path.join(job["downloadDir"], ".quqi-tmp")))
    real = os.path.realpath(d)
    if any(real == os.path.join(root, jid) for root in roots if root):
        shutil.rmtree(d, ignore_errors=True)


def cleanup_jobs():
    """清理过期 cookie 副本、日志与任务记录，保护所有活动任务与其独占临时目录。"""
    if not os.path.isdir(JOBS_DIR):
        return
    active = active_job_ids()
    now = time.time()
    entries = []
    for name in os.listdir(JOBS_DIR):
        if name == "current.json":
            continue
        m = re.match(r"^(\d{13})\.(cookies|log|json)(?:\.\d+\.tmp)?$", name)
        if not m or m.group(1) in active:
            continue
        p = os.path.join(JOBS_DIR, name)
        try:
            entries.append((os.path.getmtime(p), p, m.group(2)))
        except OSError:
            pass
    entries.sort(reverse=True)
    logs = []
    for mtime, p, kind in entries:
        if kind == "cookies" and mtime < now - 60:
            remove_quiet(p)
        elif kind != "cookies":
            logs.append((mtime, p))
    for idx, (mtime, p) in enumerate(logs):
        if idx >= 10 or mtime < now - 86400:
            if p.endswith(".json"):
                j = load_json(p)
                if j and str(j.get("jobId", "")) not in active:
                    cleanup_job_files(j, terminal=True)
            remove_quiet(p)
    # 递归清理宿主独占 tmp 下过期且非活动的 <jobId> 目录
    if TMP_DIR and os.path.isdir(TMP_DIR):
        cutoff = now - 6 * 3600
        for name in os.listdir(TMP_DIR):
            p = os.path.join(TMP_DIR, name)
            try:
                if not JOB_ID.match(name) or name in active or os.path.getmtime(p) >= cutoff:
                    continue
                if os.path.isdir(p) and not has_reparse(p):
                    shutil.rmtree(p, ignore_errors=True)
                elif os.path.isfile(p):
                    os.remove(p)
            except OSError:
                pass


def launch_ytdlp(cmd, log_path, output_dir, append=False):
    """以分离进程启动 yt-dlp，清理 NODE_OPTIONS 并注入 deno/ffmpeg 搜索路径。"""
    env = os.environ.copy()
    # 用户环境里的 NODE_OPTIONS 会破坏 yt-dlp 的 JS challenge 求解器
    for key in list(env.keys()):
        if key.upper() == "NODE_OPTIONS":
            env.pop(key, None)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    os.makedirs(TMP_DIR, exist_ok=True)
    env["TEMP"] = TMP_DIR
    env["TMP"] = TMP_DIR
    path_dirs = [os.path.dirname(cmd[0]), os.path.join(HERE, "bin")]
    if OVD_BIN and os.path.isdir(OVD_BIN):
        path_dirs.append(OVD_BIN)
    deno = find_deno()
    if deno:
        path_dirs.append(os.path.dirname(deno))
    ffmpeg = find_ffmpeg()
    if ffmpeg:
        path_dirs.append(os.path.dirname(ffmpeg))
    env["PATH"] = os.pathsep.join(dict.fromkeys(p for p in path_dirs if p)) + os.pathsep + env.get("PATH", "")
    flags = (
        getattr(subprocess, "DETACHED_PROCESS", 0x8)
        | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)
        | getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    )
    # 通过独立 pythonw 包装进程启动 yt-dlp，结束时写入 QUQI|EXIT|<code> 哨兵，
    # 使后续 host 实例能精确区分「成功 / 失败 / 进程被杀」，不再靠日志文字猜测。
    python_exe = sys.executable
    if python_exe.lower().endswith("python.exe"):
        alt = os.path.join(os.path.dirname(python_exe), "pythonw.exe")
        if os.path.isfile(alt):
            python_exe = alt
    wrapper = [python_exe, "-c", LAUNCH_WRAPPER, log_path, "1" if append else "0", output_dir] + cmd
    return subprocess.Popen(
        wrapper,
        cwd=output_dir,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
        close_fds=True,
    )


FORMAT_KEYS = ("dirTemplate", "fileNameTemplate", "audioFileNameTemplate", "container",
               "videoPolicy", "addThumbnail", "addMetadata", "restrictFilenames", "audioFormat",
               "impersonate", "useProxy", "proxy", "extractorArgs", "maxConcurrency")


def format_signature(settings, quality, audio_only):
    """文件名/格式/网络相关设置指纹：变化时不能续旧 .part，避免串格式。"""
    return [str(quality), bool(audio_only)] + [str(settings.get(k, "")) for k in FORMAT_KEYS]


def same_task(job, url, output_dir, settings, quality, audio_only):
    """任务是否与当前请求完全一致（含设置指纹），续传/自动续连共用。"""
    sig = job.get("sig") or format_signature(job.get("settings") or {}, job.get("quality", ""), bool(job.get("audioOnly")))
    return (job.get("url") == url and job.get("downloadDir") == output_dir
            and str(job.get("quality", "")) == str(quality)
            and bool(job.get("audioOnly")) == bool(audio_only)
            and sig == format_signature(settings, quality, audio_only))


def has_partial_file(job):
    """本任务 tempDir 内存在非空 .part/.ytdl 分片时才值得续传。"""
    d = job.get("tempDir", "")
    jid = str(job.get("jobId", ""))
    if not d or not JOB_ID.match(jid) or has_reparse(d):
        return False
    roots = [os.path.realpath(TMP_DIR)] if TMP_DIR else []
    if job.get("downloadDir"):
        roots.append(os.path.realpath(os.path.join(job["downloadDir"], ".quqi-tmp")))
    real = os.path.realpath(d)
    if real not in [os.path.join(r, jid) for r in roots if r]:
        return False
    try:
        for base, dirs, files in os.walk(real):
            rel = os.path.relpath(base, real)
            if rel != "." and rel.count(os.sep) >= 2:
                dirs[:] = []
                continue
            for n in files:
                if ((n.endswith((".part", ".ytdl")) or ".part-Frag" in n)
                        and os.path.getsize(os.path.join(base, n)) > 0):
                    return True
    except OSError:
        return False
    return False


def resume_job(job, job_path, manual=False, url=None, settings=None):
    """沿用原任务 tempDir 以 -c 断点续传；manual=True 供用户「继续下载」绕过自动续连上限。"""
    if not manual and int(job.get("resumes", 0)) >= MAX_RESUMES:
        raise ValueError("自动续连已达上限")
    cookie_copy = job.get("cookieCopy", "")
    log_path = job.get("log", "")
    output_dir = job.get("downloadDir", "")
    if not is_job_file(cookie_copy, ".cookies"):
        cookie_copy = os.path.join(JOBS_DIR, str(job["jobId"]) + ".cookies")
    if not is_job_file(log_path, ".log"):
        log_path = os.path.join(JOBS_DIR, str(job["jobId"]) + ".log")
    if not os.path.isdir(output_dir):
        os.makedirs(output_dir, exist_ok=True)
    temp_dir = job.get("tempDir") or job_temp_dir(output_dir, job.get("jobId", ""))
    append = os.path.isfile(log_path)
    log_offset = os.path.getsize(log_path) if append else 0
    # 优先刷新最新登录凭证；终态清理掉副本时按 jobId 重建
    try:
        fresh = canonical_cookie_path(effective_settings())
        if os.path.isfile(fresh):
            copy_cookie_for_task(fresh, cookie_copy)
    except (OSError, ValueError):
        pass
    if not os.path.isfile(cookie_copy):
        raise ValueError("Cookie副本丢失，无法续连")
    settings = settings or job.get("settings") or effective_settings()
    cmd = build_ytdlp_cmd(
        settings, validate_youtube_url(url or job.get("url")), cookie_copy, output_dir,
        job.get("mode", "cookies_and_download"), job.get("quality", ""), bool(job.get("audioOnly")),
        temp_dir,
    )
    proc = launch_ytdlp(cmd, log_path, output_dir, append=append)
    _, created, _ = process_times(proc.pid)
    job.update({
        "state": "running", "pid": proc.pid, "createTime": created, "logOffset": log_offset,
        "tempDir": temp_dir, "cookieCopy": cookie_copy, "log": log_path,
        "resumes": int(job.get("resumes", 0)) + 1, "lastResume": time.time(),
        "start": time.time(), "end": 0, "tail": "", "exitCode": None,
        "canceled": False, "cancelRequested": False,
    })
    if url:
        job["url"] = validate_youtube_url(url)
    if manual and settings is not None:
        job["settings"] = settings
        job["sig"] = format_signature(settings, job.get("quality", ""), bool(job.get("audioOnly")))
    atomic_write_json(job_path, job)
    atomic_write_json(CURRENT_JOB, {"jobId": job["jobId"]})
    return job["resumes"]


def handle_download(msg):
    cancel_probe()  # 用户明确点下载时，立即终止探测，不让探测抢占资源
    mode = msg.get("mode") or "cookies_and_download"
    if mode not in ("cookies_only", "cookies_and_download", "download_only"):
        raise ValueError("无效的运行模式")
    if mode == "cookies_only":
        return handle_write(msg)

    url = validate_youtube_url(msg.get("url"))
    settings = effective_settings(msg.get("cookieDir"))
    cookie_file = canonical_cookie_path(settings)
    if not os.path.isfile(cookie_file):
        raise ValueError("Cookie 文件不存在，请先点「获取曲奇」")

    quality = str(msg.get("quality") or "")
    if quality not in ("", "1440", "1080", "720", "480"):
        raise ValueError("无效的画质上限")
    audio_only = bool(msg.get("audioOnly"))
    output_dir = canonical_video_dir(settings, msg.get("downloadDir") or None)
    os.makedirs(JOBS_DIR, exist_ok=True)
    os.makedirs(output_dir, exist_ok=True)

    if not acquire_lock():
        _, prev = current_job()
        if (prev and prev.get("state") == "running" and same_process(prev)
                and same_task(prev, url, output_dir, settings, quality, audio_only)):
            return {"ok": True, "state": "running", "already": True, "downloadDir": prev.get("downloadDir")}
        raise ValueError("另一个下载正在启动，请稍后再点")

    try:
        cleanup_jobs()
        prev_path, prev = current_job()
        if prev and prev.get("state") == "running":
            if same_process(prev):
                if same_task(prev, url, output_dir, settings, quality, audio_only):
                    return {"ok": True, "state": "running", "already": True, "downloadDir": prev.get("downloadDir")}
                raise ValueError("另一个下载正在启动，请稍后再点")
            # 自动续连只属于「同一个任务」，且用户取消过的任务绝不复活
            if (same_task(prev, url, output_dir, settings, quality, audio_only)
                    and not prev.get("cancelRequested") and not prev.get("canceled")):
                prev_tail = attempt_tail(prev)
                if int(prev.get("resumes", 0)) < MAX_RESUMES and not FATAL_ERROR_RE.search(prev_tail) and attempt_exit_code(prev_tail) != 0:
                    try:
                        resumes = resume_job(prev, prev_path, url=url)
                        return {"ok": True, "state": "running", "resumed": resumes, "jobId": prev["jobId"], "title": display_title(prev), "downloadDir": prev.get("downloadDir")}
                    except (OSError, ValueError):
                        pass
            else:
                cleanup_job_files(prev)
        elif (prev and prev.get("state") == "failed" and not same_process(prev)
              and same_task(prev, url, output_dir, settings, quality, audio_only)
              and has_partial_file(prev)):
            # 用户点「继续下载」：沿用原任务与 .part，真断点续传
            try:
                resumes = resume_job(prev, prev_path, manual=True, url=url, settings=settings)
                return {"ok": True, "state": "running", "resumed": resumes, "jobId": prev["jobId"], "title": display_title(prev), "downloadDir": prev.get("downloadDir")}
            except (OSError, ValueError):
                pass

        job_id = str(int(time.time() * 1000))
        cookie_copy = os.path.join(JOBS_DIR, "%s.cookies" % job_id)
        log_path = os.path.join(JOBS_DIR, "%s.log" % job_id)
        temp_dir = job_temp_dir(output_dir, job_id)
        cmd = build_ytdlp_cmd(settings, url, cookie_copy, output_dir, mode, quality, audio_only, temp_dir)
        copy_cookie_for_task(cookie_file, cookie_copy)
        proc = launch_ytdlp(cmd, log_path, output_dir)
        _, created, _ = process_times(proc.pid)
        vid = video_id_from_url(url)
        initial_title = clean_tab_title(msg.get("tabTitle")) or ("YouTube 视频 · " + vid if vid else "")
        # 同任务重复点重试不绕过 MAX_RESUMES
        prev_resumes = int(prev.get("resumes", 0)) if (
            prev and prev.get("url") == url and prev.get("downloadDir") == output_dir
        ) else 0
        job = {
            "jobId": job_id,
            "state": "running",
            "pid": proc.pid,
            "createTime": created,
            "logOffset": 0,
            "tempDir": temp_dir,
            "url": url,
            "title": initial_title,
            "mode": mode,
            "quality": quality,
            "audioOnly": audio_only,
            "settings": settings,
            "sig": format_signature(settings, quality, audio_only),
            "resumes": min(prev_resumes, MAX_RESUMES),
            "cookieCopy": cookie_copy,
            "downloadDir": output_dir,
            "log": log_path,
            "start": time.time(),
        }
        atomic_write_json(os.path.join(JOBS_DIR, job_id + ".json"), job)
        atomic_write_json(CURRENT_JOB, {"jobId": job_id})
        return {"ok": True, "state": "running", "downloadDir": output_dir, "jobId": job_id, "title": initial_title}
    finally:
        release_lock()


def read_file_tail(path, root, size=4000, start=0):
    """仅读取 root 目录下文件尾部，防止路径越界；start 用于跳过历史续连日志。"""
    real = real_in_root(path, root)
    if not real:
        return ""
    try:
        begin = max(start, os.path.getsize(real) - size)
        with open(real, "rb") as f:
            f.seek(begin)
            raw = f.read().decode("utf-8", errors="replace")
        return (raw.split("\n", 1)[-1] if begin > start else raw).strip()
    except OSError:
        return ""


def read_tail(path, size=4000, start=0):
    return read_file_tail(path, JOBS_DIR, size, start)


def attempt_tail(job, size=8000):
    """当前尝试的日志尾部（从 logOffset 起），不含历史续连的错误行。"""
    try:
        start = max(0, int(job.get("logOffset", 0)))
    except (TypeError, ValueError):
        start = 0
    return read_tail(job.get("log", ""), size=size, start=start)


def attempt_exit_code(tail):
    codes = EXIT_SENTINEL.findall(tail or "")
    return int(codes[-1]) if codes else None


def classify_job(job, state, created, exit_code, tail):
    """基于退出哨兵与进程时间的单点判定：running | done | failed | resume | cancelled。"""
    if job.get("cancelRequested") or job.get("canceled"):
        if attempt_exit_code(tail) == 0:
            return "done"
        return "running" if same_process(job, state, created) else "cancelled"
    if same_process(job, state, created):
        return "running"
    code = attempt_exit_code(tail)
    if code == 0 or (code is None and state == "exited" and exit_code == 0):
        return "done"
    exhausted = bool(FATAL_ERROR_RE.search(tail or "")) or int(job.get("resumes", 0)) >= MAX_RESUMES
    return "failed" if exhausted else "resume"


def status_response(job, **extra):
    """统一状态响应结构，避免终态/运行态/续连态字段各自拼装。"""
    out = {
        "ok": True,
        "state": job["state"],
        "title": display_title(job),
        "url": job.get("url", ""),
        "downloadDir": job.get("downloadDir"),
        "percent": 100 if job["state"] == "done" else max(0, min(100, int(job.get("percent", 0)))),
        "speed": "",
        "eta": "",
        "stage": "",
        "canceled": bool(job.get("canceled")),
    }
    if job["state"] == "failed":
        out["tail"] = job.get("tail", "")
    out.update(extra)
    return out


def parse_progress(tail):
    prog = {"percent": 0, "speed": "", "eta": "", "stage": ""}
    for line in reversed(tail.splitlines()):
        line = line.strip()
        if line.startswith("QUQI|EXIT|"):
            break
        if line.startswith("QUQI|"):
            parts = line.split("|")
            if len(parts) >= 5:
                pct = parts[1].strip().rstrip("%").replace("~", "")
                stage = parts[4].strip()
                if pct in ("NA", "N/A") or stage == "postprocessing":
                    prog["percent"] = 100
                else:
                    try:
                        prog["percent"] = max(0, min(100, int(float(pct))))
                    except ValueError:
                        pass
                prog["speed"] = "" if parts[2].strip() in ("", "NA", "N/A") else parts[2].strip()
                prog["eta"] = "" if parts[3].strip() in ("", "NA", "N/A") else parts[3].strip()
                prog["stage"] = stage
            break
    return prog


def extract_title(tail, fallback=""):
    """优先取合并后的最终文件名，其次取 Destination，最后回退到已知标题或视频 ID。"""
    for line in reversed(tail.splitlines()):
        m = re.search(r'\[Merger\]\s+Merging formats into "(.+)"', line)
        if m:
            return os.path.splitext(os.path.basename(m.group(1)))[0]
    for line in reversed(tail.splitlines()):
        m = re.search(r"\[download\] Destination: (.+)", line)
        if m:
            name = re.sub(r"\.f\d+(?:\.\d+)?$", "", os.path.basename(m.group(1)))
            return os.path.splitext(name)[0]
    if fallback:
        return fallback
    m = re.search(r"\[youtube\]\s*([A-Za-z0-9_-]{11})", tail)
    vid = m.group(1) if m else video_id_from_url(tail)
    if vid:
        return "YouTube 视频 · " + vid
    return ""


def display_title(job):
    title = clean_tab_title(job.get("title"))
    if title and not re.match(r"^(?:YouTube 视频 · [A-Za-z0-9_-]{11}| failed|上次下载)$", title):
        return title
    vid = video_id_from_url(job.get("url", "")) or video_id_from_url(job.get("tail", ""))
    if vid:
        return "YouTube 视频 · " + vid
    return "上次下载"


def handle_status():
    job_path, job = current_job()
    if not job:
        return {"ok": True, "state": "idle"}
    if job.get("state") in ("done", "failed"):
        return status_response(job)

    tail = attempt_tail(job)
    prog = parse_progress(tail)
    prog["percent"] = max(prog["percent"], int(job.get("percent", 0)))
    title = extract_title(tail, job.get("title", "")) or display_title(job)
    state, created, exit_code = process_times(job.get("pid", 0))
    decision = classify_job(job, state, created, exit_code, tail)
    if decision == "running":
        # host 崩在「落 cancelRequested」与「杀进程」之间时，状态轮询直接复用 cancel 收尾补杀
        if job.get("cancelRequested"):
            return handle_cancel({"jobId": job["jobId"]})
        return status_response(job, state="running", title=title,
                               elapsed=int(time.time() - job.get("start", time.time())), **prog)

    # 自动续连与终态写盘统一持锁 + CAS，避免取消/重试瞬间的旧快照覆盖
    if acquire_lock():
        try:
            fresh_path, fresh = current_job()
            if (fresh and fresh.get("jobId") == job.get("jobId")
                    and fresh.get("state") == "running"
                    and fresh.get("pid") == job.get("pid")):
                if (decision == "resume" and not fresh.get("cancelRequested")
                        and not fresh.get("canceled")
                        and int(fresh.get("resumes", 0)) < MAX_RESUMES
                        and not same_process(fresh)):
                    fresh_tail = attempt_tail(fresh)
                    if not FATAL_ERROR_RE.search(fresh_tail) and attempt_exit_code(fresh_tail) != 0:
                        resumes = resume_job(fresh, fresh_path)
                        return status_response(fresh, state="running", title=display_title(fresh),
                                               elapsed=int(time.time() - fresh.get("start", time.time())),
                                               resumed=resumes, percent=prog["percent"])
                if decision != "resume":
                    fresh_tail = attempt_tail(fresh)
                    fresh_code = attempt_exit_code(fresh_tail)
                    fresh_state, _, fresh_exit = process_times(fresh.get("pid", 0))
                    fresh_decision = classify_job(fresh, fresh_state, None, fresh_exit, fresh_tail)
                    if fresh_decision == "running":
                        return status_response(fresh, state="running", title=title, percent=prog["percent"])
                    fresh["state"] = "failed" if fresh_decision == "failed" else "done"
                    fresh["canceled"] = fresh_decision == "cancelled"
                    fresh["exitCode"] = fresh_code if fresh_code is not None else fresh_exit
                    fresh["title"] = title
                    fresh["percent"] = 100 if fresh["state"] == "done" else max(prog["percent"], parse_progress(fresh_tail)["percent"])
                    fresh["tail"] = fresh_tail[-1200:]
                    fresh["end"] = time.time()
                    atomic_write_json(fresh_path, fresh)
                    cleanup_job_files(fresh, terminal=True)
                    return status_response(fresh)
            _, latest = current_job()
            return status_response(latest) if latest else {"ok": True, "state": "idle"}
        except (OSError, ValueError):
            pass
        finally:
            release_lock()
    # 拿不到锁时保持暂态 running，绝不把正在续连的任务误判为失败
    return status_response(job, state="running", title=title, percent=prog["percent"])


def handle_cancel(msg=None):
    """用户取消下载：先落 cancelRequested 断点，再杀进程树，保留 .part 供继续下载。"""
    if not acquire_lock():
        return {"ok": False, "error": "另一个下载正在启动，请稍后再试"}
    try:
        job_path, job = current_job()
        if not job or job.get("state") != "running" or not same_process(job):
            return {"ok": True, "state": "idle"}
        want = str((msg or {}).get("jobId") or "")
        if want and want != str(job.get("jobId")):
            return {"ok": True, "state": "idle"}
        job["cancelRequested"] = True
        atomic_write_json(job_path, job)
        if not kill_tree(job):
            job["cancelRequested"] = False
            atomic_write_json(job_path, job)
            return {"ok": False, "error": "取消失败，请重试"}
        tail = attempt_tail(job)
        done = attempt_exit_code(tail) == 0
        job["state"] = "done" if done else "failed"
        job["canceled"] = not done
        job["tail"] = tail[-1200:]
        job["end"] = time.time()
        job["percent"] = 100 if done else int(job.get("percent", 0))
        atomic_write_json(job_path, job)
        cleanup_job_files(job, terminal=True)
        return status_response(job)
    finally:
        release_lock()


def handle_history():
    items = []
    if os.path.isdir(JOBS_DIR):
        for name in os.listdir(JOBS_DIR):
            if not name.endswith(".json") or name == "current.json":
                continue
            job = load_json(os.path.join(JOBS_DIR, name))
            if not job or not JOB_ID.match(str(job.get("jobId", ""))) or job.get("state") not in ("done", "failed"):
                continue
            items.append({
                "jobId": job["jobId"],
                "state": job["state"],
                "title": display_title(job),
                "url": job.get("url", ""),
                "downloadDir": job.get("downloadDir", ""),
                "start": job.get("start", 0),
                "end": job.get("end", 0),
                "tail": job.get("tail", "") if job["state"] == "failed" else "",
                "canceled": bool(job.get("canceled")),
            })
    items.sort(key=lambda x: int(x["jobId"]), reverse=True)
    return {"ok": True, "items": items[:8]}


def handle_info():
    s = effective_settings()
    ytdlp = find_ytdlp()
    ffmpeg = find_ffmpeg()
    version = ytdlp_version(ytdlp)
    return {
        "ok": True,
        "version": HOST_VERSION,
        "ovd": s["ovd"],
        "root": s["root"],
        "rootMissing": s["rootMissing"],
        "cookieFile": s["cookieFile"],
        "cookieReady": bool(s["cookieFile"] and os.path.isfile(s["cookieFile"])),
        "cookieBrowser": s["cookieBrowser"],
        "ovdCookieFile": s["ovdCookieFile"],
        "cookieSharedWithOvd": s["cookieSharedWithOvd"],
        "downloadDir": s["downloadDir"],
        "dirTemplate": s["dirTemplate"],
        "container": s["container"],
        "audioFormat": s["audioFormat"],
        "ytdlp": ytdlp or "",
        "ytdlpVersion": "%04d.%02d.%02d" % version if version[0] else "",
        "ffmpeg": ffmpeg or "",
        "ready": bool(ytdlp),
    }


def handle_reveal(msg):
    s = effective_settings(msg.get("cookieDir"))
    target = msg.get("target")
    if target == "cookie":
        folder = os.path.dirname(canonical_cookie_path(s))
    else:
        folder = canonical_video_dir(s, msg.get("downloadDir") or None)
    if not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
    os.startfile(folder)
    return {"ok": True, "path": folder}


def kill_tree(item):
    """终止 pythonw 包装进程及其 yt-dlp/ffmpeg 子进程；探测与取消共用。"""
    pid = int(item.get("pid", 0) or 0)
    if pid <= 4 or not same_process(item):
        return True
    try:
        r = subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(pid)], timeout=10,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return r.returncode == 0 or not same_process(item)
    except (OSError, subprocess.SubprocessError):
        return False


def cleanup_probe_files(probe):
    """按 probeId 唯一命名清理本轮探测独占文件，绝不触碰其他轮次或下载任务。"""
    pid = str(probe.get("probeId") or "")
    if PROBE_ID.match(pid):
        for ext in (".cookies", ".log"):
            safe_remove_in(os.path.join(PROBES_DIR, pid + ext), PROBES_DIR)
    cur = load_json(PROBE_CURRENT) if PROBE_CURRENT else None
    if not cur or cur.get("probeId") == pid:
        safe_remove_in(PROBE_CURRENT, PROBES_DIR)


def cleanup_probes():
    """清理 PROBES_DIR 中超过 1 小时的陈旧文件，绝不触碰 JOBS_DIR。"""
    if not PROBES_DIR or not os.path.isdir(PROBES_DIR):
        return
    cutoff = time.time() - 3600
    for name in os.listdir(PROBES_DIR):
        p = os.path.join(PROBES_DIR, name)
        try:
            if os.path.isfile(p) and os.path.getmtime(p) < cutoff:
                remove_quiet(p)
        except OSError:
            pass


def cancel_probe_locked():
    """持 PROBE_LOCK 时调用：终止当前探测并清理其独占文件。"""
    if not PROBE_CURRENT or not os.path.isfile(PROBE_CURRENT):
        return
    probe = load_json(PROBE_CURRENT)
    if probe and probe.get("state") == "probing":
        kill_tree(probe)
        cleanup_probe_files(probe)


def cancel_probe():
    """下载优先：带锁取消探测，绝不触碰下载锁与任务记录。"""
    if acquire_file_lock(PROBE_LOCK, wait=0.5, ttl=60):
        try:
            cancel_probe_locked()
        finally:
            release_file_lock(PROBE_LOCK)


def probe_log_text(probe):
    return read_file_tail(probe.get("log", ""), PROBES_DIR, 1048576)


def probe_result(code, reason, base):
    return {"ok": True, "state": "result", "code": code, "reason": reason, **base}


def parse_probe_result(probe, code, exited=False):
    """把 -J --simulate 的输出解析为结构化可下载性结论。"""
    raw = probe_log_text(probe)
    data = None
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith("QUQI|"):
            continue
        try:
            obj = json.loads(s)
            if isinstance(obj, dict):
                data = obj
                break
        except ValueError:
            continue
    avail = str((data or {}).get("availability") or "")
    base = {"videoId": probe.get("videoId") or video_id_from_url(probe.get("url", "")),
            "checkedAt": time.time(), "availability": avail}
    # availability 独立于 formats 判定，且 needs_auth 属登录态而非私密
    if avail == "needs_auth":
        return probe_result("LOGIN_REQUIRED", "登录已过期，请重新获取曲奇", base)
    if avail in ("subscribers_only", "premium_only"):
        return probe_result("MEMBERS_ONLY", "会员专享，当前账号无权限", base)
    if avail == "private":
        return probe_result("PRIVATE", "私密视频，无法访问", base)
    if avail == "is_upcoming":
        return probe_result("UPCOMING", "视频尚未开播", base)
    formats = (data or {}).get("formats") or []
    if code == 0 and data and formats:
        best = ""
        if not probe.get("audioOnly"):
            heights = [(int(f.get("height") or 0), int(f.get("fps") or 0))
                       for f in formats if isinstance(f, dict) and f.get("height")]
            if heights:
                h, fps = max(heights)
                best = "%dp%s" % (h, ("%d" % fps) if fps else "")
        dur = (data or {}).get("duration")
        duration = int(dur) if isinstance(dur, (int, float)) and dur > 0 else 0
        return {"ok": True, "state": "result", "code": "OK", "reason": "可下载",
                "title": str((data or {}).get("title") or "")[:160],
                "duration": duration, "bestQuality": best or "音频", **base}
    if code is None:
        code = 1 if exited else None
    if code is None:
        return probe_result("TIMEOUT", "检测超时，请重试", base)
    # 只在 ERROR/Traceback 行做分类，避免正常日志里的 URL 文本触发误判
    err_lines = "\n".join(l for l in raw.splitlines()
                          if l.startswith("ERROR:") or l.startswith("Traceback")) or raw
    rules = [
        (r"429|Too Many Requests", "RATE_LIMITED", "请求过于频繁，稍后再试"),
        (r"Unable to download|timed out|Connection|SSLError|UNEXPECTED_EOF|HTTP Error 5", "NETWORK", "网络异常，请稍后重试"),
        (r"Sign in to confirm|not a bot|Login required", "LOGIN_REQUIRED", "登录已过期，请重新获取曲奇"),
        (r"Members-only|Join this channel|Premium video", "MEMBERS_ONLY", "会员专享，当前账号无权限"),
        (r"Private video|Video unavailable|This video is unavailable|has been removed", "PRIVATE", "私密或已删除的视频"),
        (r"Age-restricted|confirm your age", "AGE_RESTRICTED", "年龄限制，需登录确认"),
        (r"Requested format is not available", "FORMAT_UNAVAILABLE", "所选画质不可用"),
        (r"n challenge solving failed|The page needs to be reloaded|addOnDisposeCallback", "JS_CHALLENGE", "YouTube 验证未通过"),
    ]
    for pattern, c, reason in rules:
        if re.search(pattern, err_lines, re.IGNORECASE):
            return probe_result(c, reason, base)
    return probe_result("NETWORK", "当前视频暂不可下载", base)


def handle_probe(msg):
    """每次点图标都重新真实探测当前视频，与下载任务完全隔离。"""
    url = validate_youtube_url(msg.get("url"))
    vid = video_id_from_url(url)
    quality = str(msg.get("quality") or "")
    if quality not in ("", "1440", "1080", "720", "480"):
        quality = ""
    audio_only = bool(msg.get("audioOnly"))
    _, job = current_job()
    if job and job.get("state") == "running" and same_process(job):
        return {"ok": True, "state": "downloading", "videoId": vid}
    settings = effective_settings(msg.get("cookieDir"))
    cookie_file = canonical_cookie_path(settings)
    if not os.path.isfile(cookie_file):
        return probe_result("COOKIE_MISSING", "请先点「获取曲奇」", {"videoId": vid})
    os.makedirs(PROBES_DIR, exist_ok=True)
    cleanup_probes()
    if not acquire_file_lock(PROBE_LOCK, wait=1.0, ttl=60):
        cur = load_json(PROBE_CURRENT) if PROBE_CURRENT else None
        return {"ok": True, "state": "stale", "videoId": (cur or {}).get("videoId", "")}
    proc_pid = 0
    try:
        cancel_probe_locked()
        probe_id = str(int(time.time() * 1000))
        cookie_copy = os.path.join(PROBES_DIR, probe_id + ".cookies")
        log_path = os.path.join(PROBES_DIR, probe_id + ".log")
        copy_cookie_for_task(cookie_file, cookie_copy)
        cmd = build_probe_cmd(settings, url, cookie_copy, quality, audio_only)
        proc = launch_ytdlp(cmd, log_path, PROBES_DIR)
        proc_pid = proc.pid
        _, created, _ = process_times(proc_pid)
        # 锁内容记探测进程 PID：host 随 port 退出后锁不会被误判为过期
        atomic_write_bytes(PROBE_LOCK, str(proc_pid).encode("ascii"))
        probe = {
            "probeId": probe_id, "state": "probing", "pid": proc_pid, "createTime": created,
            "videoId": vid, "audioOnly": audio_only, "cookieCopy": cookie_copy,
            "log": log_path, "start": time.time(),
        }
        atomic_write_json(PROBE_CURRENT, probe)
        return {"ok": True, "state": "probing", "probeId": probe_id, "videoId": vid}
    finally:
        release_file_lock(PROBE_LOCK, proc_pid or None)


def handle_probe_status(msg=None):
    msg = msg or {}
    probe = load_json(PROBE_CURRENT) if PROBE_CURRENT else None
    if not probe or probe.get("state") != "probing":
        return {"ok": True, "state": "idle"}
    pending = {"ok": True, "state": "probing",
               "probeId": probe.get("probeId"), "videoId": probe.get("videoId")}
    if (msg.get("probeId") and msg["probeId"] != probe.get("probeId")) or (
            msg.get("videoId") and msg["videoId"] != probe.get("videoId")):
        return {"ok": True, "state": "stale"}
    code = attempt_exit_code(probe_log_text(probe))
    state, created, exit_code = process_times(probe.get("pid", 0))
    running = same_process(probe, state, created)
    if running and code is None and time.time() - probe.get("start", 0) < PROBE_TIMEOUT:
        return pending
    result = None
    if acquire_file_lock(PROBE_LOCK, wait=0.5, ttl=60):
        try:
            cur = load_json(PROBE_CURRENT) if PROBE_CURRENT else None
            if cur and cur.get("probeId") == probe.get("probeId"):
                if running and not kill_tree(probe):
                    return pending
                result = parse_probe_result(probe, code, exited=(state == "exited"))
                cleanup_probe_files(probe)
        finally:
            release_file_lock(PROBE_LOCK)
    return {"ok": True, "state": "result", "probeId": probe["probeId"], **result} if result else pending


def handle(msg):
    action = (msg or {}).get("action")
    if action == "ping":
        return {"ok": True, "service": "com.quqi.cookies", "version": HOST_VERSION}
    if action == "info":
        return handle_info()
    if action == "write":
        return handle_write(msg)
    if action == "download":
        return handle_download(msg)
    if action == "cancel":
        return handle_cancel(msg)
    if action == "status":
        return handle_status()
    if action == "history":
        return handle_history()
    if action == "reveal":
        return handle_reveal(msg)
    if action == "probe":
        return handle_probe(msg)
    if action == "probe_status":
        return handle_probe_status(msg)
    if action == "probe_cancel":
        cancel_probe()
        return {"ok": True, "state": "idle"}
    raise ValueError("未知操作：%s" % action)


def main():
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    except (AttributeError, OSError):
        pass
    args = [a for a in sys.argv[1:] if not a.startswith("--parent-window=")]
    if len(args) != 1 or args[0] != EXPECTED_ORIGIN:
        sys.stderr.write("forbidden origin\n")
        return
    while True:
        try:
            msg = read_message()
        except EOFError:
            return
        except Exception as exc:
            sys.stderr.write("[quqi] read error: %s\n" % exc)
            return
        if msg is None:
            return
        try:
            response = handle(msg)
        except Exception as exc:
            sys.stderr.write("[quqi] %s: %s\n" % (type(exc).__name__, exc))
            sys.stderr.write(traceback.format_exc())
            sys.stderr.flush()
            response = {"ok": False, "error": str(exc)}
        try:
            write_message(response)
        except Exception:
            return


if __name__ == "__main__":
    main()
