# Desktop Calendar 桌面表现层迁移可行性调查

**决策建议（2026-12-01）**：建议投入一个独立的 Electron Windows 壳 PoC。现有 Python 业务底座足以支撑原型。正式迁移取决于三项门槛：桌面挂件与 Explorer 的行为一致、所有写入口共用一个可恢复的后端、万级事项下交互更新范围可控。第一项失败且无法接受行为差异时，继续交付现有 Tk 客户端，暂缓正式前端投入。

## 1. 审计基线与运行边界

本地指定工作树 `E:/文稿/Codes/桌面月历`，分支 `main`，HEAD `99a027ed5be632ed9de440ef9fdf322f2ff2bd6f`。初查时相对本地 `origin/main` 跟踪引用各有一个独有提交，已有 `AGENTS.md`、`README.md` 修改。版本源 `version.py` 为 **0.14.0**。正式标签 `2e74883` 到 HEAD 只改变治理文档。本文以当前代码为准；[A4 无窗口组装](architecture/stage-a4-headless-composition.md)解释服务拆分，[历史路线图](architecture/architecture-migration-roadmap.md)及其中 API 草案属于较早阶段。

下文的“代码”表示静态可追溯行为，“历史测量”来自冻结的 PERF-001 记录，“官方支持”指公开 API 的能力。方案、阈值和阶段门槛是工程建议。未在当前机器验证 Electron 与产品的行为等价。遵循[测试指南](testing.md)，本轮仅检查源码、测试定义、提交历史、已有记录和官方资料。

| 资产与证据 | 当前职责、Tk 依赖 | 处置与风险 |
|---|---|---|
| `calendar_core.py` 的 Event、RoutineItem、EventCategory、Store，`habit_schedule.py`、`holiday_data.py` | 无 Tk。Store 持有已加载的领域对象，解析有效日、工作日覆盖、DDL、习惯排程与历史。Core 引入的 desktop_preferences 仅含配置标识和设备偏好 | **Keep**。沿用日期口径，跨日、跳过非工作日与习惯重复分别计算 |
| `event_input.py`、`calendar_event_service.py`、`calendar_mutation_service.py`、`event_commands.py` | 无 Tk。候选规范化、预览、单项/批量提交、事项与辅助变更、共享历史 | **Keep**。维持原有 Undo 适用范围、冲突检测、回执与不确定提交语义 |
| `desktop_calendar/storage/` 的 CalendarRepository、SQLite/JSON、StorageLifecycle、迁移/校验/恢复，`desktop_backup.py` | 权威选择、独占租约、事务和一致备份独立于 GUI。桌面确认和启动错误展示另有适配器 | **Keep** 存储逻辑，**Adapt** 启停。新档 SQLite、旧 JSON 显式升级、已激活档案按既有恢复状态打开 |
| `calendar_runtime.py`、`calendar_executor.py`、`desktop_storage_startup.py` | 两种组装共用 CalendarRuntime。SerialExecutor 不用 Tk；create_desktop_app 和 stop_desktop_storage 管理 Tk 生命周期 | **Decouple** 产品组装。后端线程开、用、关同一个会话，避免多 Store 或提前解锁 |
| `desktop_calendar/assistant/` 的 CalendarChatService、CalendarActionGateway、operation_plan/engine、ChatJournal、llm_provider | 自然语言经 Provider、计划、Pending、确认/校验进入受控业务操作。Gateway 兼容导出 TkDispatcher；该模块本身不 import tkinter，只有桌面注入时才依赖主循环 | **Keep** 服务、模型接口、日志和身份/版本复验。**Replace** calendar_chat_ui 的工作线程回调、弹窗与配置表单 |
| `calendar_chat_http.py`（assistant 下）、`desktop_calendar/remote_{service,transport,channels,interaction,cloud}.py` 等 | 本机聊天适配和出站 Worker 分开；RemoteWorker 共用聊天服务，独立 jobs 台账、绑定与去重；托盘状态通过回调发布 | **Keep** 协议及 Worker，**Adapt** 启停、状态与 UI 通知。继续共用同一 Agent |
| `desktop_calendar/reminders/` 的 ReminderEngine、reminder_rules、notification_dispatch、qq_reminders | 核心计算与投递队列不依赖 Tk；NativeReminderMixin 通过 after、after_idle 驱动 tick、轮询动作、联接 QQ 后端和窗口 | **Decouple** 时钟/投递/激活动作。独立工作循环使用同一 engine，休眠回来复查到期和投递结果 |
| `timeline_model.py`、`calendar_flow_layout.py`、`event_search.py`、`schedule_drag.py` | 月模型、分段与周内排道、搜索索引、无写入的手势预览可独立调用。模型直接读 Store，ScheduleDrag 接收服务式对象 | **Keep** 算法，**Adapt** 成有限区间查询及按日期的预览契约，去掉前端对 Python 对象和指针坐标的依赖 |
| `app.py`、`desktop_calendar/global_view/`、`desktop_calendar/ui/`、habit_ui/bulk_ui/search_palette_ui | 直接依赖 Tk。Compact 月格、议程、DDL 分区、日期详情；Global 的 Flow、Timeline、过滤、搜索定位、批选、右栏与拖动；编辑器、菜单、设置、弹窗及调度 | **Replace** 控件与事件绑定。保留快捷操作、输入定义、语义色和焦点约定。等价验收后 **Retire** DayCell/LogicalCanvas、Tk 专用调度和布局重建路径；封存主题保留源码 |
| win_integration、dpi_utils、tray_icon、global_hotkey、notification_backend、updates、Repair | 有纯 Win32 消息线程、后台 DLL，也有取 Tk HWND、焦点、窗口和对话框的代码 | **Adapt** 原生边界，**Replace** 与 Tk 特有的窗口策略绑定。详见第 5 节 |

