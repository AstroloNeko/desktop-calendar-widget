# OI-1 · 本地工具契约与验证记录

2026-12-16，基线 `5099dbf`。初审条件通过，复审采用备忘录 B 后为 GO。下文保留初审方案，实际协议以 [OI-2 交接](oi2-handoff.md) 为准。[分阶段方案](v0.16.1-plan.md)继续有效。下述接口是设计稿，尚未注册为产品入口。

## 推荐路径

外部宿主启动 `dcal mcp`（stdio），终端调用 `dcal`（argparse）。两个入口共用本机客户端，通过独立 IPv4 回环 HTTP 接入现有 BridgeRuntime。Runtime 持有唯一租约和串行队列。工具进程不打开档案。只暴露白名单业务方法，不透传 Bridge 方法名。拒绝非预期 Host、Origin、代理、重定向和超限请求。

- 读取复用 CalendarActionGateway 的 query、detail、categories。写入复用确定性候选校验、Application Services 和共享命令历史。使用服务端构造的计划和 Pending，复用已有执行及核验逻辑，不接受外部提供的命令对象。保留 BridgeRuntime 的变更观察、提醒重算和提交后通知，外部不得自行拼装 GUI 补丁。
- CalendarRuntime.apply_http 仍绑定 LocalChatHTTP 与聊天服务。新入口不走这条路径。remote_service.py 和 remote_interaction.py 存在 send_message 调用，不能一刀切关闭聊天服务或 Worker。按功能分流，在模型调用前拦截已关闭的推理，保留确定性命令与提醒。OI-2 必须逐条证明无 Key 的 QQ 命令行为，区分依赖模型的自然语言请求。
- [官方 SDK](https://github.com/modelcontextprotocol/python-sdk) 的 [v1.x 依赖声明](https://github.com/modelcontextprotocol/python-sdk/blob/v1.x/pyproject.toml) 为 MIT、Python ≥3.10，含 3.14 对应 Pydantic 约束，另有 AnyIO、HTTPX、SSE 等依赖。当前 Python 3.14.7 满足声明，未安装 mcp。推荐 OI-3 单独批准并锁定稳定版与传递依赖，避免附加 CLI extras。SDK 仅在工具子命令加载，隔离于主后端。先测冻结后导入、stdio 握手、EOF 退出、冷启动、包体增量及许可证，再决定发行。工具随主包更新，路径稳定，不默认改 PATH。

## v1 工具表

| MCP 工具 | dcal 子命令 | 范围与参数 |
|---|---|---|
| events_list / events_get | events list / get | events.read，起止日期与分页游标或稳定 ID |
| ddl_list / categories_list | ddl list / categories list | events.read / categories.read，DDL 支持状态筛选 |
| events_create | events create | events.create，标题、日期，可选时刻、类别、general 或 ddl |
| events_update / events_complete | events update / complete | events.update / events.complete，ID、目标修订与白名单变更 |
| operations_get / operations_cancel | operations get / cancel | 仅本人，按操作 ID 查状态或取消未执行计划 |
| memos_list / memos_create / memos_update | memos list / create / update | 独立 read、create、update，权益待决，默认不注册 |

建议 `POST /tools/v1/call`。CLI 的 `--json` 与 MCP structuredContent 共享结果。日期使用 YYYY-MM-DD，时刻 HH:mm，业务校验归 Python。分页游标绑定调用方、查询、档案和修订，默认 50 条，上限 100。示例为合成请求与待审批响应。

```json
{"version":1,"requestId":"r1","operationId":"9e40b085cb804e50baa95fd6bcc77742","method":"events_update","args":{"id":"demo","expectedRevision":"opaque","patch":{"title":"组会"}}}
```
```json
{"version":1,"requestId":"r1","operationId":"9e40b085cb804e50baa95fd6bcc77742","status":"pending","data":{"approval":"desktop"}}
```

读成功返回 ok，写入核验后返回 committed 和受权限限制的 ID、修订及回执。失败返回稳定 error.code 与脱敏 message。CLI 退出码建议 0 成功、2 参数或版本错误、3 权限拒绝、4 冲突或过期、5 不可用、6 等待审批、7 结果未知、1 其他失败。调用前生成写操作 ID，超时保留该 ID 查证，不自动重发。操作绑定调用方、档案世代、请求摘要，重复同参查证、异参拒绝。缺乏持久证据时返回 unknown。OI-2 验证已有回执能否证明调用方与参数绑定，不足时暂停相关写入设计，禁止擅改 Schema。

v1 只兼容增加可选输出和可发现的新能力。未知写字段、未知主版本拒绝。v0.18 的时段、v0.19 的日历归属与 v1.0 的排期计划分别按能力扩展，不改变既有日期语义。

## 信任及生命周期

用户从桌面为每个档案、入口和调用方分别配对，按表授予最小集合。随机凭据由当前 Windows 用户 DPAPI 保护，宿主配置只引用授权 ID。启动时发布受保护的实例描述，客户端先验证实例身份再提交业务数据。建议挑战应答绑定双方随机数和实例代号，请求签名覆盖方法、正文及一次性序号，拒绝重放。不得仅信任端口或进程名。若无法可靠鉴别对端，暂停回环方案并评审命名管道。DPAPI 不能隔离同一用户下的恶意程序，不承诺按进程强隔离。

撤销、轮换或关闭入口时立即拒绝新请求，执行前重新检查，未执行审批失效。修改已有内容和改期默认高风险，桌面展示来源、差异、风险与期限，仅可信本地用户操作可批准。绑定计划摘要、调用方、目标修订、session、epoch 与权限代次，原子领取一次。拒绝过期、交叉确认和并发重复执行。工具、聊天 HTTP、远程通道均无代批入口。已提交后只能走现有 GUI Undo。

未启动时快速返回 unavailable。退出、更新、恢复前停止接单，收束在途操作后释放租约。崩溃断线时写入状态未知，重启重新发现实例、重验授权、查原回执，拒绝旧会话。更新后协商版本，禁止回退为直连数据库。恢复或换档案要求重新配对。

## 备忘录例外

[M3.2 原契约](M3-2B-NEON.md)禁止把正文送入 Agent。MCP 读取正文需要明确例外，CLI 输出也可被 Agent 转读。建议首版限单独授权的只写新增，不返回正文，禁止隐含读取。若开放读取，需明确告知外部宿主可能将内容发往第三方。内置 Agent 默认上下文仍不得包含正文。

quick_memos 使用独立文档修订、session、epoch 和最近 32 条回执。相同原请求可在窗口内识别，异参拒绝，淘汰后旧修订拒写。重启可用新会话查同 epoch 的保留回执，不能重放旧请求。未命中不证明失败，不可刷新修订后自动重试。commit_memo 不进入事项命令历史，未发现通用备忘录 Undo。若要求等同事项撤销，建议暂缓备忘录写入。

## 实测和剩余验收

- `python -B tools/oi1_probe.py`。一次性合成 SQLite 档案、临时回环端口和 Mock Provider。未监听时不可用，创建后收到变更，强制终止子进程、升级停服模拟、正常重启均通过。两次重开均仅一条事项、原回执可查、旧实例令牌拒绝，检查点 Provider 调用为零。仅测试固定请求和临时令牌，未实现正式认证，未模拟提交中途断电。
- `py -3 tools/run_tests.py -p test_quick_memos.py -p test_bridge_runtime.py` 通过 26/26。覆盖备忘录回执淘汰、丢响应、重启、损坏拒写、共享提交流、Undo、恢复后旧状态拒绝及生产者关闭。未验证真实 SDK、外部 Agent、正式更新安装、GUI 审批或全工具零推理。
- OI-2 Astra 验证分权、撤销与可信审批、唯一写入、无模型与 QQ 分流、增量及提醒。OI-3 Carbon 验证双入口契约、SDK 与进程生命周期。OI-4 Neon 验证开关、用户授权和拒绝流程。OI-5 Sol 主导、Carbon 协助、Astra 专审，冻结后跑完整 L3、发行升级与 Repair、真实第三方 Agent 和跨入口核验，按阶段方案逐项记录。OI-6 产品负责人最终决策。
