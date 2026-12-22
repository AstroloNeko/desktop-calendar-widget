# TE-8A · 外部时间读取

基线 `9d493ae` 加 TE-7 第二轮工作区。只读增量，正式存储选择不变。旧 v1 的 `end` 仍为日期，既有十个工具与权限不改。客户端必须先查询能力，未知工具或未声明写入能力时不得把精确时间降成旧日期写入。

## 入口和语义

- 保持已认证的本机 `/tools/v1/call`，独立区分传输版本、业务读写契约和存储格式。两工具均要求现有 `events.read`。调用方看不到提醒配置、备注正文、备忘录、原始会话及模型凭据。
- MCP `time_capabilities` 对应 `dcal --client <授权ID> time capabilities`。当前传输 1、读取 1/2、写入仅 1。
- MCP `time_range` 对应 `dcal --client <授权ID> --json time range --start 2027-01-01 --stop 2027-01-08 --zone Asia/Shanghai`。左闭右开，最多 31 日。每页默认 50、上限 100，按响应体大小提前分页。原参数加 `--cursor` 续读到 nextCursor 为空。更换授权、修订或查询条件后重新查询。
- 使用运行时所有者的快照与 TE-3 计算。按事项及实例去重，visibleDates 限于查询窗口。跨午夜块保留完整起止、原时区、fold 和实际分钟数。旧浮动时间保留 floatingDate / floatingTime，日级截止不编造精确时刻。conflictCount 为窗口内涉及该实例的冲突对数。incomplete 时冲突数未知，不得推断空闲。skippedCount 记录展开时跳过的警告数。
- Schema 1 的正式 Bridge 在原串行边界读取。混合 Schema 2 用隔离 TimeRuntime 验证投影，尚未绑定正式外部服务。禁止用旧 Store 重建原生聚合，禁止旧工具截取第一块当作完整事项。

## 验证及下阶段

21 项离线测试通过（test_open_tools、test_open_time、test_dcal）。另用合成临时档案、关闭内置 Agent 和已有 build/oi3/sdk 实测独立 Python CLI、MCP stdio、授权撤销、返回一致性和零模型调用。未运行真实 Harness、生产网络、打包、完整 L3 或正式迁移。

TE-8B 需先接入唯一时间所有者，明确 v1 不可表示时的拒绝路径。当前 open_tools.Tools.commit 和 proof 使用旧 saveEvent 与 bridge 回执键，时间 Repository 按 epoch 和 caller 过滤回执。审批窗口只支持既有修改、完成，旧差异行没有分块起止、时区、实际时长及冲突。不得直接复用旧表单提交精确时段。按 TE-1 契约绑定预览和可信人工审批，重验授权、操作范围、版本及冲突，结果未知只查回执。新世代仍须重新配对。Live 单独授权。

## TE-8B · 单时段写入与独立审批（隔离工程验证）

基线为 TE-7 第二轮 `ef0317f` 和 TE-8A `1aad1b6`。上文写入仅 1 的说明仍适用于现行正式后端。隔离宿主必须显式注入 time_session 和 time_protection，且 TimeRuntime 必须来自隔离路径。普通启动、发行包、默认体验窗口均未开启新写入。旧客户端不可将时间工具失败降级成日期写入。隔离时间端点对 v1 事项操作返回 unsupported_version，不进行隐式转换，也不替代原有完整桌面服务。

### 契约

- `time_capabilities` 区分读写契约。隔离时间端点声明读取 2，系列只读档案的写入列表为空。调用者仍需对应的显式授权。
- MCP `time_create` / CLI `time create` 需要 events.create。参数为 title、start、end、availability（busy 或 free）、可选 deadlineAtEnd 布尔值及 operationId。仅创建一个时段，默认无截止和提醒。明确要求截止时联动结束时刻。
- MCP `time_move` / CLI `time move` 需要 events.update 与 events.read。传入 id、blockId、expectedRevision、start、end、operationId。使用 time_range 返回的 eventId、块身份和修订。仅移动未完成的单块原生事项，固定截止保留，联动截止随块移动。拒绝含独立日期锚点、多块、系列、旧记录转换、提醒或稍后提醒等无法安全覆盖的组合。
- 起止分别为 `{"local":"2027-01-01T12:00","zone":"Asia/Shanghai"}`，回拨重复时刻必须指定 fold，跳时缺口拒绝。CLI 使用 --start、--end 的 JSON 值以及 --operation-id、--deadline-at-end、--block-id、--expected-revision。原有列表参数仍为日期。operationId 继续使用 32 位小写十六进制。
- 两种写入均先返回 pending。通过同一授权的 operations_get 查询状态，operations_cancel 只取消待审批请求。unknown 时禁止换 ID 重试。回执证明历史提交，当前状态须重新查询。

### 审批和写入

沿用 [Tools](../../desktop_calendar/open_tools.py) 的调用方、授权、撤销、跨世代保留记录、容量限制和 120 秒票据。新增的[提案与提交](../../desktop_calendar/time_external.py)在同一串行所有者执行。用编辑器规则生成候选聚合，审批展示本地时间、偏移、原时区、实际分钟数、忙闲与截止。冲突只提示重叠数，超过固定截止另行提示。窗口要求先勾选风险确认再批准，默认拒绝。外部 HTTP 不接受审批指令。审批时重验授权、修订、原记录、候选内容、时区规则与冲突，拒绝不完整的计算。单次审批范围限定为单事项单块。

使用现有 Repository 事务、增量通知、提醒重算、Undo 和世代限定回执。先保留操作 ID，使用内部随机键查询提交证明，核对目标身份。中断后不恢复未执行票据。无新 Schema，无第二个写入进程。

### 验证记录

- Python 定向回归 82 项，后补 2 项旧端拒绝与 CLI 解析。另将端点重启用例升级为释放租约并重开时间所有者，复验通过，不重复计数。
- Electron Main 定向 30 项通过，覆盖错误来源、提前决策、撤销、生命周期及风险确认信号。preload 语法检查通过。
- 独立 Python CLI 与现有官方 MCP SDK stdio 接入临时合成档案，桌面控制由测试桩模拟。验证 CLI 拒绝无写入、MCP 新增与移动、关联截止 11:00 → 12:00、操作回执、撤权后拒绝。没有运行内置模型。
- 首轮未执行真实 Harness、真实鼠标审批、Windows L4、完整 L3、正式数据库切换或发布。

### TE-8B 隔离验收通过

产品负责人在 Windows 隔离窗口完成三步人工审批。使用现有 Electron 审批窗口、dcal 共享客户端、回环端点和合成时间档案。日志 `build/te8/manual-qa/result-1797931538048.txt` 记录 3/3 通过。

1. 拒绝新增后，回执为 cancelled，查询结果不变，无增量通知。
2. 允许新增 2027-01-05 09:00–10:00 合成组会，回执为 committed，随结束截止为 10:00。
3. 移动至 11:00–12:00，与 11:30–12:30 的占位安排重叠。人工确认风险后批准，回执为 committed，事项和块身份不变，截止联动至 12:00。

收口复验通过 Python 53 项（time_external、open_tools、time_runtime、dcal、open_time）、Electron 30 项及审批 preload 语法检查。与首轮覆盖有重合，不累加。独立宿主直接传递审批结果，尚未验证完整客户端接线及真实 Harness。后续先核对唯一写入所有者、旧工具兼容和正式审批链路，再单独授权 Live。正式数据库仍未切换。
