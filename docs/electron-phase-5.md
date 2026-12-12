# Phase 5 · Windows 产品集成

PERF-002 已验收，性能验证基线为 `eab2d02`。沿用既定顺序，先用合成档案演练包内组件、启动和退出，再验证正式档案接管、Windows 原生通知和自启、更新与 Repair、升级中断恢复。候选包和发行包分别验收。

## 历史 JSON 恢复兼容性（已修复）

实施已授权。5A 入口核对期间，在把 QA 后端用于正式入口之前复核了其备份恢复路径。对仍使用 JSON 的合成旧档，包内后端 `backupTo` 生成有效 Format 1 备份，`storageReview(restore)` 成功，确认后 `storageApply` 返回 `-32000 sqlite_not_active` 并结束后端。原 JSON 与备份内数据逐字节相同。本次观察到的是恢复功能不可用，原档案完好。

复现环境为 `package-qa-01` 中的 CalendarBackend.exe（SHA-256 `4117933791b21b18e1a89e3c1641a8d965b0bbade3962b3272dcd21c67ff7010`），独立 APPDATA、TEMP、脚本 Provider 与单独的合成 JSON。原始 RPC 回执、脚本及备份位于 `build/phase5/legacy-restore-b14592c0/`。复跑时将其中的 `reproduce.py` 复制到新的空目录，从仓库根目录用既有构建 Python 运行。

修复后，JSON 在生产者停止、原目录租约仍持有时执行 Tk 共用的 `restore_store`，核对已审阅备份的内容哈希，保留恢复前原始字节及旧 ChatJournal。替换前切换 journal epoch，普通替换失败回退该标识；在两个原子替换之间进程意外终止时旧对话保留归档，再次启动使用新会话。SQLite 继续走原恢复路径。源 Bridge 三项集成测试、共享恢复四项定向测试通过。重新打包的 QA 后端通过 JSON 完整往返、旧游标与 Pending 拒绝、并发租约及篡改备份测试（`build/phase5/json-restore-fixed/helpers/CalendarBackend/CalendarBackend.exe`，SHA-256 `2cc8b065694cc3ef37d5d49dfc6f1501e5f78d9f88a46ac0e40d1f45c542ce69`）。继续 5A。

## 正式集成实施清单

产品功能与 Modern / Slate 视觉冻结于 `ec04601`，PERF-002 在 `eab2d02` 验收 GO。当前 `65e0ccb` 已完成下文的隔离打包演练。正式产品仍沿用 v0.14.0 的可写目录解压分发、独立 Updater / Repair 和用户档案保护。各单元以下列证据为检查点。

| 单元 | 当前差异与实施范围 | 检查点与验收证据 |
| --- | --- | --- |
| 5A 正式入口与生命周期 | `experiments/windows-shell/main.js` 的打包分支使用 QA 身份、临时目录、替身 Agent、实验参数和 Electron 单实例锁。正式入口须区分普通启动、再次唤起、通知激活及退出，并接入 `app.py` / `win_integration.py` 现有安装占用检查和旧实例互斥。保留同一 Python Runtime、托盘及现有窗口策略。 | 用隔离安装验证双启动、Tk 与 Electron 两种启动顺序、安装占用、隐藏后唤起、关闭最后一个可见窗及托盘退出。记录窗口、后端进程与租约，验证隐藏时后台业务继续，退出后可重新获取租约。后端意外退出时显示真实状态，未知写入不重放。 |
| 5B 档案与升级保护 | QA 后端接受指定隔离目录。正式入口须经 `desktop_storage_startup.py` 与 storage lifecycle 选择原档案及权威存储；Electron 会话缓存与日历档案分别管理。复用现有迁移确认、保护副本、备份及恢复路径。 | 用合成的新档、历史 JSON、已激活 SQLite 及中断态副本验证。空档默认 SQLite；JSON 可继续使用、拒绝升级或确认升级；SQLite 占用、损坏或版本不兼容时安全停止。核对事项、首选项、ChatJournal、当前 Windows 用户下的测试 DPAPI 凭据、远程绑定及恢复后的旧游标/Pending 拒绝。保留备份恢复对照与冲突进程记录。 |
| 5C Windows 系统集成 | QA 的 `backend.py` 注入 LabNotifications；正式组合接入已有原生通知 DLL、投递状态和激活动作。复用旧 Startup 脚本管理与用户开关，处理安装路径变更。 | 在获授权的隔离 Windows 用户环境验证可见及托盘驻留时的通知、点击定位、稍后提醒、重复激活与隐私设置；核对退出后的迟到回调遵守旧版早退语义。验证开启、升级保留、关闭自启，每次登录只启动一个实例。保留激活日志、启动项目标和清理结果。 |
| 5D 分发、Updater 与 Repair | QA 包已能从包内拉起独立后端及 HWND helper，但其资源清单包含诊断页面，后端也有 fixture 入口。正式构建按发行清单收录普通 Production renderer、产品 Main/preload、独立 Python 后端及配套 DLL。沿用 `build_release.ps1`、`updater.py`、`repair_launcher.py` 与既有包校验流程，适配 Electron 多进程退出和目录布局。 | 在无开发环境的隔离安装中，从包内启动各组件；核查包内容及参数分派，排除 profiling 配置、lab/fixture 入口与测试资源。核对 ZIP / Repair 的 SHA-256、app-version 与 storage-capabilities。演练占用、校验失败、更新中断及独立 Repair 同版重装；保留原有安装保留锁、档案租约及更新前备份。失败后禁止自动启动混合版本，并验证可恢复及用户数据完整。 |
| 5E RC 与历史兼容 | 5A–5D 的证据齐备后冻结同一 RC。以 v0.14.0 实际安装布局为直接升级起点，补充覆盖历史 JSON 与不兼容旧包的代表性路径。 | 对同一哈希的发行候选验证全新解压、就地升级、Repair 后启动、双主题核心操作、托盘及提醒。逐轮打开并真正销毁设置窗、聊天窗，记录监听器、进程树、Private Bytes / Working Set 及末轮回落。记录 ZIP 字节数、解压体积与冷启动到可交互的端点、环境、样本数及分布。形成 RC 证据清单后单独作发布决定。 |

