# TE-2C · Schema 2 事项聚合与事务

[TE-2B](te2b-converter.md) 已验收，检查点 16c39aa。此阶段只验证现有 Schema 2 上的读写，文件结构不变。无正式启动、迁移、恢复或外部写入入口。

## 边界

- [TimeRepository](../../desktop_calendar/storage/time_repository.py) 只打开由测试准备的独立工作副本 repository-v2.sqlite3。要求独占租约、非日常路径、无活动权威、单一文件身份、冻结布局、通过完整性与外键检查、来源证明及不同于来源的新 epoch。不会初始化档案、创建写库或改 ACTIVE 指针。测试以 SQLite Backup API 从已核验候选生成副本，原候选不参与日常写入。
- 这是独立的事项聚合接口。旧 CalendarRepository 的文档写入和旧 EventCommandHistory 不能接收多个块，不把 v2 注册成旧 Store 的工厂。既有 SQLite 读取辅助方法加了可选的跳过事件分支，默认仍读取 v1 全部记录。新快照复用习惯、分类与日期状态，不读出备忘录正文。辅助集合的业务编辑与 Runtime 接线未切换。
- [Aggregate](../../desktop_calendar/storage/time_records.py) 由完整 fields、timing、rule 组成。timing 为 None 时保留全部旧 Event 字段，按旧习惯读取。原生值去掉五个旧时间字段，保留锚点、截止意图、预计耗时及带身份的有序时间块。读取按 ordinal 校验墙钟、UTC、忙闲、时区版本与类型，输出块的 availability。日期策略在同一事务读取，联动日期不持久化。系列及例外编解码待 TE-3 定义，在定义前遇非空系列或例外整库拒绝访问。
- 整体读取用 read_calendar_snapshot()，同一事务提供 TimeRevision 与事件、习惯、分类及日期状态。list_events() 和 get_event() 返回脱离数据库的副本。编辑必须保存预览使用的令牌，不能在提交前临时重取修订号授权旧目标。令牌包括 calendar_id、generation、epoch 和本次打开标识。

## 提交与恢复语义

1. 上层提供可信调用方、世代、唯一操作 ID 和已批准的全量目标。apply_changes 接收按 ID 索引的变更，未列 ID 保持不动，显式 None 表示移除。由应用服务分配新 ID 和决定授权，仓库本身不承担用户认证。旧转新必须在 convert_ids 逐项列明，普通写入不能倒转为旧记录。撤销该转换可以复原同一数据库中的旧表示，不反写历史文件。
2. 串行 BEGIN IMMEDIATE 内先查回执。请求摘要绑定调用范围、世代、日历、动作、基准修订、目标与完整意图。相同 ID 和意图只返回 replayed 历史证明，不把旧数据重新发布。同 ID 不同意图、旧 v1 占用的 ID、跨调用方复用均拒绝。receipt 仅返回本范围凭据，不含事项或备忘录正文。无变化也封存操作 ID，不增加修订或历史。
3. 新请求校验修订，读取受影响前像，验证整组输入。父行、变化块、单事项提醒覆盖设置、日历修订和回执同事务，写后回读对照。先释放发生变化的块序位再插入，未改变的兄弟块保持原行。已有投递记录不清空、不重发。只处理持久化，未调度提醒、投影或广播。提交成功后才更新历史。
4. Undo / Redo 传入独立操作 ID、预览令牌及原命令 ID。只允许栈顶，并复核当前修订与整组前后像。恢复原顺序、截止、兄弟块、完成状态和提醒规则。最多 100 组，关闭清空。其他连接推进修订后拒绝沿用旧历史。失败不移动栈，重放不再撤销，分支编辑清除 Redo。
5. 提交响应异常时若事务尚未提交则关闭回滚，若已结束则用独立连接验证回执。证据不足时抛出 MutationUncertainError，并隔离该实例写入，禁止自动重试。跨进程未知结果复核、旧授权/Pending 撤销与重新配对仍由后续独立生命周期门禁负责。不能把一次重新打开当作执行授权。

## 验证

[专项样例](../../tests/test_time_repository.py)使用合成档案，未操作用户数据。

```powershell
build/v011-rc-env/Scripts/python.exe -B -X utf8 tools/run_tests.py -p test_time_repository.py -p test_time_conversion.py -p test_time_contract.py -p test_time_interop.py -p test_calendar_repository_contract.py -p test_sqlite_calendar_repository.py -p test_event_commands.py -p test_reminder_engine.py -p test_quick_memos.py
```

169 / 169 通过（含 16 项新测试）。覆盖 v0.17 金样、显式转换与撤销、跨午夜双块、工作日联动、多事项增删、重排和兄弟块 SQL 跟踪、重启回读、规则与隐私、回执范围、拒绝重放和过时历史。故障注入覆盖中途异常、提交前空间错误、锁竞争、提交响应丢失、证明不可取、UTC 不符和租约失效。该轮复跑 TE-2B 转换中断用例，未实测系统断电、正式档案切换、旧版降级或完整 L3。

下一步 TE-2D 需在连续恢复门禁下接管生命周期。正式路径、可信 epoch 和会话、启动互斥、旧权限失效、辅助业务与 Runtime 兼容需独立核验，不能只放宽当前隔离路径检查。历史安装、备份恢复、Repair、降级保护仍待 TE-2E。
