# -*- coding: utf-8 -*-
"""曲奇获取 - 安装并自检本地直写组件（HKCU，无需管理员权限）"""
import ctypes
import datetime
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import urllib.request
import winreg

here = os.path.dirname(os.path.abspath(__file__))
APP_ROOT = os.path.dirname(here)
sys.path.insert(0, here)
import quqi_host as q  # noqa: E402

HOST_NAME = "com.quqi.cookies"
EXT_ID = q.EXT_ID
ORIGIN = q.EXPECTED_ORIGIN
WORK_DIR = q.WORK_DIR
RELEASE_API = "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest"
MAX_AGE_DAYS = 90


def short_path(path):
    """将含中文的路径转为 8.3 短路径，保证 bat 文件可以纯 ASCII 编码。"""
    if path.isascii():
        return path
    buf = ctypes.create_unicode_buffer(32768)
    n = ctypes.windll.kernel32.GetShortPathNameW(path, buf, len(buf))
    short = buf.value if n else path
    return short if short.isascii() else path


def find_pythonw():
    """按优先级查找可用的 Python 3.8+ 无窗口解释器。"""
    candidates = []
    py_launcher = shutil.which("py.exe") or shutil.which("py")
    if py_launcher:
        try:
            out = subprocess.check_output(
                [py_launcher, "-3", "-c",
                 'import sys,os;print(os.path.join(os.path.dirname(sys.executable),"pythonw.exe"))'],
                text=True, stderr=subprocess.DEVNULL,
            ).strip()
            candidates.append(out)
        except (OSError, subprocess.CalledProcessError):
            pass
    candidates.append(shutil.which("pythonw.exe"))
    candidates.append(shutil.which("pythonw"))
    candidates.append(os.path.join(os.path.dirname(sys.executable), "pythonw.exe"))
    for p in candidates:
        if not p or not os.path.isfile(p):
            continue
        try:
            subprocess.check_call(
                [p, "-c", "import sys;assert sys.version_info>=(3,8)"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            return short_path(os.path.abspath(p))
        except (OSError, subprocess.CalledProcessError):
            continue
    return None


def version_date(ver):
    try:
        return datetime.date(ver[0], ver[1], ver[2])
    except ValueError:
        return datetime.date.min


def is_fresh(ver):
    return version_date(ver) >= datetime.date.today() - datetime.timedelta(days=MAX_AGE_DAYS)


def download_latest_ytdlp(target_dir):
    """从官方 Release 下载 yt-dlp.exe 并校验 SHA-256。"""
    os.makedirs(target_dir, exist_ok=True)
    try:
        req = urllib.request.Request(RELEASE_API, headers={"User-Agent": "quqi-getter-installer"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            release = json.load(resp)
        assets = {a["name"]: a["browser_download_url"] for a in release.get("assets", [])}
        sums_url = assets.get("SHA2-256SUMS") or assets.get("SHA256SUMS")
        exe_url = assets.get("yt-dlp.exe")
        if not sums_url or not exe_url:
            raise RuntimeError("Release 中缺少 yt-dlp.exe 或 SHA2-256SUMS")
        with urllib.request.urlopen(sums_url, timeout=20) as resp:
            sums = resp.read().decode("utf-8", errors="replace")
        expected = ""
        for line in sums.splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[1].lstrip("*") == "yt-dlp.exe":
                expected = parts[0].lower()
                break
        if not expected:
            raise RuntimeError("校验文件中未找到 yt-dlp.exe")
        with urllib.request.urlopen(exe_url, timeout=120) as resp:
            data = resp.read()
        if hashlib.sha256(data).hexdigest().lower() != expected:
            raise RuntimeError("yt-dlp.exe 校验失败，已放弃写入")
        target = os.path.join(target_dir, "yt-dlp.exe")
        with open(target, "wb") as f:
            f.write(data)
        if q.ytdlp_version(target) == (0, 0, 0):
            raise RuntimeError("下载的 yt-dlp.exe 无法运行")
        print("已更新 yt-dlp（%s，SHA-256 校验通过）" % release.get("tag_name", "latest"))
        return target
    except Exception as exc:
        print("自动下载 yt-dlp 失败：%s" % exc)
        return ""


def ensure_ytdlp():
    """选用本机最新版 yt-dlp；过旧则联网升级，离线时保留现有最新版不降级。"""
    target_dir = os.path.join(WORK_DIR, "bin")
    target = os.path.join(target_dir, "yt-dlp.exe")
    best = q.find_ytdlp()
    best_ver = q.ytdlp_version(best)
    if best and is_fresh(best_ver):
        # onedir 版（旁边带 _internal 目录）只复制 exe 会缺少 python DLL；直接沿用原位
        internal = os.path.join(os.path.dirname(best), "_internal")
        if os.path.isdir(internal) and (
            any(f.startswith("python") and f.endswith(".dll") for f in os.listdir(internal))
            or os.path.isfile(os.path.join(internal, "base_library.zip"))
        ):
            if os.path.normcase(os.path.abspath(target)) != os.path.normcase(os.path.abspath(best)):
                try:
                    os.remove(target)
                except OSError:
                    pass
            return best
        # 把最新版同步到运行时目录，避免旧副本留在 bin 里
        if os.path.normcase(os.path.abspath(best)) != os.path.normcase(os.path.abspath(target)):
            os.makedirs(target_dir, exist_ok=True)
            shutil.copyfile(best, target)
        return target
    downloaded = download_latest_ytdlp(target_dir)
    if downloaded:
        return downloaded
    if best:
        print("离线模式：保留本机现有 yt-dlp %s（可能偏旧，可联网后重跑升级）" % q.ytdlp_version(best))
        return best
    print("请手动下载 https://github.com/yt-dlp/yt-dlp/releases/latest 的 yt-dlp.exe 放到：")
    print("  %s" % target_dir)
    return ""


def main():
    os.makedirs(WORK_DIR, exist_ok=True)
    pythonw = find_pythonw()
    if not pythonw:
        raise RuntimeError(
            "找不到 Python 3.8+（本机组件需要它运行）。\n"
            "请先安装：winget install -e --id Python.Python.3.13\n"
            "安装后重新双击「一键安装.bat」即可。"
        )

    ensure_ytdlp()
    # 把 host 脚本原子同步到运行时目录，bat 用 %~dp0 定位，彻底避开含中文的项目路径
    with open(os.path.join(here, "quqi_host.py"), "rb") as f:
        q.atomic_write_bytes(os.path.join(WORK_DIR, "quqi_host.py"), f.read())
    # 绑定「程序根目录」；保留用户在设置里填过的 cookieFile 覆写值
    old_cfg = q.load_json(os.path.join(WORK_DIR, "config.json"))
    old_override = old_cfg.get("cookieFile", "")
    cfg = {"root": APP_ROOT, "cookieFile": old_override if isinstance(old_override, str) else ""}
    q.atomic_write_bytes(os.path.join(WORK_DIR, "config.json"),
                         json.dumps(cfg, ensure_ascii=False, indent=2).encode("utf-8"))

    bat = os.path.join(WORK_DIR, "quqi_host.bat")
    bat_body = ('@echo off\r\n'
                'set "PYTHONUTF8=1"\r\n'
                'set "PYTHONIOENCODING=utf-8"\r\n'
                'set "NODE_OPTIONS="\r\n'
                '"%s" "%%~dp0quqi_host.py" %%*\r\n' % pythonw)
    enc = "ascii" if pythonw.isascii() else "mbcs"
    try:
        q.atomic_write_bytes(bat, bat_body.encode(enc))
    except UnicodeEncodeError:
        q.atomic_write_bytes(bat, bat_body.encode("utf-8"))

    manifest = os.path.join(WORK_DIR, HOST_NAME + ".json")
    q.atomic_write_bytes(manifest, json.dumps({
        "name": HOST_NAME,
        "description": "Quqi Cookie Getter local file writer",
        "path": bat,
        "type": "stdio",
        "allowed_origins": [ORIGIN],
    }, ensure_ascii=False, indent=2).encode("utf-8"))

    # 先自检再写注册表，避免自检失败留下指向坏 host 的注册项
    frame = json.dumps({"action": "info"}).encode("utf-8")
    proc = subprocess.Popen(
        [bat, ORIGIN],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        stdout, stderr = proc.communicate(struct.pack("<I", len(frame)) + frame, timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
        raise RuntimeError("直写组件自检超时")
    if len(stdout) < 4:
        raise RuntimeError("直写组件未返回有效协议头：%s" % stderr.decode("utf-8", errors="replace").strip())
    length = struct.unpack("<I", stdout[:4])[0]
    if length > q.MAX_MESSAGE or len(stdout) < 4 + length:
        raise RuntimeError("直写组件响应帧不完整")
    response = json.loads(stdout[4:4 + length].decode("utf-8"))
    if not response.get("ok"):
        raise RuntimeError("自检失败：%s" % response)

    reg_path = r"Software\Google\Chrome\NativeMessagingHosts\%s" % HOST_NAME
    # 清理旧版误写入的 WOW6432Node 键
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\WOW6432Node\%s" % reg_path) as key:
            old = winreg.QueryValueEx(key, None)[0]
        if old != manifest:
            winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER,
                               r"Software\WOW6432Node\%s" % reg_path)
    except (FileNotFoundError, AttributeError, OSError):
        pass
    # Chrome 先查 32 位视图再查 64 位视图，两个视图都写一致路径
    reg_errors = []
    for flag in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, reg_path,
                                    0, winreg.KEY_ALL_ACCESS | flag) as key:
                winreg.SetValueEx(key, None, 0, winreg.REG_SZ, manifest)
        except OSError as exc:
            reg_errors.append(str(exc))
    if len(reg_errors) == 2:
        raise RuntimeError("注册表写入失败：%s" % "; ".join(reg_errors))

    print("已注册本地直写组件：%s" % HOST_NAME)
    print("程序根目录：%s" % response.get("root"))
    print("曲奇文件：%s" % response.get("cookieFile"))
    print("yt-dlp：%s" % (response.get("ytdlpVersion") or "未找到"))
    print("ffmpeg：%s" % (response.get("ffmpeg") or "未找到（合并/仅音频需要）"))
    print("视频目录：%s%s" % (response.get("downloadDir"),
                             "（跟随 OVD）" if response.get("ovd") else ""))
    print("状态：%s" % ("就绪" if response.get("ready") else "缺少 yt-dlp.exe"))


if __name__ == "__main__":
    main()
