# 曲奇获取 · Quqi Getter

![Windows](https://img.shields.io/badge/Windows-10%2F11-0078D4?style=flat-square) ![Chrome MV3](https://img.shields.io/badge/Chrome-MV3-4285F4?style=flat-square) ![MIT](https://img.shields.io/badge/License-MIT-green?style=flat-square) ![100% 本地](https://img.shields.io/badge/%E6%95%B0%E6%8D%AE-100%25%20%E6%9C%AC%E6%9C%BA-2b8a3e?style=flat-square)

一个 320×122px 的 Chrome 小面板：**一键下载当前 YouTube 视频**，或**导出任意站点的曲奇 Cookie**；Cookie 按站点隔离保存在程序根目录，不需要安装 Open Video Downloader。

> **信任边界**：安装会注册可读写本机文件的 Native Messaging 组件，并调用本机 `yt-dlp.exe`。导出的 `*_cookies.txt` 等同对应站点的账号登录凭证，请自行保管，勿分享或提交到仓库。本项目不设服务器、无遥测，但本机 `yt-dlp` 会用 YouTube 的 Cookie 验证登录。

[隐私政策](PRIVACY.md) · [安全策略](SECURITY.md) · [第三方声明](THIRD_PARTY_NOTICES.md) · [更新日志](CHANGELOG.md) · [贡献指南](CONTRIBUTING.md) · [English Quick Start](#english-quick-start)

## 界面预览

![曲奇获取面板：空闲态与下载进度态](docs/popup-preview.svg)

打开面板只查询状态，不启动下载；点「一键下载」后显示百分比、速度与剩余时间，完成后自动合并音视频并清理临时分片。

## 功能特性

- **最高画质优先，可手动限分辨率**：默认 `bv*+ba/b` 取最高画质并自动合并音视频；设置里可选 1440p / 1080p / 720p / 480p 或仅音频。
- **断点续传与自动续连**：`-c` 沿用 `.part` 分片，进程因断电/休眠/断网中断后自动续连（最多 3 次）；分片与 `.temp.mp4` 放在同卷独占临时目录，合并后原子搬运，不污染下载目录。
- **准确的成功/失败判定**：yt-dlp 由独立包装进程启动并写退出哨兵，避免「视频已下好却误报失败」与文件占用时反复重试。
- **任意站点 Cookie 原子覆盖**：YouTube 家族写入 `youtube_cookies.txt`，其他站点按域名写入 `<site>_cookies.txt`，互不覆盖；只在点击时读取，不产生 `(1)`、`(2)` 副本；也可在设置里指定目录。
- **实时进度与中文报错**：进度条、百分比、速度、剩余时间、视频标题；失败只给一句中文人话，不铺英文堆栈。
- **可选互操作**：本机装有 [Open Video Downloader](https://github.com/jely2002/youtube-dl-gui) 时只读其配置以复用下载目录、模板、容器、代理等设置；**没有 OVD 也能独立运行**。

## 安装（Windows）

前置条件：**Windows 10/11、Chrome、Python 3.8+（仅标准库）**。`yt-dlp.exe` 优先复用本机最新版（超过 90 天未更新视为过旧，联网时从官方 Release 下载并用 `SHA2-256SUMS` 校验；离线则保留现有版本不降级）；`ffmpeg` 仅音频提取与高画质合并需要，可运行 `winget install Gyan.FFmpeg` 安装。

1. 下载或克隆本仓库，进入项目目录。加载后**不要移动目录**，否则绑定的程序根目录会失效。
2. 双击 **`一键安装.bat`**（等价于 `python native-host\install.py`）：查找 Python 3.8+、择优 `yt-dlp.exe`、把程序根目录写入 `%LOCALAPPDATA%\QuqiGet\config.json`、在 `HKCU\Software\Google\Chrome\NativeMessagingHosts` 注册 `com.quqi.cookies`（无需管理员权限）并自检。
3. 打开 `chrome://extensions/` → 开启「开发者模式」→「加载已解压的扩展程序」→ 选择 `extension` 目录。更新时请在扩展**列表页**点「移除」后重新加载，不要停在 `?id=` 详情页按 F5。
4. 打开任意已登录的网页点「获取曲奇」导出该站 Cookie；打开 YouTube 视频页（需已在 Chrome 登录）点「一键下载」下载视频。

卸载：双击 `native-host\uninstall.bat`，再在 `chrome://extensions/` 移除扩展。卸载**只注销注册表**，不会删除程序根目录的 `*_cookies.txt` 与 `%LOCALAPPDATA%\QuqiGet\`（含任务日志与临时 Cookie 副本），如需彻底清理请手动删除。

### English Quick Start (installation only)

1. Requirements: Windows, Chrome, Python 3.8+ (standard library only). OVD is **not** required.
2. Run **`一键安装.bat`** (or `python native-host\install.py`). It binds this folder as the cookie root,
   registers the `com.quqi.cookies` Native Messaging host under HKCU (no admin rights), and selects or
   downloads the latest `yt-dlp.exe` with SHA-256 verification.
3. Open `chrome://extensions/`, enable **Developer mode**, click **Load unpacked**, and select `extension`.
4. Open any signed-in page and click the toolbar icon. Nothing starts until you click
   **一键下载** (YouTube video download) or **获取曲奇** (export current site's cookies).

## 使用方法

| 面板 / 设置项 | 说明 |
| --- | --- |
| 一键下载 | 先刷新 YouTube/Google Cookie，再用 yt-dlp 下载当前 YouTube 视频；下载中变为「取消下载」 |
| 获取曲奇 | 把当前站点 Cookie 按域覆盖写入 `<程序根目录>\<site>_cookies.txt`（YouTube 家族仍写 `youtube_cookies.txt`） |
| 设置（齿轮） | 曲奇保存目录（留空 = 程序根目录）、视频下载目录、仅音频、画质上限、通知开关 |
| 打开目录 | 打开当前视频保存目录；「最近记录」默认收起，点开可看最近 3 条 |

**与 OVD 互操作**：视频目录、目录/文件名模板、容器与重封装策略、音频格式、元数据与缩略图、并发数、代理与 impersonate 等设置均只读沿用 OVD 配置（不修改 OVD 文件）。若仍用 OVD 自己下载，可在 OVD 设置里把 Cookie 文件一次性改为 `<程序根目录>\youtube_cookies.txt`，避免两处登录态分叉。

## 工作原理

```
Chrome 工具栏图标
      │  popup.html（只读查询状态，不自动下载）
      ▼
  「一键下载」 / 「获取曲奇」
      │
background.mjs ── chrome.cookies.getAll ──► Netscape cookies.txt
      │                                      │
      │ Native Messaging (com.quqi.cookies)  ▼
      ▼                              原子覆盖 <程序根目录>\<site>_cookies.txt
                                      （YouTube 家族为 youtube_cookies.txt；或在设置中指定的曲奇目录）
quqi_host.py（Python 标准库） ──► 分离进程启动 yt-dlp.exe（--cookies）
      │                                      │
      │  解析 --progress-template 输出        ▼
      └────────────────────────────► 音视频合并后保存到本地下载目录
                                      合并后自动删除临时分片与任务 Cookie 副本
```

## 权限说明

| 权限 | 用途 |
| --- | --- |
| `cookies` | 点击时按当前站点域名读取 Cookie（含子域与 CHIPS 分区）并导出为本地文件，不写回浏览器 |
| `nativeMessaging` | 连接本机 `com.quqi.cookies` 主机写文件并启动 yt-dlp |
| `notifications` | 下载完成或失败时提示 |
| `contextMenus` | 工具栏图标右键菜单 |
| `storage` | 保存扩展设置与上次结果 |
| `alarms` | 面板关闭时轮询本机下载状态，以便完成时通知 |

`host_permissions` 为 `https://*/*` 与 `http://*/*`（覆盖非 Secure Cookie 所必需，不额外申请 `tabs`）。Chrome 安装时的「读取所有网站 Cookie」警告来自 `cookies` 与全站 `host_permissions` 组合，属预期提示。

Cookie 仅在点击时按当前活动标签页的可注册站点域名（含全部子域，如 `accounts.google.com`）采集，**绝不一次性导出其他站点 Cookie**；不同站点写入独立文件。本机组件具备读写用户指定目录文件的权限。安装器仅从 GitHub 官方 Release 获取 `yt-dlp.exe`，除此之外无任何网络上报。详见 [PRIVACY.md](PRIVACY.md)。

## 常见问题

- **提示「当前站点没有可读取的 Cookie」**：先在 Chrome 登录该站点，再点「获取曲奇」；`chrome://`、`file://` 等页面不支持导出。
- **提示「未读到 YouTube Cookie」**：先在 Chrome 登录 YouTube，再点「获取曲奇」或「一键下载」。
- **提示「YouTube 验证失败，内核过旧」**：重跑 `一键安装.bat` 选用/升级 yt-dlp；若仍失败，重新登录 YouTube 后再点一次「获取曲奇」。
- **提示「下载组件未就绪」**：重跑 `一键安装.bat`，再在 `chrome://extensions/` **列表页**移除并重新加载扩展。
- **提示缺少 ffmpeg / 合并失败**：运行 `winget install Gyan.FFmpeg`。无 ffmpeg 时仅音频不可用，视频会回退到自带音频的单文件；有 ffmpeg 时自动合并音视频并删除临时分片。
- **Windows Defender 报毒**：PyInstaller 打包的 `yt-dlp.exe` 偶有误报，可从官方 Release 核对 SHA-256；如不放心可删除后重跑安装器。
- **Fork 后扩展连不上本地组件**：`extension/manifest.json` 的 `key` 与 `native-host/quqi_host.py` 的 `EXT_ID` 必须同步修改，并同步 `SECURITY.md`、`README.md` 中的扩展 ID。保留原 `key` 可维持 ID `cclelndahbckbenkjhflpdbgdldlbecc`（仅用于本地/企业分发，不用于上架 Chrome Web Store；上架需生成自有 key）。
- **如何更新 yt-dlp**：重跑 `一键安装.bat`；以超过 90 天未更新判定为过旧，联网时自动升级，离线保留现有版本。

## 限制与免责声明

仅供合法个人用途，仅下载您有权获取的内容。请遵守 YouTube 服务条款及所在司法辖区法律；不得用于绕过付费、DRM、会员或区域限制。本项目与 Google / YouTube / Open Video Downloader 及其作者无关联、未获背书，也不上架 Chrome Web Store。作者不对任何滥用或由此产生的损失承担责任。

许可边界：本项目本体为 MIT；仓库不分发 GPL-3.0-or-later 的 `yt-dlp.exe` 与 FFmpeg，仅作为独立子进程调用。若日后随包分发 `yt-dlp.exe`，须按其 GPL-3.0-or-later 履行许可与源码义务。

## 致谢与许可

- 本项目本体采用 [MIT License](LICENSE)，Copyright (c) 2026 Quqi Getter contributors。
- 最初参考 [Get cookies.txt LOCALLY](https://github.com/kairi003/Get-cookies.txt-LOCALLY)（kairi，MIT License）的导出思路，并为保持本机扩展 ID 兼容沿用了 `manifest.key`；JS 代码已全部独立重写。
- 下载能力依赖 [yt-dlp](https://github.com/yt-dlp/yt-dlp)（源码 Unlicense；Windows 独立二进制按 GPL-3.0-or-later 授权）与可选的 [FFmpeg](https://ffmpeg.org/legal.html)，均与本项目独立授权。
- 可选兼容 [Open Video Downloader](https://github.com/jely2002/youtube-dl-gui)（AGPL-3.0）的本机配置。
- 完整归属见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 贡献

见 [CONTRIBUTING.md](CONTRIBUTING.md)。本地验证：

```bash
python -m unittest discover -s tests -v
node --test tests/test_extension.mjs
```