**后端具备的能力。** HeadlessRuntime 在业务线程建立一个 Store 和一份 EventCommandHistory。events/mutations 通过 _OwnedService 拷贝参数和结果，再进入同一执行器。query、snapshot、undo、redo 已有入口。网络模型等待在调用方或 HTTP handler，Gateway 才分派短业务操作。排队超时可取消，已开始则返回 execution_uncertain。显式 stop 可等待请求、关闭 Repository、停止执行器。`tests/test_calendar_runtime.py` 已定义独立子进程检查（读空快照后 tkinter/app/win_integration 均未导入），还覆盖并发、未知提交、队列超时、重开与提醒失效。本轮未重跑。

**产品化缺口。** 直接给 HeadlessRuntime 一个文件路径会新建 Store；没传 factory 时 Store 默认用 JSON，文件扩展名不会选择 SQLite。桌面 open_desktop_storage 则先取得目录租约、检查权威标记及恢复审核，再选路径和工厂，恢复时 session.journal_path 还会切换 epoch。应在业务线程复用这段会话打开逻辑，将 session.store/history 交给既有 CalendarRuntime，统一释放顺序。不能同时调用两个独立建 Store 的构造入口。现有 HeadlessRuntime 可显式启动 HTTP、注入通知 backend 并手动 reminder_tick；内部 CalendarRuntime 有 apply_remote，但外层未提供完整的远程启停、QQ 提醒组装和常驻调度。桌面 ChatRuntime 另提供 writable gate（退出、更新、数据操作期间）、模态处理和刷新回调。后端进程必须接回这些写入门禁、恢复后的 ChatJournal、提醒动作队列和 Worker 状态。拆除 TkDispatcher 的兼容导出不构成功能前置条件。

## 2. v0.14 的刷新成本去了哪里

**历史测量。** PERF-001 以 `631fd43` 为优化前产品，`a0bef26` 加入基准，`afcfb35` 调整偏好写入、提醒空闲 tick 和窗口 Configure。随后 `f3814c8` 缩小 Compact 切日刷新，`b41023f` 加入单次月份索引，`6410ef9` 合并 Flow 点击重画，`7964e42` 补 SQLite 重开测试。Slate、300 个合成事项、6 次取中位数：同月切日 **565→189 ms**，Flow 单击 **171→165 ms**，移动 **101→83 ms**，缩放 **694→690 ms**，右栏拖宽 **628→707 ms**。六次操作累计日期格绘制 252→12、控件创建 1,680→480、DDL 重建 6→0、Flow 绘制 12→6。另一个 1,000 事项的 **42 格结果等价**对照中，日期展开 **46,864→490 次**；这个数字衡量月份投影工作量，不能当作每次同月点击的实测成本。最终发布源码未重跑完整性能矩阵。[冻结记录](../PROJECT_STATE.md)

