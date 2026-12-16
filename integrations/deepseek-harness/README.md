# Desktop Calendar · DeepSeek Harness 插件

[English](README.en.md)

Desktop Calendar v0.16.1 的可选官方 DeepSeek Harness 集成插件。它是一个纯配置型 DSH bundle，通过桌面月历自带的本地 MCP Server，把日程工具注册到 DeepSeek Harness。

![聊天助手与月历双向交换请求，选中的日期被打上对勾](docs/preview.svg)

- 不包含 `dcal.exe`、Python MCP SDK 或任何日历数据。
- 不修改 Desktop Calendar 主程序。
- 使用 DSH 自带的 `@deepseek-ai/dsh-mcp-client`，没有额外 npm 依赖。
- 兼容目标：Desktop Calendar v0.16.1 和 DeepSeek Harness 0.2.2-rc.5。开发档案不在支持范围内。

## 前置条件

- Windows。
- 已安装并运行 Desktop Calendar v0.16.1；安装目录内的整个 `dcal` 文件夹必须保留，不能只复制 `dcal.exe`。
- 已安装 DeepSeek Harness，并可在 **Plugins** 页管理当前 profile。
- 当前 DSH 版本包含 `@deepseek-ai/dsh-mcp-client`。

## 1. 取得路径和授权 ID

在 Desktop Calendar 的设置中心打开「集成」，为 **MCP 宿主** 新建授权，然后复制：

- `dcal.exe` 的绝对路径；
- 32 位小写十六进制的 **MCP 授权 ID**。

界面给出的命令示例应类似 `dcal.exe --client <MCP 授权 ID> mcp`。CLI 授权和 MCP 授权是分开的，不要混用。请使用界面提供的实际路径，不要猜测安装目录。授权范围请按需最小化；不需要写入时不要授予写入范围。

## 2. 配置

从「设置中心 → 集成」复制正式版 MCP 配置的 command 和 --client 后面的值。只使用你信任的本地安装目录。完全退出 Harness，在 Windows 用户环境变量中设置以下两项，再启动 Harness。也可以只在启动 Harness 的 PowerShell 会话中设置。

~~~powershell
$env:DCAL_EXE = Read-Host 'Absolute path to dcal.exe'
$env:DCAL_CLIENT_ID = Read-Host 'MCP authorization ID (32 lowercase hex characters)'
~~~

## 3. 安装

1. 从 GitHub Release 下载 `DesktopCalendar-DSH-Plugin.zip` 并解压。
2. 在 DeepSeek Harness 中打开 **Plugins** 页面，选择 **Add plugin** → **Install a third-party plugin**，选中解压后的 `DesktopCalendar-DSH-Plugin` 目录（包含 `package.json` 的那一层，不是 ZIP 文件）。
3. 确认插件已启用。它会插入 `desktop-calendar-mcp` 行，并复用 DSH 自带的 MCP 客户端。
4. 新开一个会话，确认工具列表中出现 `mcp__desktop-calendar__*`，然后可以直接说“查一下今天的日程”。

如果插件以独立 Git 仓库发布且 `package.json` 位于仓库根目录，也可以用 Git 地址安装；插件位于主仓库子目录时，请使用 Release ZIP 或本地目录方式。若安装后插件行报错，先完成第 2 步配置，再重新加载或重启 DSH，然后新建会话。

## 工具

工具名都带有 `mcp__desktop-calendar__` 前缀，例如 `mcp__desktop-calendar__events_list`。

| 工具（省略前缀） | 行为 |
| --- | --- |
| `events_list`、`ddl_list`、`events_get`、`categories_list`、`operations_get` | 查询日程、截止事项、单条日程及修订号、分类和操作回执 |
| `events_create` | 新增一条日程；立即提交，无需桌面逐条审批 |
| `memos_create` | 新增一条备忘录；立即提交，无需桌面逐条审批 |
| `events_update`、`events_complete` | 提交修改或完成请求，需在桌面月历审批；请求超过 120 秒或日历修订号变化时过期 |
| `operations_cancel` | 取消本授权下仍在等待审批的修改或完成请求 |

写入约定：

- 每次写入都带稳定、随机的 32 位小写十六进制 `operationId`；修改和完成还要带 `events_get` 返回的当前 `expectedRevision`。
- 结果未知时，用原 `operationId` 调用 `operations_get` 查询，不要换新 ID 重试。
- 遇到 `conflict` 或 `stale_cursor` 时，重新读取当前数据，确认原操作未提交并经用户重新确认后再用新的 `operationId` 提交。
- 授权范围决定可用的读写工具；仅授予读取范围时，写入会被拒绝。

## 更新

