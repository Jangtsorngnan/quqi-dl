# 隐私政策（Privacy Policy）

「曲奇下载」完全在本机运行，不设服务器、无遥测、无分析，不向第三方上传用户数据。Cookie 文件等同账号登录凭证，请自行保管。

- **读取的数据**：仅在用户主动点击面板中的「一键下载」或「获取曲奇」时，通过 `chrome.cookies.getAll` 按当前活动标签页的可注册站点域名读取 Cookie（**包含该站点所有子域与 CHIPS 分区，可能含 `accounts.google.com` 等账号登录态**；绝不一次性导出其他站点 Cookie），经本机 Native Messaging 主机写入本地 Netscape 格式文件（默认 `<程序根目录>\<site>_cookies.txt`，YouTube 家族为 `youtube_cookies.txt`，或在设置中指定的曲奇目录）；不写回浏览器 Cookie，项目本身不设上传通道。但本机 `yt-dlp.exe` 会以 `--cookies` 参数读取 YouTube 的 Cookie 文件，向 YouTube 验证登录并访问用户请求的视频；安装器在需要升级时会访问 GitHub 官方 Release API 下载 `yt-dlp.exe`。
- **本机进程**：`install.py` 在 `HKCU\Software\Google\Chrome\NativeMessagingHosts` 注册 `com.quqi.cookies`，生成指向本机绝对路径的 `.bat` 与 `.json`，并启动 Python 进程。该进程具备读写本机文件的权限（使用路径黑名单与 `os.path.realpath` 规范化校验，拒绝系统目录、重解析点、ADS 与组件自身目录），仅接受本扩展 origin 的 Native Messaging 调用。
- **可选互操作**：若本机装有 Open Video Downloader，仅只读其配置文件以复用下载目录、模板等设置；不读取 OVD 的 Cookie 内容、不修改 OVD 配置，仅读取其中 Cookie 路径字符串用于提示是否与本工具分叉。
- **共享对象**：不向任何第三方共享用户数据。Cookie 文件默认保存在程序根目录（`*_cookies.txt`，已加入 `.gitignore`）；任务日志与临时 Cookie 副本仅保存在 `%LOCALAPPDATA%\QuqiGet\jobs\`，任务结束后删除副本并按期清理过期文件。卸载脚本只注销注册表，上述文件仍需用户自行保管或删除。
- **合规原则**：本扩展的数据使用按 Chrome Web Store User Data Policy 的 Limited Use 原则设计（仅用于用户主动触发的本地下载与认证导出）；本项目为本地/企业分发，未上架 Chrome Web Store。
- **生效日期**：2026-12-27