| 操作 | 当前实际路径 | 剩余开销与可迁移部分 |
|---|---|---|
| Compact 同月选日 | CalendarApp.select_day → 旧/新 DayCell.draw → render_agenda(refresh_ddl=False)。相同日期可短路；跨月、跨午夜或超过 DDL 下一变化时间回到 render | 议程 _render_agenda_items 仍销毁子控件，agenda_items_on → events_on 遍历事项，同时查 routines。可以保留局部更新和时间失效条件，将每日议程纳入可见区投影 |
| 换月 | change_month 更新显示年月和选中日后 render；Compact 为固定 6 周调用 Store.month_grid_events 一次。排序后按范围预筛，一次展开候选的有效日，输出按日桶及未完成 DDL 末日集合 | 临时索引生命周期是一次 render。仍需遍历并排序事项。跳过非工作日依赖本地日历覆盖；不能按自然跨度简单裁剪。Global 另由 build_month_timeline 扫描 Store、筛类别、生成分段，再由 build_calendar_flow_layout 排周内轨道 |
| 新建/编辑 | 编辑器 save 整理字段 → build_event_candidate → upsert_event → CalendarEventService / EventCommandHistory → Repository → _refresh_event_change | Compact 遍历可见格，仅对受影响日期或选中变化重新 events_on/has_ddl_on，按标志刷新 DDL 与详情；Global 命中当前月时重建整月模型和活动 Canvas。一个跨日事项仍可能触发多轮扫描 |
| 拖动、伸缩、悬停 | GlobalDragMixin._schedule_press → ScheduleDrag；motion 合并到约 16 ms 的 preview，CanvasOverlay 复用；hover 根据命中区与操作缓存边缘标志；release → drag.finish → commit_event_preview → 服务复验提交 | 预览不写库。跨月翻页、工作日约束和松手重画都要保留。像素命中、光标和逐帧移动留在 renderer，只有有效目标日期改变才需要新业务预览 |
| 切 Global / Compact | enter_global_view、return_to_compact_view 捕获各自几何、隐藏窗口、改变样式、_rebuild_main_ui、恢复并延时 apply_window_mode | 当前模式切换连带控件生命周期；Global 保存 timeline_model/flow layout、画布命中表，不能当跨窗口永久缓存。Web 可以挂载不同视图，共用后端投影 |
| Agent 或远程编辑 | ChatRuntime 注入同一 history、TkDispatcher 和 app._refresh_event_change；Worker 与本机聊天进入同一服务/Gateway，已提交变更更新桌面，Habit 走 refresh_habits → invalidate_reminders + render | Headless 的对应 refresh 目前只失效提醒。需在各入口成功提交后统一发布一次变更，覆盖直接调用服务、Agent、远程及 Undo。不能只监听前端自己的保存响应 |

**渲染与布局的边界。** _schedule_global_render 对活动 Canvas 按模式、尺寸去重并用一个 32 ms after 合并请求；它解决重复调度。_draw_calendar_flow 仍清空 Canvas/header 后重绘。局部手势 overlay、日期格控件及 header item 可复用，议程行和整个 Flow 的图元复用有限。Global 的月份模型与 Compact 桶独立构建；同一事项的有效日、截止日、颜色还能被议程或侧栏重新求值。编辑器直接读分类/提醒配置、类别对话框统计 store.events、窗口方法写偏好、render 同时选取数据和绘制。服务已承担主要提交和校验，UI 仍持有这些展示查询与业务输入准备。

- **直接复用**：工作日/有效日/习惯算法、month_grid_events、TimelineMonth、Flow 分段与排道，以及用于校验投影一致性的旧查询与测试。
- **适配后复用**：EventChange、BatchChange、按影响日期和时间边界失效、先预览后提交、按尺寸合并刷新。投影应返回可序列化的稳定 ID、区间、分段和展示字段；实际缓存由查询层按月份、过滤条件和版本管理。
- **随 Tk 退役**：Tk after 作帧调度、Canvas tags/命中表、逐项 draw、销毁并重建卡片。可见区虚拟化优先用于长议程、Timeline 行和搜索结果；固定 42 格本身无需虚拟化。

## 3. 目标进程、通信与状态

