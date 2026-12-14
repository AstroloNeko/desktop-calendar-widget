# CLEAN-002 · 根目录与 Neon 交接

2026-12-14。唯一根工作树 main，产品检查点 `db2da0ea254b70c6640e742e6aa96b5a686f0990`。已发布版本仍为 v0.15.0。**M2 未启动**。交接只涉及目录和文档，后续开发需用户授权。

本报告记录 CLEAN-002 盘点时的目录和 Git 状态。此后根目录新增三个[开发版脚本](../../PROJECT_STATE.md#开发版启动与退出)，[CLEAN-003](CLEAN-003-REPORT.md) 另行清理了可再生构建产物。接手时以实际工作树为准。

## Neon 阅读顺序

从 [PROJECT_STATE](../../PROJECT_STATE.md) 进入 [AGENTS](../../AGENTS.md)、[ROADMAP](../../ROADMAP.md)、[模块索引](../architecture/module-index.md) 和 [M1 架构记录](../architecture/m1-foundation.md)。开发主线仅 SQLite 活跃，保留历史 JSON 救援和迁移。遵守十二条不变量与 [L1–L4](../testing.md)。

- [正式构建](../../build_release.ps1) 从 experiments/windows-shell 取 Electron，发行清单指定 [product-main.js](../../experiments/windows-shell/product-main.js)，加载 [main.js](../../experiments/windows-shell/main.js)。本地 shell 的 package.json 直接指向 main.js。保留同目录的 [product_backend.py](../../experiments/windows-shell/product_backend.py)、[calendar](../../experiments/windows-shell/calendar/) 及两套 npm 清单和锁文件。根目录 Python 导入、原生通知、图标、manifest、Updater 和独立 Tk Repair 全部原位。
- [M1.5](../architecture/m15-carbon-handoff.md) 的旧交接标题沿用历史路径，实际接入已完成。Tailwind 仅构建期使用，前缀 tw:，Preflight 关闭。[M1.6](../architecture/m16-frosted.md) 为 CONDITIONAL GO。独立 [Frosted 启动器](../../experiments/windows-shell/frosted/run.cjs) 不在正式打包清单，正式默认 Solid。实机操作另需授权。
- 未关闭真实登录自启、托盘菜单直接操作、物理混合 DPI 跨屏。程序化定位已修复，普通拖动、真实材质兼容与长期资源开销仍须单独验收。

## 盘点及目录变化

整理前后根目录均为 50 项，含隐藏项与 Git 元数据。无散落的非项目文档可安全外移。每项创建时间见本地 build/clean-002/root.json，按文件系统月份统计为 2026 年 8 月 9 项、10 月 6 项、11 月 32 项、12 月 3 项。创建时间不证明文件可删除。以下按职责列出，混合目录重复列示。

- **A 正式项目**　`assets`、`build_native_notifications.ps1`、`build_release.ps1`、`calendar_core.py`、`calendar_event_service.py`、`calendar_executor.py`、`calendar_flow_layout.py`、`calendar_mutation_service.py`、`calendar_runtime.py`、`data_backup.py`、`data_compat.py`、`desktop_backup.py`、`desktop_calendar`、`desktop_preferences.py`、`desktop_storage_startup.py`、`dpi_utils.py`、`event_commands.py`、`event_input.py`、`event_search.py`、`experiments`、`global_hotkey.py`、`habit_schedule.py`、`holiday_data.py`、`keyboard_shortcuts.py`、`native`、`native_notifications.py`、`notification_backend.py`、`repair_launcher.py`、`schedule_drag.py`、`timeline_model.py`、`tools`、`updater.py`、`version.py`、`windows_per_monitor_v2.manifest`、`win_integration.py`
- **B 开发与仓库配置**　`.agents`、`.git`、`.gitignore`、`requirements-remote.txt`、`skills-lock.json`
- **C 项目治理与许可**　`AGENTS.md`、`CHANGELOG.md`、`LICENSE`、`PROJECT_STATE.md`、`README.md`、`ROADMAP.md`
- **D 架构及技术文档**　`docs`
- **E 实验与原型**　`experiments`
- **F 测试及验收**　`build`、`tests`、`tools`
- **G 生成文件**　`build`、`__pycache__`
- **H 历史遗留**　`build`
- **I 用途不明或归属待确认**　`build`

- docs 原有 architecture、release、releases 及顶层 30 份 Markdown。整理后顶层 20 份，新增 archive/tk-client（6）、archive/v0.14-agent（4）、development（本报告）。release 是候选验收，releases 是版本说明，保留各自用途。M1 报告集中在 architecture 原址，阶段时间线留在 PROJECT_STATE，避免破坏链接。
- desktop_calendar 保留 assistant、reminders、storage、ui、updates。tests/fixtures、tools/windows_tests 与原有构建辅助脚本不动。build 内 m11、m12、m13a–e、m14、m15、m16、m1l4、perf002、phase5 分别保留原始工具和证据。历史编译资料、环境、浏览器缓存及归属不明的本地状态只做盘点。
- tools/package_release_qa.py 明确读取 docs/v0.14-windows-rc-qa.md，故该验收文件禁止移动。共享 Schema、性能报告、正式运行文件同样保留。未归并相似目录。

## 移动明细

均为既有阶段文档。移动前核对脚本、配置及文档引用，未发现外部文件名引用或需改写的文内相对链接。源文件和目标文件 SHA-256 逐项一致。路径相对于仓库根目录，可用 git log --follow 查询历史。

| 原路径 | 新路径 | 归档依据 | 移动前后 SHA-256 |
| --- | --- | --- | --- |
| `docs/interaction-engine.md` | [docs/archive/tk-client/interaction-engine.md](../archive/tk-client/interaction-engine.md) | 旧交互引擎阶段记录 | `d4ada0ab4f7a900389619088d48d1337d62c1abb6fe29430340d4e51cfc6a685` |
| `docs/interaction-polish.md` | [docs/archive/tk-client/interaction-polish.md](../archive/tk-client/interaction-polish.md) | 旧交互精修记录 | `f328530aa480aff54ba211b4a6d8b810b4342fd2de733946b14c27cc8fb10409` |
| `docs/v090-final-visual-polish.md` | [docs/archive/tk-client/v090-final-visual-polish.md](../archive/tk-client/v090-final-visual-polish.md) | v0.9.0 旧界面封板 | `b611529ab7e964af22e8523a92738830b648790ff0d9697ddb8c9fbaa8aee500` |
| `docs/v092-ui-validation.md` | [docs/archive/tk-client/v092-ui-validation.md](../archive/tk-client/v092-ui-validation.md) | v0.9.2 旧界面验收 | `180cd0d98cee1569a8a1257962d1577e3ca4eeee899fd6d6c28af40cb62622a4` |
| `docs/system-tray-phase1a.md` | [docs/archive/tk-client/system-tray-phase1a.md](../archive/tk-client/system-tray-phase1a.md) | 历史托盘 Phase 1A 设计 | `d30b1cfd60982816661e274a6330c69bf597493d3bb2e209b2719d53078d4b9d` |
| `docs/native-reminders-phase1b.md` | [docs/archive/tk-client/native-reminders-phase1b.md](../archive/tk-client/native-reminders-phase1b.md) | 历史 Windows 通知 Phase 1B 设计 | `071a45158ab5e22e3899cc8a0a586ff81c935839ecc00cfb9107c408a927834f` |
| `docs/v0.14-agent-event-reminders.md` | [docs/archive/v0.14-agent/v0.14-agent-event-reminders.md](../archive/v0.14-agent/v0.14-agent-event-reminders.md) | 阶段 B 事项提醒 | `480695294963da7798ea5677989de7e607207baa5edab1e2d73e763ad4147d51` |
| `docs/v0.14-agent-reminder-runtime.md` | [docs/archive/v0.14-agent/v0.14-agent-reminder-runtime.md](../archive/v0.14-agent/v0.14-agent-reminder-runtime.md) | 阶段 C 运行管理 | `bdcc32bb0caa92c1653cd12f9ed6bdc5cc6134b352ce7cd0e237ddc8e558086d` |
| `docs/v0.14-agent-reminder-configuration.md` | [docs/archive/v0.14-agent/v0.14-agent-reminder-configuration.md](../archive/v0.14-agent/v0.14-agent-reminder-configuration.md) | 阶段 D 配置 | `5688ed5f6e53f5ccde5c482e3ba3f51ec665658d6a56b4a0b5a61f31bad54671` |
| `docs/v0.14-agent-remote-acceptance.md` | [docs/archive/v0.14-agent/v0.14-agent-remote-acceptance.md](../archive/v0.14-agent/v0.14-agent-remote-acceptance.md) | 阶段 E/F 远程验收 | `d697d35b278cbc75b13312b77f9a76894651cce20e75a4efea38e1d2e4024115` |

## 历史证据

- 本地 build/m15 保留两主题构建及样式对照。build/m16/run-769dme 保留 Solid、Acrylic、反转和深色实机截图；run-EB5lsG 是补充截图及首轮带干扰的采样，run-8247if 是复测，run-65bSrd 为启动失败现场。它们是不同实验轮次，不应混合统计。build/m16/dpi/findings.md、trace.jsonl、startup.jsonl 为根因记录，fixed.jsonl 为修复后记录。均不随普通 Git 克隆分发。
- [历史提醒专项](../v0.14-reminder-ui-special.md) 原有 20 个链接指向已撤工作树。改为保留具体相对路径及外部档案说明。相对于仓库父目录，原件位于 `桌面月历-backups/evidence/historical-worktrees/v0140-reminders/`。按同级 evidence 下 historical-worktrees.sha256.json 比对涉及的 80 个文件，大小和摘要相符。未搬入仓库或更改外部原件。
- 将来可单独盘点 __pycache__、desktop_calendar/global_view 下残留字节码、前端 dist 及实验浏览器 profile。清理前核对占用、可重建性和证据备份。保留旧性能原始记录、历史分支、独立环境、所有未识别项及用户本地配置。CLEAN-002 阶段未删除文件。

## CLEAN-002 当时的核验与 Git 状态

- 前后均为上述 HEAD，本地 main 领先本地 origin/main 引用 17 个提交。核对本地引用、HEAD 可达 260 个提交及工作树注册。未联网、提交、建分支、打标签或发布。
- 整理前 357 个跟踪文件，普通未跟踪 0，已有未暂存 .gitignore。整理后 10 个暂存重命名，未暂存 .gitignore、PROJECT_STATE.md、ROADMAP.md、docs/v0.14-reminder-ui-special.md，新增未跟踪本报告。本轮统一收尾时已将这些文档纳入本地检查点，排除 .gitignore。
- 本地 build/clean-002 保存 original.patch、root.json、moves.json 和 before.json。保存整理前 50,944 个被忽略文件的路径、大小与修改时间，以及 432 个文件的 SHA-256（357 个跟踪文件、skills-lock.json、50 个 M1.5 和 24 个 M1.6 非浏览器档案文件）。浏览器档案只比元数据。原有 .gitignore 摘要为 `da97a06887247c5348c41ed812700f1a6b530c96ee0ac6c3aed6b967f7cf7bd3`。除三份有意编辑的文档，原跟踪内容按新旧路径对应核对，包括全部产品源码、npm 配置和锁文件。删除 0，产品修改 0。
- 校验跟踪 Markdown 和本报告的仓库相对链接、标题片段和代码行范围。历史正文中的旧命令、外部 URL、仅本机可用的证据路径不视为仓库链接。无产品变动，不执行测试、构建或桌面操作。
