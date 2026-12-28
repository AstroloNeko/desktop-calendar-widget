# Desktop Calendar 项目状态

当前正式版为 [v0.18.0](https://github.com/AstroloNeko/desktop-calendar-widget/releases/tag/v0.18.0)，上一正式版为 v0.17.0。

## v0.18.1 · Interaction Restoration · IR-0 · 2026-12-28

[IR-0 范围、时间契约和验收清单](docs/architecture/ir0-interaction-restoration.md)已验收通过。客户端 `main` 基线 `6d92f40`，云端 `5613a06`。以 v0.17.0 的 QQ 交互为恢复基线，在 v0.18.0 的时间档案上验证。Slate Frosted 采用方案 C，保留各组件现有圆角和描边宽度。

四份端云协议文件逐字节一致。现有离线基线 57 项通过，首次 30 项因临时档案硬链接权限受阻，原断言重跑全部通过。尚未验证恢复后的功能。下一步为 IR-1 查询与时间表达，IR-4 云端和 IR-5 前端可按分工并行。本轮未改产品、切库、部署或发布。

## v0.18.0 · Time Evolution · 2026-12-28

日 / 周时间表和精确时段已发布。升级前请阅读[时间格式升级与 QQ 功能说明](docs/releases/v0.18.0.md)。[TE-10 验收记录](docs/development/te10-acceptance.md)汇总真实升级、审批、通知与 QQ 交互结果。以下为各阶段的历史记录。

## v0.18 · TE-6B · 隔离时间网格试用

TE-6A.2 全天栏后继续 [TE-6B 网格手势](docs/architecture/te6a-time-editor.md)。[体验入口](tools/te6/editor.bat) 支持框选、移动、双端调整、冲突提示与最近一次保存的撤销重做。仅合成档案，待人工体验。正式客户端未开放网格写入。

## v0.18 · TE-6A.1 · 统一事项试用

TE-6A 检查点 6975f7e。[统一编辑器](docs/architecture/te6a-time-editor.md) 已在隔离合成档案验证，待人工体验。普通/紧急与 DDL 分离，支持日期、单点、跨日首日标时、连续时段、全天和日末截止。保留历史提醒键与独立截止，未切换正式库。AGY 简报独立预备，未接线。未进入 TE-6B。

## v0.18 · TE-6A · 精确时段编辑器

TE-5 已验收，检查点 `45a2783`。[TE-6A 接入决策及验证](docs/architecture/te6a-time-editor.md) 已完成隔离编辑、提交与回读，待人工验收。入口 [editor.bat](tools/te6/editor.bat)。49 项 Python、58 项 Node、双前端构建与两种尺寸离屏验证通过。正式客户端仍沿用旧 Store，未切库、未开放正式时间写入，未进入 TE-6B。

## v0.18 · TE-5 · Global 只读日周网格

TE-4 已验收，检查点 `3e34275`。[TE-5 方案与验证](docs/architecture/te5-time-grid.md) Global 收敛为「日 / 周、月度排期、时间轴」。旧月历偏好读取为月度排期，Compact 保留六周。40 项 Python、48 项 Node 定向测试与前端双构建通过，已做隔离合成离屏验证。TE-5 人工验收通过，Schema 2 仍限隔离。

## v0.18 · TE-4 · Runtime、Bridge 与提醒

TE-3 已验收，检查点 `9fe7d1e`。[TE-4 隔离接入与边界](docs/architecture/te4-time-runtime.md) 定向回归 211 项通过，附 [timeRange 合成样例](tests/fixtures/te4-time-range.json)。Schema 2 仍限隔离档案，系列只读，提醒用替身，正式客户端未切换。待评审，未进入 TE-5。

## v0.18 · TE-3 · 统一时间计算

TE-2E 已验收，检查点 `d81b871`。[TE-3 时间计算](docs/architecture/te3-time-service.md) 已完成纯 Python 计算与隔离验证，时间服务及契约 44 项、Repository 16 项通过。待评审，未接入 Runtime、Bridge 或提醒，未启动 TE-4。

## v0.18 · TE-2E · 离线安装与恢复

TE-2D 已验收并提交 `0dda30c`。降级限制 `8f1ec6a`，灾难恢复门禁 `326cfa4`。[TE-2E 离线记录](docs/architecture/te2e-recovery.md) 覆盖 122 项回归和 v0.17.0 实包代码隔离交接。目标仍是演练包，正式客户端未切换。待评审，未进入 TE-3。

## v0.18 · TE-2D · 存储权威交接

TE-2C 已验收并提交 `7d1737b`，跨世代操作防重放检查点 `4106f17`。[TE-2D 存储迁移与中断恢复](docs/architecture/te2d-activation.md) 已完成隔离工程验证，待评审。正式客户端未切换，TE-2E 及后续工作尚未启动。

## v0.18 · TE-2C · 事项聚合事务

TE-2B 已验收，检查点 `16c39aa`。[Schema 2 事项 Repository](docs/architecture/te2c-repository.md) 已在独立工作副本验证聚合读写、操作回执和 Undo / Redo，169 项定向测试通过。无正式数据库切换。系列编解码、正式生命周期及升级恢复验收尚未完成。

## v0.18 · TE-2B · 独立转换器

TE-2A 已验收，检查点 `5620d8b`。[Schema 2 与独立转换器](docs/architecture/te2b-converter.md)已完成隔离验证，101 项定向测试通过。只从完整保护快照生成非活动候选，原版本及活动 Schema 1 不变。尚未启用 v2 Repository、迁移入口或权威切换。

## v0.18 · TE-2A · 历史转换验证

TE-1B 已验收，检查点 `aaaf7f5`。[Schema 2 候选及安全迁移方案](docs/architecture/te2a-schema.md)已在隔离合成副本上验证旧时间语义、关联表、约束与事务回滚。建议存量事项保留原始墙钟和规则，精确时间另用互斥表示。正式数据库仍为 Schema 1，生产转换器与权威切换未实施。

## v0.18 · TE-1B · 2026-12-20

TE-0 `1886d2f`、TE-1 `927032d`。本轮 [TE-1B 契约与验证](docs/architecture/te1b-interop.md) 仅涉及独立时间值和合成样例。普通重叠不增加审批，固定截止与末日联动分开，派生节点删除不级联。未接入生产入口或云服务。TE-2 路线待复核，未授权迁移。

## IE-8 · 2026-12-19 · v0.17.0 Interaction Evolution · GO

本地冻结 71d6ab5，替代 0bd1025。用户反馈的上沿白屏及桌面拒绝唤回已复现，修复副本实测通过。新包 L3 1304 项、Shell 56 项、Helper 10 项和 v0.16.1 隔离升级通过。最终 RC 真实鼠标复验通过。上沿展开态自然失焦后普通窗 2 次、最大化 1 次、桌面 3 次均无须点击即可显示，测试全屏窗前台时未唤出。详见[候选包、证据与人工清单](docs/development/ie8-acceptance.md)。产品负责人最终实测通过，授权原包发布。下列状态为历史记录。

## OI-6 · 2026-12-16 · GO

产品负责人确认 DeepSeek Harness 实机接入、日程新增、修改、本人审批和回读通过。沿用冻结主包与 Repair，独立交付[可选插件](integrations/deepseek-harness/README.md)。见 [发布记录](docs/releases/v0.16.1.md)和[验收记录](docs/development/oi5-acceptance.md)。以下为历次检查点状态。

## OI-5 · 2026-12-16 · 历史 RC 检查点

基线 d0d1232。设置中心已接入独立管理接口，开发版配置显式带 --dev-profile。当前 0.16.1 为候选源码，未发布。两项升级阻断已在本地冻结提交 434a5cb 修复，完整 L3 1301 项通过。正式发布仍需独立批准，见 [联合验收记录](docs/development/oi5-acceptance.md)。

## 发布后状态 · 2026-12-16

正式标签 v0.16.0 与发布提交 `5099dbf` 对应，Neon 视觉精修和 M3.5 已收口。后续按[产品路线图](ROADMAP.md)管理。

**v0.16.1 Open Integration · OI-1 GO，OI-2 与 OI-3 离线定向验证通过**。将原 v0.17 的统一确定性接口、官方本地 MCP Server、CLI 和 Agent 解耦提前独立开发、验收及发布。[整体规划](docs/development/v0.16.1-plan.md)已批准。OI-1 完成隔离验证，见[接口契约与证据](docs/development/oi1-contract.md)。备忘录采用 B，仅独立授权新增，无事项级 Undo。见 [OI-2 实施与 OI-3 交接](docs/development/oi2-handoff.md)。[OI-3 记录](docs/development/oi3-dcal.md)与 [Neon 交接](docs/development/OI4-NEON.md)已就绪。硬性条件包括唯一可写 Runtime、零内部 LLM 调用、无模型密钥运行、可撤销分权、高风险独立审批、GUI 与提醒联动、QQ 兼容和真实第三方 Agent 验收。

其他 v0.16.x 按真实反馈维护。v0.17.0 Interaction Evolution 聚焦窗口行为解耦、QQ 式边缘面板、弹性动效、Frosted 通透度与日常交互优化。长期材质与平台预研独立排期。

<a id="ie-7d"></a>

## v0.17 · IE-7D · 产品负责人验收 GO

基于 1e9f6bf。产品负责人完成多背景试调和最终复验。Slate Frosted 浅色与深色分别固化绝对值，窗底 34.2% / 36%，卡片 57.6% / 51.2%。调整弱文字、非本月日期、事项条、分类按钮、习惯徽标及 Compact 局部表面。材质实验台和快捷键已移除，保留开发版动效实验台。原生 Acrylic、失焦降级及整窗不透明度策略不变。

f84bc4d 曾采用 Compact 4–6 周布局。按后续反馈恢复固定六周和原有淡色跨月文字，移除跨月格独立底色，Global 不变。恢复后 16 项定向测试、TS、开发构建及 300 项 Compact 无窗口验证通过。2026 年 8 月、12 月和 2027 年 2 月均显示 42 天，日程区位置稳定，30 次热切日零投影请求。此前材质阶段前端 49 项通过，Compact 三档密度共 24 组计算样式核验通过。IE-8 尚未启动。

隔离 Electron、300 项合成档案，本机原始记录位于 `build/ie7d/run-*/raw.jsonl`。

- 7noFPL 实测 Global 持续可见、Slate 浅色、8 / 9 月往返。Solid / Frosted 各 10 次，点击到快照更新回调开始中位 23.5 / 23.3 ms，到 View Transition ready 中位 56.2 / 52.3 ms，两组最大 rAF 间隔均为 63.3 ms，无 ≥50 ms Long Task。快照准备与更新均有等待，ready 不等于屏幕呈现。未复现 2583 ms，保留历史异常，未据此调整动效或月份加载。
- FWGDR0 验证 Global 双主题 × 浅深色、Compact Slate 浅色及 Solid 禁用调节。预设改变实际计算样式，对照和关闭恢复，面板无横向溢出。Global 月历与排期、详情与助理分别按 95 ms 间隔切换 6 次，均回到首项，无残留场景标记。设置与聊天各开关 5 次，每轮回到两个主窗、5 个 Electron 进程。
- 普通隐藏 90 秒，10 秒一次，Electron Private Bytes 合计 623.4 → 462.7 MiB，工作集求和 623.6 → 543.2 MiB，CPU 平均 0.038%。工作集可能重复计共享页，app.getAppMetrics 不含外部 Python 及 DWM，短采样不能排除长期泄漏。
- tXP9Nq 独立冷启动贴边自动隐藏 60 秒，Electron CPU 平均 0.037%，Private Bytes 331.0 → 312.1 MiB。边缘模块读取指针 553 次，切回 Global 后两次读数均为累计 581。与普通隐藏的前置负载不同，不作因果比较。
- motion、edge-panel、window-material 共 15 项通过。TS、开发构建、product 构建通过，正式前端产物未包含动效和材质实验台。未运行 L3 或发行包验收。

## v0.17 · IE-7C 连续交互与启动偏好 · 定向验证通过

产品负责人认可 IE-7B 其余体验，补调 Global 视图和右栏的横向切换。页面用滑块周期的四分之一（165 ms）完成主位移，滑块保留 660 ms 回弹，快照准备就绪后同步启动。独立切月沿用原时序。产品负责人已认可调速后的手感。

v0.17 正式客户端新装和升级首次启动统一应用边缘吸附、Slate、紧凑、浅色、Frosted。沿用版本校验和 saveAppearance，仅在外观不匹配时写入。成功后通过 compact-window.json 原子记录本机 interaction017 标记和边缘模式。保留置顶、位置、锁定、折叠和透明度，置顶时暂停自动隐藏。原窗口偏好文件不可读时跳过并记录，不覆盖损坏文件。开发版及入口冒烟不重设。

58 项 Node 定向、TS、开发和 product 构建通过。300 项无窗口 editor / chat / compact 验证滑块与页面时钟、反向、右栏入场首字、上一项飞入期间完成下一项及收纳中恢复、隐藏清理和热切日零投影。前一写入尚无回执时仍保留并发保护，不排队重放。贴边折叠移出用模拟时钟验证。正式启动 JS 配合窗口替身、真实隔离 Bridge 和 SQLite 档案复验首次应用及修改后重开，见本机 build/ie7/timing-q88tam2k。尚未实测发行包安装升级，IE-8 联合验收、L3 和 RC 待安排。

## v0.17 · IE-7A/B 日常体验优化 · 历史采样与修正

基于 75efe93。IE-6 人工验收 GO。IE-7A 使用隔离 Electron 45.5.0、120 Hz、200% DPI、Slate 浅色、整窗不透明度 100%，各场景每材质尝试 4 次。合成档案，当前月往返，不代表密集月份。原始数据在本机 `build/ie7/run-*/raw.jsonl`。页面 rAF 表示回调间隔，原生 resize 表示高度变化间隔，均不能当作屏幕实际呈现帧率。

- 基线 LJb6xK，Solid / Frosted 滑块 P95 均约 8.4 ms，切月最大间隔 74.9 / 50 ms，主要在触发首帧。GPU 每秒粗采 16 次，应用 3D 中位 0.4 / 1.3%，会话 DWM 0.6 / 3.6%，不足以排除瞬时合成瓶颈。
- IE-7B 保留弹簧和 320 ms 折叠曲线。主进程按刷新率预算扣除同步尺寸调用耗时。原生连续 resize 间隔（剔除动作间 ≥100 ms 停顿）中位从 31 / 31 ms 到 15 / 16 ms，P95 从 33 / 32 到 17 / 17 ms。复测 Compact 临时置顶，分别取 HkMjmV Solid 和 Xbghxk Frosted 完整四次，未改变正式层级策略。
- HkMjmV 出现一次 2583 ms Solid 切月间隔及 Frosted 折叠落点不全。Xbghxk 双窗置顶复核，切月最大 50 / 33.3 ms，Solid 折叠首帧延迟导致样本不足。另有启动未就绪、最小化、遮挡超时及夹具切视图 stale_snapshot，未计为通过。长停顿原因未定，需在持续可见条件下复核。切月首帧仍含视图快照和月份加载等待。
- Global 左栏与主画布同步进出，去除两窗月份横移结束时重复触发的 ie-rise。TS、Vite 开发及 product、Node 定向 31 项、无窗口 300 项 editor / compact 通过。待人工复核左栏、月份落位、折叠流畅度。连续勾选与恢复、切换期间首个输入及折叠与贴边联动留待后续。

### IE-7B 第二轮 · 待人工复验

- B1。Compact 用当次标题栏实测高度和窗口剩余高度同步裁切日程。有系统提示条时统一展开及折叠的垂直内边距。200% DPI、120 Hz、372 DIP 实机中，Solid / Frosted 均在 561 DIP 窗高卸载内容。卸载前后卡片高度从原先的 114.3 → 35 DIP 改为 35 → 35 DIP。
- B5。仅拖动释放时增加 140 ms 短距离吸附。收起和唤出共用 200 ms 平滑加减速，按刷新率预算扣除原生调用时间。保留窗口锁、工作区、全屏检查、无焦点唤出、减少动效及隐藏期间检测策略。隔离 Electron 原始记录 `build/ie7/run-QXqb5s` → `build/ie7/run-LGSNNi`。触发坐标由夹具提供，移动和窗口事件为原生。上沿收起 / 唤出 move 间隔中位数 Solid 31.1 / 25.5 → 15.2 / 14.7 ms，Frosted 31.1 / 29.3 → 15.5 / 15.4 ms。每种材质每边一次往返，含隐藏后归位，不能推算屏幕 FPS。左沿复验通过。右沿任务栏保护生效，无遮挡右沿及物理混合 DPI 待验。安全检查本轮约 100–111 ms，另有 150 ms 悬停及检测等待。
- B2–B4。备忘录跟随控制器实际状态纵向收展，日程与 AI 内容页随滑块横移，固定 Global 月份标题宽度。无窗口 Chrome 覆盖备忘录收展、聊天订阅释放和 2026-12 → 2027-01 标题尺寸、字号、字重及溢出。未验证最终像素观感。
- TS、开发及 product 构建、43 项 Node 定向、300 项 compact / editor / chat 通过。多订阅夹具修正及 460 DIP 带提示条的折叠跳变修正后复验。30 次热切日零月份投影请求，拖动预览零写入、单补丁无整月重载，聊天消息零日历查询或月历 DOM 变化。未跑 L3。待人工确认手感，首轮偶发长停顿仍保持观察。

## v0.17 · IE-5B 至 IE-5F · GO

产品负责人已确认动效体验通过。最终复验包含 Compact 统一箭头与分类直达、Global 和 Compact 月份标题与日期网格同向滑动。300 项无窗口夹具验证正反切月各一次投影请求，同月切日 30 次零投影请求。下方为分阶段记录，原待体验状态由本结论取代。IE-6 外部操作审批仍待独立验收。

## v0.17 · IE-5C 空间过渡与 IE-5F 收纳节奏复验 · 待人工体验

按 1091 ms 基准将划线缩短至约 158 ms，飞行结束前保留不可操作的原位占位，随后列表补位。Global 仅对切换区域使用 View Transition，三视图按页签顺序横移，直接反向时镜像时间进度。右栏开关与工作区同步，窄窗沿底部进出。Compact 由 Main 在偏好生效时按固定 DIP 端点伸缩，底栏随动，保留工作区限制、重新锁定与边缘对齐。原 IE-5C 三条待办均已实施。
42 项 Node 定向、TS、开发及 product 构建通过。无窗口 300 项 editor / compact 验证中途下一张卡片位置、划线时长、恢复、页面反向、侧栏进出、三档密度与拖拽。Compact 30 次切日投影请求为零。Global 10 次 Flow 点击在切换后立即采样 P50/P95 60.6/354.9 ms，等页面落稳后另一组 30.8/80.0 ms，均无查询。样本较小，含无窗口采样开销，不能归因为单一因素。Main 使用模拟时钟验证插值、反向、边界与减少动效。未跑 L3、真实 Windows L4。需实机确认高 DPI 连续折叠、贴边恢复、Frosted 与快速交互流畅度。

## v0.17 · IE-5D 抬起修正 / IE-5F · 待人工体验

拖拽浮层使用独立 translate，避免 scale 缩放相对视口的定位距离。收纳和落位均按实际 CSS 时间单位解析。日程卡片勾选在本地成功回执与当日完成投影同时满足后播放 A+B，Compact 页签计数入口（习惯沿用独立打卡），Global 快录上方双列，每页分别 12 / 4 项，点击勾选可复位。无新增持久化或业务接口。
19 项定向测试、开发与 product 前端构建通过。300 项无窗口 editor / compact 通过勾选及恢复、拖拽中心稳定、三档宽度与 1/1.5/2 倍缩放下入口无重叠、30 次切日零投影请求。隔离组件验证两种回执顺序、失败、快速复位、切日及减少动效。未运行 L3 或真实桌面。IE-5C 三项空间连续性反馈仍待实施。

## v0.17 · IE-5D · 离线定向通过，待人工体验

Flow / Timeline 共用拖拽浮层，保留原网格，移动跟手、日期高亮、同排拉伸，跨周仅提示目标日。释放后按提交结果落位或复位，实际排道沿用后端投影。取消、无变更和结果未知不播放成功落位。
Node 定向 8 项、TS、开发及 product 构建通过。300 项无窗口 editor 夹具验证右端拉伸取消、移动取消与提交，每手势 16 次移动，移动和取消 IPC 0，提交预检、提交及单项补丁各 1，整月重载 0。另用无窗口 Chrome 验证窄条右侧日期提示及减少动效清理。待实机复验跨周、左右拉伸、Timeline 及不同密度。IE-5C 三项反馈仍待处理。

## v0.17 · IE-5C · 离线验证通过，待人工体验

Compact / Global 切月按方向过渡，切日带动议程，Global 月历、月度排期、时间轴和分页在目标内容就绪后入场。议程只对当页新增和换位卡片做局部反馈，移除后其余行补位，不保留退出中的可交互副本。侧栏直接采用最终网格尺寸，内容滑入，收起时主区域回位，窄窗改用纵向反馈。分隔手柄不参与动画。没有引入原生窗体尺寸动画、写入或新的业务查询。

Node 定向 16 项、TS、开发和 product 前端构建通过。无窗口 Chrome 合成组件验证正反切换、异步内容、单页 16 行增删补位、侧栏、窄窗及减少动效。300 项隔离 bench（沙箱限制后在沙箱外运行）中 Compact 切日 30 次、投影请求 0、日期格提交 60 次，6 次编辑影响 6 格。Global 切日、Flow 单击、缩放及侧栏拖宽查询均为 0，释放保存偏好 1 次，隐藏重开 3 轮。Flow 10 次采样 P50 24.4 ms、P95 216.9 ms（单次高值），未归因，不代表 Windows 实际呈现延迟。未执行真实桌面验收。按要求停在 C，未实施 IE-5D / IE-5F。

## v0.17 · IE-5B / IE-5E · 动效选型已确认

IE-5 与 IE-6 本地检查点 4ad2bf7。IE-5B 让 Global 视图和侧栏、Compact 议程、设置导航与授权类型共用滑块，开关和现有滑杆增加反馈。透明度仍用原下拉框。IE-5E 仅使用模拟事项。开发版 Ctrl+Alt+Shift+M → 完成反馈，或直接打开本机 build/ie5be/DesktopCalendar-MotionLab.html。可试 A、B、C、D、A+B，已选定 A+B「划去再收纳」。默认「定稿」采用 200 / 0.55 / 2、24 px、95%（1091 ms，过冲 12.6%），保留旧预设和滑块时序。参数不写入档案。

TS、开发及 product 构建通过，正式前端不含实验台。Node 定向 10 项通过。无窗口 Chrome 验证五组滑块反向、五种反馈、窄窗明暗双主题、取消、清理与减少动效。独立 HTML 已离线播放，无外部请求。尚未验证原生 Electron 手感。真实事项完成反馈待 IE-5F，未进入 IE-5C、D、F 或 IE-7。

## v0.17 · IE-6 外部操作审批 · Pending Acceptance

Astra 在 551b251 上接续 IE-5。外部 MCP / CLI 单条修改、完成请求由 Python 对比当前事项与已校验候选值，包含跨日结束日及清空时刻连带移除的提醒。Main 使用独立沙箱窗口展示调用方、范围、前后差异与到期时间，未变化字段和技术信息按需展开。旧后端没有摘要时沿用原生框。新增、内置对话及原有审批策略不变。

安全复核涉及 open_tools.py、bridge.js、bridge-panel.js、approval-window.js 和 approval-preload.js。审批页仅使用本地静态资源及主题 Token，禁用页面脚本和导航。专属 preload 以纯文本展示，Main 仅接受该窗口主框架指定 URL 的一次选择，不下发票据、不提供全局审批接口。默认焦点为拒绝。关闭、失联、过期、撤销及日历版本变化均不批准。Python 仍复核授权、有效期、版本和票据。打包清单已补齐，未生成发行包。

离线验证通过 Python 13 项、Node 28 项、TS 和两种前端构建。build/ie6/layout.json 记录无窗口 Chrome 的 8 组模拟检查（两主题、明暗、两档视口、2 倍像素比），覆盖长文本、展开、拒绝和允许。未验证真实 Windows DPI、焦点和原生 IPC。人工验收请在隔离开发档案逐条测试修改、完成、拒绝、关闭、批准后回读、超时及撤销，确认普通页面无审批能力。未进入 IE-7。

## v0.17 · IE-5 首轮交互适配 · Pending Acceptance

IE-2 至 IE-4 检查点 551b251。Astra 接手 IE-5。开发版 Ctrl+Alt+Shift+M 保留实验台，「柔弹+」复现产品负责人试选的 600 / 0.55 / 2、24 px、95%（630 ms，12.6% 过冲），参数尚未定稿。调节仅影响实验台，不保存到用户档案。interaction.css 将该曲线分级应用到按钮复位、菜单、弹窗、设置标题、侧栏内容、议程和选择反馈。仅标题以月份或设置页签为 key，不重建月历。原生窗口时序保持独立。尚未改造卸载退场、复杂拖拽落位和跨窗口动画。

前端定向 24 项通过（Chrome 菜单测试在沙箱中端口不可用，隔离复验通过），TS 与 Vite 开发、product 构建通过。build/ie5/motion-results.json 为无窗口 Chrome 合成控件的 16 组合样式检查，含减少动效；按压与快速复位另测。仍需真实 Electron 体验反馈。

根据试用反馈，保留「柔弹+」，新增默认「舒弹」。刚度 440、阻尼比 0.55、质量 2，位移和按压比例不变。按钮复位、表面和弹窗分别为 560 / 660 / 735 ms。实验台刚度下限调至 200，开发版快捷键不变。

## v0.17 · IE-3 高度修复与 IE-4 动效基础 · 待体验验收

高 DPI 下折叠窗口可能回读为 561 DIP。已移除按高度推断展开态的逻辑，吸附与动画恢复使用 agenda_open、密度和有效工作区。任务栏移至底部后，200% 隔离窗口右侧和上沿各测 560、756 DIP，均保持原高度、前台焦点及离开收起。证据 build/ie3-hover/4b7cbed2b9914e38b70882f1dea04de3/test.log。产品负责人已确认高度问题解决。

Astra 已启动 IE-4。开发构建中聚焦 Compact 或 Global 后按 Ctrl+Alt+Shift+M 打开动效实验台，调参仅用于本地预览。复用 IconButton，卡片为模拟内容。CSS 过渡负责中断反向，原生窗口单独管理时序。未定稿、未批量接入业务组件。Main、边缘、模型、弹簧共 25 项通过，TS、Vite 两种构建通过，product 前端产物未检出实验台标识。实验台保留，柔弹参数待体验定稿。

## v0.17 · IE-2 / IE-3 · 2026-12-17 · Pending Acceptance

IE-0 获批，[IE-1](experiments/windows-shell/edge-lab/README.md) 左右边缘隔离实验 CONDITIONAL GO，检查点 c8e91d6。产品负责人改由 Astra 连续实施 IE-2、IE-3。当前工作区已接入外观页「启动与窗口行为」。沿用设备本地 compact-window.json 的 autoLower，新增位置锁定与边缘偏好。既有置顶偏好独立，置顶期间暂停自动收起。正式设置窗与托盘串行调用同一自启 Helper 并回读，开发版和冒烟模式不操作自启。

边缘模式仅在主动选择后生效。上、左、右外沿 16 DIP 内吸附，角落取最近边，同距优先上沿。避开任务栏占用边及相邻屏接缝。自动隐藏期间每 100 ms 用 Main 检测 4 DIP 边缘区域，取消透明触发窗及其离开事件依赖。150 ms 悬停、500 ms 离开、200 ms 原生过渡。系统减弱运动时直接切换。Windows Helper 在唤出前检查通知状态与全屏覆盖。无托盘不启用吸附隐藏。开发版反馈唤出失败后，200% 隔离窗复验左侧、上沿命中面板、保持前台及离开收起（build/ie1/fabeb55374e84783a0452101710f16d7）。右侧有 48 DIP 任务栏，按设计不吸附，非任务栏右沿仍待实测。

离线定向通过 Main、Edge、IPC、材质 29 项，设置 7 项，前端模型及设置 10 项，Python 入口与自启 2 项，TS 与 Vite 开发及 product 构建通过。设置测试在沙箱外使用隔离档案复验硬链接，自启脚本替身在仓库临时目录复验路径大小写，未操作真实自启。未打发行包、未跑 L3。

L4 待验：三边实际拖入拖离、三档密度与展开收起、浏览器标签及滚动条点击穿透、最大化唤出不抢焦点、全屏与混合 DPI、编辑和菜单保护、置顶及锁定、切窗/托盘/休眠/退出中断、重启几何恢复、正式设置与托盘双向自启及登录。真实自启变更须另行授权。

根据 DeepSeek Harness 多事项排期与动态重排实测反馈，v0.17.0 增列 [Agent 操作审批体验优化](ROADMAP.md#approval-ux-refinement--agent-操作审批体验)。采用摘要优先、变更对照与按需展开，保留重要风险提示和独立人工审批。用户补充说明与 Agent 推断均不构成批准。本次仅更新规划。

OI-2 已接入 Python 业务层、回环监听及 Main 审批链。默认无授权，不监听。Astra 已完成 CLI、MCP stdio 与独立工具构建。OI-4 由 Neon 负责授权、配对及审批展示，OI-5 由 Astra 负责集成、安全复核、完整回归及 RC，OI-6 由产品负责人完成人工验收及发布决策。候选分工不转移写入权。下次实施须独立授权，先核对 main 根工作树、HEAD、未提交修改与唯一写入会话。

## v0.16.0 Experience Revolution · 发布记录

M3.5 工程与最终人工验收通过，发布结论 GO。沿用 [de9008b 冻结资产](docs/releases/v0.16.0-rc.md)。新档案默认 Slate、浅色、Frosted、372 DIP，历史偏好保留。接受原生失焦纯色，连续缩放成本见[联合验收](docs/architecture/m33c-frosted.md#联合工程验收)。

原 v1.0 三大支柱改为连续独立发布，以降低风险并提前收集反馈。每版独立开发、验收、构建 RC 和正式发布，立项时分别确定里程碑、技术选型、分工与验收标准。

- **v0.18.0 Time Evolution** 首发精确时段管理。Global 用日周网格替换月历入口，单日聚焦与周视图共享入口。
- **v0.19.0 Connectivity** 首发 Google Calendar 双向闭环。复用账户、共享及跨设备能力，降低自建成本。Outlook 与 Tasks / To Do 后置，先验收专属日历，再扩展至已有及共享日历。
- **v1.0.0 Intelligence** 新增智能排期，整合前两版能力。国际化、ICS、引导、设置、文档、无障碍、稳定性与品牌等为成熟度候选，国际化与 ICS 可按依赖提前。

SQLite 保持本地权威，默认不启用同步，无需账户或模型密钥即可离线使用日历。自建账户、云端日历数据库与独立应用数据同步转为远期候选，现有 QQ / 微信服务保留。详见[同步规划](ROADMAP.md#同步模式与使用边界)。同步规划不进入 v0.16.1 或 v0.17。下文早期建议以最新路线图为准。

## v0.16.1 Open Integration · OI-4 前端交付（Neon）· 2026-12-16（待 Astra 接线与 OI-5 集成验收）

Neon 在 `3aaa7697a02cb42f43c96b9b36a44e9aad0a8aa4` 基线上完成 **OI-4 设置中心「集成」页签、内置 Agent 独立开关、CLI/MCP 授权管理、配对示例与只读原生审批展示**，严格限定在 `experiments/windows-shell/calendar/` 前端范围：新增 [open-tools-api.ts](experiments/windows-shell/calendar/open-tools-api.ts)、[open-tools-client.ts](experiments/windows-shell/calendar/open-tools-client.ts)、[open-tools-settings.tsx](experiments/windows-shell/calendar/open-tools-settings.tsx)、[open-tools.css](experiments/windows-shell/calendar/open-tools.css) 与 [open-tools-client.test.mjs](experiments/windows-shell/calendar/open-tools-client.test.mjs)，更新 [icons.tsx](experiments/windows-shell/calendar/icons.tsx)（`PlugIcon` / `TerminalIcon`）与 [settings.tsx](experiments/windows-shell/calendar/settings.tsx)。完整保留工作区原有 `.gitignore`、`experiments/windows-shell/main.js`、`启动开发版（静默）.vbs`、`v0.16.0` 正式版本与全部 Python / Bridge / Runtime / 审批安全代码。

- **独立控制与最小权限配对**：独立提供内置 Calendar Agent 推理开关（`toolsAgent`；明确关闭后保留 QQ 确定性查询、提醒及已授权 CLI/MCP 工具），按 **MCP Server（Stdio JSON）** 与 **CLI（`dcal.exe`）** 分组展示授权（上限 16 份、单授权 4096 次写入登记提示、轮换前置核对说明与禁止复制内部聊天 Token）；新配对 6 项权限默认全部不勾选，勾选 `events.update` / `events.complete` 自动连带勾选 `events.read`，取消 `events.read` 同步撤销依赖项；`memos.create` 独立标注仅新增边界（无正文读取、搜索、修改、删除及无事项级 Undo）。
- **状态完备性与只读审批安全边界**：明确区分未接通 Main/Preload（可手动开启纯内存「离线模拟演示」预览）、加载中、后端离线、凭据台账不可用（`configuration_unavailable`）、监听异常、未授权（不监听）、已授权、结果未知（停止自动重试）以及撤销时的 `cleanupRequired` 清理告警。Renderer 严格不包含 `toolsDecision`、审批票据或任何批准按钮；高风险审批区仅提供六态只读结构化示例与 `dcal.exe` 退出码参考。`dcal.exe` 路径优先读取 Main 下发，缺失时保留明确占位符，不猜测安装目录。
- **待 Astra OI-5 接入的 Main / Preload 受控契约（仅限独立设置窗主帧）**：
  - 建议新增受控 Preload API `window.calendarTools`：`toolsState({}) → {agent, listening, grants, dcalPath?}`、`toolsAgent({enabled}) → {ok}`、`toolsGrant({kind, label, scopes}) → {id}`、`toolsRevoke({id}) → {ok} | {id, revoked:true, cleanupRequired:true}`，以及可选 `onChanged(cb) → off` 变更通知与主程序解析后的 `dcal.exe` 绝对路径 `dcalPath`；如需独立 MCP 总开关，须由后端/Main 单独评审新增，前端未臆造。
- **定向离线验证结果（全绿；未执行全量回归与真机集成）**：`npm.cmd exec --offline -- tsc --noEmit` 通过；`node --test open-tools-client.test.mjs model.test.mjs weather-client.test.mjs` **18/18 通过**（1031.5 ms）；`npm.cmd exec --offline -- vite build --mode product`（56 modules，470 ms，已作为最终产物构建）通过；headless Chrome 基于 mock 在 Slate Light Frosted（`820×680`）与 Modern Dark Solid（`680×640`）核验无水平溢出、`backdropFilterCount=0` 与权限联动正确。真实 Electron 窗体与第三方 MCP 宿主实测留待 Astra OI-5。

## v0.16.0 Frosted 默认体验与设置/独立 AI 适配（Neon）· 2026-12-15（待人工实机验收）

在 `640ecf5` 基线上完成首装默认外观切换、设置中心「天气」独立二级菜单拆分，以及独立设置中心与独立 AI 助理窗口 Frosted（Acrylic）原生与前端适配，未新增第三方依赖、未改 SQLite Schema v1 与 12 条数据安全不变量、未改正式版本号 `v0.15.0` 与用户原有 `.gitignore`：

- **新安装首次启动默认外观**：[desktop_preferences.py](desktop_preferences.py)、[bridge_settings.py](desktop_calendar/bridge_settings.py) 与 [calendar_storage_lifecycle.py](desktop_calendar/storage/calendar_storage_lifecycle.py) 保持旧档案/迁移档案/废弃主题兼容回退 `modern + solid + light + compact` 不变；仅在全新 revision-0 数据库初始化（`_initialize_desktop`）时写入 `INITIAL_DESKTOP_PREFERENCES`（`slate + frosted + light + compact` 372 DIP）。不支持原生 Acrylic 的系统仍按既有策略失败闭合回退为 `solid`。
- **设置中心拆分「天气」平级菜单**：[icons.tsx](experiments/windows-shell/calendar/icons.tsx) 新增 `SunIcon`，[settings.tsx](experiments/windows-shell/calendar/settings.tsx) 将 `WeatherSettingsCard` 从「外观」拆出为紧邻「外观」的平级导航页「天气」（即时生效、无无关「应用修改」提交按钮），并将「主窗口材质」更名为「窗口材质」。
- **独立设置中心与独立 AI 助理 Frosted 适配**：扩展 [window-material.js](experiments/windows-shell/window-material.js)、[bridge-panel.js](experiments/windows-shell/bridge-panel.js)、[main.js](experiments/windows-shell/main.js)、[bridge-preload.js](experiments/windows-shell/bridge-preload.js) 与 [app.tsx](experiments/windows-shell/calendar/app.tsx)，使独立 `--settings-client` 与 `--agent-client` 共享原生 Acrylic 生命周期并保持辅助窗口独立不透明度 `1`（切回 Solid 时主窗恢复原透明度、辅助窗恢复 `1`，在途探测销毁安全忽略）。[tokens.css](experiments/windows-shell/calendar/tokens.css)、[settings.css](experiments/windows-shell/calendar/settings.css)、[weather.css](experiments/windows-shell/calendar/weather.css) 与 [chat.css](experiments/windows-shell/calendar/chat.css) 为两个独立窗口补齐四象限 Frosted 视觉层次（零 `backdrop-filter`，模态 `<dialog>` 设置框、`select option` 与浮层仍保持 100% 不透明 Solid）。
- **离线验证记录（冻结前源码测试全绿，仅 `chat.css` 末次补充 `.standalone-chat-host` 固定尺寸规则后复跑 `vite build`、`capture_frosted.mjs` 与 `vite build --mode product`）**：
  - Python 定向（`test_ui_theme.py`、`test_desktop_storage_startup.py`、`test_bridge_runtime.py`）：**66/66 通过**（9.653 s）；
  - Electron/Bridge Node 定向：`test-window-material.js`（4/4）+ `test-bridge-modes.js`（10/10）+ `test-product-main.js`（7/7）**21/21 通过**，`test-settings.js` **7/7 通过**；
  - 前端校验：`tsc --noEmit` 通过，`model` / `workspace-model` / `quick-add` / `memo-client` / `weather-client.test.mjs` **28/28 通过**，`tailwind.test.mjs` **3/3 通过**，`bench.mjs --compact 100` 与 `--settings 100` 通过（0 无关日历查询/DOM 变更/泄漏监听）；
  - headless Chrome 审计（[capture_frosted.mjs](build/m3-3c-frosted/capture_frosted.mjs) / [visual-metrics.json](build/m3-3c-frosted/visual-metrics.json)）：`ok: true`，Compact / Global / 独立设置中心（含「天气」页）/ 独立 AI 助理四象限极黑极白对比度最低 **4.83:1**，`backdropFilterCount=0`，Solid 回退 `mainAlpha=1`。
  - 已最后执行 `vite build --mode product`（53 modules，454 ms）供 [启动开发版.bat](启动开发版.bat) 实机验收使用。未执行 Python 全量 L3 与真实桌面窗口交互。

## v0.16.0 Frosted 视觉适配（Neon）· 2026-12-15（交付时待验，现人工视觉通过）

Neon 从 Astra 检查点 `0ed9114` 接管完成 **v0.16.0 Experience Revolution Frosted 视觉适配**，严格限定在纯前端样式、设置状态展示与视觉测试契约范围：修改 [tokens.css](experiments/windows-shell/calendar/tokens.css)、[compact.css](experiments/windows-shell/calendar/compact.css)、[workspace.css](experiments/windows-shell/calendar/workspace.css)、[schedule.css](experiments/windows-shell/calendar/schedule.css)、[memo-panel.css](experiments/windows-shell/calendar/memo-panel.css)、[quick-add.css](experiments/windows-shell/calendar/quick-add.css)、[weather.css](experiments/windows-shell/calendar/weather.css)、[chat.css](experiments/windows-shell/calendar/chat.css)、[settings.tsx](experiments/windows-shell/calendar/settings.tsx)（仅 `.material-status-note` 与 `data-state` 纯展示属性）、[settings.css](experiments/windows-shell/calendar/settings.css) 与 [tailwind.test.mjs](experiments/windows-shell/calendar/tailwind.test.mjs)。未修改任何 Python 模块、SQLite Schema、Electron Main / `window-material.js`、Preload / Bridge、正式版本号 `v0.15.0` 或用户原有 `.gitignore`。

- **四象限 Frosted 层次与隔离边界**：在 `[data-material="frosted"]` 下构建 `--frosted-window` / `--frosted-surface` / `--frosted-card` / `--frosted-canvas` / `--frosted-control` / `--frosted-input` 语义变量（壳层透明度：Modern Light `80%`、Modern Dark `82%`、Slate Light `76%`、Slate Dark `80%`，叠加 `--frosted-window-border` 内高光描边；Chrome 辅助区 `34%–40%`），仅作用于宿主通过 `html[data-material="frosted"]` 标记的 `main.compact`（三档密度 `372/420/460 DIP`）与 `main.workspace`（Month `.grid` 单层背景面纱、Flow/Timeline 画布、左右侧栏与嵌套 `.side-chat` 透明容器），全程零 CSS `backdrop-filter`。Solid 默认外观保持 100% 不透明且无回归。
- **不透明弹层、独立窗口与粘性表头保护**：移除会误透到弹层中的 `main.workspace` blanket `--surface-*` 透明覆盖；`.grid > label`、`.axis-corner`、`.axis-day`、`button.axis-name` 使用不透明 `--frosted-sticky` / `--frosted-sticky-panel` 消除滚动重影；`.window-menu-panel`、`.record-menu`、`.quick-add-popover`、`.cat-dropdown-pop`、`.memo-panel[data-variant="popover"]`、`.command-palette`、`.event-editor`、`.settings-center` 及独立 `.agent-chat[data-standalone="true"]` 均保持 100% 不透明。新增 `.material-status-note`（`frosted` / `fallback` / `checking` 状态样式）。
- **冻结源码离线验证（全绿；完整 L3 与实机联合验收未自动执行）**：
  - `tsc --noEmit` 与 `vite build --mode product`（53 modules，409 ms，已作为最终构建执行供 [启动开发版.bat](启动开发版.bat) 使用）通过；
  - 前端与 Tailwind 测试：`day` / `quick-add` / `memo-client` / `editor-client` / `model` / `weather-client.test.mjs` **33/33**、`tailwind.test.mjs` **3/3**（覆盖 4 套 Solid WCAG 与 4 套 Frosted 壳层透明/不透明弹层/Solid 还原断言）；
  - Electron/Bridge Node 测试 **35/35**（`test-window-material` 3/3、`test-bridge-modes` 10/10、`test-product-main` 7/7、`test-settings` 7/7、`test-bridge` 8/8）；
  - 性能防退化（`bench.mjs`）：`--compact 100`（`selection.p50=16.7ms`、`projectionRequests=0`、`editDelta=6/6`、`pythonIdlePercent=0`）、`--global 100`（`clickQueries=0`、`resizeQueries=0`、`dragQueries=0`、`dayQueries=0`）、`--settings 100`（`calendarRequests=0`、`calendarMutations=0`、`hiddenListeners=0`）；
  - 无头 Chrome 视觉与对比度审计（[visual-metrics.json](build/m3-3c-frosted/visual-metrics.json) 与 `build/m3-3c-frosted/` 共 20 张 PNG，不入库）：极端 `#000000` / `#FFFFFF` 背景下最弱 Chrome 文字对比度仍达 **4.84:1–7.92:1**（正文字与卡片 **11.14:1–17.85:1**），`backdropFilterCount=0`，粘性表头与弹层 `alpha=1`。
- **未运行与待联合人工验收项**：未运行 Python 完整 L3、`--m33c --formal-material` 实机脚本与真实桌面窗口交互；Windows 原生 Acrylic 聚焦/失焦退化、四象限与三档密度实机外观、透明度滑块与系统辅助功能/对比度降级、完整生命周期及 Solid vs Frosted DWM/GPU 对照待用户与 Astra 联合验收后收口 M3.5。

## M3.3-C 路线 B 首轮验证 · 2026-12-15（历史记录）

主工作区从 Neon 移交 Astra，基线 `b42f66a`，保留 Global 日程卡片调整。正式 React 页面聚焦时可使用 Acrylic，Compact 与 Global 在受控失焦测试中均失去背景响应，DWM 仍返回 3。建议暂不跳过 v0.16.0。Solid 默认行为不变，未启动视觉适配或发布收口。证据、限制及复验命令见 [M3.3-C 报告](docs/architecture/m33c-frosted.md)。

## M3.3-B 天气胶囊与设置中心界面 · 2026-12-15（GO）

Neon 从 Astra 检查点 `efad1bf` 接管前端实施完成 M3.3-B，未修改 Python、SQLite、Electron Main、Bridge/Preload、类型契约 `weather-api.ts`、正式版本号 `v0.15.0` 或用户原有 `.gitignore`。新增 [weather-client.ts](experiments/windows-shell/calendar/weather-client.ts)、[weather-capsule.tsx](experiments/windows-shell/calendar/weather-capsule.tsx)、[weather-settings.tsx](experiments/windows-shell/calendar/weather-settings.tsx)、[weather.css](experiments/windows-shell/calendar/weather.css) 与 [weather-client.test.mjs](experiments/windows-shell/calendar/weather-client.test.mjs)，并接入 [app.tsx](experiments/windows-shell/calendar/app.tsx)、[workspace.tsx](experiments/windows-shell/calendar/workspace.tsx) 与 [settings.tsx](experiments/windows-shell/calendar/settings.tsx)。

严格复用 `window.calendarWeather`：默认关闭、不读取设备位置、首次启用先展示隐私说明、IME 安全城市搜索（2s 冷却与候选令牌选择，不提交经纬度）、Open-Meteo (CC BY 4.0) 与 GeoNames 纯文本可复制归属说明、先订阅 `onChanged` 再读状态、冷启动 `due` 延迟 3s 触发刷新、单 `retryAfter` 定时器调度与零延迟防循环，以及离线/关闭/未就绪时静默隐藏并回收空间，确保日历交互与关闭期间零多余定时器/监听器/IPC。

离线定向验证全部通过：TypeScript 检查、Vite Production 构建（`--mode product`，53 modules）、前端单测 33/33（含 M3.3-B 天气客户端与 SSR 5 组）、`tailwind.test.mjs` 3/3、Electron/Bridge Node 32/32（`bridge-modes` 10、`product-main` 7、`settings` 7、`bridge` 8）、`bench.mjs` `--compact`/`--global`/`--settings` 100（日历零退化）及无头 Chrome 视觉与溢出校验（截图与指标见 [visual-metrics.json](build/m3-3b/visual-metrics.json)，涵盖 Modern/Slate × Light/Dark、Compact `372/420/460 DIP`、Global `1280/1100/1040/800` 响应式与设置页多状态）。开发阶段未跑 Python L3。用户随后确认 M3.3-B 人工验收通过。

## M3.3-A 天气服务与 Bridge · 2026-12-15（定向离线验证完成）

用户将主工作区从 Neon 移交 Astra，基线 `9365967`。新增 [天气服务](desktop_calendar/weather.py)、受控 Bridge 及 [TypeScript 契约](experiments/windows-shell/calendar/weather-api.ts)。默认关闭，用户主动搜索并确认城市。SQLite v1 普通偏好保存城市和授权世代，天气缓存独立于档案。无新增依赖。M3.4 智能排期延期至 v1.0.x。

定向 Python 34 项（weather、bridge_runtime、quick_memos）、Node 32 项（bridge、bridge-modes、settings、product-main）和 TypeScript 检查通过。仅用合成档案和替身，不重复 A0 联网测试。未跑 L3、发行构建或真实窗口。M3.3-B 待授权，见 [Neon 实施 Prompt](docs/development/M3-3B-NEON.md)。M3.3 整体尚未验收。

## M3.2-B 快捷备忘录界面及交互 · 2026-12-15（GO）

Neon 在 `5bb27a03`（M3.2-A）基线上完成 **M3.2-B Global 左侧栏快捷备忘录界面与交互**，严格复用 SQLite v1 受保护存储与 [memo-api.ts](experiments/windows-shell/calendar/memo-api.ts) 中 `window.calendarMemos` 五个 Global-only 接口；未修改任何 Python 模块、SQLite Schema、Bridge/Electron Main、Compact 挂件或正式版本号 `v0.15.0`，保留原有 `.gitignore` 修改，未启用 Frosted。分阶段备份保存在 `build/m3-2b-backup/`，视觉截图与实时隔离指标保存在 `build/m3-2b/`（`9` 张 PNG + `visual-metrics.json`）。

- **独立纯文本状态机与异常隔离**：新增 [memo-client.ts](experiments/windows-shell/calendar/memo-client.ts)，实现 Unicode 码点（$\le 2000$）/ NUL / 孤立代理对 / 非空白校验、`MemoErrorCode` 白名单脱敏与 Electron IPC 包装剥离、乱序 `memoState` 丢弃、单在途写入队列与在途继续输入草稿合并（不覆盖最新输入）、`replayed`/非最新 `committedRevision` 重读核对、`memo_conflict` / `memo_operation_conflict` / `memo_not_found` 草稿保留与人工解决、`memo_stale_session` 停止旧队列不跨档自动提交、`execution_uncertain`/断线停止盲重试并同世代查 `memoReceipt`（含 32 条窗口逐出识别）、跨恢复 `epoch` 隔离旧草稿并禁止跨世代查回执，以及错误读取保留原列表不空覆；模块内存单例保持全局隐藏重挂连续性（零 `localStorage` / 持久缓存）。
- **左侧栏协调布局与四套 Solid**：新增 [memo-panel.tsx](experiments/windows-shell/calendar/memo-panel.tsx)、[memo-panel.css](experiments/windows-shell/calendar/memo-panel.css) 与 [icons.tsx](experiments/windows-shell/calendar/icons.tsx) `MemoNoteIcon`，接入 [workspace.tsx](experiments/windows-shell/calendar/workspace.tsx) 与 [workspace.css](experiments/windows-shell/calendar/workspace.css)。支持默认折叠零冷启 IPC、按需首展读取、纯文本多行预览与自动换行（204px 窄栏零横溢）、1 秒防抖与 IME 组合输入保护、空白编辑不误删、两步内联确认删除、收起/隐藏/切回 Compact 前安全落盘、编辑区内保留原生 `Ctrl+Z`（`Ctrl+Enter` 立即保存、`Escape` 收回列表）以及 $\le 980\text{px}$ 窄屏顶栏弹出入口。
- **冻结源码离线验证（全绿，未跑完整 L3 与 Python 重测）**：
  - `tsc --noEmit`、`vite build`（50 模块，468 ms）与 `vite build --mode product`（`--mode product` 已最后执行供开发版启动）均通过；
  - 前端与 Bridge 定向单测：`memo-client.test.mjs` / `quick-add` / `editor-client` / `model` / `day.test.mjs` **27/27**（4.38s）、`tailwind.test.mjs` **3/3**（5.91s）、`test-bridge-modes.js` + `test-product-main.js` **16/16**（0.24s）、`test-bridge.js` **7/7**（7.87s）全部通过；
  - 性能防退化（`bench.mjs --global 100` / `--compact 100`）全部通过：Global `clickQueries=0`、`resizeQueries=0`、`dragQueries=0`、`dayQueries=0`、`visibilityCycles=3`、`releasePreferenceWrites=1`；Compact 切日 `projectionRequests=0`、单事项更新 `projections=0`、`pythonIdlePercent=0`；
  - 无头 Chrome 隔离实测（`build/m3-2b/visual-metrics.json`）：冷启折叠态备忘录 IPC = **0**；首次展开 = `1` 次 `memoState`；中文 IME 组合期输入 = `0` 次写 IPC；1s 防抖保存 = `1` 次 `memoCreate` + `1` 次确认 `memoState`；期间日历 IPC = **0**、`.work-center` DOM 变更 = **0**、编辑区内 `Ctrl+Z` 日历撤销 = **0**、四象限及 `860×680` 窄窗横溢均为 `false`。
- **Compact Stitch 视觉对齐与备忘录折叠预览优化 · 2026-12-15（GO）**：在 `3148a34` 基线上按 Stitch 设计稿与人工走查反馈完成纯前端精细打磨，保留 Python / SQLite Schema / Bridge / Main / 三档密度尺寸 / `v0.15.0` 不变，分阶段备份保存在 `build/m3-2b-polish-backup/`，视觉产物与实时指标保存在 `build/m3-2b-polish/`（`14` 张 PNG + `visual-metrics.json`）。
  - **Compact 挂件（[app.tsx](experiments/windows-shell/calendar/app.tsx)、[compact.tsx](experiments/windows-shell/calendar/compact.tsx)、[compact.css](experiments/windows-shell/calendar/compact.css)、[calendar-components.tsx](experiments/windows-shell/calendar/calendar-components.tsx)、[quick-add.tsx](experiments/windows-shell/calendar/quick-add.tsx)、[quick-add.css](experiments/windows-shell/calendar/quick-add.css)、[icons.tsx](experiments/windows-shell/calendar/icons.tsx)）**：顶栏对齐图标化置顶开关、对角放大与无框月份导航；快录栏将 `◆ DDL` 置于分类色点之前；日程卡片头部改为「`今日日程 N` / `临近 DDL M` / `习惯 done/total`」分段选项卡 + `+ 完整新增`，保留 `.agenda-toggle` 收起/展开契约；`今日日程` 展示无多余标题的紧急 DDL 雷达条（含 `已逾期 N 天` / `24h 内到期`）、右上角对齐投影时刻的分组日程行及卡片底部「`每日习惯`」一键打卡胶囊；`临近 DDL` 与 `习惯` 选项卡分别提供完整列表与清单管理入口，未添加任何 M3.3 天气胶囊或 M3.4 占位。
  - **Global 快捷备忘录折叠预览（[memo-client.ts](experiments/windows-shell/calendar/memo-client.ts)、[memo-panel.tsx](experiments/windows-shell/calendar/memo-panel.tsx)、[memo-panel.css](experiments/windows-shell/calendar/memo-panel.css)）**：`activate()` 按需加载初始状态（`MemoController` 构造及无 `window.calendarMemos` 环境仍 0 IPC），默认折叠态直接以纯文本预览最新至多 3 条备忘录（每条最多 2 行截断，超出显示 `展开全部 N 条 ›`），点击预览条目直达对应备忘录编辑，展开态编辑器、列表、冲突恢复及窄屏弹层保持不变。
  - **冻结源码离线验证**：`tsc --noEmit`、`vite build`、`vite build --mode product` 均通过；前端单测（`day` / `quick-add` / `memo-client` / `editor-client` / `model` **28/28**、`tailwind.test.mjs` **3/3**）与 Electron/Bridge 单测（`test-bridge-modes` + `test-product-main` **16/16**、`test-bridge` **7/7**）全绿；`bench.mjs --compact 100`（`372/420/460` 三档 × `560/756` × `1x/1.5x/2x`，`selection.agenda=30`、`editDelta.agenda=6`、`projectionRequests=0`）与 `bench.mjs --global 100` 通过；`build/m3-2b-polish/` 实测四套 Solid、`372/420/460` 密度、`临近 DDL` / `习惯` 选项卡、点击底部胶囊打卡及 Global 折叠预览展开均无水平/垂直溢出且 0 无关日历 IPC。
- **用户验收**：M3.2-B 人工通过，M3.2 整体 GO。保留 Neon 的 Compact / Global 调整 `d021c4d`、`9365967`。

## M3.2-A 快捷备忘录数据基础及 Bridge · 2026-12-15（定向离线验证完成）

用户确认 M3.1 GO，主工作树 main 从 Neon 移交 Astra。基线 `b242aef`。方案 B+ 使用 SQLite Schema v1 的单个受保护偏好行，备忘录独立修订号与有限回执随档案备份，不推进日历游标，不发布日历变更，不进入通用设置。仅 Global 主框架开放五个具名方法。保留 [M1 十二条不变量](docs/architecture/m1-foundation.md#m1-数据安全硬性验收条件)。

- 验证范围为 Python 156 项、Node 23 项定向离线用例、TypeScript 检查及 v0.15.0 包内存储模块兼容验证。未跑 L3、真实窗口或发行构建。证据及 [Neon M3.2-B 实施 Prompt](docs/development/M3-2B-NEON.md) 已准备。
- 当前未实施界面，M3.2 整体尚未验收。下一次写入权移交以用户授权为准。保留原有 `.gitignore` 修改。

## M3.1 快录栏增强 · 2026-12-15（GO）

Neon 在 M2 检查点 `9d0c83bc`（产品基线 `4a59a942`）上完成 **M3.1 快录栏增强**（快捷分类色点选择器 + DDL 一键切换增强），保留用户原有 `.gitignore` 修改、正式版本 `v0.15.0`、SQLite Schema v1 与 12 条数据安全不变量，零 M3.2–M3.4 功能及 Frosted 启用，零新增依赖，尚未推送或发布。分阶段备份保存在 `build/m3-1-backup/`，视觉截图与实时行为指标保存在 `build/m3-1/`（`12` 张 PNG + `visual-metrics.json`）。

- **共享快录组件与三档密度适配**：新增 [quick-add-model.ts](experiments/windows-shell/calendar/quick-add-model.ts)、[quick-add.tsx](experiments/windows-shell/calendar/quick-add.tsx) 与 [quick-add.css](experiments/windows-shell/calendar/quick-add.css)，在 Compact [app.tsx](experiments/windows-shell/calendar/app.tsx)（`372 / 420 / 460 DIP` 分别直显 `3 / 4 / 5` 个动态分类色点与 `+N` 溢出入口）与 Global 右栏 [workspace.tsx](experiments/windows-shell/calendar/workspace.tsx) 共用同一状态机，四套 Solid 象限下零换行、零水平溢出；弹层向上展开且有界滚动，不越出 Compact 折叠态或 Global 侧栏边界。
- **分类颜色语义与交互保护**：点击分类色点建立真实 `category_id` 关联（`color_mode='inherit'`）；显式自选颜色保持 `color_mode='override'`，切换分类不无提示覆盖自定义色，并可随时恢复跟随分类色；同色/长名称分类通过 Hover 提示、选中对勾双环与名称弹层列表区分；外部删分类后提示失效状态并由 Python 权威校验拒绝错误归类；`◆ DDL` 与「普通 / 紧急 / DDL」双向同步（取消 DDL 优先恢复此前非 DDL 类型），提交成功清空标题并复位 DDL、失败保留草稿，支持 IME 组合输入与连按去重保护。
- **最小 Python / Bridge 扩展**：[calendar_core.py](calendar_core.py)、[calendar_event_service.py](calendar_event_service.py)、[event_commands.py](event_commands.py)、[bridge_runtime.py](desktop_calendar/bridge_runtime.py) 与 [bridge-panel.js](experiments/windows-shell/bridge-panel.js) 扩展 `compactInfo.categories` 及 `create` 可选白名单字段（`kind`/`color`/`categoryId`/`colorMode`），复用 `event_input.build_event_candidate` 与既有单事项增量通知/Undo/Redo，零新独立 Store 或第二套创建流程。
- **冻结源码离线验证（全绿，未跑完整 L3）**：
  - `tsc --noEmit`、`vite build`（47 模块，435 ms）与 `vite build --mode product`（46 模块，423 ms）通过；
  - 前端与 Bridge 定向单测：`quick-add` / `editor-client` / `model` / `day.test.mjs` **20/20**、`tailwind.test.mjs` **3/3**、`test-bridge-modes.js` + `test-product-main.js` **15/15**、`test-bridge.js` **7/7** 全部通过；
  - Python 定向 4 套件（`test_calendar_core.py`、`test_event_input.py`、`test_bridge_runtime.py`、`test_calendar_event_service.py`）**121/121 通过**（5.899 s）；
  - 性能防退化（`bench.mjs --compact 100` / `--global 100`）通过：切日 `projectionRequests=0`、单事项新增 `projections=0`、全局点击/拖宽/缩放查询均为 `0`、`pythonIdlePercent=0`；无头 Chrome 实测点选分类/切换 DDL/输入标题产生 `0` 次 IPC。
- **用户验收**：用户确认 M3.1 人工验收通过，检查点 `b242aefbf17cd2c7290fe89c3d3a24377c83303b`。

## M2-D / M2 内部 Alpha 收口 · 2026-12-15（GO）

**用户确认 M2-D 与 M2 内部 Alpha 实测未发现问题，验收通过。** 产品基线为 `4a59a9420b22007904b1454721dbe1724d9be58e`，包含日程副标题清理和独立 AI 窗口无边框化。下一工作单元为 M3.1 快录栏增强，正式发布路线另定。详细清单、截图索引、完整测试数据及检查点序列见 [M2-ALPHA-ACCEPTANCE.md](docs/development/M2-ALPHA-ACCEPTANCE.md)。

Neon 在 `7d475cd` 基线上完成 M2-D 全部剩余存量界面重构、跨界面一致性治理（D5）与全量 L3 / 前端 / 性能防退化收口验证（D6）。严格保留用户 `.gitignore` 修改、正式版本 `v0.15.0`、SQLite Schema v1 与 12 条数据安全不变量，零 M3 特性与 Frosted 启用，零新增依赖、未推送或发布。分阶段备份保存在 `build/m2-d-backup/`，视觉验证产物保存在 `build/m2-d/`（41 张 PNG / 43 项审计指标）。

- **并行分工与统一集成（单工作树互斥写入）**：调度 `editor-management-engineer`（`editor.tsx`/`editor.css`/`management.tsx`）、`settings-center-engineer`（`settings.tsx`/`settings.css`/`settings-entry.tsx`）、`ai-assistant-engineer`（`chat.tsx`/`chat.css`）、`command-panel-engineer`（`command-panel.tsx`/独立 `command-panel.css`）及只读 `M2-D Read-Only QA Auditor`；共享代币/图标、D5 全量一致性修补与全部 Git 检查点（`f9ac516`、`2cb3c6f`、`79c8033`、`d8bb9d5`、`b75f527`、`8f8f1ce`、本 D6 提交）由 Neon 主控统一落实与核验。
- **M2-D1–D4 重构范围**：完成事项/习惯/分类/批量编辑器与 `.record-menu` 右键菜单、八选项卡设置中心与动态 Token 主题预览卡、Global AI 侧栏与独立 AI 窗口（含置底固定操作按钮与 20 条有界分页）、Ctrl+K 搜索 / 未来 7 天 / 全部 DDL 面板四级徽章与键盘焦点归位；在 `tokens.css` 补充四象限高对比实心危险操作代币与暗色原生控件继承规则。
- **D5 QA 与视觉闭环**：修复 AI `OperationPlan` 多候选项叠压裁剪、设置预览外置切换实时同步、`681×640` / `280px` 侧栏分页横溢、CommandPanel `week`/`ddl` 选项卡方向键 `↑↓ + Enter` 激活失效、Slate Dark 危险卡片头背景覆盖、只读失效控件态、切换会话残留回执及 `tailwind.test.mjs` 过渡竞态（未放宽任何断言）。
- **冻结基线（`8f8f1ce`）全量离线验证（全绿）**：
  - `npm.cmd run build`（44 模块，559 ms）与 `vite build --mode product`（43 模块，658 ms）均通过；
  - 前端单测（`model`/`day`/`editor-client`/`chat-client`/`settings-delivery`/`tailwind.test.mjs`）**20/20 通过**（10.52 s）；
  - `bench.mjs`（`--compact`/`--global`/`--editor`/`--settings`/`--chat` 100）**5/5 全部通过**（零投影退化/零隐藏监听泄漏）；
  - Node Main/Preload（`test-product-main.js` + `test-bridge-modes.js`）**15/15 通过**；Node Bridge/Settings（`test-settings.js` + `test-bridge.js`）**13/13 通过**；
  - Python 全量 L3（`py -3 tools/run_tests.py --all`）**1260/1260 通过（OK）**（271.842 s，0 失败、0 跳过）；
  - 无头视觉审计（`build/m2-d/visual-metrics.json`）**43/43 项 0 水平溢出、0 按钮裁切、表面对比度 14.06–17.06**。

## M2-B / M2-C · 2026-12-14（真实桌面联合人工验收 · GO）

**用户真实 Windows 桌面联合人工验收（M2-A2 + M2-B + M2-C）已全部通过，未发现阻断问题，正式标记为 GO**，工程检查点 `7d475cd2626f774e11f43bf8b3ee281be9da87c5`，已授权进入 M2-D 剩余界面重构与内部 Alpha 收口。

Neon 在 `9e6f5b6`（`M2-A2`）基线上完成 **M2-B（Global 全局工作台与排期视图重构）** 及 **M2-C（Compact 桌面挂件重构与 372 / 420 / 460 DIP 三档布局密度）**。保留用户原有 `.gitignore` 修改，严格排除全部 M3 特性与 Frosted 正式启用，保持 SQLite Schema v1 与 12 条数据安全不变量不变，未修改正式版本、未新增依赖、未推送或发布。分阶段原件备份保存在 `build/m2-bc-backup/` 与 `build/m2-c2-backup/`，视觉截图与报告保存在 `build/m2-bc/`。

- **M2-B Global 工作台与安全窗口控制（检查点 `4a9a703`、`9df2d4e`）**：[workspace.tsx](experiments/windows-shell/calendar/workspace.tsx)、[workspace.css](experiments/windows-shell/calendar/workspace.css)、[schedule.tsx](experiments/windows-shell/calendar/schedule.tsx)、[schedule.css](experiments/windows-shell/calendar/schedule.css) 完成 48px 统一命令顶栏、分类多选与「全部 DDL」命令入口、底部集成多选批量栏、响应式窄窗断点自适应（实测 860×680 零重叠/零裁切），以及 `Flow` / `Timeline` 在四套 Solid 象限下的语义 Token 与多选/拖拽高亮重构。[bridge-preload.js](experiments/windows-shell/bridge-preload.js) 与 [main.js](experiments/windows-shell/main.js) 新增仅对 `--global-client` 且主 Frame 生效的 `maximize` 最小 IPC，并在最大化期间跳过 `geometry-settled` 保存、退出持久化 `getNormalBounds()`。
- **M2-C Compact 与三档独立布局密度（检查点 `28ca9b9`、`7d475cd`）**：[app.tsx](experiments/windows-shell/calendar/app.tsx)、[compact.tsx](experiments/windows-shell/calendar/compact.tsx)、[compact.css](experiments/windows-shell/calendar/compact.css) 重构极简顶栏、今日/选中与紧急 DDL 概览卡、六周点阵月历、胶囊快录栏、折叠式议程+双层 DDL 卡片与底部快捷坞；通过 `compact_density` 独立配置驱动 `compact`（372 DIP）/ `standard`（420 DIP）/ `spacious`（460 DIP）三档（仅调节间距/排版/截断，禁用 CSS `zoom`/`scale`），仅作用于 `--compact-client` 的 Compact `<main data-density>`，不影响 Global、设置或独立 AI 窗口。
- **老用户迁移与 Electron 原生几何保护**：[desktop_preferences.py](desktop_preferences.py)、[calendar_core.py](calendar_core.py)、[bridge_settings.py](desktop_calendar/bridge_settings.py) 对缺失/非法 `compact_density` 解析为 `'compact'`（372 DIP）且不篡改老库；[calendar_storage_lifecycle.py](desktop_calendar/storage/calendar_storage_lifecycle.py) 与 [sqlite_calendar_repository.py](desktop_calendar/storage/sqlite_calendar_repository.py) 在全新安装 `_initialize_desktop()` 通过 `seed_initial_preferences({'compact_density': 'standard'})` 持久化默认 `'standard'`（420 DIP）同时保持空库 `revision == 0`（首条写入仍为 `revision == 1`）。[settings.tsx](experiments/windows-shell/calendar/settings.tsx)「外观 → 窗口外观」新增「紧凑窗口密度」实时切换；`main.js` 设置 `minWidth: 372`，`resizeCompact()` 根据窗口与当前显示器工作区左右边距关系（`distRight < distLeft` 保持右缘）单次 `setBounds` 同步宽高并恢复锁定，零 `setPosition` 漂移。
- **并行分工（单工作树互斥写入）**：调度 `global-workspace-engineer`（`workspace.tsx/css`）、`schedule-views-engineer`（`schedule.tsx/css`）、`compact-widget-engineer`（M2-C 初版 `app.tsx`/`compact.tsx`/`compact.css`）及只读 `M2-BC QA Reviewer`（安全/性能/对比度/缺陷审计），共享底座、跨层集成、QA 修复、三档密度及全部 Git 检查点均由 Neon 主控统一落实与核验。
- **离线构建、性能与定向回归结果**：
  - `npm.cmd run build`（43 模块，682 ms）与 `vite build --mode product`（42 模块，462 ms）均通过；`model/day/tailwind.test.mjs` **14/14 通过**（四象限 WCAG 对比度 $\ge 4.5:1$）。
  - Node Main/Preload（`test-product-main.js` + `test-bridge-modes.js`）**15/15 通过**；Node Bridge/Settings（`test-settings.js` + `test-bridge.js`）**13/13 通过**；Python L1/L2 定向 8 组套件（含偏好/生命周期/升级快照/离线降级/仓储契约/DPI）**138/138 通过**。
  - `bench.mjs`（`--compact`/`--global`/`--editor`/`--settings`/`--chat` 100）全数通过；Compact 三档 × 560/756 × 1x/1.5x/2x DPI 无溢出，切换密度零日历投影查询，切日 `p50=16.8ms / p95=20.5ms`、`cells=60 / agenda=30`、`projectionRequests=0`、`pythonIdlePercent=0`。
  - `build/m2-bc/` 收录 21 张无头 Chrome PNG 截图与 28 项 100%/200% DPI 溢出校验指标（均 `horizontalOverflow: false`、`verticalOverflow: false`）。真实 Windows 桌面冷启动、系统深浅联动、100%/200% DPI 实时密度切换及贴边锚定、Global 最大化还原等已由用户联合人工验收通过（GO）。

## M2-A2 · 2026-12-14

Neon 在 `e8a2a5b`（`M2-A1`）基线上完成 **M2-A2：明暗模式持久化、原生窗口外观同步、隐藏重挂恢复与最小设置入口**，尚未进入 M2-B（等待人工视觉/窗口验收及后续授权）。保留用户原有 `.gitignore` 修改，保持 SQLite Schema v1、Compact 几何（372 × 498/696 DIP）与 `Solid` 正式材质不变，未修改正式版本、未新增依赖、未推送或发布。修改前原件保存在 `build/m2-a2-backup/`。

- **Python 持久化与兼容边界**：[desktop_preferences.py](desktop_preferences.py) 新增 `APPEARANCE_MODES = ('light', 'dark', 'system')`、`DEFAULT_APPEARANCE_MODE = 'light'` 与 `normalize_appearance_mode`，[calendar_core.py](calendar_core.py) 与 [bridge_settings.py](desktop_calendar/bridge_settings.py) 对缺失字段兼容、非法提交拒绝、损坏库只读回落 `'light'`；`system` 仅保存 `'system'`，系统深浅切换零持久化。
- **Electron 原生外观、启动预读与生命周期同步**：[main.js](experiments/windows-shell/main.js) 建立四象限 `WINDOW_BACKGROUNDS`、`WeakMap` 去重、按需 `nativeTheme` 监听与 `before-quit` 清理、`syncNativeThemeSource` 以及开发/正式双路 `prepareStartup` / `prepareProduct` 启动预读（`bridge-panel` 在首次 `connect` 单次消费 `preloadedAppearance` 替代全量 `settingsState`，净增 Python IPC 为 0）。[bridge-panel.js](experiments/windows-shell/bridge-panel.js) 为独立设置/AI 窗口补充 `ready-to-show` / `did-fail-load` / 1500ms 兜底与提前关闭/隐藏/退出定时器清理。
- **隐藏重挂恢复与防竞态状态镜像**：[bridge-preload.js](experiments/windows-shell/bridge-preload.js) 解析最小白名单 `--initial-*` 启动参数并在 preload 持久维护 `system-color-mode` / `appearance-change` 实时镜像（`currentAppearanceHint`、`systemColorMode`、`onSystemColorMode`），保证 Compact / Global 隐藏卸载 React 后重新显示仍读取最新外观与系统深浅，无额外 Python 查询。
- **React 解析 Hook、设置入口与深色可读性修复**：[settings-client.ts](experiments/windows-shell/calendar/settings-client.ts)、[app.tsx](experiments/windows-shell/calendar/app.tsx)、[workspace.tsx](experiments/windows-shell/calendar/workspace.tsx) 统一挂载 `applyInitialRootAppearance`、`useResolvedAppearance` 与单调 `seq` 竞态保护；[settings.tsx](experiments/windows-shell/calendar/settings.tsx) 新增「外观 → 窗口外观」（浅色 / 深色 / 跟随系统，不修改 `WindowMenu`）；[settings.css](experiments/windows-shell/calendar/settings.css)、[compact.css](experiments/windows-shell/calendar/compact.css)、[workspace.css](experiments/windows-shell/calendar/workspace.css) 将前景色 `var(--accent)` 对齐为 `var(--accent-text)`。
- **离线验证与已知基线差异**：Python L1/L2（`test_ui_theme.py`、`test_bridge_runtime.py`、`test_calendar_repository_contract.py`）**40/40 通过**；Node `test-bridge-modes.js` **7/7 通过**、`test-settings.js` + `test-bridge.js` **13/13 通过**、`test-product-main.js` **4/5 通过**（新增 `Main syncs nativeTheme...` 与另 3 项通过；基线既有 `test-product-main.js:77` 因 `db2da0e` 后仍以 `getBounds: () => ({})` 模拟旧坐标而报 `x: NaN, y: NaN`，本阶段未改 `resizeCompact` 与该旧用例）。前端 `npm.cmd run build`（42 模块，651 ms）、`vite build --mode product`（41 模块，597 ms）、`model/day/tailwind.test.mjs` **14/14 通过**，`bench.mjs --compact 100` 与 `bench.mjs --settings 100` 通过（selection `p50=16.7ms`, `dom=489`, `pythonIdlePercent=0`, `calendarRequests=0`, `hiddenListeners=0`）。真实 Electron 冷启动闪白、Windows 系统深浅联动、隐藏唤起及未重构页面整体深色验收待人工 L4 核验。

## M2-A1 · 2026-12-14

Neon 在 `63d710f`（最后产品代码 `db2da0e`）基线上完成 **M2-A1：统一设计 Token 与共享组件验证**，尚未进入 M2-A2（等待单独授权）。保留用户原有 `.gitignore` 修改，未修改正式版本、Python 业务层、Electron Main 或其他页面，未推送或发布。修改前原件与差异备份保存在 `build/m2-a1-backup/`。

- **四象限 Solid Design Tokens 与材质正交边界**：[tokens.css](experiments/windows-shell/calendar/tokens.css) 建立 `Modern / Slate × Light / Dark` 四套完整语义变量（Modern Light 暖纸与主强调色 `#4d5bce`，Modern Dark 暖炭与按钮 `#5663d4` / 强调文字 `#949ff5`，Slate Light 冷岩灰 `#f1f5f9` / `#4f46e5`，Slate Dark 深海岩蓝 `#141c2b` / `#192233` 与 `#4f46e5` / `#93a4ff`）。将 `[data-material="solid"]` 剥离至末尾独立材质抽象层，确保不会覆盖 `[data-color-mode="dark"]`；在 `[data-theme], [data-color-mode]` 边界重新绑定全部旧版兼容别名；预留 `[data-material="frosted"]` 透明度与高光变量接口（零 `backdrop-filter`，默认未启用）。
- **Tailwind 语义别名与共享 `WindowMenu` 验证**：[tailwind.css](experiments/windows-shell/calendar/tailwind.css) 在保持 `tw:` 前缀、禁用 Preflight 及 `@source "./*.tsx"` 的前提下扩展 `@theme inline` 语义色与圆角别名（`--radius-ui-*` 避免循环引用）。[compact.tsx](experiments/windows-shell/calendar/compact.tsx) 与 [compact.css](experiments/windows-shell/calendar/compact.css) 对齐共享 `WindowMenu` 语义状态样式（保持首项为主题切换契约）。[bench.mjs](experiments/windows-shell/calendar/bench.mjs) 同步 Modern `--accent` 契约断言（`#6273d9` → `#4d5bce`）。
- **离线构建与无头浏览器核验**：`npm.cmd run build`（`tsc --noEmit && vite build`，42 模块，937 ms）与 `npm.cmd exec --offline -- vite build --mode product`（41 模块，436 ms）通过；[tailwind.test.mjs](experiments/windows-shell/calendar/tailwind.test.mjs)、`day.test.mjs`、`model.test.mjs` 串行 **12/12 通过**（含无头 Chrome CDP 核验四象限计算色、默认/Hover/Selected/Danger/`kbd`/强调按钮对比度均 $\ge 4.5:1$、`focus-visible` 2px 轮廓、Disabled 语义文字色与 Frosted 预留 alpha）；`node bench.mjs --compact 100` 通过（30 次切日 0 次投影查询、Modern/Slate 切换与 1x/1.5x/2x Compact 几何通过）；Python L1 `test_ui_theme.py -k legacy_theme` 1/1 通过。
- **未重构页面影响与后续衔接**：未改造页面在当前默认 `light + solid` 下沿用完整旧变量别名；[settings.css](experiments/windows-shell/calendar/settings.css) 主题预览缩略图硬编码 `#6273d9` 及 `workspace.css`/`editor.css`/`chat.css` 个别浅色硬编码阴影与混合色留待 M2-B/D 对齐。真实桌面 L4 与整体回归待后续检查点及 Alpha 验收统一处理。

## CLEAN-002 / CLEAN-003 · Neon 接手入口 · 2026-12-14

M1 最后产品检查点 `db2da0ea254b70c6640e742e6aa96b5a686f0990` 在本地 main，未推送或发布。M2 尚未开始，等待单独授权。交接时复核实际 HEAD 和工作区，保持根工作树单一写入会话。

CLEAN-002 已归档 10 份文档。CLEAN-003 已验收，两轮合计净释放 27.38 GB，项目目录约 6.39 GB。旧的两个恢复 ZIP 已按授权删除，详见 [清理记录与保留边界](docs/development/CLEAN-003-REPORT.md)。本次本地检查点包含归档、交接和三个开发脚本，产品基线不变。运行 `git status -sb -uall` 和 `git log -2 --oneline` 确认接手状态。保留用户未暂存的 `.gitignore`，不要随任务提交。

1. 先读 [开发规范](AGENTS.md)、[路线图](ROADMAP.md)、[模块索引](docs/architecture/module-index.md)、[十二条数据安全不变量](docs/architecture/m1-foundation.md#m1-数据安全硬性验收条件) 和 [测试指南](docs/testing.md)。
2. 正式入口 [product-main.js](experiments/windows-shell/product-main.js) 加载 [main.js](experiments/windows-shell/main.js)，另有 [Python 入口](experiments/windows-shell/product_backend.py) 和 [React 工程](experiments/windows-shell/calendar/)。目录名 experiments 不能作为删除或迁移依据。
3. 参阅 [M1.5 样式接入](docs/architecture/m15-carbon-handoff.md)、[M1.6 材质与 DPI 复验](docs/architecture/m16-frosted.md)、[隔离原型启动器](experiments/windows-shell/frosted/run.cjs) 和 [目录清单与证据位置](docs/development/CLEAN-002-REPORT.md)。启动原型涉及桌面 L4，查阅记录无需启动。

### 开发版启动与退出

在 Windows 根工作树中双击 [启动开发版.bat](启动开发版.bat) 或 [启动开发版（静默）.vbs](启动开发版（静默）.vbs)，用 [退出开发版.bat](退出开发版.bat) 正常退出。两个 BAT 都依赖同目录的 VBS。仅开发预览使用，日常使用保留独立安装的正式版。

- 复用项目本地 Electron、Node/npm 和 Python 3（可用 `SHELL_LAB_PYTHON` 指定）。启动时重新编译 calendar，再运行 `electron . --compact`。若检测到在运行的开发版，先保存未提交的编辑，确认后才在编译成功时重启。故障先查 `build/calendar-dev-build.log`。
- 开发档案位于 `%TEMP%/DesktopCalendarShellLab/bridge-profile`，与正式档案隔离，临时目录可能被系统清理。请使用合成数据。当前入口不加载 Frosted 原型。
- 仅检查依赖可在根目录执行 `cscript.exe //nologo "启动开发版（静默）.vbs" check`。此命令不启动客户端，也不验证真实窗口。Agent 操作桌面仍需按 L4 获得授权。

## M1.6 · 2026-12-13

Astra 在 253be61 基线上完成[隔离原生材质验证](docs/architecture/m16-frosted.md)，结论 CONDITIONAL GO。两种窗口均观察到 Desktop Acrylic。200% 下 Compact 程序化恢复位置的高度漂移已修复，首次显示、重复定位和展开收起通过隔离实机复验，尚未验证普通拖动。正式客户端继续 Solid，M2 未启动。真实登录自启、托盘菜单直接操作、物理混合 DPI 跨屏仍待验。

## M1.5 · 2026-12-13

用户授权 Astra 接回 main，完成 [Tailwind 本地构建验证](docs/architecture/m15-carbon-handoff.md)。Product 构建、前端 16 项及双主题无界面对照通过。保留专用 CSS，未启用 Preflight。停止等待 M1.6 授权。真实登录自启、托盘菜单直接操作、物理混合 DPI 跨屏仍待人工验收。

## M1.4 · 2026-12-13

M1.3-E 已验收。本轮从 8de0405 接续，清理固定 Repository 工厂传递、失效接口和旧引擎回退分支，明确回执与当前效果分别核验。参见[模块索引](docs/architecture/module-index.md)、[验证与交接](docs/architecture/m1-foundation.md#m14)和[测试指南](docs/testing.md)。

定向 126 项、Node 13 项通过。完整 L3 共 1,254 项，其中 1,253 通过，1 项在迁移前替换测试文件时报 WinError 5。未改动该夹具，含此用例的 52 项模块复验全部通过。本轮未重打包或执行 L4。真实登录自启、托盘菜单直接操作、物理混合 DPI 跨屏仍待人工验收。保留 WindowProbe 和独立 Repair 的 Tk 依赖。下一工作单元等待授权。

## M1.3-E · 2026-12-13

基线 4c8a858，M1.3-D 已验收。开发分支已移除 JSON 活跃适配器、会话及替换目标。保留历史资料查看、原件与升级快照、单向迁移、Format 1/2 恢复和安全降级边界。Schema 1–7 的兼容转换仅用于受校验的历史备份救援。现有 SQLite 用户无需迁移。详见 [M1.3-E 测试映射与包内证据](docs/architecture/m1-foundation.md#m13-e)。

最终 L3 1,253 项、Node 22 项、前端模型 15 项、实际包脚本复验 9 项通过。Production 隔离演练包通过 v0.15.0 两类升级、独立修复与同版重装，旧版读取器通过 8 点恢复中断测试。未发布。真实登录自启、托盘菜单直接操作、物理混合 DPI 跨屏仍待人工确认。可提交 M1.4 审批，未启动。

## M1.3-D · 2026-12-13

基线 c21ad56。开发分支已将 SQLite 收口为正式客户端唯一活动引擎。旧 JSON 需启动前确认，取消即退出。历史导入、备份恢复、兼容测试与更新保护继续保留。详见[启动政策及隔离演练](docs/architecture/m1-foundation.md#m13-d)。本次没有修改已发布版本或数据库 Schema。

完整 L3 1,293 项、Node 22 项、实际包内脚本复测 9 项通过。旧 JSON 和已激活 SQLite 均完成正式 v0.15.0 到隔离演练包的安装及首次启动验证。真实登录自启、托盘菜单和物理混合 DPI 跨屏按授权保留人工验收。等待阶段审阅，未启动下一单元。

## M1.3-D 前置验收 · 2026-12-13

M1.3-C 离线工程验收已通过。基于 30f9e47 完成真实 v0.15.0 隔离安装升级演练和原生通知注册、投递、激活定位与清理。[证据与待验项](docs/architecture/m1-foundation.md#m13-d-前置验收)。用户明确将真实登录自启、托盘菜单和物理混合 DPI 跨屏留待人工验收，不阻塞 M1.3-D。0.15.1 仅为 build/ 内合成版本，未修改正式版本。

## M1.3-C · 2026-12-13

M1.3-B 离线验收通过。来源身份 9657a2b、历史执行保护 f63d986，成组恢复与本记录同提交。[离线交接入口和支持范围](docs/architecture/m13-downgrade.md)。仅允许证据齐备的 SQLite 组合交接给指定正式 v0.15.0。JSON 及身份或回执无法证明安全的组合仅做救援，现行双引擎政策不变。

完整 L3 1,288 项通过。正式包内历史 Runtime 在 8 个进程中断点均拒绝提前启动，续作后重复读取通过。Runtime、Updater、Repair 已独立构建并核验。M1.2 Windows L4 与真实 v0.15.0 安装升级演练仍须单独授权并通过，M1.3-D 存储政策切换未启动。

## M1.3-B · 2026-12-12

M1.3-A 已验收。基于 1349034 完成[完整升级快照 v1](docs/architecture/m13-upgrade-snapshots.md)，与本记录同提交。目标 Updater、显式 JSON 迁移及导入空 SQLite 已接入。普通备份和原件保护继续保留。双引擎政策、Schema、存储状态转换、版本及更新能力声明不变。

完整 L3 1,273 项和设置中心 Node 6 项通过。Runtime、Updater、Repair 隔离构建及包内检查通过。[证据与限制](docs/architecture/m1-foundation.md#m13-b)。旧版标签源码已验证暂存兼容性，M1.2 Windows L4 与真实 v0.15.0 更新链仍待隔离验收。未提供降级恢复入口，M1.3-C 待单独批准。

## M1.3-A · 2026-12-12

M1.2 离线工程验收通过。基于 19d2927 将 JSON 与 SQLite 共同的 Store 读操作及变更准备提取到 StoreRepositoryModel，两个适配器独立持久化。[边界与验收证据](docs/architecture/m1-foundation.md#m13-a)与本检查点同提交。定向 224 项、完整 L3 1,263 项通过。已单独构建并核对正式 CalendarRuntime。

双引擎政策、Schema、十二项数据安全门槛不变。M1.2 Windows L4 仍待隔离验收，存储政策切换前必须安排。M1.3-A 检查点为 1349034。

## M1.2 · 2026-12-12

M1.1-A/B 已验收。自 e3651ce 起，主客户端仅构建 Electron，独立 Tk Repair 与 WindowProbe 共享依赖保留。检查点为 19d2927。离线 L3 1,260/1,260、Node 35/35、Production 构建和实际包静态检查通过。未运行 Windows L4、真实投递、升级演练或 Live。详见[归档与验收](docs/architecture/m1-foundation.md#m12)和[逐项索引](docs/architecture/m12-tests.md)。

正式发布资产保持原样。JSON / SQLite 政策和十二项安全门槛不变。M1.2 未实施存储解耦。

## M1.1 · 基础架构收敛

- 2026-12-12 A 完成[依赖冻结、测试映射与十二项安全门槛](docs/architecture/m1-foundation.md)。核对 v0.15.0 标签、正式入口与直接引用 app 的 17 个测试模块。尚未退役任何模块。
- 2026-12-12 B 完成 Agent 调度、Repair 几何与 Tk 专属启停解耦。A 检查点 `6af7d2e`，B 检查点 `e3651ce`。定向 304 项、完整 L3 1,586 项通过，三个组件隔离构建与依赖检查通过。未运行 L4。[交接与剩余边界](docs/architecture/m1-foundation.md#carbon-接手-m12-前)。
- M1.1 结束时仍保留两种主客户端构建分支。

## Electron Phase 5 · v0.15.0 GO（2026-12-12）

产品冻结于 `150dec0801e81e217d7c7863e20b4004ca06a409`，完整 L3 通过 1,586 项。Production 包位于 `build/phase5/rc-a4abc935f98f4d778b2e00ab57efa7c8/release/`。

- `DesktopCalendar-win64.zip` 为 224,478,647 字节，SHA-256 `b17fa661da8b5a4c244cc232f383521d16a042f7fbd1701ec4ee548bed7eacdf`。解压 241 个文件，共 466,074,084 字节。
- `DesktopCalendarRepair.exe` 为 18,257,530 字节，SHA-256 `7e9160e2e5317eaca4309e40f2926986044d5e8aaddcb3871413df0d49455932`。
- 用户确认最终 RC 联网人工验收全部通过，云端契约兼容性已确认，并授权发布。直接使用验收原件，未重新构建。

[正式发布说明](docs/releases/v0.15.0.md) · [Phase 5 验收记录](docs/electron-phase-5.md)

### 历史候选包 a5ba1d7（已由 150dec0 取代）

- **当时产品冻结提交**：`a5ba1d7`（`a5ba1d704a4bc006098d6687d6e8d0a062eab282`，构建自 `main` 唯一根工作树，未打标签、未推送远端）。历史演进基线：4G 视觉冻结 `ec04601` → PERF-002 验收 `eab2d02` → 首轮 RC `a81cc98`（用户已完成 12 项真实桌面验收）→ 远程绑定本地重试与解绑容错 `3840bf7` → 托盘图标与更新入口 `3f8ca91` → 全语言 PE 图标替换 `4a8a448` → 远程边界加固与六项收尾通过 `dd1c0b4` → 非破坏性「检查更新」与更新器/Repair 分离 `058900c` → 设置中心「关于」标题文案收口 `a5ba1d7`。
- **Phase 5 发布阻断与体验收口全部闭环**：此前八项发布阻断及上一版 RC 的六项产品收尾人工验收均已通过；本轮额外完成两项收尾：① 核实此前隔离 RC 无法绑定远程服务与 AI 离线 100% 由 `start_phase5_rc.ps1` 人为设置的 `127.0.0.1:1` 断网代理所致，并为该脚本增加显式 `-AllowNetwork` 参数（默认仍断网，联网模式下继续使用独立安装目录与合成档案）；② 复用 `v0.14.0` 既有版本查询与下载校验机制，将设置中心「关于 → 检查更新」改为后台非破坏性检查（检查与下载校验期间主程序、提醒与远程服务保持运行，仅在确认安装新版本且校验通过后按安全退出顺序交接 `DesktopCalendarUpdater.exe`，并将「修复或重装…」独立为单独确认入口），同时将设置中心左侧导航及对应页面标题统一收口为「关于」。`v0.15.0` 继续保留 SQLite（新档默认）与历史 JSON 双活动存储兼容。
- **当时 Production 产物与校验值**（位于 `build/phase5/rc-1f12a12349924658bee79e56a9ebd083/release/`）：
  - `DesktopCalendar-win64.zip`：`215,370,643` 字节（解压 153 文件合计 `459,195,993` 字节），SHA-256 `bc0163cd87db45eb325ec7105c7790419f037c5fe0497c38b8758f310316a7c9`。
  - `DesktopCalendarRepair.exe`：`17,201,415` 字节，SHA-256 `edbd004e158b7a93b3a806ff22120b900634c13c4dfcc0c128501930cbff6807`。
- **完整 L3 与包内验证**：在同一冻结提交 `a5ba1d7` 一次性运行完整 L3（`py -3 tools/run_tests.py --all`），**1,584 项全通（0 失败 / 0 错误 / 0 跳过，160.8s）**；前端单测 `14/14` 与 `test-settings.js` `4/4` 通过；实际发行包通过纯净度、`certifi/cacert.pem` 内置核验、64 项正式 IPC 权限隔离、三个 EXE 全语言 PE 图标组逐帧校验、独立 Repair 内嵌图标、`stage_verified_updater` 活动档案校验，以及包内 `CalendarRuntime.exe --stdio` 非破坏性 `checkUpdate` 存活、离线 `v0.15.0` 日志读取、绑定脱敏错误分类、解绑存活与 SQLite 重启持久化核验。
- **人工验收入口与剩余边界**：离线隔离运行 `./tools/windows_tests/start_phase5_rc.ps1`，联网隔离运行 `./tools/windows_tests/start_phase5_rc.ps1 -AllowNetwork`（由用户人工完成真实 AI 调用、设备绑定、远程查询、事项编辑、解绑及「设置中心 → 关于 → 检查更新 / 修复或重装…」交互确认，授权后再进入正式发布）。[Phase 5 完整验收记录](docs/electron-phase-5.md#v0150-最终冻结候选包与完整回归交付2026-12-08)

## PERF-002 · GO

用户已验收通过，性能检查点为 `eab2d02`。对照基线为 v0.14.0 Tkinter 与 Electron `ec04601`。已测 300 项 Slate 同尺寸原生交互、12 次窗口隐藏与恢复、两端各 30 分钟隔离驻留。采样窗口内未见持续私有内存增长，本轮未发现可确认的性能发布阻断。原始工件与测量工具继续保留。[PERF-002 报告与复跑命令](docs/perf-002.md)

## Electron Phase 4G · 视觉精修与双主题收口（GO，已移交 Astra）

- **阶段结论**：**GO**（2026-12-05）。Phase 4G（`4G-0` 视觉调研与隔离种子、`4G-1` 统一设计系统与 Modern 全视图精修、`4G-2` Slate 独立视觉语言与双主题联调，以及 Astra 发版前投影与工作区边界补丁 + 设置体验收尾）已全部通过真实 Windows Electron 人工验收。
- **当前冻结代码基线**：`main` 分支 `ec04601`（在 Phase 4F 功能冻结 `482419c` 之上依次合入 `0f95697`、`540ce20`、`9b81a39`、`7f782be`，Astra 的议程时间/有效日进度投影与 Compact `workArea` 边界补丁 `7a97952`，以及独立 `820×640` 设置中心窗与外观即时生效/交互式日期管理 `46a759e`、`cebc347`、`ec04601`）。
- **已验收范围**：
  - **Modern & Slate 双主题统一设计系统**：`calendar/tokens.css` 统一管理语义变量与 `data-theme` / `data-color-mode` / `data-material` 正交挂点；`calendar/icons.tsx` 统一提供纯内联线性 SVG 图标；Modern 暖纸有框体系与 Slate「石板墨韵 · 静默无框 · 粉彩条带」共用同一组件树并支持实时无缝往返切换；前端 `normalizeTheme` 保留历史归档主题别名兼容（`aero`/`win7_aero`/`paper`/`frutiger` → `modern`，`gemini_reviewing` → `slate`）。
  - **Compact 与 Global 最终布局收敛**：Compact 固定宽 `372 DIP`、随议程开关自动切换 `696` / `498 DIP` 高度并按当前显示器 `workArea` 夹紧，取消滚轮误触切月；Global 恢复宽屏经典三栏（`<=960px` 折叠分类栏）与双主题分化 Flow / Timeline；Compact 与 Global 统一顶栏 `···` 窗口菜单及独立 `820×640` 无边框设置中心窗（左侧 8 项纵向导航、`外观` 即时预览保存、`日期` 请假/放假区间与月度芯片管理、`远程` 渐进披露与高级设置折叠）。
  - **离线与实机验证**：`tsc --noEmit && vite build` 通过；前端离线单测 `14/14` 通过；`bench.mjs` 全部 5 组 300 项性能/契约基准通过；70 张分阶段实机对照截图、隔离种子与启动脚本归档于仓库外 `E:\文稿\Codes\DesktopCalendar-UI-Research`。
- **写入权交接与下一阶段**：Antigravity 已结束 Phase 4G 施工与现场清理，将 `main` 仓库根工作树的唯一写入权正式移交回 **Astra（Codex）**，按 **`PERF-002`（新旧架构综合性能对照实验）→ `Phase 5`（Windows 生产集成与打包发布）→ 首个 Electron 正式版** 推进。**Frosted 毛玻璃材质**与 **Dark Mode 深色模式**明确延期至首个 Electron 正式版之后的后续版本（已在 `tokens.css` 预留根属性与变量挂点）。交接时工作区继续保留原有的未暂存 `.gitignore` 修改。[Phase 4G 视觉交接说明（给 PERF-002 与 Phase 5）](experiments/windows-shell/README.md#phase-4g-视觉交接说明给-perf-002-与-phase-5)

### Phase 4G 分波里程碑摘要
- **4G-1 Wave 1（`0f95697` · GO）**：建立 `tokens.css`、`icons.tsx` 与 Modern Compact 视觉基准。
- **4G-1 Wave 2（`540ce20`、`9b81a39` · GO）**：完成 Modern Global 工作台、共享弹窗/编辑器/AI 聊天/命令面板与设置中心改造，以及首轮实机反馈微调。
- **4G-2 & 收尾（`7f782be`、`7a97952`、`46a759e`、`cebc347`、`ec04601` · GO）**：完成 Slate 独立视觉语言、消除完成状态闪刷与悬停滚动条闪动、拆分「外观/快捷键」、补齐议程时间/进度投影与 `workArea` 约束，并落地独立设置窗、外观即时生效与交互式日期请假/放假管理。

## Electron Phase 4F · 功能冻结

**GO**。2026-12-05，用户确认 Phase 4F 真实 Electron 人工验收全部通过。已验收的功能冻结基线为 `482419c21e049206cfdbd1945ded9f3c0a236263`。4F 修复「全部 DDL」缺少已完成事项、关闭系统节假日后请假标记消失，并核对了七类展示字段。设置操作限定到 Compact / Global 主框架，档案替换期间正常退出等待 Python 释放租约。

冻结前已通过 8 项定向离线测试及 TypeScript / Vite 构建。300 项无窗口 Compact 实验中，30 次同月切日的业务查询为 0，6 次单事项编辑的整月重建为 0。

**写入权交接**。Codex 已结束 4F 开发，将仓库根工作树（`main`）的唯一写入权移交 Antigravity，供 Phase 4G 视觉精修使用。交接时工作区留有原有的未提交 `.gitignore` 修改。[展示字段、4E 组件映射与交互契约](experiments/windows-shell/README.md#phase-4f--功能冻结与视觉交接)

## Electron Phase 4E · 设置中心与外围功能

从 4D 检查点 `693f9fe906cdd766f42e38d9be5c2c62af4da8e2` 接续。4C、4D 已由用户联合验收通过。**4E 为 GO**，用户已确认真实 Electron 人工验收全部通过。

- **4E-1**　Compact 和 Global 共用按需加载的设置中心。外观、节假日、日期状态、窗口和快捷键复用 Python 偏好与业务服务；Electron 管理原生窗口、注册冲突和文件对话框。
- **4E-2**　后台提醒、早晚简报、Provider、本机 API、设备绑定、远程启停和处理记录接入同一 Runtime。离线夹具验证了 Windows 替身投递和 QQ 替身回执，以及后台调度器、Worker 的共享与退出。
- **4E-3**　搜索与命令面板复用 Python 索引。隔离子进程验证了备份、停服恢复、旧游标拒绝、空库导入及旧 JSON 升级。安装环境的原生通知激活、开机启动与正式档案接管留待 Phase 5。[实验记录与人工验收步骤](experiments/windows-shell/README.md#phase-4e--设置中心与外围功能)

## Electron Phase 4D · Calendar Agent（2026-12-04）

从 4C 检查点 `fda300ba7294b4d87213690c449afc2c01d4bd65` 接续。Global AI 侧栏与独立聊天窗口共用一个 CalendarRuntime、CalendarChatService 和 ChatJournal。模型等待移到独立工作线程。定向测试中，模型等待期间日历查询与写入均完成；Agent 创建事项产生一次单事项通知，读取补丁时月份投影重建为零。

300 项无窗口夹具中，聊天新增两条消息时，工作台中心 DOM 变更和日历查询均为零。隐藏后聊天订阅为零。**4C 与 4D 均为 GO**。用户已完成真实 Windows Electron 联合人工验收，确认全部通过。[联合验收命令、步骤及离线验证记录](experiments/windows-shell/README.md#phase-4d--calendar-agent)

## Electron Phase 4C · 事项编辑与交互（2026-12-04）

- **4C-1**　共享事项、DDL、习惯及分类编辑器已接入 Application Services。快速新增与完整编辑均经同一事项命令历史提交。已用隔离档案验证完整字段、历史、打卡和事务回执。
- **4C-2**　Flow / Timeline 的移动和边缘调整、多选、批量事务与 Undo / Redo 已通过定向验证。300 项合成夹具中，拖动期间 16 次移动为零业务 IPC，取消为零写入，有效释放产生一次预检、一次提交和一次单事项补丁，整月重载为零。跨窗口旧游标提交被拒绝。
- **GO**。用户已完成 4C 与 4D 联合人工验收。视觉差异留待 Phase 4G。[人工验收与测试记录](experiments/windows-shell/README.md#phase-4c--事项编辑与交互)

## Electron Phase 4B · Global 工作台（2026-12-03）

从 `56d9d27` 接续。Global 原生窗口按需加载 React 工作台，与 Compact 共用同一个隔离 Runtime。月历复用六周索引，Flow 复用 Python 周排道，Timeline 复用 TimelineMonth 排序并按 32 项分页。右栏拖动只改变 CSS 宽度，释放时保存偏好。300 项 Slate 无窗口夹具中，Flow 单击、切日、缩放和拖宽过程均为零业务查询。**GO**。用户已完成真实 Electron 人工验收，未发现重大功能性问题。视觉表现及与旧版的差异留待 Phase 4G。[迁移清单与实机步骤](experiments/windows-shell/README.md#phase-4b--global-工作台)

## Electron Phase 4A · Compact（2026-12-03）

从已验收的 `f019c48` 接续。Compact 直接加载同一 React 工程，复用桌面壳、隔离档案、Backend Bridge 和六周增量投影，增加 Modern / Slate、DDL 分区、快速添加选项和可折叠日程。万项合成档案无窗口复验中，30 次切日产生 60 个日期格提交、30 次议程提交和零业务 IPC，P95 为 16.8 ms。**GO**。用户已完成真实 Electron 人工验收，未发现重大功能性 Bug。当前视觉表现作为阶段性实现接受，统一留待 UI Polish Sprint。[迁移清单与启动方法](experiments/windows-shell/README.md#phase-4a--compact)

## Electron Phase 3 · Web 月历渲染（2026-12-03）

基于 main 的 `cbd1fd3`，实验壳增加共享同一 Python 子进程的 React + TypeScript 月历入口。Python 保留业务规则、事务和排序，Renderer 只缓存当前六周，按日期更新格子和分页议程。100、300、1000、10000 个合成事项的生产 profiling 构建在无窗口 Chrome 中完成测量。各档 30 次切日均为零投影请求，60 个日期格提交、30 次议程提交；万项切日 P95 为 16.8 ms，切月 P95 为 265.6 ms。用户确认真实 Electron 人工验收通过，未发现阻断问题，Phase 3 结论为 **GO**。Phase 0 架构调查、Phase 1 Windows 桌面壳、Phase 2 Python Bridge 和 Phase 3 Web 月历均已通过验收。万项档案的切月、单事项写入及冷启动延迟列为后续优化候选。[命令、测量口径与限制](experiments/windows-shell/README.md#phase-3--web-月历)

## Electron Phase 2 · 本机后端桥接（2026-12-03）

用户已授权从 Phase 1 进入 Phase 2。工作树基线为 main 的 cbd1fd3。实验入口、协议及验收步骤见[实验记录](experiments/windows-shell/README.md#phase-2--python-backend-bridge)。Main 用私有 stdio 管道启动一个 Python 子进程，业务线程通过 open_desktop_storage 取得独占会话，复用现有 Store、History、Agent 和 Repository。写入绑定查询游标，提交后按修订失效，断线不自动重放。隔离档案已验证 CRUD、Agent/HTTP、Undo、恢复 epoch 和提交前后断管。2026-12-03 用户确认实际 Electron 面板操作、后端重连及桌面壳退出后重开同一实验档案均通过人工验收。

最终离线复验通过 37 项 Python Runtime/Bridge 用例、6 项 Node/Python 管道与 Main IPC 用例。实验后端的业务等待队列上限为 32；饱和时在执行前拒绝新任务。Phase 2 阶段结论为 **GO**。

## CLEAN-001 工作树与构建环境整理（2026-11-28）

- 日常开发统一使用仓库根目录 `main` 分支，已从旧工作树快进到正式发布提交 `2e748831eb882edbad48e230502d5718ee6d6512`，发布 Tag 保持不变。专项会话交接写入权；确需隔离时，结束后先整合或归档成果，再移除临时工作树。
- 日常使用的正式版独立安装在源码仓库与构建目录之外；源码启动器不再指向历史构建，真实用户数据位置不变。
- v0.14.0 与 v0.13.1 正式发布资产、历史工作树验收与 PERF-001 证据以及 `CLEAN-001` 恢复归档保存在仓库外备份目录。后文引用的历史 `build/` 路径均对应归档中的原工作树相对路径。
- 本地复用单一项目构建虚拟环境（位于 `build/` 下的专用环境目录）。测试、构建和包验证的临时产物集中在 `build/` 专项子目录；真实数据与凭据不做自动清理。

## v0.14.0 正式发布范围（2026-11-28）

- 产品源码冻结在 `c34360b414d39834365987d251100ec47d43b550`。`07b33e7` 及后续发布说明属于文档提交。端云兼容性证据固定云端 `f8675137ae6a596a687140719a4400c542d1344f`。
- 发布验收聚焦 v0.13 系列的数据、配置和远程服务兼容性，以及 Windows x64 包、Repair、哈希、归档完整性和隔离启动。接受已有实机和模型证据。最终源码未重新执行全量 L3、全套 L4、Live 或性能矩阵。`v0.10.2` 备份夹具及 NTFS 硬链接权限不再作为本次发布门槛，测试和历史结果照常保留。
- 三份共享 Schema 的 Git blob 一致，33 项校验通过。固定 `c34360b` 的隔离端云首轮 46 项通过、1 项 Git 环境错误；该用例独立复验通过。旧版客户端实际兼容用例在首轮通过。
- 用户已确认 PERF-001 与共享圆角按钮悬停修复，接受剩余全局视图延迟。后续性能事项见 [路线图](ROADMAP.md)。本版本冻结缓存、渲染架构和 GUI 框架调整。

## 最终候选与当前基线

- 客户端 RC 候选源码和 Windows 包基线为 `1e118ff9e5c4c6723c478c32c60e648694fd624f`（文档封板 `91c6faf7dabbf64f55340a279ead7d3ebf94fd29`）。端云回归固定云端 `f8675137ae6a596a687140719a4400c542d1344f`，其运行代码与 `a2b1d59` 一致。
- **UI-002 交接完成**：保留历史提交 `1c2bb45630ffc9ada8fbf039b7241d902b19824d`，并将 Codex 遗留的 10 个圆角与提醒弹窗 UI 精修文件在本地备份与定向回归验证后封存为独立提交 `631fd437bc563af8fef2661c8f49f20380e251dc`（由 Codex 实现、Antigravity 审查与交接）。
- **PERF-001 已交回 Codex 收口**。优化前产品基线为 `631fd437bc563af8fef2661c8f49f20380e251dc`，`a0bef26` 仅另含文档和基准工具。2026-11-28 冻结的本地测试包源码为 `7964e42e2349f91bb78d9fb7b02dab370f78c90c`。
- PRO-001 收口完成。三份共享 Schema 的 Git blob 相同，33 项本地 Schema 用例通过。协议保持主动推送 v1、交互 v2 与可选协商能力。
- 历史 RC `1e118ff` 的 L1 通过 1 项、L2 通过 82 项、L3 通过 1,536 项。端云干净归档离线回归通过 47 项，包括 v0.13.1 兼容。上述执行无失败或跳过。
- 历史 RC 的 Windows x64 候选 ZIP 已构建并通过 CRC、PE 架构和隔离合成 SQLite 重开验证。包内清单记录端云提交，实机界面、通知及真实模型仍待单独授权。
- 原 `main` 的工作区及历史 worktree 供原会话审计和恢复。完整运行记录与候选 ZIP 同属本地构建证据。

[测试入口与验收范围](docs/testing.md) · [候选包验收手册](docs/v0.14-windows-rc-qa.md)

## PERF-001 本地体验包（2026-11-28）

- P0-B `afcfb35` 保留 SQLite 局部偏好事务、提醒失效与空闲心跳优化、Configure 去重。最终几何同步采集，退出冲突可重试。全局视图恢复单一定时器，右栏按松手位置完成布局，移除了透明度缓存。
- 切日 `f3814c8`、单次月历查询索引 `b41023f`、Flow 单击重画 `6410ef9` 分别提交。冻结前的 `7964e42` 增加 SQLite 重开核验主题的测试。
- 相同脚本、Slate、300 个合成事项，各 6 次取中位数。优化前后同月切日 565 → 189 ms，Flow 单击 171 → 165 ms，移动 101 → 83 ms，缩放 694 → 690 ms，右栏拖宽 628 → 707 ms。切日绘制日期格 252 → 12，控件创建 1,680 → 480，DDL 重建 6 → 0；Flow 绘制 12 → 6。右栏测试同时检查了新版本在松手位置微移时的最终宽度。1,000 个事项的 42 格结果摘要相同，日期展开 46,864 → 490 次。
- 单元定向回归分别通过 247、94、107、114 项，冻结前主题及事项拖动回归通过 36 项。L3 只执行一次，1,557 项中 1,555 项通过、2 项错误、0 跳过。嵌套目录内的 Git 归档未取到旧版本夹具源码，两项在同一提交的集成树根目录定向复验通过。日志保存在 `build/perf2/l3.log` 和 `l3-tagged-recheck.log`。
- Modern 和 Slate 在独立 Windows 桌面上完成交互验证。两个主题分别在紧凑、全局模式静置 5 秒，未测得持续绘制或控件重建。正常用户桌面的闪烁仍待复核。右栏和缩放仍偏慢。
- 测试包为 `build/perf2/DesktopCalendar-v0.14.0-PERF001-7964e42-win64-QA.zip`，SHA-256 为 `23a89b2bf5586f14d711584c1bd634ef3909cf840000a5c281820fe0672d5ce9`。已核对 CRC、源码清单、四个 x64 模块和合成 SQLite 重开。解压后运行 `Start-Isolated-QA.cmd`；种子包含 14 个事项，Windows／QQ 通知均关闭。当前包的正常桌面目视体验待人工验收。

2026-11-28 悬停修正包：`build/perf2/DesktopCalendar-v0.14.0-c34360b-win64-QA.zip`，源码 `c34360b414d39834365987d251100ec47d43b550`，SHA-256 `74804f0b096d2bcf4308799def9cda1b20953fce0cc4dd2dcd4c420a23c97025`。旧版共享按钮在 Enter 事件中将外框请求尺寸从 88×42 改为 378×265。修复后，Modern 和 Slate 的后台与提醒窗口各 9 个可见按钮通过悬停尺寸检查，6 项离线定向测试通过。此前的全量结果对应上一版。

## 后续任务

| 任务 | 完成条件 |
| --- | --- |
| PRO-001 | 已完成两端 `brief_context` 载荷及会话协商 Schema 同步 |
| QA-001 | 已完成固定端云提交的离线联合回归 |
| UI-002 | 已完成圆角控件与提醒界面精修代码交接（`631fd437bc563af8fef2661c8f49f20380e251dc`） |
| PERF-001 | 用户已验收当前优化及悬停修复，剩余性能事项进入路线图 |
| QA-002 | 保留已有原生、实机和用户体验证据。最终包执行隔离启动与产物校验 |
| QA-003 | 保留已有 QQ 真机验收及隔离端云证据，未单独重新验收最终包的手机渲染和按钮 |
| REL-001 | 已获正式发布授权。GitHub `v0.14.0` Release 保存发布提交及 Windows 资产 |

私人运维状态与账号凭据保存在云端侧或本地私有交接资料。