**建议拓扑。** Renderer 通过隔离的 preload 调类型化能力；Main 持有窗口、托盘、快捷键及一个受监管 Python 子进程。Python 复用 CalendarRuntime、串行执行器、Repository、同一个 Agent、RemoteWorker 和 ReminderEngine。隐藏到托盘只隐藏 UI；主动退出才停止生产者并关闭权威会话。通知投递可留在现有 Python 原生后端，用户点击则给 Main 发经过校验的打开事项意图。

| 通道 | 复用、复杂度与延迟来源 | 事件、生命周期、安全与测试 |
|---|---|---|
| 既有 LocalChatHTTP | 已有 ThreadingHTTPServer；适合可选的既有集成。仅 health、会话/历史、消息、Pending 与确认/取消/操作结果。无月份/议程查询、直接编辑、拖动预览或变更订阅；Worker 自有出站传输 | loopback、精确 Host、拒绝 Origin/Sec-Fetch-Site、Bearer（health 例外）、限流和请求体上限。保持现有配置和鉴权。已有回环测试，响应是完整 JSON，Provider 当前 stream=False |
| 扩展专用 loopback API | 能复用服务和 HTTP 经验，仍需新查询/命令契约。额外端口、序列化与连接调度；适合未来有独立客户端需要时 | 推送需另做 SSE 等、鉴权、重连、并发与端口发现；由 Main 代理。可做回环契约测试，不应为浏览器直连放宽原有路由保护 |
| **Main ↔ Python，JSON-RPC over stdio（首选 PoC）** | 两进程父子关系自然，不用发现端口；新写小型双向传输，业务仍走原服务。延迟主要看消息体积、队列与序列化，尚无实测排名 | 每行一条 UTF-8 JSON，有界长度、ID 关联、单一输出队列、日志只到 stderr；通知和未来聊天片段可复用同一通道。父端检测 EOF/退出、子端检测父管道关闭。以子进程夹具测试乱序、断管、背压 |
| Windows Named Pipe | 适合后端独立存活或多个可信宿主重连。双向本机传输；需维护管道实例、帧边界、会话发现，当前无同类业务端口可直接复用 | 需当前用户 ACL、对端验证、拒绝非本地连接及重连协议；用隔离名做 Windows 集成测试。仅在 stdio 生命周期确有不足时启用 |

建议先定义少数有业务意义的查询、预览、提交、Undo 与订阅接口；保持现有 HTTP 和远程协议。Main 仅启动固定安装目录内的配套后端，使用私有继承管道并握手核对协议版本/会话。并发读写统一由 owner 排序，长聊天在业务队列外等待；写入超时用操作 ID 查回执，对缺少持久回执的操作重读当前状态，禁止盲目重放。未来若支持流式文本，独立标记消息序号、批量送 UI，完成/失败和日历提交分别确认。

| 状态 | 权威与更新粒度 |
|---|---|
| 领域 | Python 唯一写入日历。SQLite（或尚未迁移的历史 JSON）、事务、操作回执、Undo、Pending、提醒与配置继续由各自仓储/服务拥有。JS 不访问库或复制工作日、习惯和确认规则 |
| 查询投影 | Python 给当前六周的按日 ID/摘要、DDL 分组、展示所需 Habit 状态和需要的 Flow 周段；大文本/详情按需取。先复用 Python 排道，Web 按视口、字体、滚动算像素位置。日期索引在后端按查询重用；前端仅索引已收到的可见数据 |
| 瞬时交互与偏好 | Renderer 持有选中、悬停、拖动影子、未提交表单与侧栏开合；Main 持有真实窗口可见性、焦点和显示器。需跨启动保留的主题、模式和几何通过既有偏好事务保存。已加载日期的选中/悬停零 IPC |

**变更契约是迁移新增工作。** 从 EventChange.before_dates/after_dates、event_id、ddl_changed 和 BatchChange 的并集生成已提交的受影响 ID/区间。小改发补丁或失效标记，跨周排道重算受影响周；类别、习惯排程、工作日覆盖、恢复、午夜和过滤变化允许扩大失效范围。Repository 的 SnapshotToken 在 SQLite 是持久日历 ID/修订，在 JSON 是会话内代次，两者都不是单项版本。Pending 自身 revision 也另有含义。建议订阅带运行会话 ID、单调消息序号和仓储 token，快照与起始游标在同一 owner 内读取；丢包、重开或恢复时重取可见范围。前端去重和丢弃旧查询结果。现有 Change 类型并未提供完整可重放的全域事件流。

