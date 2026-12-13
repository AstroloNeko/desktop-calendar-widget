# Desktop Calendar · Windows Shell Lab

> **M1.3-E 开发分支**　隔离与正式会话均只打开 SQLite。旧 JSON 必须在业务启动前经明确确认升级。设置页仅提供新备份、恢复和向空库导入。早期阶段的双引擎记录留作历史证据。构建和验证见 [M1 架构记录](../../docs/architecture/m1-foundation.md#m13-e)。

M1.2 起本目录同时承载唯一正式主客户端。仓库根目录执行 `./build_release.ps1` 构建 Production，正式入口为 product-main.js 和 product_backend.py。下列实验命令、历史开关和验收包仅用于对应阶段。

**Phase 0–3 均已通过验收。** 以下为 Phase 1 桌面壳的实验记录。基线为 main 的 cbd1fd3、v0.14.0。此目录是单独的 Electron 应用。仅人工启动会创建两个 BrowserWindow（每次显示一个）、托盘图标和临时用户目录。全局热键默认关闭。实验不打开日历档案、不启动 Tk、不连接服务。

## 启动与退出

在准备做 L4 验收的 Windows 会话，从仓库根目录运行：

~~~powershell
Set-Location experiments/windows-shell
npm.cmd start
~~~

同目录的第二个 PowerShell 可以运行下列命令。已有实例收到消息后自行显示或退出；未运行时，stop 不创建窗口。窗口内和托盘都有“退出实验”。Alt+F4 隐藏当前窗口。

~~~powershell
npm.cmd run show
npm.cmd run stop
~~~

新检出项目需要 Node/npm、Windows 的 64 位 Python 3 和项目局部 Electron。在此目录用 npm 安装锁定依赖，然后用本地 install-electron 命令下载二进制。下面两步不打开窗口。helper 默认运行 PATH 上的 python.exe；如需指定，设置当前终端的 SHELL_LAB_PYTHON 为真实 Python 可执行文件绝对路径（不要使用 py 启动器或虚拟环境重定向器，因为 helper 会验证父 PID）。

~~~powershell
$env:electron_config_cache = Join-Path $PWD 'node_modules/.cache/electron'
npm.cmd install --ignore-scripts --no-audit --no-fund --cache=./node_modules/.cache/npm
.\node_modules\.bin\install-electron.cmd
~~~

用户目录与日志为 `%TEMP%\DesktopCalendarShellLab`、`%TEMP%\DesktopCalendarShellLab\shell.jsonl`。日志追加写入，按 start 的 PID/时间划分实验。第二个终端可实时查看：

~~~powershell
Get-Content "$env:TEMP/DesktopCalendarShellLab/shell.jsonl" -Tail 6 -Wait
~~~

## 原生策略与证据

main.js 持有 Compact 和 Global 两个互斥显示的 HWND。Compact 设置 skipTaskbar，初次显示前应用 TOOLWINDOW、清除 APPWINDOW，showInactive 后进入桌面层。Global 是可拖动、可缩放的无边框应用窗。普通点击产生焦点后才允许临时升到普通窗口带顶部；后台归位始终使用 NOACTIVATE。Compact 失焦后约 700 ms 重新检查当前模式、可见性、最小化及焦点。Tk 在复杂弹窗/同进程交互中还会延后复查，本实验只有这两个窗口。主动切回 Compact 或选择托盘“将 Compact 带到前台”会请求焦点。托盘“显示 Compact”仍用于非激活恢复。Compact 可选“切换为普通窗口”关闭失焦归位，两个窗口各有独立置顶开关。实验热键唤起 Global。

win_integration.py 的窗口操作依赖 Tk widget，模块还间接导入 dpi_utils/Tk。window_probe.py 单独移植其中小段 HWND 算法：枚举含 SHELLDLL_DefView 的宿主，找不到则取 GetShellWindow，退出置顶带，按宿主的 GW_HWNDPREV 插入，缺少邻居时退到 HWND_BOTTOM。已恰在目标处则跳过第二次移动。Main 按顺序异步启动短命 Python helper，在 User32 向窗口发消息期间保持消息循环可运行，64 位句柄通过十六进制文本传递，User32 函数声明指针宽度；对原生写操作前复验目标属于父进程。无 SetParent、永久置顶、原生 addon 或业务后端。短命 helper 会增加探针延迟，日志不适合用来估计正式渲染性能。

日志包含模式、窗口 HWND、调用前后前台 HWND、Electron 焦点/可见/最小化、原生可见位、bounds（DIP）、左上角物理坐标、屏幕 ID/缩放和 GetDpiForWindow。native.host/hostSource、hostAbove、above/below 可对照宿主及邻接关系。calls 记录插入目标、标志、返回值及 Win32 错误；查看 error、startup-error 或 tray-error 可区分 helper 启动、原生调用或托盘失败。IsWindowVisible 无法说明窗口是否被遮盖，需配合实际画面。点击“5 秒后记录状态”后可切换到其他应用或按 Win+D，留存桌面稳定后的 snapshot。

## 人工验收单

所有条目初始为 **待验**。在独立测试会话手工操作，记录 Windows 构建、屏幕/DPI、操作序列和日志时间。需要 Tk 对照时使用隔离数据的 v0.14.0 参考实例，与实验分轮观察。仅在已同意的实验会话内操作 Explorer 或休眠。实际通过、失败、可接受差异和未测分别登记。

| 项目 | 操作与判据 |
|---|---|
| P0 1–2 桌面层 | 从其他应用前台启动后观察 Compact。将普通应用盖在挂件上再移开；普通应用能遮住，回到桌面可见且可点击。检查 hostAbove 是否为挂件，记录有无 BOTTOM 回退 |
| P0 3–5 交互/归位 | 点击计数，再点击别的窗口并等待一秒。计数递增，切走后有 blur+700ms，归位前后前台仍是其他应用。隐藏后用托盘“显示 Compact”，检查 showInactive 和还原 Z 序均未抢焦点 |
| P0 6–7 Shell 行为 | 依次人工按两次 Win+D，在显示桌面和恢复后分别记录实际可见性与点击行为，同条件对比 Tk。分别打开 Alt+Tab 和任务栏查看 Compact，检查无独立条目 |
| P0 8–9 Global/切换 | 打开 Global，检查正常激活、任务栏/Alt+Tab、最小化及还原、标题栏拖动和边缘缩放；返回 Compact。手动切换三轮，核对始终只有一个可见窗口、同一对 HWND、焦点返回符合预期 |
| P1 托盘、热键、透明度 | 隐藏/恢复两种模式，点透明度切换并验证按钮仍能命中。确认 Ctrl+Alt+Shift+F11 未分配给其他应用后点击“切换实验热键”，查看注册结果；唤起后再次点击注销。注册失败保留记录。托盘不可用时用 show / stop 命令 |
| P1 显示器 | 如已有不同缩放的两个屏，将窗口拖过边界再切换模式，核对 DIP、物理位置与原生 DPI、文字和可点区域。没有该配置记未测 |
| P1 Explorer / 唤醒 | 在独立会话人工分别重启 Explorer、休眠再恢复，查看 explorer/resume 日志、托盘图标唯一性及失焦 Compact 归位；原先隐藏的窗口应保持隐藏。未收到 TaskbarCreated 也需记录 |
| P0 10 退出 | 通过退出按钮/托盘或 stop 结束。核对 quit 日志、实验 PID 及其子进程退出、图标消失、实验热键释放。无需终止其他进程 |

七项离线替身测试覆盖 Z 序顺序、保持非激活标志、邻居回退、错误与句柄所有权。重验命令为 `python -B -m unittest -v test_window_probe`。GO 要求 P0 全部实机验证；出现明确差异须提交用户决定，关键行为无法实现则 NO-GO。

## 本轮实验记录 · 2026-12-01

使用 Node 24.19.0、npm 11.17.0，项目局部安装 Electron 45.5.0 Windows x64。核对实际 electron.exe 的产品版本、包内 path.txt 及官方 ZIP 与 npm 包附带的 SHA-256 清单，摘要为 `20155c8b8aa5b1f575f3757bdf21490e0bac2f19a65a26ce9ba99bcf9f2c69bd`。main/preload/renderer 均通过 node --check，已核对 HTML 本地资源和动作映射。定向测试 7 项通过、0 失败、0 跳过。未启动实验窗口；P0、P1、退出清理和 Tk 对照均待人工验收。

## 用户实机反馈 · 2026-12-02

- **P0 4（失焦归位）人工通过。** 点击其他应用后，Compact 正常归位，焦点留在被点击的应用。
- **P0 6（连续 Win+D）人工通过。** 连续按两次 Win+D，用户确认 Compact 的可见性和点击行为符合预期。

用户随后确认普通窗口覆盖、Alt+Tab、模式切换、托盘、透明度、拖动缩放和热键唤起 Global 表现正常。点击前移曾观察正常，同时报告 Compact 无法维持普通前台，两个模式缺少置顶。旧日志中点击时 HWND_TOP 成功且目标拥有焦点；这只能证明采样时的状态。已补充前台唤起、普通窗口模式和独立置顶。在这一轮记录时，上述组合仍待实机复验；后续 Phase 1 桌面壳已获接受。

退出核对：4 个实验主 PID 均有 quit 日志，核查时均已退出；该实验路径下的 Electron 进程及窗口 helper 数量均为 0。日志可见热键注册和注销成功；本轮没有为证明退出后可重注册而占用热键，也没有目视检查退出后的托盘。87 条探针均来自同一显示器、scale 2、192 DPI。混合 DPI 尚无跨屏样本；如有不同缩放的两屏，可拖 Global 跨屏查看 scale、native.dpi 与按钮命中。Explorer 重启与休眠按用户决定跳过。

本次仅修改 main.js、preload.js、renderer.js、index.html 和本记录。7 项原生替身测试、主进程窗口层级替身检查和三份 JS 语法检查通过；本轮未启动窗口。

## Phase 2 · Python Backend Bridge

**GO（2026-12-03）**。用户接受 Phase 1 桌面壳作为本轮基线。仍使用上文的 `npm.cmd start`、`npm.cmd run stop`。首次点击“后端实验”才加载独立面板，自动连接。Main 在 `%TEMP%\DesktopCalendarShellLab\bridge-profile` 启动隔离档案；关闭面板可重新打开，点“关闭后端”或退出实验释放目录租约。无需安装新依赖。

| 层 | 入口和职责 |
|---|---|
| Renderer → Main | bridge.html、bridge-renderer.js、bridge-preload.js、bridge-panel.js。仅指定本地页面的主 frame 可以调用命名能力，Main 和 Python 双侧检查参数。窗口启用 sandbox/contextIsolation，Renderer 无 Node 接口。连接、关闭和查回执均通过 Main |
| Main → Python | bridge.js 异步启动 backend.py；固定脚本和实验目录。逐行 UTF-8 JSON-RPC 2.0，最大帧 1 MiB，Main 最多 32 个在途请求。Python 顺序读取命令，业务和提醒进入同一 owner。stderr 独立，fd 1 仅用于协议 |
| Python | desktop_calendar/bridge_runtime.py 复用 HeadlessRuntime 和 CalendarRuntime。open_desktop_storage 在业务线程取得会话；恢复时选用 epoch 对应 ChatJournal。模型、HTTP 和云端通道在默认面板中不启用。提醒由可停止的线程调度，实验投递端不发送系统通知 |

协议版本为 1。方法为 `hello`、`health`、`subscribe`、`month`、`day`、`create`、`edit`、`delete`、`undo`、`receipt`、`shutdown`。month/day 接受 ISO 日期。月份结果用 month_grid_events、TimelineMonth 和 Flow 排道，返回六周日期桶、事项摘要、DDL 日期和分段。日查询用 agenda_items_on。实验写入限于创建（日期和标题）、改标题、按 ID 删除、共享 Undo。

以下为协议形状示例，示例中的会话、修订及事项 ID 用短字符串代指真实值。写操作需原样带回快照的完整 cursor。

~~~json
{"jsonrpc":"2.0","id":7,"method":"day","params":{"date":"2026-12-02"}}
{"jsonrpc":"2.0","id":7,"result":{"cursor":{"session":"run","seq":0,"revision":{"session":"calendar","generation":0},"epoch":"epoch"},"items":[]}}
{"jsonrpc":"2.0","method":"calendar.changed","params":{"cursor":{"session":"run","seq":1,"revision":{"session":"calendar","generation":1},"epoch":"epoch"},"type":"events","operation":"client-op-001","ids":["event-id"],"first":"2026-12-02","last":"2026-12-02","visibleInvalidated":true}}
~~~

请求 ID 在一条管道中关联响应。operation 是独立的业务键；SQLite 将其与档案 epoch 一起记入既有事务回执。Pending revision 仍由原确认协议验证。owner 在工作单元前后比较仓储修订，确定发生提交后才发布通知；可用时带 EventChange/BatchChange 信息，辅助变更按可见范围失效。通知序号属于当前运行会话。输出线程至多缓存 32 条，拥塞时合并为带最新游标的失效通知。写响应与通知可能先后到达。Renderer 先监听，再连接和查询；通知、重连、页面重建或重新获得焦点时重取可见月份与日期，丢弃两份游标不一致或已过期的查询。

排队压力返回 backend_busy。写超时、断管或进程丢失返回 execution_uncertain；UI 显示最近操作 ID，可手动查 SQLite 回执并核对可见数据。旧会话/修订写入被拒，手动重连不重放命令。旧 JSON 无持久操作回执，需按当前状态核对。Main 正常关闭 stdin，由后端排空已接收命令、停止生产者、关闭库和租约；异常关闭超过 15 秒才终止自己持有的子进程。实际恢复/权威切换通过原有离线 Lifecycle 完成，面板不提供迁移或恢复命令。

**人工验收**：点击“后端实验”，确认协议 1 和 sqlite；创建一个测试事项，修改标题、删除、撤销，核对当天列表与变更序号。关闭面板再打开应读回同一事项；关闭后端再连接应保留数据并更换运行会话 ID。用 stop 退出整个实验后重新启动，确认同一实验档案可以重新取得租约。2026-12-03 用户确认上述人工验收全部通过。

**离线重验**，从仓库根目录执行：

~~~powershell
python -B tools/run_tests.py -p test_bridge_runtime.py -p test_calendar_runtime.py
node --test --test-timeout=30000 experiments/windows-shell/test-bridge.js
~~~

测试使用临时目录、脚本模型、本机回环 HTTP、替身远端传输和窗口替身。SQLite 初始化/恢复在 Windows 需要允许临时目录内的 NTFS 硬链接。

2026-12-03 最终复验：Python Runtime/Bridge 37 项通过，Node/Python 管道与 Main IPC 6 项通过，两组均为 0 失败、0 跳过。实验后端还限制业务等待队列为 32 项，超额任务在执行前被拒绝。提交期间终止子进程后重开，事项和回执均不存在；提交后、响应前终止，重开只见一项及对应回执。脚本 Agent 的 propose_events、回环 HTTP 的修改及 Undo 均进入共享变更流。Phase 2 窗口验收见上方用户确认记录。

## Phase 3 · Web 月历

从仓库根目录启动普通实验档案，再从壳窗口打开“后端实验”即可对同一档案做跨入口操作。关闭月历只关闭该视图。退出整个实验使用壳上的“退出实验”，或执行 stop。

~~~powershell
npm.cmd --prefix experiments/windows-shell run calendar
npm.cmd --prefix experiments/windows-shell run stop
~~~

人工性能验收使用独立规模档案。将以下 10000 替换为 100、300 或 1000 即可切换规模。seed 仅在首次运行时执行，目标已存在会拒绝覆盖。档案位于 `%TEMP%\DesktopCalendarShellLab-Render-10000\bridge-profile`，实验退出后保留。普通档案继续使用原 Phase 2 路径。

~~~powershell
cd experiments/windows-shell
python -I -B calendar/seed.py 10000
npm.cmd run calendar -- --fixture=10000
npm.cmd run stop -- --fixture=10000
~~~

1. 规模档案打开 2026 年 8 月。核对 42 格、选中日期、跨日摘要、截止标志、工作日习惯和议程翻页。试上月、下月、今天和手动跳月。
2. 在月历新增、改名、删除并撤销一个测试事项。在后端面板对同日事项改名，观察月历自动更新。后端断开时月历应清除可写快照。点击“刷新 / 重连”，再关闭和重开月历，核对持久化结果。
3. 对全新启动的规模档案点击“测量切日与空闲资源”。保持窗口可见，等待测量完成。它做 30 次切日、6 次往返切月、对一个临时事项做 6 次改名并删除，最后静置 3 秒。直接复制窗口底部 JSON。Electron 明细按 PID 和进程类型报告工作集（KiB）与 CPU，Python 使用本进程工作集与 CPU 时间差。首屏同时报告 Renderer 导航起点至首次月历提交和 Main 进程已运行时间。已运行的壳再次打开视图只能测热宿主。退出使用相同 fixture 参数。

### 实现及离线证据

入口位于 calendar/。使用 React / React DOM 19.3.1、TypeScript 7.0.2、Vite 8.4.1、React 类型和现有 Electron 45.5.0。锁文件固定实验局部依赖。Vite 生成静态文件；Electron 用受控 preload 加载本地构建。生产 profiling 构建启用 React Profiler。日历、调试面板共享一个受租约保护的 Python Runtime；写入沿用原有 CRUD / Undo / 回执。Python 提供有效日期、截止日、颜色、习惯完成状态和并列顺序。日期格最多两条摘要，议程每页 16 项。

`renderMonth` 每页最多 128 条当前六周记录，整批核对同一游标。已提交的单事项通知通过 `renderEvent` 取得一条最新投影及在受影响日期的插入位置。旧日期来自现有索引。连续游标才可应用补丁；批量失效、缺号或会话/epoch 变化重读当前可见月份。断线清空快照，异步请求编号阻止过期响应覆盖界面。React 挂载期注册一组通知和一个本地午夜定时器，卸载时清理。只缓存一个月。默认页面没有持续请求或动画。

无窗口基准用真实 Python、SQLite、私有 stdio 及生产 React 构建，使用 CDP 替代 Electron IPC，独立 Chrome headless 绘制页面。夹具沿用 PERF-001 的活动月集中度、历史日期、持续天数、DDL 及工作日分布，另加一个有完成记录的习惯。下表耗时为 ms，交互终点是提交后两次 requestAnimationFrame 的绘制机会。工作集取 3 秒空闲末次采样。

| 事项 | 切日 P50 / P95 | 切月 P50 / P95 | 改名 P50 / P95 | 首屏提交 | DOM 元素 | Python 工作集 KiB |
|---:|---:|---:|---:|---:|---:|---:|
| 100 | 16.7 / 16.8 | 25.3 / 33.9 | 49.8 / 51.6 | 600.7 | 241 | 34428 |
| 300 | 16.7 / 16.8 | 16.6 / 16.7 | 33.3 / 33.5 | 641.2 | 305 | 35096 |
| 1000 | 16.6 / 16.8 | 25.0 / 33.3 | 49.9 / 50.1 | 715.3 | 371 | 35856 |
| 10000 | 16.6 / 16.8 | 88.9 / 265.6 | 133.3 / 141.7 | 1596.1 | 374 | 49756 |

各档 30 次切日均产生 0 次业务 IPC、0 次扫描/日期展开/月投影、60 个日期格提交、30 次议程提交、270 条 MutationObserver 记录。React Profiler 累计渲染时间依次为 12.4、17.2、18.9、19.9 ms。DOM 记录、React 提交与屏幕实际重绘是不同指标。6 次改名各有 6 次单事项补充查询、6 次日期展开、0 次月投影、6 个日期格及 6 次议程提交。这里的扫描与展开计数只覆盖显示投影，业务写入仍有仓储校验和历史开销。

六次切月（8 月与 9 月各三次）各档均产生 6 次投影扫描；依次展开 201、624、2097、20949 次，有效分页请求 6、6、12、93 次。万项下，六次切月累计 Python 投影函数 537.5 ms，Renderer 观测的查询往返 922.4 ms（包括 Python、序列化和测试传输）。六次单事项编辑的补充查询累计 Python 1.0 ms，查询往返 8.4 ms；包含六次写入、通知、补查和资源采样的管道窗口共上行 2934 字节、下行 6258 字节。四档 Python 的 3 秒空闲 CPU 差值均为 0，短样本受系统采样粒度影响。

历史 Tk 的 300 项切日中位数 565→189 ms、另一千项夹具一次 42 格投影展开 46864→490 次各有独立口径。本次千项 8 月首次投影展开 490 次（累计 2594 减去往返六个月的 2097 及新增和六次改名的 7）。两者可核对业务路径与数量级，不能据此推算整机加速倍数。用户确认真实 Electron 人工验收通过，未发现阻断问题。Phase 3 结论为 **GO**。上表保留原无窗口测量口径，本次人工确认未提供新的量化数据。万项档案的切月、单事项写入及冷启动延迟列为后续性能优化候选。

离线重跑，从仓库根目录执行。bench 使用安装的 Chrome，或由 CHROME_PATH 指向已有 Chrome/Edge 可执行文件。每档创建并清理自己的临时 SQLite 和浏览器档案。每行输出一份 JSON，可重定向保存。

~~~powershell
npm.cmd --prefix experiments/windows-shell/calendar run build
node --test experiments/windows-shell/calendar/model.test.mjs
python -B tools/run_tests.py -p test_bridge_projection.py -p test_bridge_runtime.py -p test_calendar_runtime.py
node --test --test-timeout=30000 experiments/windows-shell/test-bridge.js
node experiments/windows-shell/calendar/bench.mjs
~~~

## Phase 4A · Compact

**GO**。用户已完成真实 Electron 人工验收，未发现重大功能性 Bug；视觉表现阶段性接受，后续统一精修。从仓库根目录启动和退出，使用已有 Electron、锁定的前端依赖和隔离的 bridge-profile。若同一实验档案的旧诊断壳仍在运行，先从其菜单退出，再启动 Compact。托盘隐藏、切换窗口或关闭调试面板均保留同一后端会话。

~~~powershell
npm.cmd --prefix experiments/windows-shell run compact
npm.cmd --prefix experiments/windows-shell run stop
~~~

| Tk Compact 的依据 | 本轮对应实现 |
| --- | --- |
| app.py 的标题栏、月份导航和 DayCell | 原 Compact HWND 内加载现有 React 工程；标题栏拖动、前后月、今天、滚轮和 PgUp/PgDn，固定六周、选中日、当日、跨日摘要和截止标记。CSS Grid 取代 Tk Canvas 坐标绘制 |
| main_region_visibility、toggle_agenda、quick_add | 临近截止、快速添加、议程折叠栏、当日事项及后续截止依次排列。收起时保留前三区。新增可选类型、颜色，已有改标题、删除和共享 Undo |
| grouped_ddl_events、agenda_items_on 和主题注册表 | Python 提供 DDL 分组、下一次进入 24 小时分区的时刻、习惯状态、事项排序及历史主题解析。每组展示前四项和总数。日期格最多两条摘要，议程按 16 项翻页 |
| Compact 的 372 宽、展开 548 / 收起 405 高及窗口偏好 | 作为初始 DIP 尺寸，可拖动缩放。位置、窗口大小、图层与透明度在正常退出时写入隔离档案旁的 compact-window.json。主题和议程开合沿用档案默认值；本窗口的选择保存在实验 userData 的浏览器存储 |
| ThemeButton、Canvas、Tk 专属布局及计时重画 | 共用语义 HTML 控件、日期格和议程组件。主题通过 CSS Variables 切换，事项颜色来自业务数据。Web 采用原生焦点、滚动、分页及表单，视觉间距和文字省略与 Tk 有差异 |
| 完整功能入口 | 完整事项、DDL 和习惯编辑器留待 4C，AI 助理留待 4D，完整设置与远端管理留待 4E。托盘中的 Global 仍是壳诊断窗口 |

前端仍在 calendar/。app.tsx 组装视图，model.ts 维护游标与单月缓存，calendar-components.tsx 共用日期格和议程，compact.tsx 管理窗口菜单与 DDL 区，compact.css 定义活跃主题和响应式布局。性能测量代码 measure.ts 在启动诊断测量时加载。Main 仅向已绑定窗口的本地页面主帧开放 Bridge；原 Python 写入、回执和租约路径继续生效。万项切月、写入和冷启动仍列在后续性能候选中。

**人工验收顺序**

1. 拖动标题栏，缩放窗口，分别切到 Modern 和 Slate；检查标题栏、文本、焦点、今日/选中日、跨日与事项自定义颜色。
2. 在目标日期快速新增普通事项与 DDL，改标题、删除和撤销。收起及展开日程，核对快速添加、临近截止和当日议程。可从菜单打开后端诊断面板验证另一入口的变更。
3. 切换月份与日期。需要已填充样本时，按 Phase 3 的 seed 步骤准备独立规模档案，启动和退出命令均附加 `-- --fixture=10000`。
4. 用另一普通窗口覆盖挂件，点击挂件再失焦，检查桌面归位、普通模式和置顶。隐藏到托盘并唤回，退出重开后核对窗口偏好。

离线验证使用 372 DIP 宽、1.5 倍缩放的无窗口 Chrome，检查 Modern/Slate 强调色、折叠、快速输入保留和页面横向溢出。最终万项样本 30 次切日 P50/P95 为 16.7/16.8 ms，业务 IPC 为零；60 个日期格与 30 次议程提交。6 次单日改标题只补查 6 个事项、展开 6 次有效日期，未重建月份。实际窗口验收结论见本节开头。

~~~powershell
node experiments/windows-shell/calendar/bench.mjs --compact 10000
~~~

## Phase 4B · Global 工作台

**GO**。用户已完成真实 Electron 人工验收，未发现重大功能性问题。视觉差异留待 Phase 4G。沿用 Phase 4A 的隔离启动方式。在 Compact 的“···”菜单选择“打开 Global 工作台”，或从托盘打开 Global。在 Global 标题栏选择“返回 Compact”。这两个入口使用原有的两个 BrowserWindow 和同一个 Python 子进程。退出整套实验使用 stop 命令。

~~~powershell
npm.cmd --prefix experiments/windows-shell run compact
npm.cmd --prefix experiments/windows-shell run stop
~~~

| Tk 工作台中的行为 | 本轮 Web 实现 |
| --- | --- |
| GlobalHeader、GlobalSidebar、Flow 和 Timeline 切换 | 标题栏保留切窗、置顶和隐藏；工具栏切月、回今天、切换三个视图。两窗口独立保存几何与置顶；隐藏窗口卸载业务视图并释放订阅，再显示时按新快照恢复 |
| 月格和当日日程 | 复用六周 View、Day 和 Agenda。日期与事项分开选择，右栏展示日程、选中事项和可用的写入入口 |
| TimelineMonth、CalendarFlowLayout | Python 处理有效日期、工作日中断、月界、跨周分段、占道及折叠风险。Flow 显示可见三道及每日隐藏计数；连续单事项提交仅展开该事项、重排旧/新有效日期涉及的周。序号缺口或会话变化重建可见月份 |
| 时间轴固定名称列、按事项排序、日期滚动 | CSS 固定名称列与可横滚日期轴，显示连续有效日期段和 DDL，每页最多 32 个事项。分页代替 Tk Canvas 的滚动行窗口 |
| 分类栏、搜索定位 | 分类多选收纳到工具栏。显式搜索复用 EventSearchIndex，每次最多 20 个事项及日期导航结果，可跨月并临时显示被过滤的目标。完整命令面板、编辑对话框和批量操作尚未迁移 |
| 右侧详情、拖宽和窄窗布局 | 宽窗停靠，窄窗堆叠。分隔条支持指针及方向键。拖动更新 CSS 变量，释放时沿 Store.save_preferences 保存宽度；支持折叠、快速新增、改名、删除和 Undo。AI 侧栏及复杂编辑留待后续阶段 |

Bridge 新增 workspace（按月、视图、分类、分页和可选目标定位）、workspaceState、workspaceSearch、setDisplay 和 setSidebar。偏好写入校验游标；仅表现偏好变化时推进现有游标。业务写入沿用已有服务和回执。显示模块按需加载，工作台缓存一个期间和筛选组合，搜索仅在提交时构建索引。

300 项 Slate 合成夹具使用无窗口 Chrome、真实 Python/SQLite 和测试传输。10 次 Flow 单击、改变视口、侧栏拖动期间均为零业务查询和零 Python 排道；拖动释放后 1 次偏好写入。10 次同月切日零业务 IPC，原有 42 个日期格 DOM 节点保留，选中属性共变化 20 次。Timeline 首页面 32 行。3 轮隐藏/恢复后每轮监听器数量均为 0/1，Python PID 保持一致。历史 Tk PERF-001 的 165 / 690 / 707 ms 采用其他计时边界，不作倍数比较。

**实机验收**：在两个主题下切换 Compact / Global，检查任务栏、Alt+Tab、置顶、焦点和重开后的各自几何；在月历切日，在 Flow 点击跨周块，在 Timeline 翻页、横滚并选择事项；用分类与搜索定位，核对右栏日期、标题、DDL 和自定义颜色。尝试拖宽、折叠、缩窄窗口及改名/撤销，再从另一窗口核对更新。专项视觉精修留待 UI Polish Sprint。

~~~powershell
node experiments/windows-shell/calendar/bench.mjs --global 300
~~~

## Phase 4C · 事项编辑与交互

**GO**。用户已完成 4C 与 4D 联合人工验收。以下测量来自隔离合成档案。

| 单元 | 实现与使用方式 |
| --- | --- |
| 4C-1 事项与 DDL | Compact 和 Global 共用按需加载的编辑器。支持起止日或持续天数、工作日、时间、性质、末日 DDL、完成状态、提醒、备注、分类、继承色与自定义色。保存副本会分配新 ID。快速新增与完整保存共用 Python 事项服务及命令历史。 |
| 4C-1 习惯与分类 | 清单可新建、编辑、停用和删除习惯或待办，支持日、周、月、年周期与间隔、结束日、工作日、提醒、当日打卡及历史分页。分类可新增、改名、改色与删除。沿用 Tk 的历史语义，习惯编辑可撤销，打卡和习惯删除不进入历史，分类变更清空已有历史。 |
| 4C-2 排期与多选 | Flow 和 Timeline 可移动事项，拖真正的左右端点可调整范围，Esc 取消。Flow 空白区可拖出日期范围后新建。Ctrl 点选、Shift 范围选择，批量完成、取消完成、改分类、平移或删除各自提交为一个命令。右键提供编辑、完成、推迟及删除等操作。Ctrl+Z 撤销，Ctrl+Y 或 Ctrl+Shift+Z 重做。 |

**业务边界**　Bridge 通过 `editorRead` 提供带游标的编辑快照和分页清单；新增具名写入 `saveEvent`、`saveRoutine`、`completeRoutine`、`deleteRoutine`、`saveCategory`、`deleteCategory`、`bulkEvents`、`commitSchedule` 和 `redo`。拖动时只显示本地目标日期，有效释放时通过 `previewSchedule` 和 `ScheduleDrag` 预检，并在同一游标下重新校验提交。SQLite 回执与写入同事务，结果未知时按操作号和档案 epoch 核对。编辑冲突需重新打开表单。

**定向验证**　TypeScript 检查和 Vite 生产构建通过。编辑器 Bridge 契约 5 项、辅助事务 32 项、排期拖拽 20 项、批量失败路径 3 项、前端模型 5 项、客户端回执与预检 2 项、模拟窗口 Main IPC 1 项均通过。覆盖 DDL 副本、分类继承色、打卡历史、批量回滚、共享 Undo / Redo、跨窗口可见性及过期写入拒绝。

| 300 项 Slate 无窗口夹具 | 最终构建实测 |
| --- | --- |
| 拖动、取消、有效释放 | 每次手势 16 次移动，移动和取消均为 0 业务 IPC；有效释放 1 次预检、1 次提交、1 次事项补丁、0 次整月重载。隐藏后业务变更订阅为 0。 |
| Global 既有交互 | 10 次 Flow 单击、10 次同月切日、窗口缩放与侧栏拖宽期间均为 0 业务查询；释放侧栏写 1 次偏好。Timeline 渲染 32 行，3 次隐藏 / 恢复后子进程 PID 保持一致。 |

**人工验收**　从仓库根目录启动实验，完成后从另一终端退出。

~~~powershell
npm.cmd --prefix experiments/windows-shell run compact
npm.cmd --prefix experiments/windows-shell run stop
~~~

1. 在 Compact 新建分类，再创建有时间、提醒、备注和自定义颜色的跨日事项。切到 Global 核对字段，另存副本并改为 DDL，核对原事项。
2. 新建每周习惯，在有效日打卡、查看历史、取消打卡。修改周期后核对历史记录。编辑分类颜色，核对继承色与自定义色。
3. 在 Flow 和 Timeline 分别拖动事项中部和真实端点，跨周移动并检查跳过非工作日的结束日期。拖到一半按 Esc，核对日期与历史。
4. 多选两项，整批平移或删除。用一次撤销恢复两项，再重做。切回 Compact 检查同步，在输入框中检查文本撤销和保存快捷键。
5. 在 Modern 和 Slate 下检查弹窗可读、关闭后焦点可用、标题栏与排期拖拽互不干扰。退出实验。

编辑器使用 HTML 表单和分页清单，排期预览显示指向的目标日期，最终有效范围由 Python 确定。既有工作台 CSS 仍有固定像素间距和尺寸，归入 Phase 4G 定向整理。原生材质另行验收。

## Phase 4D · Calendar Agent

**4C、4D 均为 GO，用户已确认联合人工验收通过。** Global 右栏可以在日程详情与 AI 助理之间切换。右栏的「独立窗口」打开同一对话，Compact 菜单也提供助理入口。独立窗口和侧栏共用聊天组件，均可输入、选择候选、核对操作预览、确认、取消、翻页、新建或清除对话。消息以纯文本显示，每页最多 20 条。模型按现有 Provider 的完整响应返回。

**通信与恢复**　具名接口 `agentState`、`agentSend`、`agentSelect`、`agentConfirm`、`agentCancel`、`agentNew`、`agentClear`、`agentResult` 复用同一 Python 服务。聊天状态由独立通知同步，日历继续消费事务提交后的变更。确认绑定会话版本、操作号和 Pending 修订。发送中断时可以重连并按请求号或操作号核对原回执；结果未知时请先核对档案，避免重复发送。

**离线验证**　3 项 Python Bridge 测试覆盖自然语言创建和修改、候选选择、取消、重复确认、历史恢复、单事项补丁，以及模型等待期间的日历查询和写入。另有 1 项候选快照过期测试、3 项聊天客户端测试及 1 项模拟 Electron Main IPC 测试通过。TypeScript 检查和 Vite 生产构建通过。300 项无窗口夹具保留 32 行 Timeline；收到两条聊天消息期间，工作台中心 DOM 变更 0 次、日历请求 0 次，隐藏后聊天监听器为 0。真实窗口验收结果见本节阶段结论。

### 4C 与 4D 联合人工验收

从仓库根目录运行以下命令。第一条构建并启动，第二条可在另一终端退出。此入口使用固定模型回复和隔离档案，数据保存在 `%TEMP%\DesktopCalendarShellLab-Agent`，窗口日志为该目录的 `shell.jsonl`。重启可继续核对同一份实验历史。

```powershell
npm.cmd --prefix experiments/windows-shell run agent
npm.cmd --prefix experiments/windows-shell run agent:stop
```

1. 在 Compact 创建分类和有时间、备注、颜色的跨日事项。在 Global 核对、另存为 DDL，再建每周习惯并打卡，核对历史与取消打卡。
2. 在 Flow 和 Timeline 移动事项、调整端点，并试一次 Esc 取消。多选两项，批量移动或删除，一次撤销、重做后切回 Compact 核对。
3. 打开 Global 的 AI 侧栏，发送「今天新增验收会议」。核对当天事项，再点「独立窗口」，检查同一对话。发送「查询今天的事项」，切换日程右栏、拖宽侧栏，随后重新打开聊天核对历史。
4. 在当天用编辑器再创建一项同名「验收会议」，发送「把今天的验收会议改到16:00」，从候选中选择一项。核对只有目标事项变更。发送「删除今天的验收会议」，选择目标后在另一窗口取消；重新发起并按预览完成确认，核对只删除一次。
5. 发送「模拟模型超时」，核对模型错误和日历内容。关闭独立窗口并重新唤起，检查历史、Pending 和焦点；默认助理快捷键为 Ctrl+Alt+J，如已被占用可用菜单打开。新建对话，核对清除指定对话的范围。
6. 在 Modern 和 Slate 检查两种窗口的可读性与输入焦点。用退出命令结束实验，再启动核对保留的历史，最后退出。

## Phase 4E · 设置中心与外围功能

**GO**。用户已完成 4E 真实 Electron 人工验收，全部通过。下列数字来自离线夹具。

| 旧版入口 | Web 客户端入口与边界 |
| --- | --- |
| 外观、窗口与快捷键 | Compact、Global 的「设置」。可保存 Modern / Slate、透明度、置顶、日程区、节假日，以及全局和窗口内快捷键。Python 校验并持久化，系统快捷键先预留、保存成功后切换。Tk 使用固定字体，Web 继续使用现有主题字体。日期页可设置选中日期或日期范围的正常、请假、假日状态。 |
| 后台与提醒 | 同一个 ReminderEngine 随 Runtime 调度，日历窗口隐藏后继续运行。可设置通道、隐私、提前天数、合并和早晚简报，预览简报、试发、分页查看提醒及取消稍后提醒。单事项规则继续在 4C 事项编辑器修改。试发结果按通道回执更新；等待回执时调度器最多每秒检查一次。 |
| AI 与 QQ / 微信 | Provider、模型地址和参数、密钥录入和移除、本机 API 和 Token 复制、自动绑定、手动 Worker Token、解绑、服务启停、公共健康检查、队列检查和最近处理记录。通道沿用现有 Worker 与云端协商；设备绑定与模型测试使用独立工作线程。 |
| 搜索、快捷命令、未来 7 天与全部 DDL | 两个视图都可打开「搜索 / 命令」，默认 Ctrl+K。支持 Python 的事项匹配、日期导航和七个快捷命令。普通搜索最多 20 条事项，周清单和 DDL 每页 32 条。选择事项可定位日期并打开现有编辑器。「设置 → 帮助」含操作说明和本地版本记录。 |
| 数据管理 | 可查看权威存储类型，在 Main 文件对话框选择新备份或待恢复文件。恢复确认后停服务、释放租约、由 StorageLifecycle 重新取租约并校验已审阅文件摘要，随后重新打开档案。旧 JSON 档案可先备份并明确升级；Web 的替换恢复面向已激活的 SQLite 档案，原始 JSON 导入要求当前库为空。 |
| 跨阶段边界 | 事项、分类、Habit、DDL、批量命令和 Agent 沿用 4C / 4D。开机启动、真实 Windows 通知、点击激活、正式档案接管、安装与更新依赖 Phase 5。FA / Glass / Paper 继续封存。 |

**数据与凭据。** 普通设置快照只返回密钥是否已配置。已保存的 API Key、Worker Token 和本机 API Token 均不会明文回传 Renderer。本机 Token 只在用户点击复制后由 Main 写入系统剪贴板。备份继续使用原有容器，AI 凭据和聊天记录独立保存。结果未知的写入需重新核对档案。设置保存使用版本校验，恢复后旧游标、Pending 与操作回执按原有会话和 epoch 规则失效。

**已执行的离线检查。** TypeScript 检查和 Vite 生产构建通过。3 项设置端到端及快捷键测试覆盖隔离 SQLite 与旧 JSON、配置重开、日期状态、密钥投影、设备绑定启停、替身通道回执、保留原文件和快捷键冲突回滚。另有 2 项 Node 租约 / Main IPC 回归和 3 项 Python 定向回归通过，覆盖调度器与 Worker 同一业务线程、提醒去重、恢复后的旧状态拒绝。300 项无窗口夹具中 Timeline 显示 32 行，远程状态通知与提醒设置保存期间日历查询、工作台中心 DOM 变更均为 0 次，隐藏后展示层监听器为 0。延迟返回的旧搜索结果未覆盖新结果。

### 人工验收

从仓库根目录启动，退出命令可在另一终端执行。此入口复用 `%TEMP%\DesktopCalendarShellLab-Agent` 实验档案；需要替换恢复时应先为其中要保留的数据创建备份。模型、远程传输和 Windows 通知均使用替身。

```powershell
npm.cmd --prefix experiments/windows-shell run agent
npm.cmd --prefix experiments/windows-shell run agent:stop
```

1. 分别从 Compact、Global 打开设置。切换主题、透明度、节假日与置顶，保存后重开；检查两个窗口的位置、快捷键冲突提示和原快捷键是否仍可用。
2. 选一个实验日期，设为请假，再改回正常。用 Ctrl+K 搜索事项、日期及命令，检查定位、编辑器、未来 7 天与 DDL 列表。
3. 在提醒页修改并保存提前时间；预览晨间或晚间简报，试发 Windows 替身通知后查看回执。隐藏主窗口并重新唤起，核对提醒状态。
4. 在 AI 页用虚构字符串测试录入、保存、重开和清除；输入框应保持为空。远程页使用 `https://offline.invalid` 和绑定码 `LAB-4E`，绑定后启用、测试连接、试发 QQ、查看结果，再关闭和解绑。
5. 在数据页创建一个新的 `.dcalbackup`，添加一条临时事项，再选择该备份。先取消恢复并核对事项仍在，再确认恢复并核对原数据、旧编辑会话和聊天上下文。最后用退出命令结束实验。

## Phase 4F · 功能冻结与视觉交接

**GO**。2026-12-05，用户确认 4F 真实 Electron 人工验收全部通过。Antigravity 的 4G 视觉精修以已验收的功能提交 `482419c21e049206cfdbd1945ded9f3c0a236263` 为基线。Gemini 的 `DesktopCalendar-UI-Research/UI-RESEARCH.md` 记录了 4D 时的界面，可沿用其中的 Tk 截图和 Modern / Slate 参考。设置、搜索及数据管理入口以本节映射为准。

| 展示内容 | 可直接使用的字段及语义 |
| --- | --- |
| Compact 日期格圆点、分类图例 | `renderMonth` 首页的 `dots[日偏移]` 按旧版顺序给出最多三个事项 ID。以 `Month.index` 查对应行的有效 `color` 与 `done`，完成色取主题 Token。习惯和待办例程不占圆点。单事项补丁只替换新旧日期涉及的圆点。筛选图例用 `workspaceState.categories[].color`。 |
| 日期状态 | `dayStates` 与首页 42 个日期同序。手动状态为 `custom`，系统节日、放假和调休用 `holidayKind/holidayLabel`，另有 `weekend`。按用户偏好显示系统标签，缺省回退到手动请假或放假。`Day` 已接收选中、今日、月外及截止日状态。 |
| DDL 分级 | `compactInfo` 提供前四个可见条目的 `tier` 与下次时间边界。`commandSearch` 的 `ddl` 组复用 `Store.complete_ddl_groups`，按逾期、24 小时内、未来、已完成分页，每页 32 条。完成组按截止时间倒序。 |
| 月度统计 | Flow / Timeline 的 `workspace.total/unfinished/deadlines` 对应当前筛选月份的事项总数、未完成数和未完成 DDL 数。单事项补丁从旧、新记录更新计数。`item.effectiveDays` 由 Python 有效日期算法提供。 |
| 跨周延续 | 直接用可见排期块的 `before/after`；`left/right/lane` 是权威排道输出。Timeline 使用 `item.segments`。 |
| 折叠 DDL 风险 | `week.hidden` 按列给出隐藏数量，`week.risk` 是有隐藏截止风险的 ISO 日期。两个字段均来自现有 Flow 布局。 |
| Agent 操作风险 | `card.destructive/confirmLabel` 来自 Python Pending 预览及确认阶段。按钮继续调用现有确认与取消方法；展示层无权推进阶段或判定执行成功。 |

**4E 组件映射与可修改范围**

| 入口 | 展示文件 | 保留的交互契约 |
| --- | --- | --- |
| Compact / Global 设置 | `calendar/settings-entry.tsx` 按需加载 `settings.tsx`，其中 `Controls` 生成表单 | 外观、日期、提醒、AI、远程、数据、帮助共用弹窗。保留表单字段名、密钥空值语义、保存版本和原生文件选择与确认。 |
| 搜索、未来七天、全部 DDL | `calendar/command-panel.tsx` | 保留搜索输入焦点、分页、过期结果抑制、结果定位和打开编辑器。快捷键由 `shortcuts.ts` 和窗口主进程分工处理。 |
| 日期、工作台、事项与聊天 | `calendar-components.tsx`、`compact.tsx`、`workspace.tsx`、`schedule.tsx`、`editor.tsx`、`chat.tsx`（均在 `calendar/`） | 保留稳定 key、局部订阅、对话框键盘行为、标题栏 drag / no-drag 及拖动命中区域。排期依赖 `.axis-name`、`.axis`、`.flow-week`、`data-axis-day`、`data-record/entity/schedule/start/end` 对应的各个属性。 |

4G 获授权后可改独立 CSS、语义 Token、视觉资源及纯展示 JSX。保留现有 client、Python 投影、游标、通知、存储、窗口策略与快捷键注册。圆点、跨周符号、折叠风险和月度统计的最终画法交给 Gemini。安装环境的通知点击激活、正式档案接管、开机启动与更新仍依赖 Phase 5。

**冻结验证。** Python 3 项覆盖日期投影与局部补丁、工作台与原排道等价、DDL 跨页及 Agent 风险。Node 5 项覆盖日期格实际 HTML、局部更新与展示通知、设置 IPC 来源、慢速档案替换退出。TypeScript 检查与 Vite 生产构建通过。无窗口 Compact 夹具补上了 4E 的外观接口；300 项下，30 次同月切日共提交 60 个日期格，业务 IPC 为 0；6 次单事项编辑更新 6 个日期格，后端扫描及月份重建均为 0。

**人工验收。** 在仓库根目录运行 `npm.cmd --prefix experiments/windows-shell run agent`。另一终端运行 `npm.cmd --prefix experiments/windows-shell run agent:stop` 可退出。

1. 在实验档案创建并完成一条 DDL。从 Compact 和 Global 打开「搜索 / 命令 → 全部 DDL」，检查已完成分级及点击定位。Compact 临近截止区域只列未完成事项。
2. 将一天设为请假，关闭系统节假日显示，在两个窗口检查该日期。重新打开系统节假日显示，核对法定假日标题。
3. 在 Flow / Timeline 切换月份和分类，选择跨周事项、修改完成状态，检查日期选择、详情与事项同步。用脚本助理预览删除，核对确认文案后取消，检查事项仍在。

## Phase 4G-1 · Modern 视觉精修（Wave 1 / 2 · GO）

- **Wave 1（4G-1A/B · GO，检查点 `0f95697`）**：建立独立语义 Token 权威源 `calendar/tokens.css`（支持 `data-theme="modern"|"slate"` × `data-color-mode="light"` × `data-material="solid"` 正交挂点，保留历史别名兼容层）与线性 SVG 图标集 `calendar/icons.tsx`；完成 Modern Compact 视觉重构并通过真实 Windows Electron 人工验收。
- **Wave 2（4G-1C/D · GO，检查点 `540ce20`、`9b81a39`）**：
  - **Step 0**：修复 Compact 接近最小高度 `315 DIP` 时 CJK 节假日/请假副标题底部字形被裁切问题（`day-meta` 提升至 `11px`、`day` 保持 `30.5px` 安全最小高度，短高度下由 `.layout` 单一承接滚动，消除双重滚动条）。
  - **4G-1C Global 工作台**：重构 `workspace.tsx` / `workspace.css` / `schedule.tsx` / `management.tsx` 与 `calendar-components.tsx`（仅非 Compact 分支）。恢复宽屏左侧常驻「事项分类」栏（`<=960px` 自动折叠为工具栏下拉）、重构顶栏/月度统计次栏与三视图分段切换、精修 1px 细分隔条（保留 `.splitter` 7px 命中热区与 `--side` 零重渲染拖拽）；Flow 采用 `--item-color` + `color-mix()` 有框浅色排期块与跨周/风险标识；Timeline 加宽粘性名称列至 `208px`，增加纯前端亮度文字对比度判定（`data-ink="light"|"dark"`）与反白描边 `◆` DDL 菱形；右键 `.record-menu` 改为视口边界夹紧的指针跟随定位，并精修多选批量条。
  - **4G-1D 共享弹窗、AI 聊天、命令面板与设置/提醒中心**：重构 `editor.tsx` / `editor.css`（三态性质分段、6 预设色盘、独立 `.editor-scroll` 滚动区与粘性底栏）、`chat.tsx` / `chat.css`（侧栏与独立窗统一气泡/白卡消息流、按需显隐候选与红色危险确认卡）、`command-panel.tsx`（完整 `↑↓`/`Enter` 键盘选择与分级徽标）及 `settings.tsx` / `settings.css`（左侧纵向导航、`外观` 页 Modern/Slate 主题预览卡片、`提醒` 页每日简报实时预览与提醒计划表、`远程` 页状态首屏与自动折叠绑定表单/「高级连接设置」渐进披露）。
  - **首轮实机反馈微调**：按用户反馈在 `main.js`、`compact.css` 与 `app.tsx` 恢复 Compact 固定宽度（`372 DIP`）与随议程开关自动切换的两档高度（收起 `498` / 展开 `696`，固定日期格绘制高度以消除 DDL 环裁切与收起留白，移除 Compact 月历滚轮切月）；统一 Compact 与 Global 顶栏 `···` 窗口菜单并在菜单内提供「设置」入口。

## Phase 4G-2 · Slate 独立视觉语言与双主题联调（GO）

- **交互体验与投影收尾（`7f782be`、`7a97952`、`46a759e`、`cebc347`、`ec04601`）**：
  - `model.ts` / `app.tsx`：同月重载时保留已挂载的 `Month` 实例（仍由 `view.pending` 阻断并发写操作），取消 Compact 已挂载后的加载底栏弹出，消除勾选完成/取消完成时的整页闪刷与跳动。
  - `compact.css` / `workspace.css`：`.agenda-actions` 在 `:hover` / `:focus-within` 过渡期间保持 `overflow: hidden` 且各纵向列表容器显式设定 `overflow-x: hidden`，消除光标滑过事项时底部横向滚动条闪动；修复周末恰逢今日时 Global 今日胶囊文字被周末色覆盖的 CSS 特异性问题。
  - `desktop_calendar/bridge_projection.py` / `main.js` / `calendar-components.tsx`（`7a97952`）：补齐议程 `timeLabel` 与跨日有效日进度 `progress[i]` 投影，Compact 切换展开/收起时按所在显示器 `workArea` 自动夹紧高度与位置（保留 `minHeight: 315`）。
  - `bridge-panel.js` / `bridge-preload.js` / `settings.tsx` / `settings.css` / `settings-client.ts`：拆分独立「外观」与「快捷键」左侧分区（共 8 项）；新增独立无边框 `820×640` 设置中心窗口（`--settings-client`，最小权限帧校验）统一 Compact 与 Global 的设置尺寸且不再连带弹出 Global；修复 `modern.css` 对独立设置窗的 `24px` 边距裁切；将 `外观` 改为改动即刻保存预览、将 `日期` 重做为「请假与放假管理」（可自由选起止日/快捷天数、一键增删与当月标记芯片移除）、表单页改用不关窗的「应用修改」。
- **Slate 独立视觉语言（纯 `[data-theme="slate"]` CSS 驱动，零复制组件树）**：
  - 核心色板：`#FAFAF8` → `#FCFCFA` → `#FDFCF9` 冷润三阶表面、深石板墨字 `#0F172A`、靛蓝 `#4F46E5` / `#EEF2FF`、静默无硬描边次级控件与输入框（`#F0F1EF`）。
  - Compact 与 Global 特征分化：隐藏 Modern DDL 环与整格红框，改用日期旁极简鲜红圆点（`#DC2626`）；Global 周末列采用暖杏色 `#FBF4ED`、邻月列采用冷灰 `#EDF0F3`；Flow 采用 `~15%` 无硬框柔和粉彩排期块；Timeline 采用 `~22%` 柔和粉彩横条配深石板色高对比文字、无光晕锐利红菱形 `◆` 与 `!` 紧急标记。
  - 历史归档主题兼容：`settings-client.ts` 的 `normalizeTheme` 将 `aero` / `win7_aero` / `paper` / `frutiger` 回落至 `modern`，`gemini_reviewing` 映射至 `slate`（由 `model.test.mjs` 离线单测覆盖）。
- **验证结果（2026-12-05）**：`tsc --noEmit && vite build` 通过；前端离线单测 `14/14` 通过；`bench.mjs` 全部 5 组 300 项套件（`--compact` / `--global` / `--settings` / `--editor` / `--chat`）全通过；全阶段 70 张实机对照截图与隔离启动器已归档于仓库外 `E:\文稿\Codes\DesktopCalendar-UI-Research`。

## Phase 4G 视觉交接说明（给 PERF-002 与 Phase 5）

**当前代码冻结基线**：`ec04601`（含 Astra 的 `7a97952` 与全部 4G-1 / 4G-2 验收提交）。后续由 **Astra（Codex）** 接手推进 **`PERF-002` → `Phase 5` → 首个 Electron 正式版**；Frosted 毛玻璃材质与 Dark Mode 明确延期至首个 Electron 正式版之后。

PERF-002 已从 `eab2d02` 验收通过，Windows 产品集成已开始。[Phase 5 隔离打包演练](../../docs/electron-phase-5.md)

### 1. 视觉文件与设计系统地图

| 文件（位于 `experiments/windows-shell/calendar/`） | 职责边界 |
| --- | --- |
| `tokens.css` | 全软件唯一语义 Token 权威源（表面阶梯、字色、边框、状态色、圆角、阴影、`z-index`、动效时长、主题特征开关、旧 4F 变量别名），以及基础重置、5px Chromium 细滚动条与 `.record-menu` 共享右键菜单。 |
| `icons.tsx` | 纯内联 `1.5px` 几何线性 TSX SVG 图标组件集（`stroke="currentColor"`），无外部静态图片或第三方图标包依赖。 |
| `modern.css` | Phase 3 独立调试页基础回退样式；容器规则显式排除 `.compact`、`.workspace` 与 `.standalone-settings-host`，避免污染正式窗口。 |
| `compact.css`、`compact.tsx`、`app.tsx` | Compact 桌面挂件 UI、共享 `WindowMenu`、DDL 卡片、快捷选项弹层，以及 `StandaloneChat` / `StandaloneSettings` 独立窗口根宿主。 |
| `workspace.css`、`workspace.tsx`、`schedule.tsx`、`calendar-components.tsx` | Global 经典三栏工作台、月历 / Flow / Timeline 三视图、跨周块与时间轴渲染、共享 `Day` 与 `Agenda` 组件。 |
| `editor.css`、`editor.tsx`、`management.tsx`、`command-panel.tsx` | 共享 `<dialog>` 事项/习惯/分类/批量编辑器、右键菜单定位与 `Ctrl+K` 搜索/命令面板。 |
| `chat.css`、`chat.tsx` | Global 右栏 AI 助理与独立 `600×720` AI 窗口共用的消息流、候选列表与危险操作确认卡。 |
| `settings.css`、`settings.tsx`、`settings-entry.tsx`、`settings-client.ts` | 左侧 8 项纵向导航设置中心（支持独立 `820×640` 无边框窗与 `<dialog>` 内嵌回退）、外观即时保存、交互式日期请假/放假管理与 `normalizeTheme()` 别名归一化。 |

- **三维正交根属性**：`app.tsx`（Compact / StandaloneChat / StandaloneSettings）与 `workspace.tsx`（Global）在 `document.documentElement.dataset` 及各自 `<main>` 根节点同步写入：
  - `data-theme="modern" | "slate"`（预留 `"frosted"`）
  - `data-color-mode="light"`（预留 `"dark"`）
  - `data-material="solid"`（预留 `"mica" | "acrylic"`）
- **历史主题别名兼容清单**（`settings-client.ts` → `normalizeTheme()`）：`aero`、`win7_aero`、`paper`、`frutiger`（及其他未识别值）统一解析为 `modern`；`gemini_reviewing` 解析为 `slate`；仅在渲染边界归一化，不改写用户持久化配置。

### 2. PERF-002 性能排查与不可破坏契约清单

**视觉层已落实的渲染性能自律（经全量 `.css` 静态核验）**

- **零 `backdrop-filter`**：日期格、排期条、右键菜单、弹层与窗口容器均未启用实时毛玻璃滤镜，若 PERF-002 观测到异常 GPU 合成占用，优先排查 Electron/Chromium 窗口层或系统合成器而非 CSS 滤镜。
- **零 `transition: all` / 零 `@keyframes` / 零 `will-change`**：所有微交互过渡限定具体属性（`background`、`color`、`border-color`、`opacity`、`transform`），时长采用 `--dur-fast: 90ms` / `--dur-normal: 130ms` 且响应 `@media (prefers-reduced-motion: reduce)` 自动归零；空闲状态下无常驻装饰动画或隐式 GPU 提升层。
- **轻量化原生绘制**：使用 5px `::-webkit-scrollbar`（刻意不写 `scrollbar-width` 以保留 `::-webkit-scrollbar-button { display: none }` 隐藏 Windows 原生箭头）；数字、日期、统计与进度统一启用 `font-variant-numeric: tabular-nums` 防止数字变动引起布局抖动。
- **保留增量渲染边界**：维持 `Day`、`Agenda`、`Flow`、`FlowWeek`、`Timeline` 的 `React.memo` 稳定 props；Global 右栏拖宽仅更新 CSS 变量 `--side`；同月重载保留已挂载 `Month` 防止整页闪刷；`calendar/vite.config.ts` 目前仍保留 `'react-dom/client': 'react-dom/profiling'` 别名供 PERF-002 采样，Phase 5 发版前应评估切回标准生产入口。

**优化或重构时不得破坏的样式 / 交互耦合点**

- **行内数据变量与状态属性**：`--item-color`（行内仅传递业务色供 `color-mix()` 与左色条消费）、Timeline 横条 `data-ink="light"|"dark"`（按相对亮度决定文字黑白与 `◆` 描边）、AI 聊天 `article[data-role="user"|"assistant"]`、以及 4F 排期拖拽依赖的 `.axis-name`、`.axis`、`.flow-week`、`.splitter`、`data-axis-day`、`data-record`、`data-entity`、`data-schedule`、`data-start`、`data-end`。
- **防 Blink `<fieldset>` 滚动压缩容器**：`.event-editor .editor-scroll`（`editor.tsx`）与 `.settings-center .settings-scroll`（`settings.tsx`）必须保留在 `<fieldset>` 内部承担唯一纵向滚动，切勿将其合并回 `<fieldset>`，否则 Chromium 下会导致滚动高度塌陷、粘性底栏遮挡表单。
- **独立设置窗边距隔离**：必须保留 `modern.css` 中的 `main:not(.compact):not(.workspace):not(.standalone-settings-host)` 与 `settings.css` 中的 `main.standalone-settings-host { position: fixed; inset: 0; padding: 0; }`，否则独立 `820×640` 设置窗会被旧调试样式的 `24px` padding 裁切。
- **无边框窗口 `drag` / `no-drag` 热区**：Compact `<header>`、Global `.work-header`、独立设置窗 `.settings-header` 标记 `-webkit-app-region: drag`；所有按钮、输入框、菜单、`.record-menu`、`.agent-chat`、弹窗及排期手势区域显式标记 `-webkit-app-region: no-drag`，调整顶栏 DOM 层级时需维持该边界。
- **基准与回归选择器契约**：`bench.mjs --settings` 依赖设置窗内 `dialog input[name=assistant_hotkey]`（当前位于外观/快捷键共享 `<form>` 内按需显隐）、8 个分类标签精确文本与 `output[role="status"]` 保存回显（`'已保存'`）。
- **未来扩展挂点**：保持 `data-theme` / `data-color-mode` / `data-material` 三维属性与 `tokens.css` 注释占位块完整，新增样式一律消费语义 Token，不硬编码主色或背景色。

### 3. Phase 5 打包与资源自检清单

- **字体栈零外链**：`--font-sans` 仅使用 Windows 原生系统字体（`"Segoe UI Variable Text", "Segoe UI", "Microsoft YaHei UI", "Microsoft YaHei", sans-serif`），无外链字体、无 `.woff2`/`.ttf` 静态打包需求。
- **图标零外部路径**：所有界面图标均由 `calendar/icons.tsx` 内联编译进 JS bundle，无额外 `.svg`/`.png` 前端运行路径依赖（系统托盘图标仍由 Electron 主进程独立提供）。
- **Vite 产物与 CSP 兼容**：`vite.config.ts` 配置 `base: './'` 与 `modulePreload: { polyfill: false }`，`npm --prefix experiments/windows-shell/calendar run build` 仅产出 `calendar/dist/index.html` 与 `calendar/dist/assets/*.{js,css}`（当前共 10 个本地文件，零外部请求）；与 `calendar/index.html` 严格 CSP（`default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:`）完全兼容（`'unsafe-inline'` 仅用于 `--item-color`、`--side`、Grid 轨道及右键菜单坐标等数据/几何行内样式）。Phase 5 打包仅需纳入 `calendar/dist/` 完整产物，无需额外搬运字体或图标目录，但正式发版前需复核 `vite.config.ts` 中 `react-dom/profiling` 别名及窗口背景初色配置。

### 4. 已验收视觉变更速览（相对 Phase 4F 基线）

- **Compact 固定尺寸与防误触**：主进程锁定宽度 `372 DIP`（`resizable: false`），高度随议程区展开/收起在 `696` / `498 DIP` 间切换并按当前显示器 `workArea` 夹紧（`minHeight: 315`）；固定日期格绘制高度消除 DDL 环裁切与收起留白；移除 Compact 月历滚轮切月；议程副标题展示 `timeLabel` 与有效日进度 `progress[i]`。
- **Global 经典三栏与响应式折叠**：宽屏常驻左侧「事项分类」栏，`<=960px` 自动折叠进工具栏分类下拉，`<=740px` 右栏切换为下方堆叠；顶栏、月度统计次栏与三视图分段切换清晰分层；Modern 与 Slate 在 Flow/Timeline 排期块、周末/邻月列底色及 DDL 指示上形成明确视觉分化。
- **统一窗口菜单与独立设置中心**：Compact 与 Global 顶栏统一采用 `···` 窗口菜单（含「设置」入口）；两处打开设置均唤起独立无边框 `820×640` 设置中心窗（`--settings-client`，不再连带拉起 Global）；设置中心改为左侧 8 项纵向导航（拆分「外观」与「快捷键」），「外观」支持改动即刻保存预览，「日期」重做为交互式「请假与放假管理」（支持选段、快捷天数与当月芯片一键移除），「远程」按绑定状态自动折叠配置表单并将兜底检测与手动 Worker Token 收进「高级连接设置」。

