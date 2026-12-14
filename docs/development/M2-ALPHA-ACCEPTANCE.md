# Desktop Calendar — M2 内部 Alpha 工程验收记录

- **离线验收日期**：2026-12-14
- **分支 / 工作树**：`main`（唯一根工作树 `E:\文稿\Codes\桌面月历`）
- **正式版本**：`v0.15.0`（未修改版本号、未打 Tag、未推送、未发布）
- **工程冻结验证基线**：`8f8f1cea3f4048ca22a26a44c6feb6a067bd044a`（产品源码检查点 `b75f527a49b99badd48cf56f6c5ee3388f7c904d`，另附 M2-D6 文档提交）
- **验收状态**：**GO**。2026-12-15 用户反馈当前实测未发现问题，同意继续下一阶段。
- **人工验收产品基线**：`4a59a9420b22007904b1454721dbe1724d9be58e`。两次收尾修改后定向复核 20/20 通过。完整 L3、五组基准与截图仍对应下文离线基线，不外推至未单独核验的系统或在线场景。

---

## 1. M2-A 至 M2-D 完成情况

| 阶段 | 范围 | 状态 | 关键检查点 |
| --- | --- | --- | --- |
| M2-A1 | 四套 Solid 语义 Design Tokens、Tailwind v4（`tw:` 前缀、无 Preflight）、共有图标与 `WindowMenu` 契约 | GO（已验收） | `e8a2a5b9c7ab26e03438b3ffa0c0c89e612563d0` |
| M2-A2 | `appearance_mode`（`light`/`dark`/`system`）持久化、Electron 原生背景同步、启动预读防闪白与隐藏重挂恢复 | GO（联合 L4 通过） | `9e6f5b6d1a768fd43ae90dd2655ecdc0aef513ae` |
| M2-B | Global 工作台、统一顶栏、`Flow` / `Timeline` 排期、分类多选、批量底栏及安全最大化/还原 IPC | GO（联合 L4 通过） | `4a9a703daa81b5bcc1149daf8e40857b414c8860` / `9df2d4e47056bf6917ff0af49eb63a986026800a` |
| M2-C | Compact 挂件重构与正交三档布局密度（`compact` 372 / `standard` 420 / `spacious` 460 DIP）、老用户平滑迁移 | GO（联合 L4 通过） | `28ca9b9c17d1eb853878368c85ef637a36ced27c` / `7d475cd2626f774e11f43bf8b3ee281be9da87c5` |
| M2-D1 | 事项编辑器、习惯/待办、分类管理、批量操作及 `.record-menu` 右键菜单重构；共享高对比危险色与原生控件深色代币 | **GO** | `f9ac5168b0ed320602103e6accfe8476a1dbbcec` |
| M2-D2 | 八选项卡设置中心全面重构、真实 Token 主题预览卡、高风险二次确认与安全状态标签 | **GO** | `d8bb9d5ccb6a437070e09d1ed3de44afce38ed17` |
| M2-D3 | Global AI 侧栏与独立 AI 对话窗设计语言统一、20 条有界分页、候选项卡片与高风险确认条 | **GO** | `2cb3c6f0b150fa9c1f4c356158095afc34961bcb` |
| M2-D4 | 独立 `command-panel.css` 提取与 Ctrl+K 搜索 / 未来 7 天 / 全部 DDL 四级徽章重构 | **GO** | `79c8033e3b46436adfcc7cbee11b266c398423f7` |
| M2-D5 | 跨界面视觉与只读 QA 审计闭环修正（确认按钮置底固定、外置主题预览同步、键盘焦点、窄窗零溢出与对比度核验） | **GO** | `b75f527a49b99badd48cf56f6c5ee3388f7c904d` / `8f8f1cea3f4048ca22a26a44c6feb6a067bd044a` |
| M2-D6 | 内部 Alpha 完整 L3 / 前端 / 基准回归与验收文档归档 | **GO** | 见`ceb4585` |

**明确未启用 / 排除项（Archived / Out of Scope）**：
- `Frosted` 材质保持关闭，全量 CSS 零 `backdrop-filter`，运行态强制 `data-material="solid"`。
- `Modern`（#4d5bce / #5663d4）与 `Slate`（#4f46e5）为唯二活跃主题；历史 `frutiger`、`aero` / `win7_aero`、`paper` 继续归档保留源码兼容性但不纳入用户界面与视觉测试。
- M3 功能（天气胶囊、快捷备忘录、AI 主动空档建议、快录快捷分类/DDL 快切）零实现、零占位、零模拟数据。

