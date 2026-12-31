# 第三方声明（Third-Party Notices）

「曲奇获取」本体（Chrome 扩展 JS 与 Python Native Messaging host）以 MIT License 授权，见 [LICENSE](LICENSE)。
以下组件以各自独立协议授权；本文件仅作归属与合规说明，不变更其条款。

## 1. yt-dlp（运行时外部工具，不随仓库分发）

- 项目主页：https://github.com/yt-dlp/yt-dlp
- 源码协议：The Unlicense（https://github.com/yt-dlp/yt-dlp/blob/master/LICENSE）
- 二进制许可说明：官方 Windows 独立可执行文件为 PyInstaller 打包，含 GPL-3.0-or-later
  等第三方代码，合并作品按 GPL-3.0-or-later 授权；另含 Python PSF-2.0、OpenSSL 1.x
  双许可与 Microsoft Distributable Code 限制，详见
  https://github.com/yt-dlp/yt-dlp#licensing 与
  https://github.com/yt-dlp/yt-dlp/blob/master/THIRD_PARTY_LICENSES.txt
- 分发方式：本仓库**不包含** `yt-dlp.exe`。`install.py` 在首次安装时从官方 Release
  下载 `yt-dlp.exe` 并对照同一 Release 的 `SHA2-256SUMS`（兼容旧版 `SHA256SUMS`）校验；也可复用本机已安装的副本。
  本项目仅以独立子进程命令行调用，未修改该程序，也不构成其衍生作品。若日后随包分发 `yt-dlp.exe`，
  须按 GPL-3.0-or-later 履行许可与源码提供义务。

## 2. Get cookies.txt LOCALLY（设计参考与致谢）

- 项目主页：https://github.com/kairi003/Get-cookies.txt-LOCALLY
- 作者与协议：kairi，MIT License，Copyright (c) 2023 kairi
  （https://github.com/kairi003/Get-cookies.txt-LOCALLY/blob/master/LICENSE）
- 说明：本扩展最初参考该扩展的 Netscape cookies.txt 导出思路，并沿用 `manifest.key`
  以保持本地扩展 ID 兼容；当前 JS 代码已全部独立重写，不含原扩展源码，也未分发原扩展。
- 原许可声明：

```
MIT License
Copyright (c) 2023 kairi

Permission is hereby granted, free of charge, to any person obtaining a copy of this
software and associated documentation files (the "Software"), to deal in the Software
without restriction, including without limitation the rights to use, copy, modify,
merge, publish, distribute, sublicense, and/or sell copies of the Software, and to
permit persons to whom the Software is furnished to do so, subject to the following
conditions: The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software. THE SOFTWARE IS PROVIDED "AS IS",
WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.
IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR
OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT
OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
```

## 3. Open Video Downloader / youtube-dl-gui（可选互操作）

- 项目主页：https://github.com/jely2002/youtube-dl-gui
- 许可证：AGPL-3.0（https://github.com/jely2002/youtube-dl-gui/blob/main/LICENSE）
- 说明：本机安装了该程序时，本项目仅以只读方式读取其用户配置文件
  （`%APPDATA%\com.jelleglebbeek.youtube-dl-gui\config.store.json`、
  `preferences.store.json`）与可选的 `bin\yt-dlp.exe` 路径以复用用户设置；
  未复制、链接或分发其任何代码。本项目与其无关联、未获背书。

## 4. FFmpeg（可选外部依赖）

- 项目主页：https://ffmpeg.org ；许可说明：https://ffmpeg.org/legal.html
- 许可证：基础为 LGPL-2.1-or-later；启用 `--enable-gpl` 的构建整体为 GPL-2.0-or-later，
  具体以用户所安装构建为准。
- 说明：本仓库不分发 `ffmpeg.exe`，仅在用户本机存在时作为独立命令行工具调用。

## 5. Python 标准库

- Python 组件仅使用标准库；Python 解释器由用户自行安装，未随仓库分发，无需额外声明。

## 6. 图标

- `extension/icons/*.png` 为本项目程序生成的几何图形，无第三方素材。
