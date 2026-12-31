# 更新日志（Changelog）

## 4.5.0 (2026-12-29)

- 更名为「曲奇下载 / Quqi DL」，简化面板标题与介绍，定位为一键下载视频网站（当前兼容 YouTube，后续扩展更多站点）。

- 「获取曲奇」从仅 YouTube/Google 扩展为**任意 http(s) 站点**：按当前活动标签页现算可注册站点域名，采集该站点（含子域、全路径、Secure 与非 Secure）及 CHIPS 分区 Cookie，原子覆盖写入 `<程序根目录>\<site>_cookies.txt`；不同站点各自独立文件，绝不互相覆盖或污染 YouTube 下载凭证。
- YouTube 家族（含 `youtu.be`）仍采集 `youtube.com` + `google.com` 并写入 `youtube_cookies.txt`，下载前刷新路径与 OVD 互操作完全不变；仅 YouTube 视频页触发点图标检测，非 YouTube 页不再误报「检测失败」。
- 权限收放：`host_permissions` 扩为 `https://*/*` + `http://*/*`（非 Secure Cookie 必需），不申请 `tabs`；host 侧文件名白名单强制 `_cookies.txt` 后缀并做路径/重解析点校验，`cookie_format.mjs` 补 Unicode 行分隔符过滤。
- 三组对抗子代理交叉纠察后裁决：按站点隔离文件而非混写单一文件、采用最小全站权限而非 `<all_urls>`、禁止全量导出其他站点 Cookie；第二轮对抗再补：扩展与本机组件版本不一致时禁止写盘（防止旧 host 把任意站点 Cookie 覆盖进 `youtube_cookies.txt`）、共享托管后缀回退完整 host 防跨租户采集、按页面协议构造 CHIPS 分区并过滤外分区、无法定位 Cookie store 时宁可不导出、切标签清除残留检测态。
- 许可与打包：本体改为 GPL-3.0-or-later；Windows 发布包内置官方 `yt-dlp.exe`（2026.12.12，SHA-256 校验），附 `SOURCES.txt` 源码要约与 `THIRD_PARTY_NOTICES.md` 归属说明，源码仓库仍不放二进制。
- 验证：37 项 Python + 15 项 JS 单测与 CI 一致性校验全过。

## 4.4.0 (2026-12-28)

- 「重试下载」改为真正的「继续下载」：失败或取消后保留同卷独占临时目录中的 `.part` 与 Cookie 副本，复用原任务以 yt-dlp `-c` 断点续传；画质/音频/文件名格式等设置变化时自动改走新任务，绝不串格式；URL 仍只来自当前活动标签页。
- 新增「取消下载」：下载中主按钮变为「取消下载」（合并阶段禁用），取消时先落 `cancelRequested` 断点再终止进程树，任务标为「已取消 · 可继续下载」，保留 `.part`，不会自动复活；若取消瞬间已成功完成则如实显示「下载完成」。
- 终态写盘与自动续连统一收进 `download.lock` 内做 `jobId + pid` CAS，消除取消/重试瞬间的旧快照覆盖；`handle_status` 终态写盘不再裸写。
- 对抗子代理交叉纠察后收敛：复用 `kill_tree`、`resume_job`、`status_response`、`resetButtons` 与单行按钮，零增高，未新增按钮或权限。

## 4.3.0 (2026-12-28)

- 新增「点图标即检测」：每次点击扩展图标打开面板，都从当前活动标签页现取视频地址，真实运行 yt-dlp `-J --simulate` 元数据探测，验证登录态、视频可用性与实际可选画质；面板零增高显示「检测中…」→「可下载 · 1080p60 · 12:34」或一句中文不可下载原因，切标签会自动重检。
- 检测与下载完全隔离：独立 `probes` 目录与 `probe.lock`，不写 `current.json`、不碰 `download.lock`、不进历史记录、不写 Cookie 文件（只用临时副本）；点「一键下载」立即取消检测并直接下载当前视频，正在下载时检测自动让位。
- 探测格式选择与真实下载共用 `format_selection` / `common_ytdlp_options`，保证「检测能下」与「实际下载」一致；带 25 秒超时、进程树清理与结构化错误码。
- 对抗子代理交叉纠察后加固：探测按 `probeId` 与视频 ID 双向绑定（过期结果一律丢弃）、每轮唯一日志/Cookie 文件名、锁内 CAS 终态与带锁取消、错误码只按 ERROR 行分类且 429 优先于登录过期；仅私密/会员等确定性失败禁用下载，网络/登录/风控类允许强行下载。同步收敛了工具搜索、文件锁、日志尾读取与 UI 复位等重复实现。

## 4.2.1 (2026-12-28)

- 修复「点一键下载却下了上一个视频」：面板不再缓存失败/历史任务的 `retryUrl`，下载按钮一律以当前活动标签页为准；后台拒绝外部覆盖 URL，并发现在跑的任务属于别的视频时明确提示而不是静默假装开始；host 的自动续连仅限同一个视频，切换新视频时绝不复活旧任务。

## 4.2.0 (2026-12-27)

