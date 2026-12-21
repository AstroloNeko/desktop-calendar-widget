# TE-7 · 简报接线前的提醒账本兼容性阻断

基线 `eecff63`。首轮已验收，后续接线暂停。仅复现了两套账本使用者的交接风险，未证明已发布客户端存在该问题。

## 修复复核

已获授权并完成定向修复。ReminderEngine 的可写副本深复制同一个只读视图，保存账本与配置前核对转换关联。与 TimeRepository 共用关联结构校验，拒绝损坏记录。历史无关联字段的账本保持兼容。

新增 test_time_brief_ledger，隔离合成档案覆盖晨晚空报和模拟提交、配置写回、重启、已处理、损坏与旧副本。accepted、unknown 各自的同刻新增提交均为 0。连同原有提醒、配置、时间编辑、事务和历史测试共 135 项通过。未触发真实通知。

## 隔离复现

1. 用 test_time_runtime.RuntimeTests 的临时档案生成 old，分别模拟已接受和提交结果未知，再按原时刻转换为 Schema 2。重新打开后原投递键仍有效，同刻触发数为 0。
2. 复制这份合成账本到另一个空白临时 SQLite Store，启用晨报，关闭空报发送。使用 Mock 通知后端，执行原 DeliveryQueue.tick，测试钟为 2027-01-02 08:00。队列写入一个简报批次。
3. 将队列写回的账本作为同一 Schema 2 事项的计划输入。在内存中替换测试快照与待发队列，用模拟记账和提交回调计数。未将该账本写入 Schema 2 档案，未发送真实通知。

| 原状态 | 原投递记录 | legacyTriggers | 触发时刻 | 投递键 | 模拟再次提交 |
|---|---|---|---|---|---|
| accepted | 保留 | 丢失 | 不变 | 改变 | 1 |
| unknown | 保留 | 丢失 | 不变 | 改变 | 1 |

## 原因与最小修复建议（待授权）

- [ReminderEngine](../../desktop_calendar/reminders/reminder_engine.py) 的 _state_view 和 _state 按字段清单重建状态，遗漏 legacyTriggers。[DeliveryQueue](../../desktop_calendar/reminders/notification_dispatch.py) 写入简报批次时将整个状态保存。[时间提醒](../../desktop_calendar/reminders/time_plans.py) 随后无法找到原投递键。
- 读视图与可写副本共用字段定义，复用现有结构校验，保留转换关联。损坏时停止自动处理，不能默认为空表。接入时通过唯一 owner 串行更新并校验当前账本，禁止旧快照覆盖新投递。
- 覆盖晨晚报空报、正常模拟提交、设置保存、结果未知、已处理、重启与撤销重做。验证同刻新增提交为 0，真正改期后仍可触发一次。不得删除历史回执或通过禁止所有简报规避。
