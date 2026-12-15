# Desktop Calendar 路线图

## 正式版本 · v0.16.0 Experience Revolution

2026-12-15 确认不跳版。交付 M1 基础架构、M2 下一代视觉系统、M3.1 快录增强、M3.2 快捷备忘录、M3.3 天气胶囊及通过正式验收的可选 Frosted。新安装默认 Slate、浅色、Frosted、372 DIP。保留已有偏好，缺失材质的历史档案及不支持 Acrylic 的环境使用 Solid。M3.4 智能排期不纳入本版。[执行顺序与发布门禁](docs/development/v0.16.0-plan.md)。

## v1.0.0 愿景 · 主动式个人时间管理系统

从智能日程管理工具向主动式个人时间管理系统演进。按实际进度可继续发布其他 0.x 版本。以下仅为产品方向，不预定技术架构、具体小版本或实施授权。

1. **精确时段事项管理**。参考 Outlook Calendar 和 Google Calendar 的日、周时间网格，支持时间块、事项时长、拖拽调整和冲突管理，与 Calendar、Flow、Timeline、DDL 和现有事项系统协同。
2. **智能排期**。分析可用空档、优先级、预计时长、时间约束及冲突。AI 提出建议，用户确认后执行，支持安全撤销。
3. **账户体系与 Local-first 云同步**。保持本地数据权威和离线可用，支持跨设备日程同步、数据保护、冲突处理与恢复。

独立预研候选包括 Enhanced Frosted（Windows App SDK、DesktopAcrylicController + IsInputActive，用于研究非激活材质控制）和远期真正的 Liquid Glass。两者均不阻塞 v0.16.0，也不绑定 v1.0.0 交付。

## M2 Next-Gen UI（内部 Alpha · GO）

在 `v0.15.0` / M1 架构基线上完成前端下一代视觉体系与全存量界面重构（2026-12-15 用户实测通过，Frosted 仍未开放）。详见 [M2 内部 Alpha 验收记录](docs/development/M2-ALPHA-ACCEPTANCE.md)。

- [x] M2-A1 统一四套 Solid Design Tokens（Modern / Slate × Light / Dark）、Tailwind v4 语义映射与 `WindowMenu` 契约。
- [x] M2-A2 `appearance_mode`（浅色 / 深色 / 跟随系统）持久化、Electron 原生背景同步、启动预读防闪白与隐藏重挂恢复。
- [x] M2-B Global 工作台、Flow / Timeline 排期视图、分类筛选、「全部 DDL」命令入口与安全最大化/还原控制（真实桌面 **GO**）。
- [x] M2-C Compact 桌面挂件与正交三档布局密度（紧凑 372 / 默认 420 / 宽松 460 DIP）、老用户平滑迁移与 DPI 保护（真实桌面 **GO**）。
- [x] M2-D1–D5 事项/习惯/分类/批量编辑器、八选项卡设置中心、Global 与独立 AI 助理、Ctrl+K 命令面板重构及全量一致性闭环（离线全绿）。
- [x] M2-D6 冻结源码全量 Python L3（1260/1260 OK）、前端全测与 5 项性能基准通过。
- [x] M2 内部 Alpha 用户实测通过（**GO**，产品基线 `4a59a94`）。

## M3 生产力功能