---

## 2. 四套 Solid 外观与正交配置覆盖

- **活跃外观矩阵**：`Modern Light`、`Modern Dark`、`Slate Light`、`Slate Dark`，结合 `appearance_mode`（`light` / `dark` / `system`）实时解析，独立正交组合，不互相覆盖。
- **共享外观基底**：`experiments/windows-shell/calendar/tokens.css` 统一管理背景、面板、卡片、边框、文字、强调色、功能状态色与高对比危险操作（`--danger-solid` / `--text-on-danger`），并通过 `dialog` / `select option` 继承宿主 `color-scheme`。
- **三档 Compact 密度**：仅作用于 `--compact-client` 的 `compact_density`（`compact` 372 / `standard` 420 / `spacious` 460 DIP），不影响 Global、设置中心（820×640 独立窗 / 弹窗）与独立 AI 窗（600×720）。

---

## 3. 旧版存量功能对齐清单

| 模块 | 对齐与保留的存量功能 | 代码归属 |
| --- | --- | --- |
| **Global 工作台** | 月历 / 月度排期（Flow）/ 时间轴（Timeline）三视图、真实动态周数、分类多选与未分类筛选、「全部 DDL」面板、右栏拖宽与折叠、AI 侧栏切换、Undo/Redo、多选批量栏、置顶/返回 Compact/最大化还原/托盘隐藏 | `workspace.tsx`, `workspace.css`, `schedule.tsx`, `schedule.css`, `management.tsx` |
| **Compact 挂件** | 桌面层/置顶切换、今日概览、紧急 DDL 胶囊、六周点阵月历（节假日/请假标记/自定义色）、胶囊快录（类型与配色）、折叠式议程+双层 DDL、习惯列表、未来 7 天 / 全部 DDL / 搜索 / 设置入口、三档固定 DIP 宽度与贴边保持 | `app.tsx`, `compact.tsx`, `compact.css` |
| **事项与管理编辑器** | 事项新建/编辑/复制副本/删除二次确认、跨日/结束日、全天与时刻、`skip_non_working_days` / `end_as_ddl` / `done`、一般/紧急/DDL 分段、分类与颜色来源/自定义拾色器、提醒规则、习惯/待办周期与星期选择及历史打卡折叠、分类管理分页列表、批量完成/分类/平移/二步确认删除、`.record-menu` 右键菜单、旧游标/并发锁与未知结果提示 | `editor.tsx`, `editor.css`, `management.tsx`, `editor-client.ts` |
| **设置中心（8 选项卡）** | 1. **外观**：实时主题预览卡（跟随当前解析深浅色）、浅/深/跟随系统、紧凑窗口密度、透明度、桌面层/置顶、展开默认状态；2. **快捷键**：全局呼出与 14 项应用内快捷键、注册状态提示；3. **日期**：起始/结束日、快捷跨度、设为请假/假日/清除、当月标记统计；4. **提醒**：默认规则、早晚每日简报、通道聚合与隐私、实时简报预览、Windows/QQ 试发（含 QQ 发送确认）与调度/贪睡表；5. **AI**：模型 HTTPS 地址、模型名、超时、受保护密钥输入、本机 HTTP API 开关与端口、测试配置/复制 Token/移除密钥/确认重置；6. **远程**：状态英雄卡、服务器激活后本地保存失败断点重试（不重耗激活码）、绑定/重绑/解绑确认、在线检查与近记录；7. **数据**：SQLite 引擎标记、安全备份、恢复备份与旧版 JSON 导入二次确认及原生复核；8. **帮助**：快捷键指南、当前版本号、检查更新、更新日志与进度、GitHub 主页、独立 Repair 入口 | `settings.tsx`, `settings.css`, `settings-entry.tsx`, `settings-client.ts` |
| **AI 助理** | 多会话下拉选择、新建/清除内联确认、跳转独立窗口、20 条有界分页、空会话示例指令、纯文本气泡、反馈与错误码条、多轮消歧候选项列表、`OperationPlan` 高风险红色警告卡片与置底固定确认/取消按钮、业务回执核验与断线重连提示 | `chat.tsx`, `chat.css`, `chat-client.ts` |
| **命令面板与辅助弹窗** | Ctrl+K 快捷键、搜索 / 未来 7 天 / 全部 DDL 三选项卡、清空搜索、`YYYY-MM-DD` 定位、四级状态徽章（`已逾期`/`24 小时内`/`后续`/`已完成`）、分页、键盘 ↑↓+Enter+Esc 及关闭焦点恢复、过期响应丢弃 | `command-panel.tsx`, `command-panel.css` |

