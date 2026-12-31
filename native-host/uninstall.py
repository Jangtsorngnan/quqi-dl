# -*- coding: utf-8 -*-
"""曲奇下载 - 注销本地直写组件（保留用户 Cookie 与下载目录，不删数据）"""
import winreg

HOST_NAME = "com.quqi.cookies"
reg_path = r"Software\Google\Chrome\NativeMessagingHosts\%s" % HOST_NAME
for flag_name, flag in (("64", winreg.KEY_WOW64_64KEY), ("32", winreg.KEY_WOW64_32KEY)):
    try:
        winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER, reg_path, flag, 0)
        print("已注销 %s 位视图：%s" % (flag_name, reg_path))
    except (FileNotFoundError, AttributeError, OSError):
        pass
try:
    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r"Software\WOW6432Node\%s" % reg_path)
except (FileNotFoundError, OSError):
    pass
print("程序根目录的 *_cookies.txt（含 youtube_cookies.txt）与 %%LOCALAPPDATA%%\\QuqiGet\\ 的运行时文件均已保留，")
print("如需彻底清理请手动删除（Cookie 文件等同账号凭证）。")
