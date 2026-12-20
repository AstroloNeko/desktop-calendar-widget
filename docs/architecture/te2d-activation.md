# TE-2D · SQLite 权威交接与恢复

前置检查点为 TE-2C `7d1737b` 和[跨世代拒绝证据](te2d-replay.md) `4106f17`。本阶段实施存储层入口。仅对 Windows 隔离合成档案启用，正式 DATA_DIR、existing_only 和默认启动拒绝走新入口。v0.17 的 Store、备份与更新选择器仍拒绝 Schema 2。禁止单独放开开关。

## 交接协议

- [open_time_storage](../../desktop_storage_startup.py) 在业务生产者启动前持同一个档案租约，检查来源、请求明确确认、调用 TE-2B 完整保护与转换、接管或恢复，直至关闭 [TimeRepository](../../desktop_calendar/storage/time_repository.py)。StorageLifecycle.migrate_time / resume_time_migration 供独立协调与故障复验。只处理 ACTIVE v1，不接受空档案、JSON 或其他恢复任务。
- [协调器](../../desktop_calendar/storage/time_activation.py) 在原 ACTIVE 下核对来源与候选，再持久写 RECOVERY_REQUIRED / time_upgrade。门禁前失败仍选 v1，不扫描采用遗留候选。门禁记录来源路径和文件身份、权威及见证摘要、逻辑摘要、完整快照名、候选路径及身份、目标摘要、新旧 epoch、旧聊天世代和外部授权保护摘要。seal 用于检测损坏，不是可信来源认证。
- 门禁内按历史 Journal 逐库撤销 Pending，核对旧记录与撤销后的逻辑等价性。远程任务保留原载荷。跨代操作 ID 摘要先落盘，再将旧授权替换为空授权并保留 Agent 开关。旧配对文件不能授权。随机独占临时文件避免覆盖中断残留。禁止把未知结果当成成功或自动重投。
- Windows 同卷无覆盖 rename。只允许指定候选和指定目标恰有一个存在，复核文件身份、快照、旧库、辅助档案、Schema 2 逻辑等价及聚合可读性，最后原子置 ACTIVE。保留原库，保持日历 ID、顺序及修订，分配新 epoch 和会话。新会话不继承 Undo、旧授权或旧游标。每次事务核对租约、权威、见证与活动文件身份。
- 门禁内中断仅向前重验，证据不足停留在恢复状态。ACTIVE 已发布但响应丢失时只重开，不重新转换。不恢复已撤销的授权，不自动回滚或反写 JSON。

## 合成验收

使用 build/v011-rc-env 的 Python，tools/run_tests.py 对 test_time_activation、test_time_repository、test_time_conversion、test_storage_lifecycle、test_desktop_storage_startup、test_upgrade_snapshot、test_backup_recovery_integration、test_open_tools、test_dcal 九个模块执行 161 项通过。最后收紧连续租约并补非空金样后，复跑 test_time_activation 和 test_desktop_storage_startup 共 53 项通过（含 14 项切换测试，重叠不累加）。

[故障注入](../../tests/test_time_activation.py)覆盖取消、过时预览、竞争、目标被替换、两份目标、门禁和快照损坏、源库变化、聊天库丢失、远程终态变化、发布写失败。子进程依次在门禁、Journal 撤销、工具撤权、文件落位和 ACTIVE 写后强退。验证实际 Windows 文件操作和合成 DPAPI，未模拟物理断电。非空档案回读十个历史样例及辅助表，另验新库写入、Undo / Redo 和重启回执。

## 下一道门禁

[M1 不变量](m1-foundation.md#m1-数据安全硬性验收条件) 1–7 由单一权威、显式同意、完整保护与租约约束，8–10 由新世代、权限撤销和终态保留约束，11–12 继续禁止未经验证降级和反向写入。TE-2E 须验证 v0.17 实包、安装互斥、升级与 Repair、备份格式、历史保护链、拒绝证据保全和安全回退。正式入口还需 v2 辅助业务、Runtime、提醒和外部工具联调。未执行 L3、实际安装、旧程序降级或日常档案迁移。