### 风险与验收边界

- 优先排查可能造成双写、权威档案回退、未知操作重复执行、更新混装或 Repair 破坏用户数据的问题。发现新阻断时单独记录候选包哈希、合成档案状态、复现步骤、日志、影响范围和恢复结果，再决定是否暂停。
- 离线用合成数据、脚本 Provider 和替身传输验证。真实通知、自启、原生窗口和安装覆盖仅在单独授权的隔离 Windows 环境验收。既有包内 helper 验证只覆盖下文列出的行为。
- 延续同月切日零业务 IPC、单事项增量更新、拖拽预览零写入及后台状态隔离。按变更边界回归；保留 PERF-002 原始证据。Flow 点击、排期移动与边缘调整、万项切月及单事项写入延迟、Electron 基础内存均为非阻断候选。既有 30 分钟驻留及 HWND 复用样本不能回答独立窗口销毁后的长期资源趋势。Frosted、Dark Mode 与专项性能优化继续延期。

## 隔离候选包

### 5A 双客户端本机隔离验收

2026-12-06，本机启动前两个固定互斥量均空闲。使用独立安装副本、进程级 APPDATA / LOCALAPPDATA / TEMP / TMP、空快捷键、关闭通知的合成档案和 QA 替身。Tk 先开，Electron 拒绝；Tk 收到其托盘退出命令后释放互斥量。Electron 先开，Tk 提示占用；关闭 Compact 窗口后原 HWND 隐藏，再次启动 Electron 唤回同一 HWND。QA 退出命令走正常退出生命周期，释放互斥量。CIM 核验两份测试安装下剩余进程数为零。保留 `build/phase5/local-5a-01/checks.jsonl` 和 `shell.jsonl`。Electron 托盘菜单的人工点击、隐藏期间业务服务和实际系统通知投递未在此次测量中覆盖。

### 5B 跨版本 Pending 重新出现（已修复）

同一合成档案中，先用包内后端创建一项会议、备份，生成待确认的删除操作，再恢复该备份。随后由 `v0.14.0` 标签的正式存储入口打开恢复后的 JSON，确认当前 ChatJournal 查不到旧操作；再走旧版显式同意升级 SQLite 的入口。升级成功后，旧版将 journal 路径从 `ai-assistant/epoch-…/sessions.sqlite3` 切回 `ai-assistant/sessions.sqlite3`，同一操作 ID 再次可见，状态为 `pending`。日历在两次检查时均有一项会议，未执行确认或删除。

影响范围是 Electron 恢复 JSON 后交回已发行的 Tk v0.14.0，并在旧版升级到 SQLite。该旧程序创建迁移状态时丢弃 journal epoch。原始失败结果与脚本位于 `build/phase5/legacy-journal-01/`。

修复在档案租约内先提交默认及历代 epoch Journal 的撤权事务，再发布 JSON 替换或 SQLite 恢复状态。保留对话消息、请求标识、执行结果与审计，终止旧授权及多轮消歧。若进程在撤权后、档案切换前退出，旧日历仍可打开，已撤销的授权仍失效。每份 Journal 内的解密或写入失败会回滚该事务并阻止档案替换。

包内后端 SHA-256 为 `3d494c45956596eeb1026fb5e43440c40e29a79142ea59e6328345918d6a36f7`。使用 v0.14.0 标签的正式存储入口、CalendarRuntime 与确认服务复验历史记录备份还原、JSON 恢复、旧版同意升级及再次启动。旧删除 ID 在新 JSON 会话中被拒绝，升级与重启后均返回 cancelled，会议始终保留。两条历史消息可读，新操作可生成 Pending。见 `build/phase5/revoke-verified/result.json` 和同目录脚本。SQLite/JSON 共享恢复、故障回滚与进程中止用例以及两项 Bridge 集成回归通过。

### 独立 Windows 手工复核入口

正式入口已接入旧 Tk / Updater 的应用互斥量，通过管道在窗口切换、后端重启和隐藏期间保持保护，退出时释放。独立名称的 Win32 定向测试已覆盖 Tk 先开、Electron 先开和安装占用三个方向。5A 实机包使用相同的入口、窗口及实例保护，日历后端仍使用合成档案与替身。此次验收范围为启动与生命周期，正式档案接管在 5B 验证。

已准备 `build/phase5/entry-smoke-01/Phase5A-Windows-QA.zip`，内含校验过的 v0.14.0 解压版和普通 Production renderer 的 5A 候选。仅在断网、可丢弃的独立 Windows 会话内解压到可写目录，从解压根目录的 PowerShell 执行：

```powershell
.\phase5_entry_acceptance.ps1 -Client Tk -DisposableSession
.\phase5_entry_acceptance.ps1 -Client Electron -DisposableSession
.\phase5_entry_acceptance.ps1 -Client Status -DisposableSession
```

