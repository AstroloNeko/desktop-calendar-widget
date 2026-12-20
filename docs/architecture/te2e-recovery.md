# TE-2E · 离线安装与恢复验收

基线 TE-2D `0dda30c`。外部操作降级限制 `8f1ec6a`，旧灾难恢复门禁 `326cfa4`。仅 Windows 隔离档案。正式入口继续使用 Schema 1。

## 边界

- [旧灾难恢复](../../desktop_calendar/storage/calendar_disaster_recovery.py) 仅接受可证明的 v1。有效旧权威允许库损坏或丢失，有效见证和唯一可辨认的旧库允许元数据损坏。出现时间迁移目录、未完成门禁、世代不明、Schema 2 时均拒绝。合成脚本原先在门禁、落位和 ACTIVE 三处切回 v1，复验三处均拒绝。已发行历史程序本身未修改。
- [普通备份](../../desktop_calendar/storage/calendar_sqlite_backup.py) 对 v2 使用 Format 3，旧读者拒绝。使用 Backup API，验证元数据、DDL、时间块、关联表及备忘录。历史 Format 1/2 在离线候选中转换，绝不直接激活 v1。重建要求明确授权、提醒复核及核对备份摘要。[恢复协调](../../desktop_calendar/storage/time_backup.py) 先生成独立完整保护，保留旧库，复用连续恢复门禁与新 epoch。旧回执保留为防重复证据，不充当新世代成功结果。投递键取并集，原生提醒状态不同、回执冲突等情况拒绝并要求复核。未开放系列数据或线上恢复。
- [安装能力](../../desktop_calendar/updates/update_storage_guard.py) 保留历史 storage-capabilities.json 的严格 [1]。目标 0.18 起还要求独立 storage-transition.json，Schema 2 拒绝旧包。预检和持租约后的实际安装均查原包，后者另查解压目录。清理仅识别已核验的历史资源名与摘要。转换清单只用于演练，新版正式构建尚未签发该能力，禁止仅改版本直接发行。
- [降级](../../desktop_calendar/storage/offline_downgrade.py) 保留原 v0.15 安全组合。Schema 2 只接受经验证的 v0.17.0 目标、同档案的历史 Schema 1 快照和独立干净安装。核验 ZIP、完整安装树、来源组件、DPAPI 证明及当前保护快照。检查外部工具记录存在性，不打包授权秘密。历史证明缺失、当前或快照有外部工具痕迹、未能证明安全的历史执行结果只允许救援。保守判断可能同时拒绝仅用过只读授权的档案。旧版自行撤权后已丢失的关联无法反推。禁止自动重试或回写旧库。

## 实测

[离线演练脚本](../../tools/te2/rehearse_release.py) 参数为本地 v0.17.0 ZIP，固定 SHA-256 `2ce7bc1a8755647e5aef945f8a9138b1dd43dec21f1073aa8d8c7dcb7ae4b9fa`。使用项目 Python 环境及 build/te2-e/dist 下由 PyInstaller 生成的两项辅助程序。加载实包嵌入字节码，分进程执行。真实 v0.17 创建合成档案及暂存目标更新器 → 实际复制到临时安装目录并生成 Format 2 与带来源证明的保护快照 → 新入口转换 → Repair 拒绝旧包并暂存同版包 → 重装及 Format 3 → 外部操作证据不明拒绝 → 无外部操作合成场景保护后降级 → 原版 Runtime 模块重新读取事项，提醒保持关闭。八步通过。

目标使用合成版本标记和不可运行的占位主程序。测试隔离互斥名，替代进程等待和日常实例检查，拦截重启。未启动真实 Electron、Repair GUI、打包 EXE 引导器或访问网络。首次 Repair 脚本误导入仅 Updater 使用的模块，已修正隔离脚本。新增 ZIP 校验后旧测试文本占位包无效，已改真实 ZIP 并保持原断言。Format 3 回读对比保存后的规范化数据，保留两段时间块和分钟截止。

最终 11 个模块 122 项通过，含 test_time_backup、test_time_activation、test_time_repository、test_backup_recovery_integration、test_update_compatibility、test_update_manager、test_repair_launcher、test_downgrade_safety、test_offline_downgrade、test_release_evidence、test_upgrade_snapshot。前置修复定向轮次不累计。未执行 L3、物理断电、真实安装替换、整包 RC 或发布。正式启用前仍需 Runtime、辅助业务、正式构建声明、完整程序升级与回退联验。