- [x] M3.1 快录栏增强（**GO**）。Compact 三档密度与 Global 共用分类色点、失效分类校验和 DDL 快切，用户人工验收通过。
- [x] M3.2-A 快捷备忘录数据基础与 Bridge。方案 B+ 定向离线验证完成，SQLite Schema v1 不变。
- [x] [M3.2-B Global 左侧栏备忘录界面与联合验收](docs/development/M3-2B-NEON.md)（**GO**）。用户确认人工验收通过，M3.2 整体 GO。
- [x] M3.3-A0 Open-Meteo 联网可行性有条件通过。M3.3-A 天气服务、缓存与具名 Bridge 定向离线验证通过。
- [x] [M3.3-B 天气胶囊、设置与联合验收](docs/development/M3-3B-NEON.md)（**GO**）。2026-12-15 用户确认人工验收通过。
- [x] [M3.3-C 首轮验证与技术决策](docs/architecture/m33c-frosted.md) **CONDITIONAL GO**。接受系统失焦纯色行为，保留历史实测。
- [x] Astra 正式材质接入及隔离档案定向验证。
- [x] [Neon 视觉适配](docs/development/FROSTED-NEON.md)及人工视觉通过。[联合工程验收](docs/architecture/m33c-frosted.md#联合工程验收)建议进入 M3.5。
- [x] M3.5 [候选构建、升级与 Repair 工程验收](docs/releases/v0.16.0-rc.md)。
- [x] 2026-12-15 最终 RC 人工验收通过，已获正式发布授权。[v0.16.0 发布说明](docs/releases/v0.16.0.md)。
- [ ] M3.4 智能排期转入 v1.0 产品愿景，替代此前固定排至 v1.0.x 的安排，未授权开发。

### M3.3-C 验证与发布决策

- **范围与分工**。Astra 复用 [M1.6 原生 Acrylic 成果](docs/architecture/m16-frosted.md) 和 M3.3-C 证据，采用 Electron 官方接口。Neon 负责四套外观适配与可读性。
- **窗口行为**。优先验证 Compact 长时间失焦后的实际材质表现与桌面层归位、Global / Compact 反复切换、托盘隐藏与唤回，以及 372 / 420 / 460 DIP 三档下的移动、展开与收起。检查闪烁、黑框、裁剪及交互命中。
- **透明度**。Frosted 生效时整窗实际不透明度固定为 100%，禁用透明度滑块，保留用户已保存的 Solid 偏好。切回或降级至 Solid 时恢复原值与滑块。
- **性能**。在相同窗口、数据及操作条件下对照 Solid 与 Frosted，关注 DWM 和 GPU 合成开销、实际画面流畅度及空闲资源。无法可靠采集时明确记录限制，不单凭 Electron 进程树 CPU 或窗口 API 延迟判定通过。
- **发布条件**。核对失焦过渡、重新聚焦后的真实材质恢复及系统不可用时的安全回退。失焦持续模糊不作为门禁。未通过最终验收或未获发布授权不得发布。

## M1 基础架构

M1.1–M1.6 已完成阶段工作。[目录归档](docs/development/CLEAN-002-REPORT.md)与[磁盘清理](docs/development/CLEAN-003-REPORT.md)已收尾。Neon 从[项目状态及开发版入口](PROJECT_STATE.md)接手。M2 验收结果见上。

- [x] M1.1 依赖冻结和边界解耦，M1.2 退役 Tk 主前端，保留独立 Repair。见[实施记录](docs/architecture/m1-foundation.md#m12)。
- [x] M1.3-A–E 已验收。SQLite 唯一活动存储，保留历史档案救援和升级保护。见[存储退役记录](docs/architecture/m1-foundation.md#m13-e)。
- [x] M1.4 清理遗留运行分支并更新[模块索引](docs/architecture/module-index.md)和[交接记录](docs/architecture/m1-foundation.md#m14)。
- [x] M1.5 [Tailwind 本地构建验证](docs/architecture/m15-carbon-handoff.md)，未迁移现有样式。
- [x] M1.6 [Windows Frosted 可行性实验](docs/architecture/m16-frosted.md)完成，CONDITIONAL GO。Compact 程序化恢复高度已修复。正式启用前仍需核验真实交互与资源开销，发布路线另行决定。
- [ ] 真实登录自启、托盘菜单直接操作、物理混合 DPI 跨屏仍待人工验收。
- [ ] WindowProbe 的间接 Tk 依赖已评估。是否拆分另行决定，保留独立 Tk Repair。后续技术验证须单独授权。

## v0.15.0 · GO（2026-12-12）

- [x] Electron 正式集成完成，保留历史 JSON 与 SQLite 兼容路径。
- [x] 150dec0 完成试发、能力持久化、回执、共享 Schema 与托盘角标修复。完整 L3 通过。
- [x] 用户确认最终联网人工验收全部通过及云端契约兼容，批准[正式发布](docs/releases/v0.15.0.md)。

## v0.14.0

- 交付默认即时提醒、独立单事项规则、同类聚合、Windows／QQ 分渠道台账，以及四选项卡提醒中心。
- 晨间简报兼容原每日简报配置与去重。晚间独立调度和去重，初始关闭。Agent 通过已有字段级确认修改提醒配置。
- Modern 与 Slate 为活动主题，历史主题 ID 继续可读。测试入口按 [L1–L4](docs/testing.md) 分层。
- 功能冻结。发布以 [项目状态](PROJECT_STATE.md) 中的 v0.13 升级兼容性、已有验收证据和最终 Windows 产物核对为准。

## v0.14.1 与后续

v0.14.1 规划日历图片与可视化。设置中心整合暂缓。本轮范围为本地日程及现有消息通道，多端同步与云端日程调度留待独立规划。

后续版本的性能技术债包括全局模式打开延迟、全局窗口缩放、右栏拖宽和更深层的 Tk 渲染开销。PySide6 及其他 GUI 框架留待单独评估。v0.14.0 保留已经验收的 PERF-001 优化。

## M1.3 正式客户端存储政策

开发分支的正式客户端仅以 SQLite 运行。在业务服务启动前识别历史 JSON，用户可确认安全迁移或退出。保留完整快照、迁移保护副本、旧 JSON 导入、Format 1 备份恢复及异常 SQLite 禁止回退。已发布的 v0.15.0 保留 JSON / SQLite 两条活动路径。开发分支在 M1.3-E 移除了 JSON 活跃适配器。

## Electron Phase 5 后续性能债务

PERF-002 已验收。这五项为非阻断性工作，列入后续验证或优化。

- Flow 事项选中反馈延迟。
- 排期移动及边缘调整反馈延迟。
- 万项数据规模下的切月性能及单事项写入延迟。
- 独立设置窗和聊天窗反复创建、销毁时的资源释放验证。
- Electron 基础内存占用优化。

30 分钟后台采样和原有 Compact 窗口的隐藏与恢复结果仅覆盖该实验场景。[PERF-002 测量范围与数据](docs/perf-002.md)