1. Tk 先开时，启动 Electron 应提示实例占用。关闭提示，记录 Status，然后从 Tk 托盘退出。
2. 单独启动 Electron，等待 Compact 日历加载。再次启动 Electron 应唤起同一实例。切至 Global，隐藏后从托盘唤起，核对一项合成编辑仍在。分别在启动、隐藏、唤起后记录 Status。
3. Electron 运行期间启动 Tk，应提示月历已运行。关闭提示，从 Electron 托盘退出，稍候记录 Status。确认测试进程全部退出，再启动 Tk 确认保护已释放，最后从托盘退出。
4. 保存 `acceptance-data/processes.jsonl`、`acceptance-data/electron/shell.jsonl` 及两种占用提示的实际结果。启动脚本只为本次进程树设置测试路径。真实旧版使用固定会话互斥量，请勿在日常 Windows 会话中运行。

使用仓库当前已有 Electron、npm 依赖及 Python 打包环境。从仓库根目录执行。

```powershell
./tools/build_electron_phase5_qa.ps1 -Python build/v011-rc-env/Scripts/python.exe -Run package-qa-02
```

输出位于 `build/phase5/package-qa-02/DesktopCalendarPhase5QA/`。普通 Vite 构建使用标准 React Production 入口，性能采样可以显式传入 Vite `--mode profiling`。候选包的后端与窗口探针均从该包 `resources/helpers` 启动，分别使用同目录 PyInstaller runtime。Renderer 继续使用包内文件和现有 IPC。

包内入口使用独立 QA 应用名及临时档案 `DesktopCalendarPhase5QA-Agent`。默认启用替身 Agent、远程传输和通知后端。原生冒烟需另行授权。从隔离 PowerShell 会话设置独立 `TEMP` 和 `TMP` 后执行 `DesktopCalendarPhase5QA.exe`，以同样环境运行 `DesktopCalendarPhase5QA.exe --lab-quit` 退出。

### 已验证

- `package-qa-01` 已离线构建。普通 Vite 产物、Electron 可执行文件与两个 Python helper 同包。TypeScript 和 Node 语法检查通过。
- 对包内后端复用了独占租约、并发请求、CRUD、写回执、退出与重连测试。使用 `CALENDAR_QA_BACKEND` 指向包内 `CalendarBackend.exe` 后执行 `node --test --test-name-pattern='one lease' experiments/windows-shell/test-bridge.js`。包内后端另通过 SQLite 启动和一次脚本 Agent 查询。
- 包内窗口探针能启动并拒绝无效 HWND。真实窗口和托盘尚待实机冒烟。

### 后续门槛

- 确立正式档案入口与 Tkinter 互斥，验证迁移同意、备份、旧 JSON / SQLite、DPAPI 凭据、聊天和远程绑定。先用副本测试。
- 在隔离安装中复核原生通知注册、点击与冷暖启动，以及旧开机启动入口的交接。
- 复用现有更新和 Repair 路径，验证包内后端与 DLL 配对、升级中断、恢复及回退。
- 冻结发行包后测量正式安装体积和冷启动。功能性阻断须附复现条件、证据及影响范围。

<a id="upgrade-authority"></a>
### 升级保护阻断与 0.15.0 后端检查点

正式包后端入口为 `_internal/CalendarRuntime/CalendarRuntime.exe --stdio`。隔离 APPDATA 下，新档案使用 SQLite，创建事项后正常关闭管道；第二个写入者被目录租约拒绝，重启后会话已更换，epoch 保持且可读回原事项。实测脚本及合成档案在 `build/phase5/runtime-015/`。这次验证仅覆盖包内后端。

在另一个空的隔离档案内仅放入上述已关闭的有效数据库，保留原文件名，省略权威状态、见证文件及历史 JSON。桌面启动返回 `unrecognized_storage_recovery_required`。相同档案下，升级归档预检放行，无 SQLite 能力声明的模拟安装包进入真实 `updater.main()`，退出码为 0，安装标记被替换，保护备份数为 0，并请求重新启动。数据库 SHA-256 未变。测试使用专用互斥量，替代旧进程等待、日常实例探测、弹窗及末端程序启动。原始结果为 `build/phase5/upgrade-orphan-bd6udcp2/result.json`。

影响范围为无法确认存储权威的异常档案参与更新或共用更新器的修复流程。暂停交付 RC。恢复实施时应在启动更新器前与安装租约内复用桌面档案识别规则；验证异常档案拒绝且安装文件未变，以及正常空档案、历史 JSON、已激活 SQLite 和已发行 0.14.0 更新链的兼容性。5C–5E 余项和真实托盘、通知验收仍待完成。

### 升级保护修复与历史更新器边界

升级预检和安装器租约内分别重新判定档案。历史 JSON 和新目录沿用桌面识别规则；SQLite 校验见证、数据库身份、epoch 及恢复状态。在途迁移、恢复和无法确认权威的目录均拒绝覆盖。Repair 与正常更新共用目标包预检和实际安装器。18 项定向测试通过，覆盖预检之后元数据丢失、残缺见证、安装标记及档案保持、无重启、备份顺序与 Repair。

