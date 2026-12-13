# Desktop Calendar 开发分支模块索引

适用于 M1.4。已发布的 v0.15.0 仍有双引擎路径。旧审计、阶段设计和性能报告按各自标注的提交读取。当前存储变更必须满足 [M1 的十二条不变量](m1-foundation.md#m1-数据安全硬性验收条件)。

## 从操作找到代码

| 入口 | 实现与职责 | 验证位置 |
| --- | --- | --- |
| Windows 主客户端 | [product-main.js](../../experiments/windows-shell/product-main.js) 引导 [main.js](../../experiments/windows-shell/main.js)。Main 管理单实例、窗口、快捷键和托盘。独立进程 [window_probe.py](../../experiments/windows-shell/window_probe.py) 对接 Windows。 | test-product-main.js、test-bridge-modes.js。实际桌面另验 |
| 日历与设置 | [React 工程](../../experiments/windows-shell/calendar/) 保留视图和有界缓存。[bridge-panel.js](../../experiments/windows-shell/bridge-panel.js) 与 preload 限制调用来源和具名操作。[backend.py](../../experiments/windows-shell/backend.py) 分发请求。 | 前端 *.test.mjs、test-settings.js、test_bridge_editor.py |
| 正式业务进程 | [product_backend.py](../../experiments/windows-shell/product_backend.py) 在创建服务前完成启动确认。[BridgeRuntime](../../desktop_calendar/bridge_runtime.py) 使用 [HeadlessRuntime](../../calendar_runtime.py) 的串行执行器和同一份 Store。 | test_desktop_storage_startup.py、test_bridge_runtime.py |
| 业务写入与 Undo | [calendar_core.py](../../calendar_core.py) 定义模型和日期规则。[事项服务](../../calendar_event_service.py)、[习惯与分类服务](../../calendar_mutation_service.py) 和 [命令历史](../../event_commands.py) 通过 Repository 提交变更集。 | test_calendar_repository_contract.py、test_event_commands.py |
| Agent 和远程入口 | [助手](../../desktop_calendar/assistant/) 维护 Journal、Pending 和操作计划。[operation_engine.py](../../desktop_calendar/assistant/operation_engine.py) 核对回执与结果。[remote_service.py](../../desktop_calendar/remote_service.py) 复用当前 Runtime。 | test_calendar_task_plan.py、test_calendar_batch_delete.py、test_bridge_chat.py |
| 提醒 | [reminder_engine.py](../../desktop_calendar/reminders/reminder_engine.py) 管理规则与投递证据。单键写入成功才递增提醒视图版本。需要共同变更的配置和台账一次提交。 | test_reminder_engine.py、test_reminder_delivery.py |
| 更新与修复 | [build_release.ps1](../../build_release.ps1) 生成 Production 主包与独立 Repair。[updater.py](../../updater.py) 与 [repair_launcher.py](../../repair_launcher.py) 共用 [安装目标及升级保护](../../desktop_calendar/updates/)。 | test_update_compatibility.py、test_backup_recovery_integration.py。真实安装另验 |

## 三个容易混淆的边界

1. **选择档案。** [桌面启动](../../desktop_storage_startup.py) 在持有租约时调用 [StorageLifecycle](../../desktop_calendar/storage/calendar_storage_lifecycle.py) 的 _select。它可以完成已暂存的激活，只返回活动状态和 SQLite 路径。Updater 预检使用只读 update_source，实际安装取租约后重新判定。看到旧 JSON 不能推断 SQLite 权威消失。只读救援模型不能充当导入数据源，正式导入须严格验证原始字节。
2. **证明提交。** [SQLite Repository](../../desktop_calendar/storage/sqlite_calendar_repository.py) 在一个事务里写业务变更和回执，确认后才发布内存变更。revision 用于提交冲突检测。Bridge 游标还包含会话、通知序号和档案 epoch。收到回执只能证明提交，核验删除还要检查冻结的目标 ID 集合及其当前存在性。结果未知时禁止自动重放。旧 Journal 的协议兼容判断仍保留。
3. **替换与降级。** Runtime 停止写入生产者，串行线程核对最终游标，在释放租约前执行已确认的替换。普通 Format 1/2 日历备份、迁移原件和[完整快照](m13-upgrade-snapshots.md)用途不同。[离线降级](m13-downgrade.md)要求可信历史包、同一档案、独立保护点及兼容回执。成组发布时保持 RECOVERY_REQUIRED，最终验证后才能切回 ACTIVE。旧 JSON 仅供救援。

执行命令见[测试指南](../testing.md)。开发进度、历史证据和未关闭事项见[项目状态](../../PROJECT_STATE.md)。
