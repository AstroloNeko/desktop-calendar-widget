# M1.3-B 完整升级快照 v1

2026-12-12。基线 1349034。实现见 [upgrade_snapshot.py](../../desktop_calendar/storage/upgrade_snapshot.py)。本机制只生成和验读本地历史证据，不提供降级入口。

## 三种保护

| 产物 | 责任 | 边界 |
| --- | --- | --- |
| Format 1 / 2 普通备份 | 日历数据交换及现有恢复 | 不用于整档案回滚 |
| `original-<epoch>.json`、`before-restore-<epoch>.sqlite3` 等 | 迁移或替换前的原件保护 | 按原生命周期处理，不能代替独立服务状态 |
| `upgrade-snapshots/v1-<UTC>-<manifest SHA-256>/` | 保存一次操作前的档案、程序身份和一致性证据 | 包含敏感本地数据，只限受控环境 |

## 路径边界

`profile/` 对应目标 APPDATA 下 DesktopCalendar。逐项允许以下持久化内容。

- calendar_data.json 原始字节（如存在），当前及留存的 `calendar-<epoch>.sqlite3`。主库包括偏好、日期状态、提醒投递状态及 operation_receipts。SQLite 活跃时，JSON 只作历史材料。
- storage-state.json、.storage-managed、.sqlite-upgrade-declined、`original-<epoch>.json`、`before-restore-<epoch>.sqlite3`。当前迁移所引用的 `stage-<epoch>/migration-report.json` 和保护原件按状态中的摘要核查。恢复或导入后核查旧库及保护库存在。数据库备份保留逻辑内容，文件字节布局可能变化。
- ai-assistant/ 下 configuration.dpapi、sessions.sqlite3、`epoch-<epoch>/sessions.sqlite3`、wechat-jobs.sqlite3。保留聊天、Pending、远程任务、消息去重及回执。兼顾生命周期创建的 runtime-json、`runtime-<epoch>` 同类目录。AI 与远程配置均沿用原凭据容器。
- 正式目录同级 DesktopCalendar-Web/compact-window.json 单独映射为 shell/compact-window.json。其余窗口偏好来自日历数据。

排除 Chromium 会话与缓存、日志、临时写入、锁、SQLite sidecar、安装树、更新下载、普通备份目录、旧快照、迁移候选与中间报告、灾难恢复取证目录，以及注册表、通知注册、启动快捷方式等系统状态。不扫描任意外部导入文件所在目录。外部 JSON 导入保护的是导入前的目标档案，原输入文件不改写。

## 接线与一致性

1. 目标 updater.py 等待父进程退出，验证实例互斥、安装目录和包，进入现有安装保留区及档案租约。StorageLifecycle.update_source 重新判定权威，SQLite 另验原能力声明。已有权威数据时先生成完整快照，再做原有 before-update 备份。覆盖前重验快照、来源程序、权威和安装目录。新空档案无数据快照。Repair 沿用目标 Updater。
2. desktop_storage_startup.py 在生产者启动前执行确认。设置中心 backend.py 在用户确认后关闭聊天，停止 Runtime、等待生产者、核对最终游标。迁移及导入重新获取租约，核对已审阅原件的文件身份和摘要。JSON 迁移在写见证及 PREPARING 之前生成快照，空 SQLite 导入在候选生成前保护目标。每次新操作都重新生成，不按日期、版本或相同摘要跳过。
3. 新迁移和导入在原状态增加可选的 upgrade_snapshot 证据名，不改变状态转换。STAGED / ACTIVATING 续作校验本次证据及对应 JSON 摘要或导入前 epoch。旧版本已经开始的无引用操作仍按原恢复协议续作，不认定其拥有完整快照。
4. 生成时要求存活且属于目标档案的独占租约。按稳定路径顺序对所有入选库同时持有 BEGIN IMMEDIATE 写保留，另开只读连接逐库调用 SQLite Backup API，包含已提交 WAL。所有锁覆盖采集与验证。它们并非跨库事务，逻辑一致性依赖先排空生产者与协作进程遵守租约。独立文件复查文件身份、内容摘要及清单，外部程序恶意并发改写不在信任模型内。
5. 采用同卷 `.partial-<随机值>`，文件写入后刷新，校验完成后目录重命名发布。普通失败清理本次临时目录，崩溃残留不具合法名称，不可当作有效快照。Windows 无可移植的目录 fsync 保证，断电恢复须重验。验证失败即中止，不自动重放操作。

## Manifest 与保留

manifest.json 记录 format=1、UTC created、purpose、profile（目录规范路径、卷与文件标识的摘要）、source、target、storage、files 和 verified。storage 含引擎、Schema、epoch；SQLite 另含 calendar_id、revision。每项文件有长度与 SHA-256。外层名称绑定清单 SHA-256，验证时枚举实际路径、拒绝越界和重解析点，核对精确集合、长度、摘要、SQLite integrity_check、外键及权威数据。verified 字段不能单独作为放行依据。摘要只能发现损坏，不具备数字签名的防伪能力。

升级目标绑定解压前后核对的 ZIP 摘要和包内版本。来源为安装的应用版本标记及主 EXE 摘要，缺主程序时使用本地 Updater 身份，无法读取有效历史版本号时标为 null。直接迁移两端使用当前程序，源码测试仅记录模块摘要。安装文件摘要不等于历史发行 ZIP 摘要，缺少经独立验证的匹配历史发行包时禁止自动降级。

预留入选文件与 WAL 总字节的两倍加 16 MiB。此估算不保证后续安装空间，实际 I/O 失败同样阻断。无自动轮转或静默删除。历史包、已验证快照、系统现有保护材料分开保管。空间不足时先核对唯一可恢复副本、对应程序和待续作引用，再由用户决定归档，不以普通备份替代。

不解密或导出 API Key、Token、会话密文。快照继承本地档案目录的权限，日历、文件名与元数据仍敏感，整个目录没有额外加密。DPAPI 按原 Windows 用户、原设备及可用密钥材料验收，不承诺跨账号或跨机可用。摘要正确也不能证明凭据能够解密或服务端绑定仍然有效。

## M1.3-C 前置条件

- 必须单独验证历史发行包来源、版本、能力、档案归属及密钥可用性。迁移目录或更换设备不能直接复用原目录身份。
- 还需设计恢复前新保护点、停机与排他、所有库和 sidecar 的成组切换、中断与失败恢复。不得把快照直接覆盖到活动档案。
- 恢复后作废旧会话、游标与 Pending，防止历史客户端重新执行旧确认。保存已提交回执，协调远程去重、提醒重放与已有绑定，不能把快照时点后的操作视作从未发生。
- 在切换存储政策前关闭 M1.2 待办 L4，另做已发行 v0.15.0 → 新目标的真实隔离升级、Repair 与异常档案演练。保留现有严格的 storage-capabilities.json。未经授权不执行真实替换或降级。
