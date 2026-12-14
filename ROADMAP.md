# Desktop Calendar 路线图

## M1 基础架构

M1.1–M1.6 已完成阶段工作。[目录归档](docs/development/CLEAN-002-REPORT.md)与[磁盘清理](docs/development/CLEAN-003-REPORT.md)已收尾。Neon 从[项目状态及开发版入口](PROJECT_STATE.md)接手。M2 尚未开始，需另行授权。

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