从发行 EXE 提取并执行 v0.14.0 原始版本检查、摘要校验、staging 和 handoff 代码，在旧安装副本上分别将正常 JSON、SQLite 档案升级至 0.15.0 集成演练包。两次均安装了目标 Electron 及冻结更新器，并验证了对应格式的保护备份。关闭了发布网络访问，重启的 Electron 使用无窗口 Node 模式；最终 RC 的 GUI 启动仍需单独验证。演练包 SHA-256 为 `e558b0f41c5c32d3a561beda8bcb87bb66deb5bae51811c4c81facb76c8d6780`。

异常档案下，旧客户端允许暂存，目标更新器展示拒绝提示。提取同一冻结更新器的安装入口，仅将错误提示重定向到证据，得到返回码 1、安装程序与数据库字节未变。直接运行发行版旧更新器却返回 0、替换程序且未生成备份。目标版本可以保护正常更新和 Repair 的交接，无法更改已分发的独立旧二进制。恢复指引须使用附带新版更新器的已校验目标包，禁止手工调用旧更新器；异常档案应先离线保全并确认存储权威。证据与脚本位于 `build/phase5/upgrade-015-final/` 的 `result.json`、`orphan-result.json`、`handoff.py` 与 `packaged-refusal.py`。实机拒绝对话框的自动关闭未能可靠完成，已清理此次测试进程。

### 正式档案恢复确认与实际写入目标不符（暂停）

升级保护修复提交 `417d3f1` 之后，继续核对同一 0.15.0 集成演练包的正式数据管理入口。在已完成升级的 SQLite 安装副本中，使用复制的合成档案，先创建备份中没有的标记事项，再从 Global 的设置操作进入恢复。安装包的 Electron Main 实际给出的提示是“确认更换当前实验档案？”，按钮为“取消 / 继续”。选择继续后，包内正式后端成功恢复了当前 ACTIVE 档案，重启后标记事项消失。仅替换 Electron 窗口、文件选择和确认对话框，保留包内 Main 操作处理、Bridge、冻结后端、租约、备份和恢复执行。脚本与输出为 `build/phase5/installed-restore-consent/check.cjs`、`result.json`。测试仅涉及隔离副本。

影响是用户可能在认为正在操作实验档案时同意替换正式数据。另经设置页源码核对，选择保留 JSON 的用户只能看见备份和升级按钮，已有后端恢复路径在设置中心缺少入口。最小修正为正式模式显示实际操作、当前目标档案和所选文件，保留默认取消，恢复 JSON 入口；在两种存储权威下分别验证取消与同意。Phase 5 暂停于该数据安全门槛。通知真实注册、最终包验收均未执行。

### SQLite 唯一活动引擎策略评估与恢复确认收口

建议 v0.15.0 RC 维持现有兼容范围，待产品决策后单独实施启动策略。现有正式入口先构造 Runtime、打开档案并启动提醒等服务，再接收 Bridge 握手；设置内的迁移确认已经晚于业务启动。若要求 JSON 用户只能迁移或退出，需要在 Runtime 之前增加只读识别与显式确认，跨确认界面绑定来源摘要、取得独占租约后重新判定，取消或失败均不得启动业务服务。新档及已激活 SQLite 可直接沿用现有入口。按用户提供的信息，两位现用户都已迁移，该门槛本次不会缩短其启动或升级流程。

现有迁移的原 JSON 保护副本与候选库校验、恢复后旧 Pending 永久失效、旧游标拒绝和异常 SQLite 禁止回退均须保留。即使退役活动 JSON，Updater / Repair 在升级旧安装时仍需识别并保护 JSON。保留旧 JSON 导入空 SQLite 及 Format 1 恢复到 SQLite。历史发行链证据继续有效；若实施新策略，需另验已升级安装的首次启动确认、拒绝、来源变化、迁移中断重启、正常激活 SQLite 免迁移，并在同一 RC 重验关键路径。物理清理延期。

正式数据管理现在显示操作、后端核实的目标档案目录及引擎、来源文件和覆盖影响，默认取消；无法核实目标时不提交。保留当前兼容策略时，JSON 设置页亦可打开已有恢复功能。用正式 Main 操作处理、重新冻结的后端、替身原生对话框和两种隔离档案验证：取消后标记事项仍在，确认恢复并重连后标记消失，引擎保持。脚本位于 `build/phase5/consent-policy/check.cjs`。类型检查与 Production renderer 构建通过。最终 RC 仍需真实窗口复核。

### 5C / 5D 集成检查点与 Repair 目标目录阻断

v0.15.0 保留 JSON / SQLite 活动兼容，后续策略已登记 ROADMAP.md。通知回执、点击定位、稍后提醒、托盘自启与独立 Repair 入口已接线。新的离线通知用例覆盖失败回执、重复点击和稍后提醒；隔离 Startup 验证已有同安装脚本转换、开关及保留不明脚本。类型检查、product renderer 构建和 Main/preload 语法检查通过。未执行真实原生注册、点击或登录自启。

本地构建入口为 `build_release.ps1 -ElectronRC`，使用现有构建环境、全新输出目录、普通 Production renderer 以及包内 Runtime、HWND helper、Updater 和 Repair。构建演练 ZIP 的 SHA-256 为 `0fb8a7e27e6f6249001902b24bdea6d14b4339c6b31abe8a7f9f09ca79752548`。本次打包与系统集成编辑有时间重叠，该哈希只标识演练产物，后续须从冻结提交重新构建同一 RC 进行 5E 验收。

