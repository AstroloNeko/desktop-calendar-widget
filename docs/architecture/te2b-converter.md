# TE-2B · Schema 2 与独立候选库转换器

基线 [TE-2A](te2a-schema.md) / 5620d8b。冻结文件结构，**不启用 v2 运行**。本阶段只有 Python 内部接口，不接受用户提供的输出路径，没有 CLI、IPC、开机调用或档案切换。正式版本和活动读写器继续使用 v0.17.0 / Schema 1。

## 文件契约

[sqlite_schema_v2.py](../../desktop_calendar/storage/sqlite_schema_v2.py) 的 statements() 定义全部 DDL。保留 application_id，user_version=2。schema_migrations 保留 1 的应用时间并另记 2。沿用 v1 的非事件关系与原事件字段顺序。测试固定 sqlite_master 中 type、name、tbl_name、sql 排序结果的指纹，防止共享 DDL 漂移。额外对象及不认识的布局拒绝转换，不自动清理或猜测兼容性。

| 关系 | 规则 |
|---|---|
| events | 事件身份、分类、顺序、revision 不变。time_version=1 仅保留旧时间字段，绝不猜时区或把旧跨度变成忙碌块。2 仅用 timing_json 与 tz_rules，旧时间列必须空，DDL 由时间头表达。标题和完成操作不改变时间版本 |
| time_blocks | 父项必须为 2。块 ID、顺序在同父项唯一。起止墙钟含区域及必要 fold，同时保存 UTC 秒与六态忙闲。时间窗索引按 calendar_id、start_utc、end_utc。不能把 UTC 与墙钟分开编辑 |
| time_series / time_exceptions | 系列归属唯一，原始实例键与 occurrence_id 各自唯一，移动后原键不变。取消与变更补丁互斥，移动后日期范围可检索。规则版本和 JSON 容器已固定，TE-3 再定义语义。转换不产生系列或例外，旧习惯继续独立 |
| conversion_proof | 每份转换库一条，包含版本、映射、时区规则版本、来源日历及修订、旧 epoch、逻辑摘要和快照封印。独立于业务回执。库文件摘要另由 Candidate 持有，不写回库本身 |

原生时间头上限 16 KiB，单端墙钟 1 KiB。严格解码需按 ordinal 传入全部块，read_timing 拒绝重复键、缺失安排、顺序断裂、时区规则不符及 UTC 不一致。仅 SQL 约束不足以证明业务有效。日期锚点与固定截止有表达式索引，linked_end 必须按有效日复算。尚未接入生产 Repository、查询计划或原生写入事务。

## 受控调用顺序

[time_conversion.py](../../desktop_calendar/storage/time_conversion.py)

1. 上层负责停止生产者、安装互斥及可信人工确认。在真实 DirectoryLease 下 preview 返回 Source 供绑定。跨确认阶段必须保留原对象，不允许执行时重取一个值冒充原确认。该值不是授权令牌。
2. convert(manager, lease, approved_source=...) 重查租约、ACTIVE、见证、档案路径、文件身份、epoch、修订、业务校验和整个 v1 的逻辑摘要。摘要按固定表序和 rowid 顺序覆盖每个原始列值，包括备忘录有限回执和通知记录。rowid 本身不是业务身份。
3. 新建并独立核验 migration 完整快照，复用 SQLite Backup API 读取已提交 WAL。在快照保护之外预留三倍数据库大小加 16 MiB。已知覆盖范围沿用 M1，不能假定 integration.dpapi 或外部授权可由快照恢复。
4. 只从快照读取，逐表流式写入新建 time-stage-随机值/candidate.sqlite3。BEGIN IMMEDIATE 内建立完整 v2、按旧列复制、记录证明、检查完整性和外键。关闭并只读重开，对照布局、证明、旧表逻辑摘要及新增空表。校验源仍一致并绑定候选文件身份和 SHA-256。
5. 仅完整返回的 Candidate 可供后续复核。verify_candidate 只适用于原 v1 仍为 ACTIVE 时。旧读取者不认识 v2。任何异常都不得启用候选、覆盖源文件、重放操作或删除保护快照。中断残留不按文件名推断有效，不自动接管。重复调用产生独立快照与目录，上层不得无界重试。摘要证明一致性，不能单独认证历史发行来源。

## 验证与后续边界

在仓库根目录运行项目构建解释器，使用 [合成测试](../../tests/test_time_conversion.py)。

```powershell
build/v011-rc-env/Scripts/python.exe -B -X utf8 tools/run_tests.py -p test_time_conversion.py -p test_time_contract.py -p test_time_interop.py -p test_upgrade_snapshot.py -p test_storage_lifecycle.py -p test_sqlite_calendar_repository.py
```

101/101 通过。首次试跑证明表 SQL 占位符少一个，事务失败，已修正并复验。重复 ZIP 成员警告来自损坏备份拒绝样例。覆盖冻结金样及附加 DDL、WAL、源未变、备忘录同 revision 改动、租约竞争、权威异常、额外索引、快照破坏、候选篡改和同字节换文件、空间和访问故障、五个阶段异常及两次子进程强退。强退点为提交前与已提交但尚未复开。重启仍选原 v1，残留未获采用。未模拟物理断电或实际磁盘写满。

对应 [M1 不变量](m1-foundation.md#m1-数据安全硬性验收条件)：1–4 仅接收已激活 v1，无初始化、JSON 或回退。5–7 持租约复核来源并验证独立保护，源不被覆盖。8–10 不改变活动 epoch、不接管或重放任何历史操作。11–12 不降级、不反写。阶段性隔离不替代实际切换验收。

下一步先评审独立 v2 Repository 的读取、严格校验、聚合写入及回执与 Undo 事务。启用前还需验证连续 RECOVERY_REQUIRED 门禁、新 epoch、所有旧授权与 Pending 失效、幂等证据、历史备份与安全回退、安装互斥、Updater / Repair 和签发身份。当前转换器不允许直接放入已进入 RECOVERY_REQUIRED 的档案中执行，后续协调器须在 ACTIVE 期间生成并复核候选，持锁持久记录来源与候选证据后才进入连续门禁。未实施切换或发布。