- 架构与可靠性整体优化（多组对抗子代理辩论后裁决）：yt-dlp 由独立 pythonw 包装进程启动并向日志写入 `QUQI|EXIT|<code>` 退出哨兵，`handle_status` 改为基于哨兵和进程时间的单点状态判定，彻底消除「成功被判失败 / 旧日志污染 / 锁竞争误判 / 无限续连」。
- 同卷临时目录隔离：`-P "home:<下载目录>" -P "temp:<同卷独占目录>"`，音视频分片、`.part` 与 ffmpeg `.temp.mp4` 均落在宿主独占目录，最终搬运为同卷原子 rename；任务终态仅清理本任务独占目录，不再污染用户可见下载目录；`-c` 续传沿用同一 `tempDir`。
- 复用率收敛：host 内部统一 `atomic_write_bytes` / `is_job_file` / `same_process` / `status_response` / `active_job_ids`；`cleanup_jobs` 保护活动任务 Cookie 与日志，非活动 Cookie 立即删除；通知点击按实际任务目录与通知类型路由。
- 安装器加固：自检先于注册表写入、配置/bat/manifest 原子替换、校验 onedir `_internal` 内含 python DLL、8.3 短路径不可用时回退本地编码 bat；致命错误识别与中文文案同步覆盖磁盘满、路径过长、权限拒绝等 Windows 错误码。

## 4.1.0 (2026-12-27)

- 面板高度压到约 122px，单行按钮「一键下载 / 获取曲奇 / 打开目录」，进度条右侧直接显示百分比、速度与剩余时间，不再被长标题挤出。
- 参考 Open Video Downloader（`jely2002/youtube-dl-gui`，AGPL-3.0）的 yt-dlp + deno 组合及 yt-dlp 官方抗限速方案：启用 `-c` 断点续传、`--retries 10`、`--fragment-retries 30`、`--retry-sleep fragment:exp=1:20`、`--socket-timeout 30`、`--throttled-rate 100K`、`--http-chunk-size 2M`、`-N` 并发分片（跟随 OVD `maxConcurrency`，上限 4），检测到 deno 时启用 `--js-runtimes deno`。针对性修复 `Got error: xxx bytes read, xxx more expected` 反复重试后失败。
- 自动断电续连：进程因断电/休眠/断网中断后，打开面板或再次点击下载时自动以原任务续传（最多 3 次），沿用 `.part` 分片并复制磁盘上最新的曲奇文件，面板显示续连次数。
- 默认下载最高画质（`bv*+ba/b`），设置页可选 1440p / 1080p / 720p / 480p 或仅音频。
- 修复文件被占用时的误报：目标视频正被播放/扫描导致 yt-dlp 写元数据失败（`WinError 5`）时，不再误报「YouTube 验证失败，内核过旧」，也不会反复自动续连，而是提示关闭占用程序后重试；正常 `Solving JS challenges using deno` 日志不再触发内核过旧误判。
- 进一步对齐 OVD 的后处理与清理思路：同画质内优先 H.264+AAC+mp4 兼容流（`-S`），显式 `--no-keep-video` 在合并后删除分离音视频临时文件（保留 `.part` 供续传），无 ffmpeg 时回退单文件有声格式，缩略图内嵌不落单独文件，并定期清理本程序 jobs/tmp 过期临时文件；运行目录改为纯 ASCII 的 `%LOCALAPPDATA%\QuqiGet`，安装器不再单独复制 onedir 版 `yt-dlp.exe`（避免缺失 `_internal` 导致无法启动），并适配官方 `SHA2-256SUMS` 校验文件名。

## 4.0.0 (2026-12-27)

- 面板改为「打开即只读」：不再自动下载，显式提供「一键下载」与「获取曲奇（不下载）」两个按钮，常驻进度槽、设置齿轮与默认折叠的最近 3 条记录。
- Cookie 默认写入程序根目录的 `youtube_cookies.txt`（安装时写入 `config.json` 绑定），不再跟随 OVD 的 Cookie 路径；设置页可单独指定曲奇目录。
- 修复 `ERROR: [youtube] ... The page needs to be reloaded.`：yt-dlp 在全部候选中按版本择优并自动升级过旧版本，启动子进程时清理 `NODE_OPTIONS`，避免破坏 YouTube JS 求解器。
- 修复「未命名视频」：任务创建时写入当前标签标题，日志优先解析 `[Merger] Merging formats into`，始终回退到视频 ID；失败只显示中文人话。
- 删除设置页的模式三选一，收紧 Cookie 目标校验（仅允许固定文件名且不得写入组件自身目录），任务记录保留期收紧到 1 天 / 10 份。

## 3.0.0 (2026-12-27)

- 新增可视化下载面板：点击工具栏图标即弹出并自动开始下载，实时显示进度条、速度、剩余时间与视频标题。
- 新增失败原因中文提示、重试按钮、打开下载文件夹与最近 6 条下载记录。
- yt-dlp 使用 `--progress-template` 输出结构化进度，native host 解析后供面板轮询。
- 脱离 Open Video Downloader 也可独立运行：内置默认配置，安装器自动获取并校验 yt-dlp.exe。
- 安全加固：Native Messaging origin 校验、路径白名单与重解析点防护、OVD 配置与模板校验、
  原子单飞锁与 PID 创建时间比对、协议大小上限、Cookie 副本定期清理。
- 权限收窄：移除未使用的 `downloads` 权限，host 权限限定 YouTube / Google 域。
- 补齐 MIT LICENSE、第三方声明、隐私政策、安全策略、单元测试与 CI。

## 2.1 (2026-12-27)

- 有 OVD 时跟随其配置，无 OVD 时使用内置默认配置；工具探测扩展到 PATH / WinGet / 自带目录。

## 2.0 (2026-12-26)

- 改为「一键下载当前 YouTube 视频」：点一下覆盖 Cookie 并调用 yt-dlp 按 OVD 设置下载。
- 设置页收敛为模式、下载目录、下载形式与画质上限。

## 1.0 (2026-12-26)

- 基于 Get cookies.txt LOCALLY 思路重构的一键 Cookie 覆盖导出版本。
