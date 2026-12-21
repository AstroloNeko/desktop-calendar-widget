# TE-6A · 精确时段编辑器

前置 TE-5 已验收，检查点 `45a278313af3d5844bc229975740a5a5bc1b9a2a`。本阶段只开放独立合成窗口。

## TE-6A.1 · 统一事项试用版（待体验）

前版检查点 6975f7e。下列交互更新优先于后文的 TE-6A 初版说明。普通和紧急独立于 DDL，不拆分为两套事项。快录与旧写入口不变。

| 输入 | 展示及占用 | 勾选 DDL 后 |
| --- | --- | --- |
| 只填日期 | 日期范围，空闲 | 末日 24:00，可指定时刻 |
| 同日仅开始 | 时间点，无占用 | 默认取该时刻，可改，保存为 fixed |
| 跨日仅开始 | 首日标时，中间自由安排 | 末日 24:00，可指定时刻 |
| 开始及结束 | 连续时段，默认忙碌，跨日包含夜间 | 自动随结束瞬间，包含时区与 fold |
| 全天 | 含末日，默认忙碌，可切换空闲 | 末日 24:00，可指定时刻 |

仅填结束时刻禁止保存。已存 fixed 即使与结束相同也不推断关联，操作「重新设置截止」才替换。重复日程需显式规则，实验窗不创建循环。跨日日期锚点可带 startAt，仅首日有效，不得作为循环模板。单块、无其他锚点时可显式使用 linked_end 加 source=blockEnd，Python 从唯一时间块派生截止，预览跟随。旧 linked_end 仍按最后有效日计算。未改 SQLite Schema，扩展报文仅供隔离试验，正式切换前需复核其他消费端，尤其是简报中的首日标时。

旧版无时刻 DDL 在 event_input.py 使用 23:59 占位。样例 23:59:30 旧 Store 已逾期，时间服务仍有效，次日零点一致。日末 24:00 仅为显示，保留日期语义，不写非法时刻、不改变历史 due、投递键或调度。旧版显式时间按本地墙钟判断逾期，未推断历史时区。正式 Store 未改，历史记录在该窗口仍禁止编辑。

91 项 Python 和 60 项 Node 定向测试通过。沙箱内临时档案硬链接被拒，部分 Bridge 后端退出，沙箱外隔离复跑通过。TS、开发及 product 构建、Modern 深色窄窗和 Slate 浅色宽窗离屏保存回读通过。未运行真实通知、正式迁移或完整回归。

## TE-6A.2 · 全天栏预览

实验编辑器合并全天和忙闲。无时刻默认空闲，改为忙碌即全天占用。只填开始时刻保持空闲，填完起止默认忙碌，显式选择优先。已有空闲全天记录保留类型。日周网格复用连续横条，默认三行，紧急用橙色感叹号，截止用菱形。斜纹仅跟随忙碌全天锚点。15 项前端定向测试、类型检查、双构建与宽窄两档离屏保存回读通过，待人工评估。

## 体验

运行 [editor.bat](../../tools/te6/editor.bat) 或在根目录执行 `node tools/te6/run.cjs`。复用本地 Node、Electron、Vite 和固定 tzdata 的 Python 环境。单独输出到 build/te6/editor，不替换开发版 dist。每次新建临时合成档案，自动填入本周 18 条示例（周三至周四交流，周六徒步，周五可展开更多），无导入参数，退出后不保留日程。禁止输入真实数据。显示区 Asia/Shanghai，编辑可填 IANA 时区。

点「新增事项」后保存，在「本周事项」选择标题再次编辑。移出本周后用日期定位查看。可试 23:40 至次日 00:17、普通日期与全天切换、末日 24:00 或指定时刻。重复时刻选第一次或第二次，跳过的时刻需修改。这里只验证新建和编辑，不接入系统提醒。

## 正式写入路径决策

- 当前正式入口由旧 Store 持有唯一写权，只开放既有 timeRange。旧 saveEvent 不承载新时间字段，禁止另起一个 Schema 2 写者，禁止 Renderer 指定路径或决定迁移。旧版完整新增、快录和 Compact 保持现状。
- 后续正式接入须在启动阶段由宿主通过存储权威、迁移和租约选择唯一 owner。先让原有日历投影、分类、历史、偏好、提醒等消费者适配同一 owner，再在可信 Global 主帧按会话能力启用编辑接口。现有 Schema 2 subscribe 只有时间会话能力，不足以替换整套旧客户端。切换前另验完整升级、回退、历史入口、关闭重开和通知投递。
- [隔离入口](../../tools/te6/session.py) 使用独立临时目录，先初始化空旧库，复用 TE-2 正式转换链和 TE-4 time_session。独立 preload 只转交 subscribe、timeRange、timeEditorRead、timeEditorSave。主进程校验窗口、主帧和固定本地 URL。未扩权正式 preload。
- [编辑器](../../experiments/windows-shell/calendar/time-editor.tsx) 经 [客户端](../../experiments/windows-shell/calendar/time-editor-client.ts) 传 cursor、eventId（新建用 null）、单次 operation 和 draft。只允许 title、placement、deadline、estimateMinutes。Python [构造聚合](../../desktop_calendar/time_editor.py)，[Runtime](../../desktop_calendar/time_runtime.py) 串行复核游标，经 Repository 事务更新、回执、增量刷新、提醒重算、变更通知。新增默认无提醒。回读核对同一会话、世代、修订、ID 和编辑内容。结果不明锁定提交并显示操作号，不自动重发。回执人工核查沿用 Runtime timeReceipt，未开放实验台回执管理。
- 普通日期不占时，全天默认空闲，单时间块默认忙碌。日期结束日含当天，时间块结束不含。保留已有块身份和不可见字段。关联末日仅适用于日期跨度，派生日期由 Python 计算。时段可另设固定截止。保留已验证的旧式半开日期表示。跨午夜需明确次日。允许时间重叠。
- 不转换旧事项、不展平多块、工作日序列、单点及混合锚点。系列档案只读。尚有稍后提醒或修改将破坏提醒锚点时不写入。冲突预览、框选拖动、系列编辑、正式写入开关不在本阶段。

## 验证

- Python 定向 49 项通过（test_time_editor、test_time_runtime、test_time_repository、test_time_contract）。含拒绝越界字段、过期会话游标、重复操作、夏令时、跨日、半开日期、提醒、事务、Undo / Redo 与重启。
- Node 定向 58 项通过（time-editor、time-grid、day、model、test-bridge、test-bridge-modes、test-product-main）。类型检查、开发和 product 前端构建通过。product 前端未检出实验入口或编辑保存方法。
- `node tools/te6/run.cjs --smoke`，另加 `--narrow`。真实离屏 Electron、独立 preload、Python、临时 Schema 2 验证新增、回读、改为全天、18:05 关联末日、再次打开且无重复。Slate 浅色宽窗和 Modern 深色窄窗截图在 build/te6。未运行全量 L3、真实桌面 L4 或正式安装升级。
