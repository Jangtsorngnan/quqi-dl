# 贡献指南（Contributing）

欢迎提交 Issue 与 Pull Request。

## 开发环境

- Windows 10/11、Chrome、Python 3.8+、Node.js 20+（仅用于测试 JS）。

## 本地验证

```bash
python -m unittest discover -s tests -v
node --test tests/test_extension.mjs
python -m py_compile native-host/quqi_host.py native-host/install.py native-host/uninstall.py
```

## 提交前检查

- 不要提交任何 Cookie 文件、任务日志、`config.store.json`、`preferences.store.json`。
- 不要提交含本机路径的清单/bat 文件或第三方二进制（`.exe`）。运行时生成物实际位于
  `%LOCALAPPDATA%\QuqiGet\`（仓库外）；`.gitignore` 中 `native-host/` 下几行是 v3 遗留路径。
- 修改 `extension/manifest.json` 的 `key` 时，需同步修改 `native-host/quqi_host.py` 的
  `EXT_ID`，并同步 `SECURITY.md` 与本文件中的扩展 ID（当前 `cclelndahbckbenkjhflpdbgdldlbecc`）；
  `install.py` 自动复用 `q.EXT_ID`，CI 会校验扩展 ID 与版本一致性。
- 新增第三方依赖时，同步更新 `THIRD_PARTY_NOTICES.md`，并更新 `PRIVACY.md` 生效日期。

## 代码风格

- Python 仅使用标准库，UTF-8 编码；原生消息 stdout 只输出协议帧，日志写 stderr。
- JS 使用 ES Modules，不用内联脚本（遵循 MV3 CSP）。