**阻断：Repair 将其他应用识别为月历安装。** 在隔离目录创建通用 PyInstaller 布局，仅含 `_internal/` 和模拟应用自己的 `LICENSE`，没有月历主程序或版本标识。Repair 的实际目录选择校验接受该目录。使用演练包中的四个真实程序/元数据文件，走现有 Updater 安装及独占档案租约，结果返回 0，覆盖原 LICENSE，写入月历 EXE 并请求启动。用独立互斥量及空合成档案运行，进程等待、日常实例查询及最终重启由替身处理。未访问真实应用。脚本与前后哈希见 `build/phase5/repair-target-review/probe.py`、`result.json`。

建议在 Repair 选目录和 Updater 实际覆盖前共享目标身份校验，采用可识别的月历程序或历史版本专属安装证据。单独的通用目录不足以授权覆盖。证据不足时提示另选目录或在新目录解压。需覆盖无关目录、旧版主程序损坏但仍有可信发行证据、正常就地升级与同版修复。待定向修复后再冻结包并执行 5E；真实恢复确认框、通知、托盘、二级窗生命周期、最终体积和启动时延仍待最终验收。

### Repair 目标身份修复验收

Repair 选目录、Updater 取得安装锁后及实际覆盖前均复用安装身份校验，通过已发行月历资源的 SHA-256 和配套程序文件识别历史 Tk / Electron 安装。13 项定向回归已通过。同一候选包完成无关目录拒绝且不修改文件或请求重启、v0.14.0 正常升级、主程序损坏修复及同版重装四组验证。成功路径的三个已安装程序哈希与发行候选一致。失败路径执行冻结入口，以替身接收报错和重启请求。证据在 `build/phase5/identity-acceptance/`；候选 ZIP SHA-256 为 `70d8818608e8ec3b289c828963ccdf7f85ff5123a8e048b3e7ee3b42c511046c`。
### 5E 暂停记录 · 候选包保留实验断开入口

Repair 修复检查点为 `67ec510`。静态检查上述 SHA-256 的 ZIP，正式入口使用的 `resources/app/bridge-preload.js` 向 Renderer 暴露 `bridge.disconnect`。`bridge-panel.js` 对 Compact 和 Global 主帧注册并接受此方法，随后直接调用 `bridge.stop()`。`bridge.js` 会关闭包内 Python 子进程的标准输入，使其结束服务并释放档案租约。产品构建屏蔽了实验面板，但保留了该面板使用的后台控制接口。此结论来自实际包文件；未主动中断实例，未观察到提醒漏发或数据损失。

影响范围为正式窗口对共享 Runtime 生命周期的控制。最小修复建议为仅在实验模式暴露并注册诊断专用方法，同时保留正式退出、恢复和重连路径。重建后核对包内 preload 和 Main 两侧并定向回归。等待授权。

本次最终离线回归运行 1,582 项，2 项失败、1 项报错，见 `build/phase5/identity-acceptance/rc-l3.log`。恢复推进时先复核提醒替身、恢复测试的 Journal 保护器和依赖当前月份的日期用例。Modern 首次启动观测已到达 Compact；设置窗探针的选择器未匹配，二级窗生命周期及资源释放尚无验收结论。

经授权，正式 Main 按产品清单隔离六个实验方法（disconnect、resources、day、month、edit、delete）；正式窗口的 preload 禁用同组 API 和夹具日期。保留健康核对、回执、正常退出及恢复。修复后的两种注册表、实验面板生命周期及慢恢复租约共四项离线检查通过。原 L3 三项分别存在通知队列替身、Journal 加密替身不一致及相对日期依赖，调整测试输入后原有业务断言全部通过。下一检查点以冻结源码重建并核对实际包。

### 5E 冻结候选包交付 · 待最终人工验收

源码为 `a81cc98`。沿用 `build/phase5/rc-2b6a40ef1fd84bd8b91e26e5fd04310f/release/` 中的普通 Production 包。ZIP 为 224,425,349 字节，解压文件合计 466,019,493 字节，SHA-256 为 `51315dc58ee107cff26ed51d0236459853c141f5d5e6cbf343b1698764c65617`。独立 Repair 为 18,239,133 字节，SHA-256 为 `b5f400ab073d297667f1504242793065e631ab88d76e8135a56c13efad8ab5ea`。

- 全量 L3 执行于 `67ec510`，共 1,582 项，2 项失败、1 项报错。冻结提交修正测试队列、Journal 保护器及日期锚点，三项定向复验通过。冻结提交另通过正式/实验注册表及生命周期定向检查。包内 Main/preload 与冻结源码一致。未在冻结提交重新运行全量 L3。
- 同一 ZIP 完成 v0.14.0 更新器交接与同版 Repair，安装载荷逐文件一致。包内真实 Runtime 异常退出后，Compact 显示 offline，点击重连取得新会话，恢复可编辑状态，Global 正常打开并退出。记录在 `build/phase5/rc-diagnostic-tests/` 与 `rc-native-acceptance/run-zN1ClO/`。
- Modern、Slate 各连续三轮创建并销毁独立设置窗、聊天窗。每轮关闭后均回到 9 个进程，Compact 的 DOM 事件监听器均为 409。Modern 三轮私有字节依次为 320671744、321179648、316116992；Slate 为 312979456、312922112、312037376。三轮样本仅反映短时回收，逐进程 Working Set 和 Private Bytes 在 `run-79hhbc`、`run-lMVv70`。
- Windows 真实通知一次返回 submitted，AUMID、CLSID、开始菜单快捷方式按“无→有→无”变化，续跑重新核查均不存在。未确认用户实际看到通知或点击定位。真实文件选择与恢复确认框已在升级后的隔离 JSON 档案验证目标、来源、风险文字与取消，取消后档案字节一致（`run-k1dDkm`）。
- Windows 进程冷启动到 Compact 可编辑（同一 ZIP、新合成档案、系统文件缓存未清空、CDP 观测），8 次为 7815、6691、2600、8304、6024、2772、8783、2633 ms，中位数 6357.5 ms。包含后续探针未通过但已到达有效计时终点的运行。
- 托盘创建有日志，自动化未能唯一识别 Explorer 中的隔离图标，菜单点击待人工。其他人工边界为通知视觉/点击定位，以及真实登录自启。当前测试进程均已退出。历史 v0.14.0 更新器的既有异常档案限制仍按上文处理。

