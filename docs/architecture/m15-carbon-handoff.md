# M1.5 本地 Tailwind 验证

2026-12-13 用户将实施交回 Astra，以下结果取代原交接安排。基线 985b42f，产品代码 cde2136。

## 实施与复验

- 在 experiments/windows-shell/calendar 内锁定 tailwindcss 和 @tailwindcss/vite 4.3.5，仅 devDependencies。package-lock.json 新增 466 行，未改上层依赖。Vite 保持 profiling 专用别名。app.tsx 在 tokens.css 前引入 tailwind.css，层顺序为 theme、base、components、utilities。原有未分层 CSS 优先，关闭自动扫描，仅显式扫描同级 TSX，类名前缀为 tw:。
- @theme inline 将 shell 解析到当前元素的 --bg-window。样例仅由 tailwind.test.mjs 在内存注入。Product 未包含样例，assets 下 CSS 合计 154784 → 154823 字节，JS 保持 382451 字节，均为未压缩值。
- 在上述目录运行 npm run build、npm exec --offline -- vite build --mode product 和 node --test --test-concurrency=1 *.test.mjs。两种构建通过，串行 16/16 通过。初次并行运行旧 15 项均通过但曾出现 Vite WebSocket 24678 端口占用提示，串行复验未出现。
- 本地 build/m15 保留 before、after、colors、preflight 对照。用无界面 Chrome 加载 product 的 index、workspace、chat CSS，对照标题栏、按钮、输入框、日期格和数字、设置弹窗、弹窗标题和关闭按钮。Modern、Slate 所采样属性与基线一致，包括 drag 和 no-drag。仅在夹具增加 Preflight 时，两主题的标题栏、日期数字和弹窗标题 border-top-style 均从 none 变为 solid，故不启用。
- 同一页面切换主题后，用 Canvas 读取 tw:bg-shell 与 tw:bg-shell/85。Modern RGBA 分别为 (245,244,239,255) 和 (244,243,239,217)，Slate 为 (250,250,248,255) 和 (249,249,248,217)。半透明通道有 1 级舍入。未调整整窗透明度。以上仅覆盖 CSS 夹具，未执行 L3 或真实桌面 L4。
- 回退时从 985b42f 还原 calendar 的两个包文件、vite.config.ts 和 app.tsx 中本次改动，移除新增的 tailwind.css、tailwind.test.mjs，按旧锁文件同步本地依赖后重跑构建与前端测试。无需数据迁移。

## 原交接背景（已结束）

2026-12-13。产品基线 cde2136（M1.4），交接提交仅更新文档。Carbon 接管 main 根工作树唯一写入权，Astra 暂停，M1.6 另行授权。开始前核对 git status -sb、git log -2、AGENTS.md、PROJECT_STATE.md 和[模块索引](module-index.md)。保留用户的 .gitignore 修改，不纳入提交。按工程规范先备份核对已有差异。新增依赖须先说明具体包及用途并取得批准。

## 任务边界

仅验证 Tailwind 本地构建期集成，不使用 CDN，不做全量样式迁移。前端位于 experiments/windows-shell/calendar，使用该目录的 package.json 和锁文件，避免改动上层 Electron 依赖。基线为 React 19、TypeScript 7、Vite 8。检查 vite.config.ts 的 profiling 专用别名，正式构建保持 product 模式。

1. 先记录现有构建及 Modern、Slate 对照。app.tsx 加载 tokens.css、modern.css 等，独立视图还有专用 CSS。保留 data-theme、data-color-mode、data-material 边界。测试样例限隔离夹具，避免带入正式包。
2. 验证样式层顺序和 Preflight 影响。优先从不启用全局重置的配置开始，对照按钮、输入、边框、日期格、弹窗和无边框窗口拖动区域。保留专用 CSS，记录是否需要禁用 Preflight。
3. 验证一个使用既有语义变量的表面色和透明度修饰符（例如 bg-shell/85）。核对两套主题切换后的实际计算色及 alpha，普通不透明表面不应变化。不得改变窗口整体透明度、功能色或引入新主题。
4. 在前端目录运行 npm run build、npm exec --offline -- vite build --mode product 和 node --test *.test.mjs。记录新增依赖与锁文件、产物体积差异、两主题验证结果及未测项。真实桌面操作按 L4 单独授权。不要重跑无关全量矩阵。

不改业务状态、IPC、Python、存储、窗口策略或原生材质。遵守[十二条不变量](m1-foundation.md#m1-数据安全硬性验收条件)。遇到新的安全阻断或需要扩大范围时暂停汇报。完成后更新阶段记录，建立本地检查点，交回 HEAD、工作区状态、可复现命令、样式入口与回退办法。停止等待下一阶段，不推送、打标签或发布。

## 既有待办

- [M1.4 证据](m1-foundation.md#m14)中 WinError 5 出现在合成测试夹具替换文件时。52 项复验通过，具体原因未知。无需为前端集成调整存储或放宽测试。
- 真实登录自启、托盘菜单直接操作、物理混合 DPI 跨屏仍待人工验收。
