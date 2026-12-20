# TE-4 · Runtime、Bridge 与提醒

TE-3 检查点 `9fe7d1e`。本轮验收对象为 Windows 隔离合成档案。正式客户端仍走旧 Store，未切换正式数据库。所有业务写入仍经同一租约及 Repository，沿用[十二条不变量](m1-foundation.md#m1-数据安全硬性验收条件)。

## 会话与范围

- [TimeRuntime.open](../../desktop_calendar/time_runtime.py) 通过 open_time_storage 取得已确认迁移的独占档案，串行执行器负责查询、变更、历史和提醒。退出先停止执行器，再关闭库并释放租约。未创建平行 Store。
- [BridgeRuntime](../../desktop_calendar/bridge_runtime.py) 支持现有会话的 timeRange。新库使用 [backend.serve](../../experiments/windows-shell/backend.py) 的显式 Python 参数 time_session，仅限隔离目录。没有命令行开关、Renderer 迁移能力或正式 Preload 扩权。新库通道只接受 hello v1、subscribe、timeRange、timeReceipt、timePatch、timeUndo、timeRedo、shutdown。
- [TE-5 合成样例](../../tests/fixtures/te4-time-range.json) 可直接取 result 预览。实查时必须以 subscribe 返回的当前 cursor 替换样例游标。fromDate 含、toDateExclusive 不含，zone 为固定库 IANA 名，working 为带区起止对。无工作范围不推定全天可用。区间或响应过大应缩小窗口。
- [投影](../../desktop_calendar/time_projection.py) 的 events 按 eventId 和 occurrenceId 去重。days 中用同一键关联事项、截止、时刻点。slices 额外带 blockId、裁切后瞬时和相对当日日界的起止分钟，使用 days.minutes 作实际日长。原块在 events.blocks。旧记录按工作日规则展示，floatingTime 不转 UTC、不生成忙碌块。标题与样式可用，备注、凭据和投递账本不外传。
- [系列读取](../../desktop_calendar/storage/time_series.py) 只识别 rule_version 1，规则为 frequency 及可选 interval、weekdays、until、count、fold。original_key 为原始当地日期，occurrence_id 必须与 TE-3 原计划身份一致。取消或完整 timing + completed 例外。全取例外，不依赖索引日期筛选。8 页预算用尽时不完整结果不提供冲突及空档结论。系列档案限只读预览，禁止写入、备份放行及自动投递，subscribe 报 readOnly 与 reminderReview。系列写入及恢复一致性须另验。

## 提交与提醒

- 完整聚合只供受信应用层 apply。timePatch 仅允许原生事项 title、done，不收整份记录，旧路径不得改写原生时间。Undo/Redo 必须给出目标操作及独立操作 ID。过时游标拒绝。结果不明用 timeReceipt 查本世代回执，禁止自动重投。提交后只读取变化事项，重算其提醒，广播前后日期并集，按整段重新计算冲突邻居。超过 100 项退回失效通知。范围提示基于会话区，其他显示区应保守刷新。
- [提醒](../../desktop_calendar/reminders/time_plans.py) 沿用旧 _plan_for_event 和已投递键。新规则 mode=zoned，anchor 可选 absolute + at、deadline、start 或 block + blockId。minutes 为实际分钟，days 按当地墙钟，日期需明确时钟与时区。缺口、歧义未消解、无法确认的旧稍后提醒等进入复核。旧设置及规则不批量改写。
- 提醒 tick 由宿主提供带偏移时钟，内部 UTC 比较，空闲不查库。仅在隔离测试注入 submit 替身。先持久化 unknown，明确接收后改 accepted，确认丢失不重发。复用 native_reminder_state，保留原有其他投递记录。旧版 QQ 与 Windows 实际发送通道未切换。未接入正式自动调度、系统通知点击或真实外部服务。

## 验证

项目构建环境执行 tools/run_tests.py，选中 test_time_runtime、test_time_service、test_time_contract、test_time_interop、test_time_activation、test_time_backup、test_time_repository、test_calendar_runtime、test_bridge_runtime、test_reminder_engine、test_reminder_delivery。211 项通过，其中新增 15 项。合成样例落盘后另复核原 mixed_range 用例，未重复计数。

首轮扩展回归中模拟 v99.0.0 更新包缺少 TE-2E 要求的 storage-transition.json。保留缺声明拒绝，再补齐合成声明验证成功，不修改发布保护。未执行完整 L3、正式切库、原生通知、生产网络或发布。