人工入口为仓库根目录运行 `./tools/windows_tests/start_phase5_rc.ps1`。该命令验证 ZIP、解压到独立目录并启动合成档案。依次操作托盘“隐藏”“打开 Global”“退出桌面月历”，确认窗口恢复和启动命令返回。真实登录自启需另行安排。正式发布仍待用户授权。

### 最终人工验收及远程绑定阻断

用户确认原 RC 的 12 项人工验收全部通过，包括托盘唤回、通知点击定位和真实登录自启。另行测试发现设备绑定失败。隔离启动器向 Python 子进程传递不可用的 HTTP(S) 代理；用户所见通用异常无法区分代理失败、云端拒绝或本地保存失败。

代码核对另确认一处独立的兼容性缺陷。正式后端默认调用真实激活服务。网络激活返回后，backend.py 再次比较含外观和提醒的全设置版本，变化时直接丢弃返回的 Binding；保存抛错也丢弃该结果。v0.14.0 Tk 保留已激活结果，允许仅重试本地保存。受影响条件是服务器已激活、但本地保存失败或等待期间设置变化；一次性激活码可能已消费。未使用真实码，无法判定本次用户操作是否触发该路径。待批准最小修复：Python 保留待保存结果，按绑定目标与档案身份检查冲突，提供只重试本地保存的具名操作，向 UI 返回脱敏分类错误。更新入口与图标任务保留，统一封板在修复后进行。

新增独立阻断：隔离 JSON 档案中以真实 serve 处理 hello、settingsState、remoteUnbind、health，仅将 AIConfiguration.save 替换为抛出 PermissionError 的写入替身。前两次请求有应答；第 3 次异常逃出 serve，第 4 次健康查询未处理。解绑凭据文件写入失败可终止共享 Runtime。此路径有别于远端已激活后的本地重试；建议仅在解绑边界返回脱敏失败并保留后端，复核保存结果和后续健康查询。待授权。

绑定修复使用 Runtime 内存中的已激活结果与一次会话内的本地保存票据；异常退出丢失未持久化结果，应核对服务端状态，禁止自动再激活。隔离定向用例验证无关外观变更、重复保存、设备与会话冲突。解绑单独验证写入前失败并保留原绑定、后续健康和日期查询、原子替换后报错时重读结果及正常解绑。既有真实 Bridge 帧与替身设置集成回归通过。

### v0.15.0 最终冻结候选包与完整回归交付（2026-12-08）

- **最终产品冻结提交**：`a5ba1d7`（`a5ba1d704a4bc006098d6687d6e8d0a062eab282`）。在 `3840bf7`、`3f8ca91`、`4a8a448`、`dd1c0b4` 基础上合入非破坏性更新检查分离 `058900c` 与设置中心「关于」标题文案收口 `a5ba1d7`：
  - **远程绑定与解绑边界补强**：待保存绑定（`pending_binding`）存续期间允许保存无关的在线兜底检查间隔（`remote_safety_check_minutes`），拒绝直接覆写 `remote_url` / `remote_token` / `remote_enabled` 并在前端锁定对应输入且强制展开绑定卡片，防止误点「应用修改」或切换其他设置导致已消费激活码丢失；解绑在写入前失败时同样保留内存中的待保存票据，且全部异常回执在设置底栏以警示态高亮。
  - **非破坏性更新检查与更新器/Repair 分离**：复用既有 `desktop_calendar/updates/update_manager.py`（`check_for_update`、`is_newer_version`、`download_update`）与 `update_payload.py`（`stage_verified_updater` → `check_archive`），将设置中心「关于 → 检查更新」改为后台非破坏性版本查询：查询及新版本下载、SHA-256 与存储兼容性校验期间，主程序、后台提醒与远程服务保持运行；已是最新版时直接原地提示，发现更高版本时内联展示版本说明与实时下载进度，仅在用户确认「下载并安装更新」且暂存校验通过后，才拉起已验证的 `DesktopCalendarUpdater.exe` 并按「先停服排空 `backendPanel.stop()`、再释放单实例锁 `Local\DesktopCalendarWidgetV2`、最后退出主进程」安全交接；「修复或重装…」独立为次级确认按钮（与托盘「退出并检查更新或修复」共用 `DesktopCalendarRepair.exe`）。设置中心左侧导航及对应页面标题统一收口为「关于」（保留内部 `帮助` 路由标识与全部布局功能不变）。
  - **联网隔离原因核实与显式开关**：全仓排查确认产品代码与包内 `CalendarRuntime.exe`（已封入 `certifi/cacert.pem`）不含任何强制断网或假代理逻辑；此前隔离 RC 中远程绑定失败及 AI 助理显示离线 100% 由 `tools/windows_tests/start_phase5_rc.ps1` 人为注入的 `HTTP_PROXY`/`HTTPS_PROXY=http://127.0.0.1:1` 与 `--disable-background-networking --proxy-server=http://127.0.0.1:1` 所致。现已为该启动脚本增加显式 `-AllowNetwork` 参数（默认仍保持断网代理，开启 `-AllowNetwork` 时继续使用独立安装目录与合成档案，仅解除测试脚本人为设置的网络限制）。
  - **正式图标与产品纯净度收口**：`DesktopCalendar.exe`、`DesktopCalendarUpdater.exe`、`DesktopCalendarRepair.exe` 全语言 PE 图标资源组均已逐帧替换为 `assets/calendar.ico`，所有 Electron `BrowserWindow`（Compact、Global、独立设置窗、独立 AI 窗）显式绑定 `calendar.ico`，独立单文件 `DesktopCalendarRepair.exe` 内嵌 `assets/calendar.ico` 并在 Tk 根窗加载 `iconbitmap`；清除正式包 `index.html` 与独立 AI 窗残留的「实验档案」标题及顶栏 `···` 菜单中的无效「后端诊断」项；将 `v0.15.0` 完整 `CHANGELOG.md` 与更新后的 `README.md` 随包封入。