- **插件**：下载新 Release ZIP，在 Plugins 页关闭并移除旧版本，再按安装步骤选择新目录。通过本地目录或 GitHub 安装的版本不会通过 npm registry 自动更新。
- **Desktop Calendar 更新或修复后**：确认设置中心显示的 `dcal.exe` 路径仍指向现有文件；如路径变化，更新 `DCAL_EXE` 。重新授权、重置档案等导致旧授权失效时，重新生成 `DCAL_CLIENT_ID`。
- **DeepSeek Harness 更新后**：检查插件行是否处于 active；若失败，确认 DSH 仍内置 `@deepseek-ai/dsh-mcp-client` 并支持本插件的配置方式。配置变更后新建会话验证。

## 卸载

1. 在 DeepSeek Harness 的 Plugins 页关闭并移除 `DesktopCalendar-DSH-Plugin`。
2. 删除 `DCAL_EXE`、`DCAL_CLIENT_ID` 环境变量。
3. 在 Desktop Calendar 设置中心撤销这份 MCP 授权。
4. 完全重启 DeepSeek Harness。

卸载不会删除日历数据或 Desktop Calendar 安装目录。

## 常见错误

| 现象 | 可能原因 | 处理 |
| --- | --- | --- |
| 插件激活失败，提示 `DCAL_EXE must be...` 或 `DCAL_CLIENT_ID must be...` | 环境变量未设置、未被 DSH 进程继承，或 ID 格式不对 | 在启动 DSH 的环境中设置两个变量并完全重启 DSH；ID 必须是 32 位小写十六进制 |
| 启动失败，出现 `spawn ... ENOENT` | `DCAL_EXE` 路径错误；只复制了 `dcal.exe` 而没有保留 `dcal` 目录 | 从设置中心重新复制绝对路径，保留完整 `dcal` 目录 |
| 工具已出现但调用返回 `denied` | 使用了 CLI 授权 ID；授权被撤销；授权的 Windows 用户或档案不匹配 | 重新申请 MCP 授权，更新 `DCAL_CLIENT_ID` |
| 调用返回 `unavailable` | Desktop Calendar 未运行或正在更新 | 启动桌面月历或等待更新完成；若持续出现，确认 `DCAL_EXE` 与授权仍有效 |
| 会话中没有 `mcp__desktop-calendar__*` | 插件未启用、插件行失败，或旧会话未刷新 | 检查 Plugins 页状态，修复配置后新建会话；必要时重启 DSH |
| 调用返回 `invalid_arguments` | 日期/时间格式或参数不符合 schema，或缺少 `operationId` | 使用 `YYYY-MM-DD`、`HH:mm` 格式，按工具 schema 修正参数 |
| 修改或完成返回 `pending` | 请求在等待桌面端审批，不是错误 | 在桌面月历确认；用同一个 `operationId` 调用 `operations_get` 查看回执 |
| 回执为 `expired` | 超过 120 秒未审批，或日历修订号变化 | 重新读取数据后重新提交，并为新请求生成新 `operationId` |
| 回执为 `unknown` 或写入结果不确定 | 请求可能已发送但无法确认 | 用原 `operationId` 调用 `operations_get`；不要换新 ID 重试 |
| `conflict` 或 `stale_cursor` | 数据已变化，`expectedRevision` 或游标过期 | 重新读取最新事件或列表，再用新的 `operationId` 提交 |
| `operation_conflict` | 同一个 `operationId` 被用于不同内容 | 每个新请求使用新 ID；不要修改已提交请求的参数 |
| `busy` | 待审批请求过多 | 先处理或取消已有待审批请求 |

## 安全与数据

- 插件只启动本机的 `dcal.exe` 并通过 stdio 与其通信；`dcal.exe` 再通过本机回环接口访问正在运行的 Desktop Calendar。插件不直接读取日历数据库，也不调用模型 API。
- 授权 ID 不是 DPAPI 保护的密钥本身，但仍是本机凭据标识。不要把真实 `DCAL_CLIENT_ID`、个人绝对路径或包含它们的 profile patch 提交到公开仓库或发到 issue。
- 在 Desktop Calendar 中撤销授权会阻止后续调用。写入范围由授权决定；不需要写入时不要授予。
- 插件 ZIP 不包含 `dcal.exe`、Python MCP SDK、日历数据或运行日志。

## 许可

本插件以 MIT 许可分发，见 [LICENSE](LICENSE)。模板与资源的再分发许可说明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

备忘录仅支持新增，无事项级撤销。外部宿主可能把工具结果发给模型服务，请先用只读权限测试。移除插件时请同步撤销授权。更新或修复日历前请完全退出宿主。
