# OI-3 · 独立工具工程验收

2026-12-16，Astra，前置检查点 `c0a1355`。独立工具通过隔离验证，尚未形成 v0.16.1 RC。

## 发行与配置

- [dcal.py](../../dcal.py) 定义十个工具和 argparse 命令。[共享客户端](../../desktop_calendar/dcal_client.py) 仅依赖标准库和提取自 llm_provider 的 [UserProtection](../../desktop_calendar/user_protection.py)。沿用 [OI-2 协议](oi2-handoff.md)，不加载 Runtime 或内部模型。工具清单为静态能力列表，实际权限逐请求核对。
- Windows x64 Python 3.14.7、PyInstaller 6.22.3、官方 mcp 1.30.0。用构建 Python 在空的专属目录执行 `python -m pip install --only-binary=:all: --target build/oi3/sdk -r requirements-dcal.txt`。锁定 30 个发行项目。主构建脚本仅在调用 [独立构建步骤](../../tools/build_dcal.ps1) 时临时设置 Python 路径。首次打包遗漏 pywintypes，补上 --target 不会自动激活的 pywin32.pth 路径后通过。正式安装位置为 `DesktopCalendar\dcal\dcal.exe`，整个 onedir 目录必须保留。默认不改 PATH。
- MCP 宿主 command 使用该 EXE 的绝对路径，args 为 `["--client","<MCP 授权 ID>","mcp"]`，不经 shell。CLI 示例为 `dcal.exe --client <CLI授权ID> --json events list --start 2026-12-01 --end 2026-12-31`。不同入口分别授权。写入带 `--operation-id` 或 MCP 的 operationId，必须是预先保存的随机 32 位小写 hex。修改用 `--expected-revision` 与 `--patch`。备忘录推荐 `--content -` 从 UTF-8 stdin 读取。
- CLI 退出码 0 已完成或无变化，1 其他错误，2 参数或版本，3 拒绝，4 冲突、过期或未找到，5 不可用或忙，6 待审批，7 未知，8 授权容量已满。始终核对 status，取消不代表提交。跨入口不能代查回执。未知时仅用原授权执行 `operations get --operation-id <原ID>`，禁止自动重发。达到上限后先核对未决操作，旧授权撤销后无法代查。

## 定向结果

- test_dcal 3 项，test_open_tools 9 项，test_calendar_chat 的 DPAPI 1 项通过。覆盖 CLI 参数映射与状态码、授权类型隔离、验签失败不发送正文、丢回执不重试及原有后端安全契约。
- [实包探针](../../tools/check_dcal.py) 命令为 `python -B tools/check_dcal.py build/oi3/dist/dcal/dcal.exe`。临时合成 SQLite、真实当前用户 DPAPI、关闭内置 Agent、无 Key、Mock Provider 零调用。启动真实工具进程，模拟宿主以 2025-06-18 请求初始化。通过工具枚举、CLI 新增与去重、MCP 回读中文与 DDL、审批等待与取消、双端新增备忘录、MCP 新增、跨授权拒查、撤权拒绝及 EOF 正常退出。逐帧 JSON 解析且退出后 stdout 无额外内容。未接入真实第三方 Agent。
- 实际 PYZ 的项目模块仅有 desktop_calendar、dcal_client 和 user_protection，包含 mcp，无 calendar_runtime 或 sqlite3。142 文件合计 48,351,481 字节，以 DesktopCalendar/dcal 前缀单独 DEFLATE 6 压缩为 24,090,264 字节。此为新增目录成本，完整发行 ZIP 净差留 OI-5。
- 原始记录在本机 build/oi3/probe2.log。每次新建进程，未清空文件缓存。CLI 三次从创建到分类查询退出 1590、590、596 ms，每 5 ms 采样，最大工作集 42.58 MiB，对应 Private Bytes 28.91 MiB。MCP 三次从创建到取得工具表 1251、1171、1249 ms，就绪工作集 73.46–73.89 MiB，Private Bytes 56.82–57.11 MiB。只测独立进程，样本不用于 P95 或长期驻留推断。

## OI-5 仍需实测

完整 L3、实际主包和 Repair、真实宿主、用户审批、升级后授权与路径稳定性。尤其检查宿主持续占用 dcal.exe 或 DLL 时的更新行为，验证升级前关闭与宿主重连，禁止强杀第三方宿主。复核 SDK 及传递依赖的许可证随包清单、进程退出和错误日志脱敏。