- **最终 Production 发行产物**（构建目录 `build/phase5/rc-1f12a12349924658bee79e56a9ebd083/release/`）：
  - `DesktopCalendar-win64.zip`：`215,370,643` 字节（约 `205.39 MiB`；解压后共 153 个文件，合计 `459,195,993` 字节 / 约 `437.92 MiB`），SHA-256 为 `bc0163cd87db45eb325ec7105c7790419f037c5fe0497c38b8758f310316a7c9`。
  - 独立 `DesktopCalendarRepair.exe`：`17,201,415` 字节（约 `16.40 MiB`），SHA-256 为 `edbd004e158b7a93b3a806ff22120b900634c13c4dfcc0c128501930cbff6807`。
- **完整 L3 与包内定向验证**：
  - **完整 L3**：在同一冻结提交 `a5ba1d7` 上一次性完整执行 `py -3 tools/run_tests.py --all`，运行 **1,584** 项测试（耗时 `160.820s`），**1,584 通过、0 失败、0 错误、0 跳过**。
  - **前端与 Bridge 回归**：`tsc --noEmit && vite build` 通过；前端离线单测 `14/14` 通过；`test-settings.js` `4/4` 通过；新增 `test_non_destructive_update_check_and_verified_staging` 覆盖断网检查后后端存活、同版不误报、错误版本标签拦截、进度推送与校验暂存。
  - **发行包纯净度、权限与包内 Runtime 验证**：ZIP CRC 校验通过，确认排除 `react-dom/profiling`、`perf002`、`agent_fixture`、`seed.py`、`bench.mjs`、`bridge.html` 及测试脚本，确认封入 `certifi/cacert.pem` 且生产 `settings-*.js` 已统一为「关于」；正式 `bridge-panel.js` 注册 64 个受控产品路由（新增 `checkUpdate` 与 `installUpdate`），完全隔离 `disconnect` / `resources` / `day` / `month` / `edit` / `delete` 六个实验控制口；三个 EXE 的全语言 `RT_GROUP_ICON` / `RT_ICON` 逐帧与 `assets/calendar.ico` 二进制一致，独立 `DesktopCalendarRepair.exe` CArchive 内含 `assets\calendar.ico`，`installation_target()` 与 `stage_verified_updater(DesktopCalendar-win64.zip)` 针对活动 SQLite 档案实测通过；隔离环境下直接拉起包内 `_internal/CalendarRuntime/CalendarRuntime.exe --stdio`，核验 `productVersion="0.15.0"`、默认 `SQLite` 初始化、离线读取包内 `v0.15.0` 更新日志、断网 `checkUpdate` 返回受控错误且 Runtime 会话保持存活、未核验 `stageUpdate` 被拒绝、断网 `remoteBind` 脱敏归类为 `connection`、`remoteUnbind` 后 `health` 与写入正常、以及重启后 `epoch` 保持与事项持久化读回。
- **既有有效证据复用与剩余人工验收入口**：
  - 复用已通过的 v0.14.0 JSON/SQLite 就地升级与异常档案保护、同版 Repair、恢复确认目标展示与跨版本 AI Pending 撤权、PERF-002 原生性能矩阵、本阶段记录的 8 次冷启动（中位数 `6,357.5 ms`）与 Modern/Slate 各 3 轮独立设置窗/聊天窗创建销毁资源回收数据，以及用户已通过的 12 项实机验收与 6 项产品收尾人工验收。
  - **默认离线隔离复验**：`./tools/windows_tests/start_phase5_rc.ps1`（自动校验 `bc0163cd...`，断网代理 + 独立目录 + 合成档案），可验证「设置中心 → 关于 → 检查更新」断网报错时主程序不退出，以及「修复或重装…」确认后唤起 `DesktopCalendarRepair.exe`。
  - **隔离联网人工验收**：`./tools/windows_tests/start_phase5_rc.ps1 -AllowNetwork`（独立安装目录 + 合成档案，仅解除测试脚本人为断网限制），由用户人工执行真实 AI 调用、设备激活绑定、远程查询、事项编辑与解绑，以及在线「检查更新」（当前线上最新 Release 为 `v0.14.0`，预期原地提示已是最新版本 `v0.15.0` 且不退出主程序）。测试全程不触碰生产用户档案、不自动消费激活码。