**隔离与故障处理。** Renderer 只加载打包内容，开启 contextIsolation、sandbox，禁用 nodeIntegration，限制导航/新窗口和 CSP。preload 每项能力仅暴露所需字段，Main 校验发送 frame、来源、参数和权限，Python 再校验身份、状态及版本。密钥录入如需满足 Renderer 完全不接触明文，应走独立受信任的凭据输入界面；Renderer 只读“已配置”等状态。DPAPI 解密、模型调用和远程绑定留在 Python。恢复/升级期间暂停写入，等待 Worker、聊天、提醒与执行器退出后关闭库再释放租约；若无法确定保存完成，维持写入阻断。进程重启重新检查权威标记、租约、epoch 与已存在的操作回执，重订阅；不得从前端缓存恢复数据库或静默回退 JSON。Electron 单实例锁之外仍保留与旧客户端互斥和目录租约，更新期间只启用一套更新器并沿用存储兼容检查。[Electron 安全指南](https://www.electronjs.org/docs/latest/tutorial/security)

## 4. Web 表现层选择

建议 Phase 3 暂用 **React + TypeScript**。理由是可将月格、按周条带、长列表行和聊天消息按稳定 ID 划成独立组件，为每类交互建立可检查的渲染计数；团队熟悉 Vue 时，同一试验用 Vue 完全成立。没有本项目三框架对照数据。

| 方案 | 实际实现代价与取舍 |
|---|---|
| React + TS | 按 ID 订阅、稳定 props 与 memo 可限制重画；若把整月或每个聊天片段放入顶层 context，收益会消失。需约束状态所有权，初版只引入实际需要的依赖。[React memo](https://react.dev/reference/react/memo) |
| Vue + TS | 单文件组件结合模板/CSS 适合编辑器和主题；细粒度响应式和稳定 props 适合日期格。大只读投影宜用浅层状态，避免深层代理成本。长列表仍需虚拟化。[Vue 性能指南](https://vuejs.org/guide/best-practices/performance) |
| Svelte + TS | 编译式组件和细粒度状态适合拖动提示及高频局部文本，依赖选择可精简；团队需熟悉代理、衍生值和替换快照的语义。维护风险主要在复杂交互的测试与团队经验。[Svelte 状态模型](https://svelte.dev/docs/svelte/$state) |

三者均可用 CSS Grid、语义变量、Pointer Events 和组件/浏览器测试。比较 AI 辅助开发时，用同一个“拖动跨周事项＋取消”任务检查生成代码的类型、覆盖和依赖数量；当前没有足以量化助手成功率的项目证据。建议自建月格和条带，用现有分段/工作日/DDL 夹具做黄金对照。成品日历能省标准网格与手势工作，但对定制周内排道、溢出日、筛选、共享预览和 Undo 需大量转换。保留 Modern/Slate 的语义色与操作习惯，按 desktop_preferences 读取历史 ID；FA、Glass、Paper 只保留原资源。

## 5. Windows 能力与阻断条件

| 能力 | 当前实现 | 官方支持、适配与风险 |
|---|---|---|
| Compact 桌面层、Win+D | win_integration._desktop_host 枚举含 SHELLDLL_DefView 的顶层宿主，失败取 GetShellWindow。send_to_desktop 退出 topmost，用 GW_HWNDPREV 和 SetWindowPos 插到宿主上方，失败用 HWND_BOTTOM。实际是顶层 Z 序插入，代码未将窗口 SetParent 到 WorkerW | Electron 可取原生 HWND，缺少针对该 Explorer 层级的稳定高层契约。**需 Win32 适配＋实机 PoC**。在 Explorer 重建、连续 Win+D、其他应用覆盖后记录可见性、前台 HWND、鼠标命中，和 Tk 对照 |
| 置顶、暂时交互、后台显示 | apply_window_mode、_activate_desktop_session、失焦延迟归位，模态期间暂停置顶；底层移动使用 NOACTIVATE | setAlwaysOnTop、showInactive 可表达部分行为，回桌面仍需上一行适配。用户主动打开与后台恢复分别验焦点 |
| Alt+Tab、任务栏、无边框、两种模式 | Compact 用 toolwindow 清 appwindow；Global 用 make_frameless_app_window，独立几何、可缩放，最小化到任务栏。切换会重建 shell 内容 | frame:false、skipTaskbar、可缩放和窗口 bounds 有 API；Alt+Tab、owner、最大化拖动、模态返回须实测。PoC 可分别创建两类窗口并保证同一时刻只有目标窗口可交互 |
| 透明与输入 | 当前有窗口 alpha，日格、拖动手柄及空白区有实际鼠标交互。目标路径未发现全窗/逐像素输入穿透开关 | Electron 提供透明窗口及 setIgnoreMouseEvents 等；普通交互保持可点击。窗口级忽略鼠标与透明像素命中是不同契约，后者不列作既有功能 |
| 托盘与快捷键 | TrayIcon 自有隐藏 HWND、消息循环、TaskbarCreated 重注册与可用性探测；global_hotkey 的 RegisterHotKey、prepare/commit/rollback 与旧配置兼容。ApplicationLifecycleMixin 将命令送回 Tk | Main 的 Tray、globalShortcut 可优先替代，注册占用、配置失败回滚、托盘消失时可找回窗口、明确退出释放热键须验。两个宿主不得同时注册 |
| DPI、多屏、几何 | dpi_utils 的 PMv2、DpiManager、work area 和 LogicalCanvas；view_mode 的几何读写通过 dpi_utils 间接依赖 Tk；两个模式分别保存坐标 | Electron screen 提供 DIP、scaleFactor、显示器变更。复用旧配置语义，区分位置和逻辑尺寸、负坐标及 Win32 物理像素。混合缩放拖屏、拔屏重开须验 |
| 通知、休眠、Explorer 生命周期 | notification_backend.WindowsNotificationBackend、native_notifications.WinRTTransport 与原生 DLL 管注册、发送和动作；Tk 轮询激活与 QQ 结果。托盘有 Explorer 恢复代码，未见等价的完整挂件/唤醒保证 | **优先保留原生实现**，打包后验证 AUMID/快捷方式、点击、稍后、冷启动/热激活、去重与隐私。恢复时重新检查 HWND、托盘和提醒时钟；可见投递不能用提交成功替代 |
| 自启、单实例、更新/Repair、凭据 | win_integration 写 Startup/DesktopCalendar.vbs 启动脚本；SingleInstance 用 Local 域命名互斥量。updater、updates/update_storage_guard、repair_launcher（Tk UI）、build_release 管原安装结构；UserProtection 用当前用户 DPAPI | Main 有登录项及 requestSingleInstanceLock API。升级须识别旧自启入口、互斥量和目录租约，避免双启动。保留 DPAPI 用户上下文、旧路径和备份校验；改装载路径、后端/DLL 配对、Repair UI 和恢复流程后方可交付 |

文档确认的是基本窗口、原生句柄、托盘、快捷键和显示器接口。Win+D 对本产品的效果、不同 Windows/Explorer 版本、透明窗口的合成/输入与实际焦点均待实机比较。[Electron 窗口](https://www.electronjs.org/docs/latest/api/base-window) · [屏幕](https://www.electronjs.org/docs/latest/api/screen) · [托盘](https://www.electronjs.org/docs/latest/api/tray) · [全局快捷键](https://www.electronjs.org/docs/latest/api/global-shortcut) · [应用生命周期](https://www.electronjs.org/docs/latest/api/app) · [Microsoft SetWindowPos](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-setwindowpos)

## 6. 对照评测及渐进路线

**同数据、同动作、同终点。** 复用 tools/benchmark_perf001.py 的 seed_synthetic_calendar、PerfCounters 和 tests/test_perf001_regressions.py 的投影/局部刷新断言。现有档是 20/300/1,000 个事项，脚本会创建 Tk 窗口。后续提取固定的合成数据，保留 300 历史对照，增加 100/10,000；双方导入同一份夹具，固定日期、工作日覆盖、习惯、DDL 密度、跨周条带、机器、DPI、窗口和主题。记录版本、冷/热缓存、重复次数和分位数；历史 6 次中位数只作锚点。新测量统一用输入至首个**呈现正确结果的帧**，另记后端提交和应答时间。基准定义差异单列。

| 场景 | 同时采集的指标 | 建议门槛 |
|---|---|---|
| 同月选日、悬停、切月 | P50/P95、整表扫描、有效日展开、组件提交/布局范围、IPC 数/字节 | 热缓存切日与悬停零后端扫描/请求；切月一次范围查询，42 格与旧查询等价 |
| 修改一项、拖动/伸缩、跨周 | 受影响 ID/周、扫描与补丁大小、预览请求数、输入至绘制、P95 帧间隔与掉帧 | 一次提交；局部修改不发全量快照，无关周无需重新排道；高频移动按帧合并，同目标日期不重复求预览 |
| 聊天与远程并发 | 用脚本模拟流式片段和提交，测聊天批次、业务队列等待、选择延迟及丢失/重复更新 | 流式输出期间可继续选日；后台提交在各可见投影恰好体现一次 |
| 常驻成本 | 冷启动到可交互、空闲 CPU、Main/renderer/GPU/Python 等整树私有内存及工作集、跨夜/休眠后的计时器/句柄与内存趋势 | 分开报告基础开销与增长。重复隐藏、唤醒、换月后无持续泄漏；在相同硬件上共同确定可接受的绝对资源预算 |

在 100/1,000/10,000 三档均核对业务摘要；对比原版 P95 与更新范围，先解释退化项再放行。IPC 耗时单列排队、编码、传输、解码，避免把布局或业务等待误判为通道瓶颈。

| 阶段与依赖 | 最小交付及 Go / No-Go |
|---|---|
| 0 调查（本轮） | 审阅当前边界、历史基线和以下门槛，决定是否授权壳实验 |
| 1 Windows Shell，无业务依赖 | 在经授权的独立 Windows 会话用纯色占位窗口、一个可点击区域、托盘、热键和最小 HWND 适配。以 Tk 为对照，记录系统版本、DPI、Z 序/前台、Win+D 两次、Alt+Tab、任务栏最小化、点击短暂前移再归位、切模式、Explorer 重启、休眠恢复、混合 DPI 跨屏及关机清理。重复后挂件仍可找回、普通应用不被抢焦点、无遗留注册才 Go。关键行为无法等价时提交具体差异，由产品决定是否接受 |
| 2 Python Bridge，壳通过后 | 仅隔离 SQLite/旧 JSON 夹具。组合已有租约与执行器，握手、查月、增改一项、Undo、一次 Agent 提交推送；模拟崩溃/断管、重复请求、第二实例、恢复 epoch、退出中请求。重开验证提交至多一次、无双写、未知结果可核对、租约安全释放。提醒/远程使用替身验证调度和停止；任一失败则不接真实档案 |
| 3 月历渲染，依赖版本化查询与事件 | 最小 42 格、日议程、跨周排道、改单项、换月；核对 v0.14 输出与第 6 节计数。千/万事项无选日全量重算、无全库重传，记录主观及帧延迟、常驻预算，确认收益再选定前端栈 |
| 4 分批迁移，依赖 1–3 通过 | 先 Compact 与详情，再编辑器/Habit/DDL、Global Flow/Timeline、搜索批选与拖动，再聊天/提醒设置和其余设置。Modern/Slate 分批验收，逐项对照键盘、焦点、确认、Undo 与偏好恢复。允许切回稳定客户端；同一档案任一时刻只有一个写主 |
| 5 产品集成，依赖功能等价 | 早期即可用合成档演练路径/打包，正式阶段验证一套升级及 Repair、后端/DLL 身份、通知/自启、迁移同意、旧档/凭据/聊天和绑定、更新中断恢复。隔离安装与真实 Windows 验收通过才考虑发布 |
| 6 Tk 退役，依赖发布后可靠性与回退演练 | 必要功能、长期运行和稳定版恢复均验收，再移除活动 Tk 入口/绘制链；历史源码、主题资源和可恢复发布资产按既有治理保留 |

**下一轮只做 Phase 1。** 优先证实 Compact 的桌面层、焦点和恢复组合；这项能力即使业务后端、UI 和通信全部完成也无法补救。壳通过后，先补权威存储会话与提交后变更发布，再迁移控件。日期规则、事务、存储迁移、Agent、Remote Worker 和提醒业务均可沿用。此次未实施 PoC、未进行桌面/Live 操作或性能复测。
