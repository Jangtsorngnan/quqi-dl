# 曲奇获取

下载当前 YouTube 视频，或导出任意站点 Cookie。只在你点击时下载。

![面板预览](docs/popup-preview.svg)

## 安装

需要 Windows 10/11、Chrome、Python 3.8+（无需管理员，OVD 非必需）。

1. 双击 `一键安装.bat`：注册本机组件并准备 `yt-dlp.exe`（Windows 发布包已内置）；安装后请勿移动目录。
2. `chrome://extensions/` → 开发者模式 → 加载已解压的扩展程序 → 选 `extension`。
3. 在 Chrome 登录目标站点，点图标选「一键下载」或「获取曲奇」；Cookie 按站点隔离存入本地 `*_cookies.txt`。打开面板只检测，不自动下载。

卸载：运行 `native-host\uninstall.bat`，再在 Chrome 移除扩展；卸载只注销注册表，Cookie 与临时文件需自行删除。

## 须知

安装会注册可读写本机文件的 `com.quqi.cookies` 组件；Chrome 的「读取所有网站 Cookie」提示属预期，仅点击时按当前站点采集，无服务器、无遥测。`*_cookies.txt` 等同登录凭证，勿分享或提交仓库。

[隐私政策](PRIVACY.md) · [安全策略](SECURITY.md) · [第三方声明](THIRD_PARTY_NOTICES.md) · [更新日志](CHANGELOG.md) · [贡献指南](CONTRIBUTING.md)

GPL-3.0-or-later · 仅供合法个人用途，与 Google / YouTube / OVD 无关联；Windows 发布包内含 `yt-dlp.exe`，FFmpeg 需自备。

连不上：在扩展**列表页**移除并重新加载；缺 ffmpeg：`winget install Gyan.FFmpeg`；Fork 须同步 `manifest.json` 的 `key`、`quqi_host.py` 的 `EXT_ID` 与扩展 ID `cclelndahbckbenkjhflpdbgdldlbecc`。
