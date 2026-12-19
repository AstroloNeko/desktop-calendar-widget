# TE-0 · Neon 日周网格交接草案

仅供评审，尚未进入 TE-1。以下方法与字段均为拟议契约，不是已经注册的 IPC 或可直接调用的工具。收到单独授权并确认 TE-4 fixtures 后才开始 UI 实施。

[领域决策和验收依赖](../architecture/te0-time-evolution.md) · [当前月模型](../../experiments/windows-shell/calendar/model.ts) · [现有后端投影](../../desktop_calendar/bridge_projection.py)

## 产品与工程边界

Global 增加日、周两种精细视图，复用单一时间网格，月历、月度排期和时间轴照常可用。不要把现有 42 格月模型改成每分钟一条记录。Compact 保留六周、密度、边缘吸附及折叠高度，只消费摘要。沿用现有主题、材质、motion tokens、Reduced Motion、增量订阅、冲突确认与撤销。无新增依赖。

界面建议从顶部往下排布日期表头、全天与未定时区、可滚动时间网格。DDL 在截止点显示独立标志，有时段的同一任务不重复计算事项数。全天过多时折叠计数。无时刻的旧事项显示在未定时区，有时刻但无时长的旧事项使用点标记。默认不把它拉成有占用的矩形。周视图、日视图和详情共享选中对象，切换保留日期、滚动锚点与焦点。

## 数据分工

| 层 | 权威职责 |
|---|---|
| Python | 权限、日界、时区、规则展开、工作日、有效区间、忙闲、截止、冲突、旧时刻、可修改范围、计数与写入结果 |
| Main / Preload | 已授权的显式方法及请求验证。不得开放任意方法、数据库或脚本执行入口 |
| TS 客户端 | 订阅、分页、游标、按键合并、窗口补丁、作废过期响应、请求去重与限流 |
| Renderer | 几何、组件、命中区、视口裁切、滚动、动效与临时拖拽。设备像素与 DIP 不混用。不从系统日期、标题或颜色推导业务状态 |

键必须视为不透明字符串。eventId 标识一个任务，occurrenceId 对应原始实例，blockId 标识一个逻辑安排，segmentId 区分按展示日期切出的可见片段。非重复事项的 occurrenceId 可空。同一模板的不同实例必须有不同的显示键。不得再单凭 eventId 覆盖多条。移动后旧 segmentId 可失效，恢复选择用 eventId + occurrenceId + blockId。跨午夜仍只有一次提交和一个 Undo。

## 拟议只读协议

time.range 请求带 contract、fromDate、toDateExclusive、displayZone、filters、已知 cursor 和可选 pageToken。首版按可见 1/7 日加有限预取。服务端限制范围、展开数与分页字节；pageToken 绑定授权、范围、筛选、时区、规则版本及完整快照。例子仅展示一日一个跨午夜片段，轴标记只列一项。

```json
{
  "contract": 2,
  "rangeId": "r1",
  "cursor": {"session":"s","epoch":"e","seq":8,"revision":{"session":"rs","generation":42}},
  "displayZone": "Asia/Shanghai",
  "days": [{"date":"2027-01-08","minutes":1440,"ticks":[{"at":0,"label":"00:00","offset":"+08:00"}],"itemCount":1}],
  "allDay": [], "unscheduled": [], "points": [], "deadlines": [],
  "segments": [{
    "segmentId":"seg2","eventId":"report","occurrenceId":null,"blockId":"b1",
    "date":"2027-01-08","startMinute":0,"endMinute":30,
    "continuesBefore":true,"continuesAfter":false,
    "title":"整理实验数据","timeLabel":"前日 23:00 – 00:30",
    "done":false,"busy":true,"conflict":false,"group":"g1",
    "column":0,"columnCount":1,"canMove":true,"canResizeStart":false,"canResizeEnd":true
  }],
  "next":null,"incomplete":false
}
```

