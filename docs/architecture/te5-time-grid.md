# TE-5 · Global 只读日周网格

TE-4 已验收，检查点 `3e34275`。初版为兼容旧偏好保留四个入口。经体验确认，Global 收敛为「日 / 周、月度排期、时间轴」。旧 calendar 在读取时解析为 flow，原 flow、timeline 保持不变，不因加载自动写偏好。日 / 周只在会话内切换，默认周一至周日，点日期聚焦单日，再点返回，顶部前后键按当前粒度移动。月度排期复用当月 dayStates 展示节假日与手工请假、放假，保留日期选择、事项条、截止标记和右侧详情。Compact 仍用原六周网格。

## 接线与边界

- 复用本地 experiments/te-prep 的固定日期头、全天栏、小时基准列与最小列宽思路。原型保留在本机。正式 [网格](../../experiments/windows-shell/calendar/time-grid.tsx) 和[布局](../../experiments/windows-shell/calendar/time-grid-model.ts) 不引用原型文件或手工样例。
- Global 主框架才可使用只读 timeRange，Main 限制 1–7 天、校验游标并固定 working 为空数组。按周、区域与游标取数，同周日聚焦和分类筛选复用结果，忽略迟到响应。切换月份时沿用既有月历与侧栏更新。
- [投影](../../desktop_calendar/time_projection.py) 增补日界 UTC、真实小时刻度、独立日期归属、当地钟面和旧浮动时刻归属日。[合成样例](../../tests/fixtures/te4-time-range.json) 保留 TE-4 旧字段。23/25 小时按实际经过分钟排列，周视图异常小时在列中提示。旧浮动时刻不自动获得时区，变长日放入日期栏，普通日显示为非占用时间点。
- 时间块按原始块身份标示跨日续段。相交组并排，列可复用，下一组恢复全宽。短时段最小显示高度只用于布局。虚线表示不占用，截止标记独立于工作块。当前时刻按分钟更新，隐藏时停止。网格不发业务写入，现有独立详情和快录保持原行为。
- Schema 2 仍限隔离。旧客户端只能展示旧档案已有的日期、时刻和截止，无法凭空出现原生时长。新块仅通过合成投影和隔离测试验证。无拖拽写回、系列写入、偏好迁移或正式切库。

## 证据

- 40 项 Python 定向测试通过（time_runtime、bridge_workspace、time_service），包含纽约春秋切换及跨区截止。48 项 Node 测试通过（time-grid、day、model、motion、bridge-modes、product-main）。TypeScript、开发与 product 模式 Vite 构建通过。
- Electron 隐藏离屏窗口加载 product 前端与合成 Bridge，检查 1450、1081、981、821、790 宽度和单日。修复窄窗表头被裁切。1450 下可视宽和内容宽均 974，790 下周表可视宽 783、内容宽 910，单日均 783。同一周在该轮缩放和切换日视图期间仅一次 timeRange。Modern/Slate、明暗及前端材质样式抽样，未验证真实 Acrylic。截图留在本地 build/te5，侧栏使用空月历替身，与时间表分开验证。
- 待人工复核三档密度、真实桌面材质、混合 DPI、长标题和高密度同日安排。未跑 L3，未开始 TE-6。

## 三视图复核

24 项前端定向测试、类型检查、开发与 product 构建通过。隐藏 Electron 使用合成档案、真实 Bridge 和 Python 后端，旧 calendar 打开月度排期且偏好原值未变，周七列、单日聚焦和时间轴通过。100 项合成数据无头基准 Global、Editor、Compact 通过。月度排期十次连续选日无查询、原日期格复用，Compact 六周与增量更新保留。未执行原生桌面切窗或 L3。
