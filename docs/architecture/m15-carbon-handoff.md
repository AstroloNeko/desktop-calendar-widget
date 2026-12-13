# M1.5 交接给 Carbon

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