### 2026-12-12 交接复验暂停 · 共享试发 Schema 条件

基线 b16181e，Carbon 工作树已在 build/phase5/carbon-final/handover.zip 备份校验。隔离测试 test_delivery_and_scheduled_notices_conform_to_proactive_schema 捕获的 test 请求具备 32 位十六进制 ID、private=true、count=0、空 items/actions，省略 is_test。实际失败于 proactiveNotificationRequest.allOf[6]（docs/proactive-notifications-v1.schema.json 第 257 行）。该 if 只用 properties，字段缺席时也成立，then 要求 type=brief。以相同合法公共字段构造最小私密样本，test 使用 32 位 ID，event、ddl、brief 使用 64 位 ID，省略标志时前三者仅失败于此条件，显式 false 均通过，true 仅 brief 通过。未访问线上服务，无法据此判定生产端行为。

建议经授权后协调共享契约维护者，仅在该 if 内增加 required 数组，要求 is_test 存在才判断 true。保持 v0.14.0 线上载荷，保留直接验证共享 Schema。当前未改共享文件或协议。测试夹具已补齐 Windows 事件队列、重启时通知后端及无工作线程替身。QQ 能力不可用及可用跨重启读取用例通过；设置与回执、托盘合成两组 Node 文件合计 6 项通过。完整报文矩阵、异常降级补验、冻结构建、最终 L3 与发行包验收待继续。

已授权修正第 257 行条件，仅在 is_test 存在且为 true 时强制 brief 与空动作。四类报文 × 三种字段状态、实际试发和定时载荷定向测试通过。云端契约维护者须同步同一份 Schema，并用相同三态样本核对校验器，发布前记录云端对应提交。当前仅修改本地共享契约，未部署或调用云端。

## 2026-12-12 · 试发与托盘修复后交付（取代此前候选包）

产品冻结于 `150dec0801e81e217d7c7863e20b4004ca06a409`，完整 L3 通过 1,586 项。Production 包位于 `build/phase5/rc-a4abc935f98f4d778b2e00ab57efa7c8/release/`。

- `DesktopCalendar-win64.zip` 为 224,478,647 字节，SHA-256 `b17fa661da8b5a4c244cc232f383521d16a042f7fbd1701ec4ee548bed7eacdf`。解压 241 个文件，共 466,074,084 字节。
- `DesktopCalendarRepair.exe` 为 18,257,530 字节，SHA-256 `7e9160e2e5317eaca4309e40f2926986044d5e8aaddcb3871413df0d49455932`。
- 使用 `./tools/windows_tests/start_phase5_rc.ps1` 启动隔离档案。仅由用户在联网隔离环境使用 `-AllowNetwork` 复验 QQ 通道、晨间和晚间试发、隐私模式、重启后的能力状态及托盘角标。发布前须确认云端共享契约提交并取得发布授权。

### 验证记录

- QQ 通道测试使用 32 个十六进制字符、manual_test=false、空内容且强制私密。晨晚试发使用 64 个字符、manual_test=true。捕获完整请求并验证共享 Schema，覆盖隐私、简报上下文版本、正常定时事项、DDL 和晨晚简报。替身 404 与 200 分别验证能力不可用、可用及重启读取。Windows 标题及提交语义通过离线验证。
- 共享 Schema 的 Git 原文（LF）SHA-256 为 `bee687e3b3d5daa9a8c990ed5c68b317bfd0b46a9af52a127b751dd210d01d8d`。仅在对应 if 增加 required，四种类型各测缺失、false、true。前两种不触发测试简报限制，true 仅接受符合条件的简报。云端同步后须以相同样本复验。历史云端基线不能证明本次同步。
- Node 设置与回执定向测试共 7 个不同用例通过，覆盖中英文详情与结构化状态的优先级、已提交与已发送、失败与结果未知、托盘状态转换及异常回退。
- 使用 `./build_release.ps1 -ElectronRC` 完成类型检查和 Production 构建。同一源码执行 `tools/run_tests.py --all`，首次仅测试运行器子进程解码报错。改用 PYTHONUTF8=1 统一父子编码后完整重跑，125.923 秒，失败、错误、跳过均为零。日志与核验脚本见 `build/phase5/carbon-final/`。
- 实包核对 ZIP CRC、两份校验文件、版本、证书、更新入口、回执文案、正式脚本逐字节匹配、三个 EXE 图标及独立 Repair 一致性。包内 Bridge 权限测试 2 项通过。隔离启动包内 Runtime 验证 SQLite、初始角标与版本历史，使用实包 ICO 验证 16/20/24/32/48 像素合成。未启动真实桌面，实际 Shell 显示、线上接收与云端部署状态均待人工确认。

## 2026-12-12 · 最终发布验收 GO

用户确认最终 RC 联网人工验收全部通过、云端契约兼容性确认完成，并批准正式发布。此结论取代前文待验状态。云端结论来自用户确认，未提供新的云端提交号，不将历史基线当作本次部署证据。

复核冻结提交 150dec0801e81e217d7c7863e20b4004ca06a409、版本 0.15.0、上节两份发行资产大小和 SHA-256、配套校验文件以及包内 Repair 与独立文件的一致性。沿用同一构建、1,586 项 L3 与人工验收结果。冻结后仅更新验收启动器和文档。包内日志保留编写日期，正式发布日期以 [Release Notes](releases/v0.15.0.md) 为准。