---

## 4. 视觉截图与无头渲染证据索引

### 4.1 M2-B / M2-C 主界面证据（`build/m2-bc/`）
- 共 **21 张 PNG** 及 `build/m2-bc/visual-metrics.json`（28 项采样均 `horizontalOverflow: false`、`verticalOverflow: false`）：
  - 四象限主界面：`{modern,slate}-{light,dark}-{compact,global}.png`（8 张）
  - 场景与响应式：`compact-dense.png`、`compact-collapsed.png`、`global-timeline.png`、`global-flow-dense.png`、`global-narrow.png`、`global-sidebar-collapsed.png`、`global-chat-rail.png`（7 张）
  - 三档密度与深色补充：`compact-density-{compact,standard,spacious}.png`、`compact-density-{compact,standard}-collapsed.png`、`compact-density-{compact,standard}-dark.png`（6 张）

### 4.2 M2-D 剩余界面与收口证据（`build/m2-d/`）
- 脚本：`build/m2-d/capture_m2_d.mjs`；指标：`build/m2-d/visual-metrics.json`（43 项表面采样全部通过：**0 项水平溢出、0 项按钮/弹窗裁切、表面对比度 14.06–17.06**）；共 **41 张 PNG**：
  - **四套 Solid 核心 6 界面（24 张）**：
    - 设置中心独立窗（820×640）：`settings-{modern-light,modern-dark,slate-light,slate-dark}.png`
    - 独立 AI 聊天窗（600×720）：`chat-standalone-{modern-light,modern-dark,slate-light,slate-dark}.png`
    - Global AI 侧栏（1280×800）：`chat-sidebar-{modern-light,modern-dark,slate-light,slate-dark}.png`
    - 事项编辑器（1280×800）：`editor-{modern-light,modern-dark,slate-light,slate-dark}.png`
    - Ctrl+K 命令面板（1280×800）：`command-{modern-light,modern-dark,slate-light,slate-dark}.png`
    - 批量危险删除二次确认（1280×800）：`batch-danger-{modern-light,modern-dark,slate-light,slate-dark}.png`
  - **关键业务场景、失败/空状态与 Compact 3 档弹窗（17 张）**：
    - 设置关键页签与窄窗：`settings-reminders.png`、`settings-remote.png`（待本地保存告警 + 4 条混合回执历史）、`settings-data.png`、`settings-ai.png`、`settings-narrow-681.png`（681×640 自适应折叠零溢出）
    - AI 助理边界态：`chat-empty-state.png`、`chat-confirm-danger.png`（消歧候选 + 置底固定确认删除操作栏）、`chat-error-state.png`（断线重连告警）
    - 编辑器场景与校验：`editor-ddl.png`、`editor-habit.png`（含历史打卡芯片展开）、`editor-categories.png`、`editor-validation-error.png`
    - Compact 372 / 420 / 460 DIP（200% DPI）弹窗：`command-ddl-compact-372.png`、`editor-compact-372.png`、`editor-compact-420.png`、`editor-compact-460.png`、`settings-compact-372.png`

---

## 5. 冻结基线自动化测试与性能防退化结果（`8f8f1cea3f4048ca22a26a44c6feb6a067bd044a`）

> 严格区分类别汇报：不把未运行或待人工检查项计入通过。

