# Neon · v0.16.0 Experience Revolution · Frosted 视觉适配授权 Prompt

你接管 Desktop Calendar 的单一主工作树，负责可选 Frosted 视觉适配。先核对 main、HEAD、git status 和 Astra 材质检查点，保留用户 .gitignore 和其他未提交修改。阅读 AGENTS.md、PROJECT_STATE.md、ROADMAP.md、[实施计划](v0.16.0-plan.md)和 [M3.3-C 正式接入记录](../architecture/m33c-frosted.md)。沿用已有验证，不重复技术调研。若基线冲突或发现平台阻断，保留证据并报告。

## 已完成的边界

- 正式窗口已经接通官方 Acrylic。开发版从根目录启动开发版.bat 进入，设置中心 → 外观 → 主窗口材质。退出开发版.bat 退出。仅用隔离档案，实机操作先核对专项授权。不要用旧 --m33c 注入样式代替正式画面。
- Python appearance.material 是偏好。Main 的 calendar-material 推送 solid、frosted、unsupported、failed。useMaterial() 读取实际状态。仅 Compact / Global 生效时 html 与 main 的 data-material 为 frosted。独立设置与聊天窗保持 Solid。主题和明暗继续独立。失焦纯色已接受，禁止强制抢焦、维持模糊或写回偏好。不要改变 100% 整窗不透明度锁定或回退语义。

## 本单元范围

在 experiments/windows-shell/calendar 内基于 tokens.css 现有材质变量和末尾最小透明规则，优化两主窗背景层次、文字对比、边界及高密度内容。避免将公共表面变量无差别透明化导致弹层内容重叠。复用语义 CSS 和共享控件，必要时仅调整纯展示 JSX。Solid 保持默认且不应出现视觉回归。不得逐卡模糊、模拟桌面图、引入持续动画或新依赖。不改 Main、Preload、Python、业务状态、IPC、数据、窗口策略和性能契约。

覆盖 Modern / Slate × Light / Dark，Compact 三档与展开收起、Global 月历 / Flow / Timeline / 侧栏、快捷备忘录、天气、菜单与弹层。核对深浅复杂背景、长标题、选中态、自定义色、聚焦与失焦、重新聚焦和 Solid 回退。不得将 DWM 标识当作视觉证据。未经授权不操作真实桌面、生产服务或真实档案。

## 交付与停止

执行受影响前端定向测试、TypeScript 和 Vite product 构建。提供可复验步骤、截图对照、修改清单、测试结果和待验项目，更新项目状态并建立独立本地检查点。未执行的实机项交联合验收。GPU/DWM 对照及正式 RC 由后续联合阶段负责。不要改版本号、推送、发布或进入 M3.5。完成后移交写入权。
