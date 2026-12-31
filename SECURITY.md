# 安全策略（Security Policy）

## 支持范围

仅支持最新版本的「曲奇下载」。本扩展是本机运行的 Chrome MV3 + Native Messaging 工具，
所有 Cookie 与下载操作都在用户本机完成。

## 报告漏洞

请勿在公开 Issue 中披露安全漏洞。可通过 GitHub 的 Security Advisories 私下报告，
并尽量附上：复现步骤、影响范围、Chrome/Python/yt-dlp 版本与最小 PoC。
维护者会在确认后尽快修复并致谢。

## 已实施的安全边界

- Native Messaging origin 校验：host 启动时比对 Chrome 传入的
  `chrome-extension://cclelndahbckbenkjhflpdbgdldlbecc/`；仅阻止其他 Chrome 扩展经 Native
  Messaging 调用，本机同权限进程仍可直接启动该组件，属本机工具固有限制。
- 路径校验：`os.path.realpath` 解析重解析点并逐级检查祖先，拒绝系统目录、其他用户目录、
  盘符根目录、UNC、保留名、尾空格/尾点、ADS 与组件自身目录；Cookie 目标限定为
  `youtube_cookies.txt` 或 `<site>_cookies.txt` 白名单文件名，杜绝覆盖目标目录中其他文件。
- 配置校验：OVD 配置文件仅作只读解析，模板与代理参数经白名单/正则校验后才进入命令行。
- 协议上限：Native Messaging 帧与 Cookie 文本均有大小上限，stdout 仅输出协议帧。
- 最小权限：扩展仅声明必要的 `cookies / nativeMessaging / notifications / contextMenus /
  storage / alarms` 权限（不申请 `tabs`）；host 权限为 `https://*/*` + `http://*/*`，仅用于按当前站点采集 Cookie。
- 凭据清理：任务专用 Cookie 副本在任务结束后删除，并定期清理过期任务与临时文件。

## 用户责任

Cookie 文件等同于账号登录凭证，请自行保管，不要分享或提交到版本库。
运行时清单与 bat 生成在 `%LOCALAPPDATA%\QuqiGet\`（仓库外，含本机绝对路径）；
`.gitignore` 中 `native-host/com.quqi.cookies.json` 等条目为 v3 遗留路径，切勿手动提交类似文件。
