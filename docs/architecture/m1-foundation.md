# M1 依赖冻结、测试映射与交接

M1.1 为历史基线，主客户端退役见 [M1.2](#m12)，Repository 边界见 [M1.3-A](#m13-a)，完整升级快照见 [M1.3-B](#m13-b)。

## M1.1-A · 2026-12-12

基准为 v0.15.0 的附注标签，解引用到 4447fbcf2c37c1aece06f90a25b9c240ac56bfbc。产品冻结于 150dec0，发行包摘要与 1,586 项离线结果见 [Phase 5](../electron-phase-5.md)。保留标签、已发布资产、原始验收记录、PERF-001/002 与封存主题。用 git show v0.15.0:路径 读取旧实现，无需切换工作树。

### 正式入口和保留边界

以下路径相对仓库根。Shell 指 experiments/windows-shell/，包内目录指 desktop_calendar/ 下的同名目录。

| 消费者 | 入口、共享依赖与处置 | 必须保留的验证 |
| --- | --- | --- |
| Electron | build_release.ps1 -ElectronRC → Shell/product-main.js、main.js、桥接脚本和 calendar/。无该参数的 app.py 构建仍在，待 M1.2 审批 | test-bridge-modes.js、test-settings.js、前端模型测试、正式包入口检查 |
| CalendarRuntime | Shell/product_backend.py → backend.py → bridge_runtime.py → calendar_runtime.py、desktop_storage_startup.py、Store、History、Services、Agent、提醒、远程与存储。保留 desktop_backup.py、data_backup.py、data_compat.py | test_bridge_runtime.py、test_calendar_runtime.py、test_bridge_chat.py、test_desktop_storage_startup.py、test_backup_recovery_integration.py |
| 日历与设置 | calendar_flow_layout.py、timeline_model.py、schedule_drag.py、event_search.py、desktop_preferences.py、keyboard_shortcuts.py、global_hotkey.py 仍服务 Bridge | test_bridge_projection.py、test_bridge_workspace.py、test_bridge_editor.py、test_global_hotkey.py |
| Windows | Shell/window_probe.py → update_state 和 win_integration.product_autostart → dpi_utils.py。后者有 Tk Canvas 类型定义，禁止全局排除 tkinter。product_backend.py → notification_backend.py → native_notifications.py 与通知 DLL | test_dpi_utils.py、test_window_behavior.py、test_native_notifications.py、test_notification_backend.py。登录自启、焦点、托盘、通知点击需独立 L4 |
| Updater | updater.py、updates/install_target.py、update_storage_guard.py、update_payload.py、StorageLifecycle.update_source、两种保护备份和 storage-capabilities.json 均保留 | test_update_manager.py、test_update_compatibility.py、真实历史包升级验收 |
| Repair | repair_launcher.py 保留 Tk、dpi_utils.py、ui/ui_theme.py、updates/release_notes_ui.py 与目标 Updater 交接。提取 dialog_geometry 后无需借道 update_dialog.py。保留 themed_controls.py 直至其余消费者退役 | test_repair_launcher.py、test_release_history.py、test_update_dialog.py。独立 EXE 与实窗另验 |

### 待退役清单与测试分流

以下仅为候选，不批准删除。表中测试文件相对 tests/，覆盖全部 17 个直接导入 app 的模块。先逐条转移混合用例中的业务断言，再考虑封存纯 Tk 断言。对应测试是复核入口，不代表已证明逐项等价。

| 待退役模块 | 直接依赖 app 的测试 | 接替验证与边界 |
| --- | --- | --- |
| app.py、app_lifecycle.py、storage_startup_ui.py、tray_icon.py、tray_badge.py、view_mode.py、global_hotkey_ui.py | test_frameless_global.py、test_window_behavior.py、test_tray_lifecycle.py | 保留系统策略与几何断言，Shell/test-settings.js 角标、热键及 L4 实窗 |
| global_view/、search_palette_ui.py、event_selection.py | test_global_search_ui.py、test_schedule_drag_ui.py、test_perf001_regressions.py | 工作台搜索、拖拽和 Flow 由 Bridge 与模型验证，保留历史性能基线 |
| bulk_ui.py、habit_ui.py | test_bulk_events.py、test_calendar_mutation_service.py、test_event_command_ui.py、test_event_input.py、test_day_detail_habit_label.py | 服务事务、输入、Undo、Habit 标签分别保留在业务和投影测试 |
| reminders/reminder_center.py、reminder_ui.py、reminder_widgets.py | test_reminder_routing.py | 保留投递路由和通知点击定位，不删除引擎、台账或远程通道 |
| ui/interaction_visuals.py、ui/ui_draw.py | test_interaction_polish.py、test_ui_theme.py | 保留主题兼容与 Repair 依赖，旧绘制断言单独归档 |
| backup_ui.py、updates/update_dialog.py 中旧主程序弹窗 | test_release_history.py、test_update_dialog.py、test_update_compatibility.py | 保留日志解析、几何、历史读者及安装安全测试，另核对 test_backup_ui.py |

其他间接消费者包括 assistant/calendar_chat_ui.py 与 tk_dispatcher.py（test_calendar_chat.py 的调度测试），工具包括 tools/benchmark_perf001.py、check_calendar_chat.py、check_desktop_storage.py 等。M1.2 前还须核查动态导入、tools/check_*、Windows 工具及 README 启动命令，不以静态引用为唯一删除依据。

### M1 数据安全硬性验收条件

1. 同一档案任一时刻仅有一个权威活动数据源。
2. 已激活 SQLite 永不静默回退 JSON。
3. 未经确认不得自动迁移历史 JSON。
4. 权威不明时禁止初始化空档案。
5. 安装、迁移、恢复与回滚均遵守档案独占租约。
6. 迁移确认绑定原文件身份和摘要，执行时复核。
7. 保护快照验证完成前禁止覆盖原数据。
8. 替换数据后旧会话、旧游标与旧 Pending 失效。
9. 快照恢复不得复活已撤销的 Agent 执行权。
10. 不重放结果未知的操作来修复状态。
11. 降级须配对历史程序版本与对应完整快照。
12. 不建立 SQLite 到历史 JSON 的反向同步。

以上为后续验收门槛。M1.1 时完整升级快照与降级能力尚未实施。保留现行 JSON / SQLite 政策、历史导入及 Format 1/2 恢复。M1.1 时 SQLite 仍继承 JsonCalendarRepository，不得提前删除父类或改写旧更新器校验的能力声明。

### 交接规则

A 只冻结映射。B 仅调整调度、共享几何与 Tk 启停边界。每个单元独立提交，以 PROJECT_STATE.md 和 git log 为准。Carbon 接手前核对 HEAD、工作区和授权范围，保留用户修改，禁止并行写入。M1.2 及后续单元分别审批。

## M1.1-B · 2026-12-12 实施与接管

A 检查点 6af7d2e。B 的实现、测试和本记录同提交。

- CalendarActionGateway 继续使用注入的 dispatcher。Tk 聊天和调度测试直接引用 tk_dispatcher.py。正式 product_backend 导入与 HeadlessRuntime 启停的独立进程断言覆盖旧 Tk 模块隔离。
- desktop_storage_startup.py 只保留共享存储选择、租约和会话。Tk 命令行、构造、关闭和失败时的对象保留移至 tk_app_startup.py。app.py、app_lifecycle.py、三项启动测试及五个历史工具均已切换导入。保留先停生产者再释放租约的顺序。
- dialog_geometry 原样移至 dpi_utils.py，Repair、旧更新窗、聊天、热键及提醒界面直接导入。独立 Repair 测试禁止重新导入旧主程序更新窗和 themed_controls。未新增 Repair 功能。
- 对比 A 的 Python AST，存储、启停和几何函数体一致。11 个模块定向测试 304/304，首次沙箱内 23 项因 os.link 被拒，使用相同隔离配置在沙箱外重跑通过。完整 L3 使用 PYTHONUTF8=1 和 tools/run_tests.py --all，1,586/1,586 通过，145.012 秒。定向用例包含在 L3 内。另有 Node 快捷键冲突测试 1 项及临时目标自启读写检查通过。
- 使用现有构建环境和 build_release.ps1 对应入口单独打包 CalendarRuntime、CalendarWindowProbe、DesktopCalendarRepair，核对 EXE 内 PYZ 模块和通知 DLL。三者均未收集 app、app_lifecycle、tk_app_startup、tk_dispatcher、旧更新窗或 themed_controls。Runtime 未收集 tkinter。Helper 因 win_integration → dpi_utils.LogicalCanvas 仍收集 tkinter，Repair 保留 Tk 界面。记录见本地 build/m11/。未执行桌面 L4、正式发布打包或历史升级演练。

### Carbon 接手 M1.2 前

建议允许单独审批主前端退役。获批后将 tk_app_startup.py 加入旧客户端候选，处理 app_lifecycle.py 与 tools/benchmark_perf001.py、check_calendar_chat.py、check_desktop_storage.py、check_interactions.py、check_system_tray.py 的旧入口。保留历史证据及共享 DPI、通知、自启、热键和 Repair 路径。不得全局排除 Tk，或误删 product_autostart 中用于识别旧 app.py 自启命令的字符串。核验默认构建、历史启动说明和混合测试后再删除对应代码。实际窗口、通知、登录自启及托盘行为留待授权的隔离 L4。

## M1.2

2026-12-12，基于已验收的 e3651ce。 [逐项退役与测试索引](m12-tests.md) 列出 31 个主客户端文件（含三个启动器）、33 个历史工具和 14 个整文件退出发现的测试。历史源码与测试可从 Git 基线恢复，删除前已校验本地归档 build/m12/pre-retirement-e3651ce.zip。保留性能报告、主题资产和 v0.15.0 发布证据。

- 根目录执行 `./build_release.ps1`，不再传 ElectronRC。沿用 build/v011-rc-env 的 Python 和已安装的 Node 依赖。仅构建 Production 主客户端及原有配套组件。通知显式使用目标 EXE。product_autostart 中的历史 app.py 路径仅用于识别本安装拥有的旧启动项。
- 定向 Python 338 项、补测 18 项通过。首轮 L3 暴露旧 DPI 测试仍计算 Tk 主程序及子进程临时 Git 配置缺值。改验 Electron 清单和两个原生对话框构建参数，仅在测试环境设 GIT_CONFIG_COUNT=0 后四项复验通过。最终 `tools/run_tests.py --all` 1,260 项全部通过，217.157 秒，无跳过。定向与完整测试有重合。
- Node 串行运行 calendar/*.test.mjs、test-bridge-modes.js、test-bridge.js、test-product-main.js、test-settings.js，共 35 项通过。RC_BRIDGE_TEST_DIR 指向解压后 resources/app。包内 Main 由替身 Windows / Electron 环境驱动，覆盖安装排他、托盘显隐和角标、Compact 边界、快捷键冲突、退出顺序、恢复确认和升级交接。日志见本地 build/m12/。
- 本地验证包位于 `build/phase5/rc-7803c4d408c842fba6c07f72c33ead03/release/`。版本沿用 0.15.0，仅供隔离测试。DesktopCalendar-win64.zip 为 224,449,439 字节，比正式包小 29,208 字节，SHA-256 为 `faf8be964dca5fb82a21ced17c4f0251a4a2e5af9e891d35368ada14e863d1b2`。独立 DesktopCalendarRepair.exe 为 18,232,566 字节，SHA-256 为 `2a377a1ea7376de5a217d19c2b1f4d79b5a1e527cfebe91b30b56fcb078580d6`。
- ZIP 解压 241 文件、466,046,548 字节。核对 CRC、入口、图标、通知 DLL、证书、存储能力、原生 DPI 清单和包内外 Repair。未带 Profiling 或测试页面。四个 PYZ 均未含退役模块。CalendarRuntime、Updater 不含 tkinter。独立 Repair 保留 Tk。CalendarWindowProbe 仍经 win_integration 和 dpi_utils.LogicalCanvas 引入 Tk，登记后续维护。正式包原已采用 Electron，源码减少不等同于发行体积同比减少。

### 待单独授权的 L4

1. 使用一次性 Windows 会话、安装目录与合成档案。验证双实例唤回、双主题、多 DPI、窗口层级、失焦、置顶、托盘隐藏唤回、快捷键冲突和退出释放租约。
2. 检查自启启停及登录，核验通知注册、投递、点击定位、清理和外部启动项保护。
3. 分别演练旧 JSON 和 SQLite 档案升级、保护备份、异常权威拒绝、损坏主程序修复及同版重装。使用匹配版本的隔离升级材料，不覆盖正式安装。

以上均未执行。保持十二项数据安全门槛及双引擎策略，未新增快照或降级能力。交接时保留本地 .gitignore 修改，核对 HEAD 后等待 M1.3-A 单独审批。

## M1.3-A

2026-12-12，基于 19d2927。M1.2 离线工程验收通过。原 L4 清单仍待完成，须在存储政策切换前进行隔离专项验收。

### Repository 边界

- desktop_calendar/storage/store_repository_model.py 中的 StoreRepositoryModel 只持有既有 Store 引用。记录查找、列表、日期状态、偏好、日历快照与候选校验共 11 个方法从 JSON 适配器原样提取。对外返回分离副本。内部候选按对象身份复用未变记录，对调用方传入的新对象做深拷贝。准备期间不写盘、不发布候选、不推进 revision。
- JsonCalendarRepository 与 SqliteCalendarRepository 各自直接继承该类。JSON 保留会话代次、兼容性检查、迁移前备份、临时文件替换、摘要检查和结果不确定保护。SQLite 保留加载版本、关闭检查、BEGIN IMMEDIATE、事务回滚及持久操作回执。标准库 json 用于数据编码，与 JSON 文件适配器无关。
- CalendarRepository 协议、Store 工厂、Schema、存储权威判定和策略不变。显式 SQLite 工厂可在禁止导入 JSON 适配器的进程中写入、重开和核对 revision。默认 Store 工厂、历史兼容和现行双引擎仍需要 JSON 适配器。不得据此从分发包排除 JSON。十二条安全门槛继续适用。

### 离线证据

- 与基线做 AST 对照，除初始化外，原 JSON 的 19 个方法和 SQLite 的 21 个方法体全部一致。共享契约新增候选对象隔离与身份复用测试，在两个适配器分别执行。SQLite 另有封锁 JSON 适配器导入的独立进程测试。
- 12 个模块定向 224 项通过，覆盖 Repository、批量、事务故障、Undo / Redo、Agent、回执重放和增量投影。单项编辑的 SQL 跟踪为一次事件 INSERT、无 DELETE。投影补丁仅展开一个事项，月份投影重建为零。Agent 写入同样验证单次变更与零月份重建。
- 附加合成对照使用两种 Store 各 300 项。修改一项、批量完成 50 项、撤销和重做后逐步对比全部事项和历史栈深度，重开后再核对持久化结果。操作期间拦截 read_calendar_snapshot、month_grid_events、read_document，均未触发。此检查约束调用次数，不代表端到端延迟实测。原候选列表校验仍随集合长度增长。
- 按 build_release.ps1 的 CalendarRuntime 参数单独构建 product_backend.py，保留原生通知 DLL。对比 M1.2 包内 PYZ，539 → 540 个模块，唯一新增项为 desktop_calendar.storage.store_repository_model。检查字节码的导入，SQLite 和共享模块均未引用 JSON 适配器。CalendarRuntime.exe 由 5,527,263 变为 5,528,556 字节。构建和测试日志在本地 build/m13a/。未启动真实 Runtime、未重打完整发行包。
- 完整离线 L3 通过 1,263/1,263，265.925 秒，无跳过。相对 M1.2 新增三项，定向用例包含在 L3 中。未实施 M1.3-B。

## M1.3-B

基线 1349034。M1.3-A 已验收。[快照格式、路径清单、原子发布、保留和恢复前提](m13-upgrade-snapshots.md)。现有十二项门槛继续生效。安装、迁移、导入每次均按当前权威生成独立证据。未更改 Schema、引擎政策、状态转换或历史更新能力声明。

- 定向回归先跑存储、启动、备份和更新共 106 项。补强旧安装目标身份测试，确保到达备份后重验步骤。最终快照与更新定向 31 项通过，其中新增 10 项。首次 WAL 夹具未持有实际读取过的连接，已修正并验证四库非空 WAL。故障覆盖竞争写入、租约、空间、访问失败、替换、崩溃、续作、损坏及越界。两轮有重叠，不累加。Node test-settings.js 6/6 通过。
- 最终完整 L3 1,273/1,273，215.270 秒，无跳过。使用隔离目录、临时凭据替身及本地 Git 历史。重建只在临时副本核验日历、回执、配置、聊天和远程任务，未激活真实服务。
- 复用正式参数分别构建并检查下列 EXE 的入口、内嵌模块及调用符号。三个 PYZ 均收集升级快照模块。Runtime 经后端和生命周期调用，Updater 在安装前调用，Repair 通过原有暂存接口交给目标 Updater。仅 Repair 含 Tk。证据目录为本地 build/m13b/。

| 组件 | 字节 | PYZ 模块 | SHA-256 |
|---|---:|---:|---|
| CalendarRuntime | 5,541,730 | 541 | d823743d1c3434f76bca5dbdabf4c139b0a9abcbaa78de917d2fbab1873b8654 |
| DesktopCalendarUpdater | 14,722,814 | 523 | 189d9d9c361f831bd2410a7c83fa4914031c7685dc098de2a7d5992d48e353be |
| DesktopCalendarRepair | 18,246,692 | 537 | 8b0a2f0673fc053aafc638bd8a19fc34becab937269c14a4fb438010588e8517 |

从本地 v0.15.0 标签 4447fbc 提取历史 Python 源码，在两种合成档案上使用包含本次 Updater 的合成包，旧 stage_verified_updater 均提取出摘要相同的目标程序。未执行 EXE、真实版本发现、安装覆盖、重启、原生 DPAPI 跨进程恢复或联网验收。真实 v0.15.0 历史链和 M1.2 L4 仍须在存储政策切换前专项验收。M1.3-C 未启动。

## M1.3-C · 来源身份保护

基线 419aeee。M1.3-B 离线工程验收通过。v1 清单新增可选 source.components 和 origin_dpapi。安装来源包含主程序、Runtime、Updater、resources/app 全部资源、存在时的 app.asar 和解包目录。Windows 以本地 DPAPI 绑定完整清单，不能防御同一用户权限下的恶意代码。恢复必须另验独立固定的正式 ZIP 摘要及实际解压文件全集。旧 v1、源码运行或缺少凭据的快照保持可读，只做救援。

已在 build/m13c 隔离目录复核已发布 0.15.0 与 M1.2 验证包。二者主程序摘要均以 c52354a6 开头，22 项业务指纹区分了 Runtime 和 Updater。正式 ZIP 匹配发布说明 b17fa661…，全树核对通过，开发包被拒绝。身份及相关更新定向 33/33。storage-capabilities.json 未变化。

## M1.3-C · 历史执行保护

来源身份检查点 9657a2b。旧 JSON 无持久化回执；旧 SQLite 只以 bridge:<epoch>:<token> 读取回执。committed_revision 非空且旧 Renderer 将非 null 视作成功，不可用虚假版本表达拒绝。仅绑定两个库中完全相同、在目标快照最终 revision、完整事件请求摘要可重建的成功记录。缺失、被覆盖或有歧义就拒绝自动降级。当前后续内部写入的原始证据留在独立保护点。

定向 5/5。正式包内嵌 Python 代码在隔离合成档案与临时 DPAPI 密文上连续两次识别新世代回执，拒绝重复提交，旧会话不能确认，历史 ready 操作读为 cancelled，聊天保留。RemoteWorker._intake 返回已有 submitted 任务，提醒引擎替身在早、中、晚均无发送。未操作生产绑定或真实通知。成组恢复另验。

## M1.3-C · 成组交接与中断续作

2026-12-13，历史执行保护检查点 f63d986。[操作说明与限制](m13-downgrade.md)。新增 before-downgrade 保护点与源码维护命令。沿用既有安装互斥、租约、见证与 RECOVERY_REQUIRED。全组验证前不撤销启动保护。无数据库 Schema、双引擎启动策略或发行版本变更。

定向 8/8，含真实 Windows 文件占用、空间不足、错误凭据、保护点与恢复数据分离、续作及重复请求。另在合成档案执行 8 次子进程硬退出，正式包内历史代码 8 次拒绝，完成后连续两次读取通过。完整离线 L3 1,288 项通过，275.447 秒。记录位于 build/m13c/ 下的 crash.log、group3.log、l3.log。

按 build_release.ps1 对应参数独立构建，逐一检查 EXE 入口和 PYZ。均包含 SQLite、生命周期、快照与来源验证，均未收集离线交接命令。Runtime 保留通知 DLL，Updater 保留快照生成与校验，Repair 仍委托已验证更新器。以下仅为本地验证 EXE，未生成新版正式发行资产。

| 组件 | 字节 | SHA-256 |
| --- | ---: | --- |
| CalendarRuntime | 5546137 | 0d0d678d01c0619b112eac309faa2cd89367c25e28716eb47bed4ae62538b256 |
| DesktopCalendarUpdater | 14727552 | c3c381522a8aca2245828fdac32bfa9dc1d98fcade7ab8f27e0e8953970409b6 |
| DesktopCalendarRepair | 18253051 | 835382ae5381945002ebaf7769960e0d0de1cc2da54e1d3923a0c286fb11187b |

M1.2 的 L4 清单及真实 v0.15.0 安装升级链未执行。两项均为 M1.3-D 政策切换的硬性前置条件。

## M1.3-D 前置验收

2026-12-13。M1.3-C 离线工程验收通过。以下记录更新上节的待验状态。仅使用 build/m1l4 下的合成档案和隔离安装，未访问发布服务。源包 v0.15.0 的 SHA-256 为 `b17fa661da8b5a4c244cc232f383521d16a042f7fbd1701ec4ee548bed7eacdf`。由 30f9e47 导出副本，仅在副本中设置演练版本 0.15.1，并指向同一基线的本地前端构建环境。Production 构建含 TypeScript、Vite、原生 DLL 和四个辅助组件。测试 ZIP 在 src/build/phase5/rc-81140ac96221437abfa5148c573fd9b5/release/，SHA-256 为 `2e8012a2ef4a2ff8461c84a580501901c74a8c198c3aba5192a103fe868c210f`，禁止发布。

### v0.15.0 安装演练通过

- cases.py、exercise.py、install.py。使用正式包内 CalendarRuntime.exe 的 PYZ 更新模块，替换网络响应为本地发行信息及文件流，执行新版本识别、下载校验及目标更新器暂存。未通过线上 GitHub Release 或 UI 发起检查。真实目标 Updater 分别覆盖 JSON 和 SQLite 安装。两例限定自动拉起为 Node 模式，随后单独启动 Electron。安装树文件与目标逐一匹配，数据文件摘要未变化，Format 1 / 2 保护备份、完整快照来源证明、目标包摘要和 Runtime 读回通过。SQLite epoch 保持，JSON 未迁移。
- handoff.ps1 另验 SQLite 完整进程交接。真实旧客户端 PID 27900 可见时启动已暂存的目标 Updater，传入旧进程 PID。仅结束该隔离实例路径和父 PID 匹配的实例保护子进程，触发原有退出逻辑。Updater 等待退出后覆盖并正常自动拉起 PID 16088。新旧均有原生可见窗口、托盘和 quit 记录。见 l4/APPDATA/DesktopCalendar-Web/shell.jsonl。
- orphan 保留 SQLite 与见证、移开权威文件，旧包预检拒绝且未安装。damaged 与 reinstall 使用测试 Repair 包内的身份检查和暂存逻辑、真实 v0.15.0 发行载荷及其 Updater，分别完成主程序损坏修复与同版重装，逐文件核对并验读保护备份。未操作 Repair 联网 GUI。
- finish.py 复核上述六组隔离目录，取得互斥及各档案租约，检查合成事项、数据库完整性、适用的备份和升级快照。无本轮残留应用进程。

### Windows L4 部分通过

- windows.mjs、native.py 与 json、sqlite 目录内的 shell.jsonl。仅在隔离 QA 窗口通过本机临时调试端口触发已有控件操作。Modern 和 Slate、Compact 工具窗、双模式切换和置顶开关、隐藏后第二实例唤回相同 HWND、托盘创建、正常退出通过。独立助理获得焦点后 Compact 失焦归位通过。F23 组合冲突被识别，退出后 F22、F23 组合可重新注册。原生 DPI 均为 192，实测渲染倍率 2 和强制 1.25，未验证真实混合 DPI 跨屏。
- 隔离 APPDATA 下实际 CalendarWindowProbe 启用、读取和停用自启成功，遇到外部占位脚本时拒绝覆盖或删除。没有修改真实自启目录。
- 尚需单独授权真实通知的 HKCU 和开始菜单临时注册、投递、点击定位及清理。真实登录自启须在允许的隔离 Windows 登录环境验证。另待人工验证托盘菜单直接隐藏及唤回、物理跨屏。未执行注销、重启或系统设置修改。上述 L4 缺口关闭前不切换存储政策。

### 追加验收与授权

2026-12-13，用户授权一次专项验收，并将真实登录自启、托盘菜单和物理混合 DPI 跨屏留待人工验收，三项均未计为通过，不再阻塞 D。

同一隔离 SQLite 安装，独立合成档案。首次重定向 USERPROFILE 导致 Windows 无法解析开始菜单，注册前停止。保留系统已知文件夹定位、继续隔离 APPDATA、LOCALAPPDATA 和临时目录后，第二次投递为 submitted，未捕获激活。最终 build/m1l4/toast-f2531b3f5e30 的单条提醒尝试一次，账本 submitted。03:23:12 UTC Shell 从 Compact 切至 Global，渲染端确认选中次日事项 M1QA-f2531b3f5e30，随后正常退出。每次均独立检查 HKCU AppUserModelId、CLSID 和开始菜单快捷方式，退出后各项均不存在。未改动真实登录启动和 Windows 通知偏好。

## M1.3-D

2026-12-13，基于 c21ad56。开发分支正式客户端仅运行 SQLite。已发行的 v0.15.0 及其双引擎行为不变。保留 JSON 适配器作为旧资料处理和隔离测试依赖，未进行物理删库、反向同步、Schema 变更或 Repair 扩展。

### 启动边界

1. Electron Main 持有安装互斥后，通过同一 CalendarRuntime 进程的私有 `--desktop-stdio` 启动交换，在创建业务窗口前等待准入。未新增 Renderer、Preload 或网络接口。仅受信 Main 能响应原生确认框，退出是默认及取消选项。
2. `desktop_storage_startup.prepare_product_storage` 在独占租约中核查权威。新档案及已激活档案按原生命周期打开。只有可识别并通过校验的历史 JSON 才显示来源路径。旧版拒绝标记不构成授权。确认前不启动日历业务、Agent、提醒或远程服务。
3. 允许后复用 StorageLifecycle.migrate。重新取得租约，复核文件身份与摘要，另建迁移完整快照、原件保护和候选库。保留历史 JSON 原始字节。拒绝、断线或校验失败不自动重试。迁移时关闭进程的正常流程会等待后端释放租约。
4. 正式会话在构造 Store 前拒绝 JSON，包括直接 `--stdio` 和预检后出现的 JSON。中断后继续按原有恢复规则核验。缺失完整快照证据的历史 STAGED 或 ACTIVATING 转换须人工复核，不直接激活。已激活 SQLite 权威异常禁止回退。旧 JSON 导入空库和 Format 1 恢复至 SQLite 仍可用。

### 证据

- 启动、快照、恢复等定向 117 项通过。用正式拒绝未授权 JSON 替换原先预期正式版直接打开 JSON 的一项测试，保留隔离 JSON 读写和旧资料兼容断言。另增 5 项。最终完整 L3 1,293 项通过，无跳过，235.270 秒。重复 ZIP 成员警告来自异常备份夹具。Node 22 项通过，包内脚本复测 9 项通过，不与前者相加。
- build/m13d/ 下的 target.log、l3.log、node.log、build.log 及隔离验证脚本记录本轮测试。沿用上次 0.15.1 合成版本策略。Production 构建包含 tsc、Vite、通知 DLL、Runtime、WindowProbe、Updater 与 Repair。路径 src/build/phase5/rc-1e3afbcb2e6b4f77a726c04176679ec6/release/DesktopCalendar-win64.zip，224,513,004 字节，SHA-256 `9b131c2c6c2800beca8e8fc7324f51ce7310c387732b9171fa5963da49deb69d`。仅用于演练，禁止发布。
- 正式 v0.15.0 ZIP 与前置演练相同。旧包内更新模块使用离线发行响应，实际执行目标 Updater，安装树逐文件核对，原数据未改写。两例均分开启动 Electron 核验，自动重启链沿用前置演练。真实确认框仅操作专属进程、匹配完整合成路径和按钮文本的控件。测试脚本初次未识别 CCCommandLink 控件时中止，未触发迁移。
- JSON 退出 PID 34560，无业务窗口、无权威切换、原件未变。确认 PID 41784，升级后 ACTIVE，具有 update 和 migration 两个独立快照及原件保护。PID 41960 重启未再迁移。已有 SQLite PID 40448 直接启动，只有 update 快照，原 epoch 未变。核对两组数据库完整性、合成事项、保护备份、DPAPI 快照证明及历史包身份。包内 Runtime 另验直接访问 JSON、确认前断线、确认时改写、孤立数据库及无效 JSON 均拒绝。无本次残留测试进程。

真实登录自启、托盘菜单及物理混合 DPI 跨屏仍待人工验收。通知实机证据来自本节前置验收，未重复投递。未接触生产服务和日常档案，未启动下一单元。

<a id="m13-e"></a>
## M1.3-E · JSON 活跃存储退役

2026-12-13，基线 4c8a858。M1.3-D 工程验收通过。已发布的 v0.15.0 未改动。本节取代旧阶段对开发分支双引擎和测试适配器的描述。

- 删除 desktop_calendar/storage/json_calendar_repository.py。calendar_core.Store 要求显式路径，默认使用 SqliteCalendarRepository。旧单项 upsert/delete 也走已有变更集，Store.save 仍只允许辅助状态，不允许覆盖业务集合。旧模型的兼容查看由 calendar_migration.read_legacy_calendar 提供，宽容读取可能不完整，不能作为迁移输入。
- desktop_storage_startup、calendar_storage_lifecycle、bridge_runtime、bridge_settings 和 windows-shell 的 backend、bridge-panel、settings 移除 JSON 会话、在线升级、JSON 写回目标及双引擎分派。移除 data_backup.restore_store、应用内拒绝升级标记写入。保留历史标记在完整快照中的清单。启动确认和独占租约不变。
- v0.15.0 旧测试的 Schema 7 习惯备份曾通过容器预检却无法恢复到 SQLite。calendar_sqlite_backup 和 calendar_disaster_recovery 现在对 Format 1 预检及候选生成使用同一严格转换校验。Schema 1–7 仅在此兼容路径复用既有别名、默认值和已记录的规则锚点。保留原件、实际来源 Schema、完成历史。未记录的历史世代不能推算，缺少必要字段、无法映射、重复 ID 或冲突会拒绝恢复。直接 JSON 导入和启动升级仍限定 Schema 8/9。Format 2、Updater 原件保护、快照身份、降级安全界限及前述十二条不变量不变。
- tools/check_repository_backends.py 只测 SQLite，check_calendar_chat_live.py 改用 SQLite 合成输入，未执行真实模型请求。配置、协议和 Manifest 的 JSON 序列化继续保留。

### 测试迁移对照

| 基线测试 | 现行验证与发现数变化 |
| --- | --- |
| test_json_calendar_repository 的 12 项 | test_legacy_reader 保留 5 项，覆盖 1–9 读取、损坏、重复、查询隔离与注入。临时写入、替换、提交后异常、结果不可读与未记 Undo 五项改由 SQLite 回滚、回执复查和不确定提交测试承担。旧适配器复用改验新 epoch 与拒绝旧游标，原 JSON 输出结构转由 Format 1 原始字节断言保护。净减 7。 |
| test_sqlite_calendar_repository | test_calendar_repository_contract 17 项及 test_calendar_runtime 的 10 个别名现在已直接运行 SQLite，取消重复发现。保留关闭与无 JSON 输出断言。删除已不存在的 JSON 目标 API 调用测试，改验 Store 拒绝 JSON 路径、Bridge 拒绝启动和恢复至 SQLite。净减 28。 |
| test_data_backup、test_backup_recovery_integration | 退役 6 个依赖 JSON 覆盖、重载、回滚或自动改写的用例。原件与损坏拒绝、迁移保护、恢复中断及 Journal 事务在现有生命周期套件中覆盖。增加旧版本逐代恢复、不可映射拒绝、保护备份失败三项。Journal 提交后崩溃改验原权威不变、Pending 已撤销及再次恢复。净减 3。 |
| test_desktop_storage_startup | 移除两个已失效开关及 JSON 恢复目标用例，沿用正式入口拒绝隐式升级、忽略旧拒绝标记、取消后保留原件与确认时源文件变动保护。净减 2。 |
| 其他业务、Agent、提醒、拖拽、迁移、降级及性能测试 | 等量迁移。tests/storage_fixture.py 仅生成合成输入、准备 SQLite 记录和调用真实隔离恢复。事务计数及故障注入针对 _commit 与 receipt。未确认的提交须隔离内存并从独立连接检查落盘结果。 |

### 隔离验证证据

- build/m13e 下的本地 QA 副本只为通过旧版升级发现使用 0.15.1，复用当前前端依赖。正式版本文件不变。构建脚本执行 TypeScript、Vite product、原生 Helper 与 PyInstaller。rc-04ee7f8cd74a460989cdaae6878a2a1e 的主 ZIP 224,485,657 字节，SHA-256 d8e25d3618aa40e5e171ab263402ad1ec0442956d783c33e3b1aec0a4e47a1ec。Repair 18,244,554 字节，SHA-256 8212528ef88cac1e1d11c3daca8460d7c6d2db68eb432c8b3ea6998a60bb884e。与 D 演练包相比分别减少 27,347 和 9,161 字节，压缩差值不等于模块本身体积。核验 ZIP 全部成员和构建树。Runtime、Updater、Repair 的 PYZ 模块分别从 542、524、538 降至 541、523、537，均无 JSON 写入适配器。Probe 保持 143。
- chain.log 记录 v0.15.0 正式 ZIP 校验、包内更新模块和离线响应、实际目标 Updater 及全树比对。合成 JSON 取消、确认、迁移和重开通过，原件一致且 update 与 migration 快照分开。已有 SQLite 保持 epoch，仅有 update 快照。独立 Repair 从实际包加载安装校验和暂存逻辑，用历史包实际执行损坏修复、同版重装并重开。未操作 Repair GUI。抑制自动启动，使用包内 stdio 核验，无生产网络。
- seed-downgrade.log 记录 SQLite 成组恢复 8 点中断、旧程序阻止提前打开、真实历史读取器两次重开，Pending 取消、旧会话拒绝、远程任务去重且提醒与简报未重投。历史 JSON 只救援，不自动降级。
- Node 入口与设置 22 项、前端模型 15 项通过，实际包内脚本另复验 9 项。300 项无窗口 profiling 夹具只用于计算和通信契约。30 次切日零投影请求，6 次编辑零扫描、零整月投影，更新 6 格和 6 次议程。10 次 Flow 点击、窗口缩放与拖宽均零业务查询，释放写偏好一次。16 次拖动移动及取消零 IPC，释放各一次预检、提交、单项补丁，零整月重载。与 L3 并行，时间尾值不作生产延迟对比。
- 最终完整 L3 从 1,293 到 1,253 项，300.618 秒全通过，零跳过。初轮仍有 JSON 专属夹具，另有一次合成档案快照目录 rename 返回 WinError 5，未修改快照机制或放宽断言。修正夹具后定向 165 项及完整复验均通过，未复现该 Windows 临时错误。重复成员警告来自恶意 ZIP 夹具。产品和工具净减 271 行。真实登录自启、托盘菜单直接操作、物理混合 DPI 跨屏仍待人工验收。

<a id="m14"></a>
## M1.4 · 维护性优化

2026-12-13，基线 8de0405。M1.3-E 工程验收通过。[模块索引](module-index.md)描述当前入口和运行顺序，历史文档仍按原基线解释。

- 清理 StorageLifecycle 内部选择结果中固定的 SQLite 工厂。启动、备份、导入、恢复与隔离 Runtime 共用现行 Store 默认适配器。保留只读旧档案模型注入和安装预检的 JSON 识别。没有调整权威状态、SQLite Schema、快照格式或降级限制。
- 删除无调用且始终抛错的 invalidate_snapshots，补齐 Repository 协议中的回执、偏好及目标查询。去掉提醒全量回写和无持久化回执的提交分支。保留旧 Journal 协议判断、结果未知保护及提交后效果核验。运行期只持有一份可写 Store。
- WindowProbe 成本复核取自 M1.3-E 隔离构建。window_probe.py 的自启操作使用 win_integration.product_autostart，经 dpi_utils 间接加载 tkinter。PYZ 包含 tkinter 与 tkinter.constants。解包目录的 _tkinter.pyd、tcl90.dll、tcl9tk90.dll 共 5,578,539 字节。该数字不能作为 ZIP 可节省体积。本轮未拆分 Helper、未调整独立 Repair 或打包配置。
- 三项人工验收继续保留，分别为真实登录自启、托盘菜单直接操作及物理混合 DPI 跨屏。未进入后续技术验证。
- 验证记录位于 build/m14。target.log 中 126 项通过，node.log 中 13 项通过。l3.log 记录完整 L3 共 1,254 项，1,253 通过，1 项报错，无跳过。test_upgrade_snapshot 的 test_same_bytes_replaced_after_review_block_migration 在夹具 replacement.replace(self.source) 处遇到 WinError 5，发生在调用 migrate 之前。未确定文件被拒绝访问的原因。recheck.log 中原快照模块、存储生命周期及 Bridge 共 52 项全部通过，含原报错用例。未修改该用例、未增加自动重试，不把定向复验当作完整 L3 单次全绿。后续若复现，先采集临时路径的文件占用证据。