- minutes 是当天真实经过分钟数。轴刻度由 Python 给出，重复小时标偏移，缺失时段不接受落点。建议首版每列按真实经过时间定位，DST 当天加醒目标志和列内刻度，短列尾部留不可放置区。若要求跨列本地钟点严格对齐，先评审折叠/缺口双轨。不要假定一天恒为 1440 分钟。
- timeLabel 与原始可编辑端点分开。后端提供允许的端点和日期轴映射，禁止解析显示字符串。当前时刻线使用权威时钟锚点和可见窗口内低频刷新，休眠、跨日、系统时区变化后统一重新同步。
- 全天行给日期起止、裁切、延续、忙闲。日期项给 label、进度、当日排序、完成与权限。点和截止给 minute、日期与风险。不同组均携带稳定标识。颜色与类别来自现有解析，来源标识不等于分类。
- Python 输出确定性相交组和列位置，按开始、结束及稳定键打破并列。透明时间块仍可为可读性并排，业务冲突独立。短事项最小点击高度只改变命中区，不能延长业务时间。极窄列优先提供可打开的重叠列表，不遮掉操作。
- 同一快照所有分页到齐才标记完整。数据不足、截断或时区不可用必须明示。禁止显示“无冲突”误导用户。旧请求晚到不得覆盖刚切换的周。

### 增量与编辑

1. time.patch 以 rangeId、baseCursor、cursor、removeSegmentIds、upsertSegments、替换的日期摘要/分组和失效范围表示。删除旧切片，再插入新切片，连带受影响的冲突组。只重排相关列。游标断档、区域规则变化、范围失效才重取当前窗口。月度摘要由后端独立给出，同日多块计一次，详情可展开全部安排。
2. pointerdown 记录抓取偏移、原始键、目标游标和作用范围。移动期间基于本地轴与缓存做几何预览，零逐帧 IPC、零业务写入。移动默认保持实际时长；起止拉伸只能拖真实端点。允许取消、失焦回位和键盘等价操作。吸附粒度建议 15 分钟，表单可精确到分钟，不自动舍入已有时间。
3. 松开后 time.preview 提交意图（create/move/resize/unschedule）、稳定键、scope、目标日期、轴分钟、展示时区、cursor。不得提交自由拼装的数据库行。Python 返回标准化前后值、受影响范围、冲突/截止警告、预览票据及有效期；无权限不返回敏感标题。普通直接操作沿用既有确认策略，高风险和外部修改不得由 Renderer 自行批准。
4. time.commit 只带绑定意图的票据、operation 与预期 cursor，复验权限、版本、实例和冲突。committed 经现有订阅合并一次；stale 重取受影响范围再预览；denied/invalid 回位；unknown 查询回执，不自动换 ID 重发。拖动结束立即反馈，不等待动画才提交。全局 Undo 同时还原所有受影响切片。
5. 动画使用现有中断机制。保持手指/指针锚点，禁止先向左上跳，落位后再轻微回弹。隐藏、组件卸载、切视图取消临时动画。勿按帧改变 React 根状态或持续重绘 Frosted。

## 要求 Astra 在 TE-4 提供的合成夹具

| 情形 | 可验收行为 |
|---|---|
| 普通日期、全天、旧时间点、截止同日 | 各归其位，旧值不平白变一小时 |
| 一事项两块及独立截止 | 块可单独拖动，DDL 不移动，详情与计数正确 |
| 23:00–00:00 和 23:00–00:30 | 一段与两段，切片边界无假拖柄 |
| 端点相接、三重叠、跨列连锁 | 相接无冲突，重叠可读，移走后仅邻组回填 |
| 夏令时、重复小时、非整小时偏移 | 正确轴、落点、消歧与拒绝 |
| 单次改期移入、移出、取消、同日双实例 | 不重影、不漏项，不误改系列 |
| 切周迟到响应、外部写入、审批过期、未知回执 | 不回滚新快照，不产生第二次写入 |
| Compact 三宽、Global 窄侧栏、200% DPI、深浅两主题、Solid/Frosted | 键盘可达、滚动自然、无溢出，窗口几何不变 |

建议 UI 写入范围限 experiments/windows-shell/calendar/ 下日周视图、时间客户端、样式和对应测试。原生窗口、Bridge 权限、Runtime、存储和协议调整由 Astra 独立接管。此文不移交当前工作区写入权。