### Passed（全部在冻结基线实测通过）
- **TypeScript & Vite 开发构建**：`Set-Location experiments\windows-shell\calendar; npm.cmd run build` — **通过**（44 模块，559 ms，0 TS 错误）。
- **Vite Product 构建**：`Set-Location experiments\windows-shell\calendar; npm.cmd exec --offline -- vite build --mode product` — **通过**（43 模块，658 ms；无测试实验室代码进入正式包）。
- **前端单元测试（Node + 无头 Chrome 样式对比度）**：`node --test --test-concurrency=1 model.test.mjs day.test.mjs editor-client.test.mjs chat-client.test.mjs settings-delivery.test.mjs tailwind.test.mjs` — **20/20 通过**（10.52 s；四套 Solid 象限 WCAG 对比度全部 >= 4.5:1，WindowMenu/Frosted hook/外观同步/投递回执状态码全部通过）。
- **Electron Main / Preload / Bridge 模式测试**：`node --test experiments\windows-shell\test-product-main.js experiments\windows-shell\test-bridge-modes.js` — **15/15 通过**（295.06 ms）。
- **Electron Settings / Bridge 集成测试**：`node --test experiments\windows-shell\test-settings.js experiments\windows-shell\test-bridge.js` — **13/13 通过**（11.78 s）。
- **Python 全量 L3 离线回归**：`py -3 tools/run_tests.py --all` — **1260/1260 通过（OK）**（271.842 s，0 失败、0 错误、0 跳过；含 500 事项批量移位 Undo/Redo 计时 `10->0.073s / 50->0.137s / 100->0.271s`）。
- **性能防退化（`bench.mjs`，5 项顺序实测全数通过）**：
  - `--compact 100`：`selection p50=16.6ms / p95=17.2ms`，`cells=60 / agenda=30`，`projectionRequests=0`，`editQueries.projections=0`，`editDelta cells=6 / agenda=6`，`dom=529`，`firstCommit=999.4ms`，`pythonIdlePercent=0`。
  - `--global 100`：`timelineRows=32`，`clickQueries=0`，`resizeQueries=0`，`dragQueries=0`，`dayQueries=0`，`releasePreferenceWrites=1`，`visibilityCycles=3`。
  - `--editor 100`：`moveIPC=0`，`cancelIPC=0`，`releasePreviews=1`，`releaseCommits=1`，`eventPatches=1`，`monthReloads=0`，`hiddenSubscribers=0`。
  - `--settings 100`：`calendarRequests=0`，`calendarMutations=0`，`staleSearchIgnored=true`，`hiddenListeners=0`。
  - `--chat 100`：`calendarMutations=0`，`calendarRequests=0`，`messages=2`，`hiddenChatListeners=0`。

### Failed / Skipped
- **Failed**：0 项（最终冻结源码下无失败用例；注：`tailwind.test.mjs` 修复前曾于系统并发负载下因 CSS `120ms` transition 固定 `sleep` 竞态失败 2 次，已于 `8f8f1ce` 改为等待 `document.getAnimations()` 完成且未放宽任何断言，此后连续 2 次运行 20/20 通过）。
- **Skipped**：0 项。

### 离线验收未覆盖的专项场景（用户总体反馈未逐项确认）
- 真实 Windows 桌面开机自启、系统深浅联动冷启动与长期驻留闪白感受。
- 真实 Electron 中 Compact 372/420/460 DIP 弹窗手感、独立设置窗/AI 窗开关及高 DPI（100% / 150% / 200%）清晰度。
- 真实大模型连接测试、Windows 系统 Toast 通知、QQ 远程真实推送与在线更新安装包下载流程。

### Archived（已归档，不测、不启用）
- `frutiger`、`aero` / `win7_aero`、`paper` 归档主题视觉验收；`Frosted` 正式材质开放。

---

## 6. 已知限制与非阻断提示

1. Windows 原生 `<input type="date">` / `<input type="time">` 内部弹窗及原生文件选择框、系统 `confirm()` 弹窗仍遵循操作系统/Chromium 平台原生外观（已确保 `color-scheme` 跟随宿主深浅色，表单输入框与文本对比度正常）。
2. 无头 Chromium 使用隔离合成档案渲染；真实桌面下多显示器混合 DPI 热切换、任务栏遮挡边界及长会话连续滚动仍需 L4 人工体验确认。
3. 本轮故意不涉及 PERF-002 万项极端数据矩阵专项重构、不启用 Frosted、不实施 M3。

---

## 7. 最终 L4 人工验收参考清单（非逐项实测记录）

使用开发版启动脚本：启动根目录 `.\启动开发版.bat`（退出使用 `.\退出开发版.bat`，均隔离在实验档案目录，不触碰正式用户数据）。

