# Neon 接手 M3.2-B · Global 左侧栏快捷备忘录

## 可直接转发的实施 Prompt

Neon，收到用户明确授权后，请接手主工作树，仅实施 M3.2-B 快捷备忘录界面及定向验证。M3.1 人工验收已 GO，Astra 已完成 M3.2-A 数据层与 Bridge。先核对 main、HEAD、工作树及此文件对应的提交。阅读根目录 AGENTS.md、PROJECT_STATE.md、ROADMAP.md 和 [M1 数据安全不变量](../architecture/m1-foundation.md#m1-数据安全硬性验收条件)。按规范备份并保留原有 .gitignore 修改。不要恢复旧会话任务、并行写入或重做存储架构。

### 范围

1. 在 [workspace.tsx](../../experiments/windows-shell/calendar/workspace.tsx) 的 Global 左侧 cat-sidebar 工作分类下方接入按需加载的轻量纯文本备忘录。提供列表、新建、编辑、确认删除、保存状态、失败与冲突提示。支持长文本、中文输入法、键盘操作和窄栏滚动。保留分类筛选、左右栏独立折叠、快录与右侧日程及 AI。不要改 Compact、窗口策略或添加跨设备同步、AI 推送、转事项等功能。
2. 复用 Modern / Slate × Light / Dark 的 Solid Tokens 和共享控件。CSS 独立，Tailwind 沿用 tw: 前缀与禁用 Preflight 的配置。不新增依赖，不启用 Frosted。
3. 通过独立 client 与 hook 管理读写、异步顺序、冲突和草稿。只使用 [memo-api.ts](../../experiments/windows-shell/calendar/memo-api.ts) 中的 window.calendarMemos。禁止通用 IPC、日历游标写入、明文日志、localStorage、浏览器持久缓存或把正文送入 Agent、远程服务与提醒。仅以纯文本渲染。

### 契约及交互

- Global 主框架独有。memoState() 返回 session、epoch、revision、items。每项为 id、content、created_at、updated_at，UTC 时间，新建置前。缺失文档从 revision 0 开始。最多 200 条，单条非空白、无 NUL、最多 2000 个 Unicode 码点。整个文档上限 256 KiB，含回执预留，可能先于条数触顶。
- 写入公共参数为 session、epoch、operation、expectedRevision。session 与 epoch 原样传回，expectedRevision 取已知备忘录修订号。operation 每次新操作用 crypto.randomUUID().replaceAll('-', '')。memoCreate 另传 content，memoUpdate 另传 id 和 content，memoDelete 另传 id。只传列出的字段。
- 成功返回 id、committedRevision、revision、replayed。committedRevision 是该操作实际提交版本，revision 是当前版本。不能把旧回执当作仍是最新文本的证据。成功后按需重读确认，不覆盖期间继续输入的新草稿。不要发送整份列表。
- 输入约 1 秒防抖，IME 合成期间不保存。单次只允许一个写入在途，合并后续草稿。折叠、切换和隐藏时协调保存，避免依赖组件卸载才能提交。草稿留在内存并绑定档案世代，明确显示未保存状态。空白编辑不能隐式删除。退出或崩溃前未提交的文字无法保证恢复。
- memo_conflict、memo_operation_conflict、memo_not_found 时保留草稿并重新读取，提示人工核对。memo_stale_session 时停止旧队列并刷新身份，禁止跨档案自动提交。memo_limit、memo_invalid 提示调整输入。memo_invalid_document、memo_unavailable、memo_storage_error 时禁止用空列表覆盖原数据。
- execution_uncertain、断线或未知结果禁止盲重试。重连先核对 epoch，同世代用当前 session、epoch、原 operation 调 memoReceipt。返回 revision、committedRevision、id。后两项为 null 仅表示无可用证明。最多保留最近 32 个操作，跨恢复世代不可查询旧回执。查不到时保留草稿、重读并人工核对。不同世代隔离旧草稿，禁止套用旧 id。去除 Electron 错误包装，未知错误不展示内部参数。
- 仅首次展开、重新激活或需要核对时读取。清理定时器和订阅，丢弃乱序结果。禁止逐键 IPC、定时轮询、刷新月份、触发 Flow 排道或把文本输入提升到整个月历的 React 状态。编辑区内 Ctrl+Z 等操作留给文本编辑器。

### 交付

使用合成档案和假时钟验证 CRUD、IME、防抖、写入期间继续输入、隐藏重挂、冲突、断线、回执过期与恢复换代。验证四套 Solid 外观、长文与窄栏、分类筛选及 M3.1 快录无回归。执行定向前端测试、TypeScript 和普通 Production 构建，记录备忘录输入与保存的 IPC 次数及日历查询和重绘次数。真实桌面另行授权。发现数据安全或接口阻断，先给证据和最小方案，停止相关修改。

更新阶段文档并建立独立本地提交，给出启动、退出与人工验收清单。未实测前标记 Pending Acceptance。不修改 Python、存储、Bridge 权限、正式版本号，不推送、发布或进入 M3.3。完成后停止。

## Astra 的 M3.2-A 证据与边界

基于 b242aef。SQLite v1 preferences 的 quick_memos_v1 保存独立格式 1 文档，正文随数据库与备份保存，无额外加密。Repository 在 BEGIN IMMEDIATE 事务中比较修订号、更新文档和请求摘要回执。普通设置投影排除该键，全量保存保留它。仅有备忘录的档案拒绝空库导入，历史 JSON 不得注入保留键。Format 2 备份和恢复候选校验文档。恢复检查额外绑定备忘录修订号，旧备份恢复可能移除当前备忘录。

- 两批 Python 定向回归共 156 项不同用例。test_quick_memos、test_bridge_runtime、test_offline_downgrade、test_downgrade_safety、test_upgrade_snapshot、test_storage_lifecycle、test_calendar_repository_contract、test_desktop_storage_startup、test_backup_recovery_integration。验证全量和增量保存、损坏拒写、提交故障、回执淘汰、重启查询、原日历游标和 Agent Pending 仍可使用、日历及提醒表与操作回执不变。降级夹具验证快照后新增备忘录只留在降级前保护副本，不阻断合法降级。
- Node 的 test-bridge-modes.js、test-settings.js、test-bridge.js 共 23 项，含 Global 来源校验、隔离 Python 子进程 Format 2 往返及确认后变更拒绝。TypeScript 无输出检查通过。重复复验不累计。
- 本机隔离验证脚本 build/m32a/archive.py 使用正式 v0.15.0 ZIP（SHA-256 `b17fa661da8b5a4c244cc232f383521d16a042f7fbd1701ec4ee548bed7eacdf`），校验 CalendarRuntime.exe（`f6a067a1398dcff0b40cdd5aaa9be53cc36f5b43f817ad347b80cb4f2db0fdc6`），加载其 PYZ 中的旧版存储模块。合成档案经旧版打开、修改主题、全量保存、重开，新版回读正文与回执相同。旧版只把文档当未知偏好，不具备新版空库导入保护。仅支持匹配历史程序与完整快照的既有降级路径。未运行旧版桌面、安装升级、完整 L3 或真实用户数据测试。
