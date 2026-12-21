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