1. [ ] **外观四象限与跟随系统**：在设置中心 → 外观切换 `Modern Light` / `Modern Dark` / `Slate Light` / `Slate Dark` 与 `跟随系统`，确认主题预览卡实时联动，Compact、Global、编辑器、设置中心及独立 AI 窗色彩、文字可读性、无刺眼白边/漏色。
2. [ ] **事项编辑、DDL、习惯与分类**：在 Compact 与 Global 下分别新建/编辑/复制/删除事项、跨日事项、DDL、习惯打卡及分类管理，确认按钮可达、校验报错清楚、右侧右键菜单及多选批量删除二次确认顺畅。
3. [ ] **设置中心八选项卡全通**：逐一浏览外观、快捷键、日期（起始/结束、设为请假/假日、月统计）、提醒（每日简报预览与试发回执）、AI（配置表单与重置确认）、远程（状态卡与折叠说明）、数据（备份创建、恢复/导入二次确认）、关于（版本号 v0.15.0、日志与 GitHub 链接）。
4. [ ] **AI 助理与 Ctrl+K 命令面板**：在 Global AI 侧栏与独立 AI 窗口分别测试空会话示例点击、多轮消息/滚动、`OperationPlan` 确认取消流程；按 `Ctrl+K` 分别使用「搜索」「未来 7 天」「全部 DDL」，核验方向键 `↑`/`↓` + `Enter` 直接激活选中项、关闭后焦点正常归位。
5. [ ] **Compact 三档密度与 372/420/460 弹窗**：切换「紧凑 372 / 默认 420 / 宽松 460」，在最小 372 DIP 宽度下打开设置弹窗、事件编辑器与 DDL 命令面板，确认不水平溢出且底部保存/关闭按钮始终可用。

---

## 8. 完整 M2 本地 Git 检查点链（`main`，未推送）

| 检查点 | Commit SHA | 说明 |
| --- | --- | --- |
| 交接起点 | `63d710f70f3c3dee1fa3275306bf42ac255bcb34` | CLEAN-002/003 收尾与开发启动器（最后产品代码 `db2da0e`） |
| M2-A1 | `e8a2a5b9c7ab26e03438b3ffa0c0c89e612563d0` | 4 套 Solid Design Tokens、Tailwind 语义映射与 WindowMenu 验证 |
| M2-A2 | `9e6f5b6d1a768fd43ae90dd2655ecdc0aef513ae` | 明暗模式持久化、原生背景同步与隐藏重挂恢复 |
| 夹具修复 | `314e95dde6155f39b0f086a647e5db2ceb2b1286` | 修正 `test-product-main.js` 负坐标显示器模拟 `getBounds` |
| M2-B | `4a9a703daa81b5bcc1149daf8e40857b414c8860` | Global 工作台、Flow/Timeline 排期视图及 Global 最大化/还原 |
| M2-C | `28ca9b9c17d1eb853878368c85ef637a36ced27c` | Compact 挂件重构与 460 DIP 原生几何适配 |
| M2-B/C 修复 | `9df2d4e47056bf6917ff0af49eb63a986026800a` | Global 窄窗顶栏、Solid 对比度与 QA 审计修复 |
| Compact 三档 | `7d475cd2626f774e11f43bf8b3ee281be9da87c5` | Compact 372/420/460 DIP 三档密度与老用户迁移（B/C 联合验收 **GO**） |
| M2-D1 | `f9ac5168b0ed320602103e6accfe8476a1dbbcec` | 记录 B/C GO、共享高对比危险色与控件深色代币、重构编辑器与右键菜单 |
| M2-D3 | `2cb3c6f0b150fa9c1f4c356158095afc34961bcb` | 统一重构 Global AI 侧栏与独立 AI 聊天窗口 |
| M2-D4 | `79c8033e3b46436adfcc7cbee11b266c398423f7` | 提取 `command-panel.css` 并重构 Ctrl+K 命令面板与全部 DDL 视图 |
| M2-D2 | `d8bb9d5ccb6a437070e09d1ed3de44afce38ed17` | 重构八选项卡设置中心与真实 Token 主题预览卡 |
| M2-D5 (Code) | `b75f527a49b99badd48cf56f6c5ee3388f7c904d` | 跨界面视觉与只读 QA 问题全量修复 |
| M2-D5 (Frozen Test) | `8f8f1cea3f4048ca22a26a44c6feb6a067bd044a` | `tailwind.test.mjs` 确定性等待动画，冻结源全部 1260+48 项测试与 5 基准通过 |
| M2-D6 | `ceb4585` | 补齐 `M2-ALPHA-ACCEPTANCE.md`、`PROJECT_STATE.md` 与 `ROADMAP.md` |
| M2-D 收尾 1 | `27f50b26fdd9cef87e569585bdd8bf11e2f6d597` | 去掉已完成事项重复状态文字，统一独立 AI 标题并移除默认菜单 |
| M2-D 收尾 2 | `4a59a9420b22007904b1454721dbe1724d9be58e` | 独立 AI 窗口无边框化，增加顶栏拖动和关闭入口 |
