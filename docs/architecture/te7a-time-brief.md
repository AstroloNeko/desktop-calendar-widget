# TE-7A · 时间感知晨晚简报设计、实现与交接

基线检查点 `45a278313af3d5844bc229975740a5a5bc1b9a2a`（工作区同时存在 Astra 未提交的 TE-6A 变更）。本轮仅新增独立模块 `desktop_calendar/reminders/time_brief.py`、合成样例 `tests/fixtures/te7a-time-brief.json`、离线测试 `tests/test_time_brief.py` 与本交接文档，未改动任何既有运行入口、旧简报链路、Schema、云端协议或前端代码。

---

## 1. 现有简报架构审查与兼容边界

### 1.1 触发、取数、投递与防重机制

| 组件 | 现行实现（只读位置） | 触发/运行机制 | 本轮评估结论 |
|---|---|---|---|
| 调度与窗口 | `notification_model.py` (`brief_window`, `brief_policy_key`, `BRIEF_CATCHUP = 4h`) | 晨报策略键 `brief`、晚报 `brief_evening`；晨报窗口在 `min(start+4h, 18:00/evening_time)` 截断，晚报至次日 `00:00` | **保持不变**（后续可补显式显示区校验） |
| 投递队列与去重 | `notification_dispatch.py` (`DeliveryQueue.tick`, `remove_stale`, `brief_changed`) | 以 `identity(policy, channel, date, account)` 为 `batches` 主键；先持久化 `dispatching` / 失败重试上限 3 次 / `unknown` 不自动重投 | **保持不变**（核心防重与断点安全） |
| 渠道开关与隐私 | `reminder_config.py` / `reminder_engine.py` | 字段级版本核对、切源 `config_cutovers`、QQ 主动推送能力标志与开启授权门禁；`private=True` 不上送明细 | **保持不变** |
| 内容取数与分组 | `notification_model.py` (`brief_content`, `BriefProgress`, `Notice.summary`, `Notice.windows_summary`) | 仅消费旧 `Store.events`（`has_time`, `due_at`, `duration_days`, `skip_non_working_days`, `end_as_ddl`, `event_type`），输出 6 组扁平项 | **待替换升级**（由 `time_brief.py` 承接） |
| QQ Protocol v1 封装 | `qq_reminders.py` (`notice_payload`) + `docs/proactive-notifications-v1.schema.json` | 5 组 `brief_counts`（`timed`/`untimed`/`unfinished`/`upcoming`/`overdue`）、`items`（≤50）、`fallback_text`（≤4000 字符）、`brief_context_version == 1` | **外部契约保持不变**，由 `build_qq_payload` 兼容投影 |
| 设置中心预览/试发 | `bridge_runtime.py` (`briefPreview`, `testDelivery`) + `settings.tsx` | 读取草稿 `brief` 与 `private`，按设定时间点调用 `brief_content` 并返回 `{at, count, titles, progress}` | **后续最小接线替换取数来源** |
| Agent / 微信简报 | `calendar_reminder_tools.py` (`query_brief`) + `remote_interaction.py` (`quick_query`, `proactive_reference`) | 支持 `scope="agenda" | "ddl" | "remaining"`、`slot="morning" | "evening"` 与 `source == "wechat"` 隐私/紧凑行裁切 | **后续最小接线替换取数来源** |

### 1.2 现有简报与 TE 时间体系的主要兼容缺口

1. **只识别旧 `Event` 单时刻模型**：`brief_content` 直接读 `event.has_time` / `event.due_at` / `event.duration_days`，无法消费 Schema 2 的 `Aggregate.timing`（多 `Block`、独立 `anchor`、`allDay`、独立 `fixed`/`linked_end` `deadline`、`estimateMinutes`、多态 `availability`）。
2. **多日进度与跨午夜缺失**：旧版仅给出单日 `clock`，没有连续多日进度（`第 3/5 天` / `第 3/5 工作日`）、跨午夜起止（`昨日 22:00–今日 02:00`）、全天空闲/忙碌区分，也缺少时段重叠提示与忙碌区间并集时长。
3. **旧版日期型 DDL 逾期口径偏差**：旧 `Store.is_event_overdue` 使用 `datetime.combine(end_date, due_at.time()) < now`；当 `has_time=False` 时占位 `00:00` 会导致纯日期 DDL 在到期当天上午即被标为逾期。TE-3 `time_service.overdue` 规定纯日期截止直至次日 `00:00` 才算逾期。
4. **多日 DDL 在非末日丢失当期感知**：旧 `brief_content` 对 `end_as_ddl=True` / `event_type="ddl"` 仅判断 `last_day == today` 或放入 `upcoming`，未体现当日仍处于多日有效跨度中的执行进度。
5. **循环实例与不完整展开**：旧模型无 `occurrenceId` 维度，也不感知 `page_budget` 截断或 `skipped_day` 等不完整状态。
6. **试发草稿与预览仅基于 `Store.events`**：`bridge_runtime.py` 的 `briefPreview`、`testDelivery` 与 `DeliveryQueue.tick` 尚在旧 Store 上运行；`TimeRuntime` 目前也尚未托管 `brief` 批次调度。

---

## 2. TE-7A 独立实现与核心边界

新增纯函数式读模型 [time_brief.py](file:///e:/文稿/Codes/桌面月历/desktop_calendar/reminders/time_brief.py)：

- **权威引擎复用**：直接调用 `time_projection.decode_item`、`time_recurrence.expand`、`time_service.calculate`、`time_service.overdue`、`time_service.past_deadline`、`time_service._boundary` 与 `time_contract._zone` / `_day`，不自建第二套日期/时区/冲突计算引擎。
- **零环境依赖**：`build_time_brief(source, now, zone, ...)` 强制要求带偏移 `now`（否则抛 `TimeContractError('missing_offset')`），AST 静态扫描确保模块内不存在 `datetime.now` 或 `date.today` 调用。
- **统计与身份不变量**：
  - 所有当日计数（`today_total`、`today_completed`、`today_remaining`、`completion_percent`）基于 `today_day.items` 按 `(event_id, occurrence_id)` 去重统计；同一事项的多时间块、`anchor` 与 `deadline` 节点均不重复计数，循环同日多实例各自保留独立身份。
  - 真实忙碌时长 `busy_minutes` 直接取 `today_result.busy` 区间并集（自由全天、时间点、`estimateMinutes` 均不计入忙碌）。
  - 晚报严格使用 `item.completed` 计算完成情况，绝不因时间块已结束而推定完成，也不自动修改或顺延事项。
  - 当 `incomplete_source` 或 `skipped_day` 出现时，`today_total`、`today_completed`、`today_remaining`、`completion_percent`、`busy_minutes` 均置为 `None`，并明确提示展开不完整，避免输出误导性统计。
- **数据隐私保护**：`private=True` 时清空所有 `sections`、`conflicts`、`tomorrow`、`stats` 数值与 `completion_line`，仅保留泛化汇总（如 `共 N 项，打开桌面月历查看。`），不接触 `notes`、`category_id`、ChatJournal、备忘录或凭据。

---

## 3. 新旧时间语义映射

| 语义类型 | 旧版 (`Event`) | 新版 (`Timing` / `Aggregate`) | TE-7A 简报分类与展示规则 |
|---|---|---|---|
| 普通日期事项 | `has_time=False, duration_days=1` | `anchor={"kind":"date","date":...}` | 归入 `todos`（若另有本日块则合并展示），`busy=0` |
| 单一时间点 | `has_time=True, event_type!="ddl"` | `anchor={"kind":"point","at":Moment}` | 归入 `points`，显示钟点（折返时刻附 UTC 偏移），`busy=0` |
| 连续多日事项 | `duration_days>1, skip_non_working_days=False` | `anchor={"kind":"date","startDate":...,"endDate":...}` | 仅在有效日纳入当日总数，标注 `第 k/N 天` |
| 工作日跨度事项 | `duration_days>1, skip_non_working_days=True` | `anchor={"kind":"date","startDate":...,"workdayCount":N}` | 遵循 `date_states`（请假/假日）与 `Store.is_workday`；跳过日不入当日安排；有效日标注 `第 k/N 工作日` |
| 全天事项 | 无独立区分 | `anchor={"kind":"allDay",...,"availability":...}` | 归入 `all_day`；`free` 不占忙碌时长，`busy`/`out_of_office` 等占当日真实时长并参与冲突 |
| 精确时段 / 多时间块 | 无 | `blocks=[Block(...), ...]` | 按 `time_service.calculate` 裁切到当日 `slices` 归入 `timed_blocks`，自由块标 `空闲`；多块共享唯一 `(event_id, occurrence_id)` 统计身份 |
| 跨午夜时段 | 无 | `start` 与 `end` 跨局部日界 | 当日半开 `[t, 次日00:00)` 显式展示 `t–24:00` 且不漏入明日；真正跨零点标注 `昨日 HH:MM–今日 HH:MM` / `今日 HH:MM–明日 HH:MM` |
| 独立固定 / 末日联动 DDL | `event_type="ddl"` / `end_as_ddl=True` | `deadline={"mode":"fixed"|"linked_end",...}` | 归入 `today_deadlines` / `overdue_deadlines` / `upcoming_deadlines`；有工作块晚于截止时追加 `晚于截止时间` |
| 仅日期 vs 分钟级截止 | `has_time=False`（旧版误用 `00:00` 判逾期） | `date` vs `Moment` | 纯日期截止当天不过期，次日 `00:00` 起逾期；分钟级截止严格按 `now > deadline` 判定 |
| 预计耗时 | 无 | `estimateMinutes` | 仅作文本参考提示（如 `预计 1 小时 30 分钟`），不计入 `busy_minutes` |

---

## 4. 多渠道输出设计

- **Windows 短摘要 (`render_windows_summary` / `render_windows_notice`)**：
  - 按 `已逾期 DDL > 今日截止 > 今日日程 > 时间点 > 全天 > 待办 > 其他未完成 > 近期 DDL > 明日安排` 提取最多 3 条高优先级摘要，首行附带当日概览或晚报完成度，总行数紧凑适合 Toast 展示。
- **QQ 兼容报文与纯文本 (`render_qq_text` / `build_qq_payload`)**：
  - 分组配额控制（`QQ_SECTION_QUOTAS`）+ 单行 80 字节裁切（标题首行若超 80 字节按 ` · ` 智能折行避免数字被腰斩）+ UTF-8 `<= 1900` 字节硬预算。
  - `build_qq_payload` 将 TE-7A 多分组按优先级去重映射回 Protocol v1 的 5 个兼容组（`timed`, `untimed`, `unfinished`, `upcoming`, `overdue`），使 `sum(brief_counts.values()) == count <= 500`、`len(items) <= 50`，并严格遵循 `brief_context_version == 1` 与 `private=True` 脱敏要求，已通过 [proactive-notifications-v1.schema.json](file:///e:/文稿/Codes/桌面月历/docs/proactive-notifications-v1.schema.json) 校验。
- **内部完整预览 (`render_preview_text` / `to_preview_dict`)**：
  - 保留原有预览字段 `at`（本地 `YYYY-MM-DDTHH:MM`）、`count`、`titles`、`progress`，同时输出结构化 `stats`、`sections`、`conflicts`、`tomorrow` 与完整分层文本 `text`。

---

## 5. 完整合成晨报与晚报示例（基于 [te7a-time-brief.json](file:///e:/文稿/Codes/桌面月历/tests/fixtures/te7a-time-brief.json)）

以下示例均来自 `2027-01-06`（`Asia/Shanghai`）合成档案实测输出（含 11 项当日事项、2 项已完成、7 个日程切片、1 处重叠、跨午夜块、工作日请假跳过、预计耗时及明日安排）：

### 5.1 晨间简报（08:00 · 完整预览）

```text
早上好，2027-01-06（周三） · 今日共 11 项 · 已安排忙碌 9 小时 20 分钟 · 今日截止 1 项

【今日截止】（1）
- 18:00 截止 · 提交实验报告 · 预计 1 小时 30 分钟

【今日日程】（6）
- 昨日 22:00–今日 02:00  连续温控实验
- 09:00–10:30  课题组周会
- 10:00–11:00  仪器校准预约
- 14:00–16:00  实验样品制备
- 16:30–17:30  提交实验报告
- 今日 22:00–明日 02:00  夜间反应监控

【时间点】（1）
- 15:00  提交报销单 · 预计 15 分钟

【全天事项】（1）
- 全天 · 学术年会

【今日待办】（1）
- 整理实验数据 · 第 3/5 工作日 · 预计 1 小时

【已逾期 DDL】（1）
- 逾期 2 天 · 补录试剂台账 · 01-04 截止

【近期 DDL】（1）
- 明日 17:00 截止 · 提交项目开题摘要 · 预计 45 分钟

【时段冲突提示】（1）
- 10:00–10:30  课题组周会 与 仪器校准预约 重叠（30 分钟）
```

### 5.2 晚间简报（18:30 · 完整预览）

```text
晚上好，2027-01-06（周三） · 今天辛苦了！
今日 11 项 · 已完成 2 项 · 尚未完成 9 项 · 完成率 18%

【今日未完成截止】（1）
- 18:00 已逾期 · 提交实验报告 · 预计 1 小时 30 分钟

【未完成定时安排】（6）
- 昨日 22:00–今日 02:00  连续温控实验
- 09:00–10:30  课题组周会
- 10:00–11:00  仪器校准预约
- 14:00–16:00  实验样品制备
- 16:30–17:30  提交实验报告
- 今日 22:00–明日 02:00  夜间反应监控

【未完成时间点】（1）
- 15:00  提交报销单 · 预计 15 分钟

【未完成全天事项】（1）
- 全天 · 学术年会

【未完成待办】（1）
- 整理实验数据 · 第 3/5 工作日 · 预计 1 小时

【已逾期 DDL】（1）
- 逾期 2 天 · 补录试剂台账 · 01-04 截止

【近期 DDL】（1）
- 明日 17:00 截止 · 提交项目开题摘要 · 预计 45 分钟

【时段冲突提示】（1）
- 10:00–10:30  课题组周会 与 仪器校准预约 重叠（30 分钟）

【明日重要安排】（3 项）
- 明日 17:00 截止 · 提交项目开题摘要
- 今日 22:00–明日 02:00  夜间反应监控
- 09:30–11:00  评审会议
```

### 5.3 Windows 短摘要与 QQ 报文文本

Windows 晨间短摘要：
```text
今日 11 项 · 忙碌 9 小时 20 分钟 · 1 处冲突
逾期 2 天 · 补录试剂台账 · 01-04 截止
18:00 截止 · 提交实验报告 · 预计 1 小时 30 分钟
昨日 22:00–今日 02:00  连续温控实验
共 11 项，打开桌面月历查看
```

QQ 晚间报文 `fallback_text`：
```text
晚上好，2027-01-06（周三） · 今天辛苦了！
今日 11 项 · 已完成 2 项 · 尚未完成 9 项 · 完成率 18%
今日未完成截止
· 18:00 已逾期 · 提交实验报告 · 预计 1 小时 30 分钟
未完成定时安排
· 昨日 22:00–今日 02:00  连续温控实验
· 09:00–10:30  课题组周会
· 10:00–11:00  仪器校准预约
· 14:00–16:00  实验样品制备
· 16:30–17:30  提交实验报告
（本组共 6 项）
未完成时间点
· 15:00  提交报销单 · 预计 15 分钟
未完成全天事项
· 全天 · 学术年会
未完成待办
· 整理实验数据 · 第 3/5 工作日 · 预计 1 小时
已逾期 DDL
· 逾期 2 天 · 补录试剂台账 · 01-04 截止
近期 DDL
· 明日 17:00 截止 · 提交项目开题摘要 · 预计 45 分钟
冲突提示
· 10:00–10:30  课题组周会 与 仪器校准预约 重叠（30 分钟）
明日重要安排
· 明日 17:00 截止 · 提交项目开题摘要
· 今日 22:00–明日 02:00  夜间反应监控
· 09:30–11:00  评审会议
共 11 项，查看完整列表
```

---

## 6. 定向验证范围与结果

使用项目内含 `tzdata 2026f` 的解释器 `build\v011-rc-env\Scripts\python.exe` 在标准沙箱中执行：

- `build\v011-rc-env\Scripts\python.exe tools\run_tests.py -p test_time_brief.py -v`：**16/16 通过**（覆盖单日/时间点、多时间块与耗时区分、全天空闲/忙碌、跨日/跨午夜半开边界、工作日跳过与 `linked_end`、`fixed`/纯日期/分钟级 DDL 与超截止警告、同事项多块去重、晚报不推定完成且只读无副作用、循环多实例与预算耗尽降级、美东春跳/秋折及跨区投影、空日程、85/505 项截断与 Schema 校验、全渠道零泄漏隐私模式、旧 `Store` 开关兼容与 `Aggregate`+`time_projection` 一致性）。
- `build\v011-rc-env\Scripts\python.exe tools\run_tests.py -p test_time_brief.py -p test_time_service.py -p test_time_contract.py -p test_reminder_delivery.py -p test_agent_reminder_runtime.py`：**88/88 通过**。
- `test_time_runtime.py` 在当前 Windows 沙箱因 `StorageLifecycle._initialize_desktop` 调用 `os.link` 触发 `WinError 5` 未在沙箱内执行通过；完整 L3、真机桌面通知、QQ 实网投递与 `StorageLifecycle` 隔离库测试均**未执行**。

---

## 7. 尚待决定的产品问题

1. **简报显示区（`zone`）来源与配置方式**：沿用运行时固定/检测到的日历显示时区，还是允许用户在设置中单独指定简报展示时区？跨区旅行时如何协调？
2. **「同事项兼有今日时间块与明日截止」的设置开关语义**：当用户关闭「近期 DDL（`upcoming`）」时，同时在今日安排了工作块的事项是否仍应在「今日日程」展示（当前设计默认是，避免丢失当日块），而仅隐藏其明日截止条目？
3. **「冲突提示」开关与阈值**：是否沿用当前默认在晨/晚报展示冲突提示，还是在设置中心增加开关（如 `brief.conflicts`）或最小重叠分钟阈值？
4. **明日安排中的普通待办筛选**：当前晚报「明日重要安排」纳入了明日截止、明日精确时段、明日时间点、明日全天事项与明日标记为 `urgent` 的待办；普通未排时段的 `general` 待办默认不列入以免信息过载，需产品确认是否满意。
5. **旧客户端设置项 `brief.timed` / `brief.untimed` 文案与细分**：未来设置页是否保持这两个既有开关，还是补充「跨午夜/时段冲突/明日预告」开关？

---

## 8. Astra 后续最小接线清单

以下接线均应在 TE-6 / 正式数据库切换或双读就绪后，由统一写入会话按顺序完成：

1. **确定显示区与带偏移时间注入**（`bridge_runtime.py` / `time_runtime.py` / `reminder_engine.py`）：
   - 统一获取经过 `_zone(zone)` 校验的 IANA 时区与带偏移 `now`（`datetime.now().astimezone()` 再映射到显示区），禁止无偏移时间进入 `time_brief`。
2. **在 `DeliveryQueue` 中接管晨晚简报生成**（`desktop_calendar/reminders/notification_dispatch.py`）：
   - 在 `tick`（第 373–393 行）与 `brief_changed`（第 481–485 行）中，保留现有 `brief_window`、`brief_policy_key`、`batches` 主键与重试状态机；
   - 内容构建改用 `brief = build_time_brief(source, when_aware, display_zone, brief_prefs, slot=slot, private=private)`；
   - Windows 文本取 `render_windows_notice(brief)`，QQ 报文取 `build_qq_payload(brief, binding, notification_id=..., triggered_at=..., expires_at=..., attempt=...)`（或将 `TimeBrief` 传入改造后的 `Notice` / `qq_reminders.notice_payload`）。
   - `record["brief_items"]` 继续仅存脱敏后非标题元信息（`eventId` / `occurrenceId` / `section` / `date`），严禁写入标题或备注。
3. **升级设置中心简报预览与试发**（`desktop_calendar/bridge_runtime.py`）：
   - `briefPreview`（第 386–428 行）调用 `build_time_brief(...)` 并返回 `to_preview_dict(brief)`；因 `to_preview_dict` 已保留 `at`、`count`、`titles`、`progress`，现有 [settings.tsx](file:///e:/文稿/Codes/桌面月历/experiments/windows-shell/calendar/settings.tsx) 可零改动或渐进增强渲染 `sections` / `conflicts` / `tomorrow`。
   - `testDelivery`（`slot != "test"`）复用 `render_windows_notice(brief, manual_test=True)` 与 `build_qq_payload(brief, binding, ..., manual_test=True)`。
4. **升级 Agent 与微信 `/brief` 查询**（`desktop_calendar/assistant/calendar_reminder_tools.py`）：
   - `query_brief`（第 207–242 行）改调 `build_time_brief(source, now_aware, zone, settings, slot=slot, scope=scope, brief_date=day, private=private)`；
   - 按 `source == "wechat"` 分别使用 `render_qq_text(brief)` 或 `render_preview_text(brief)`，同时输出兼容键 `date`、`scope`、`slot`、`private`、`agenda_count`、`text`、`items`、`completion` 与新结构化 `stats` / `sections` / `conflicts`。
5. **联调验证与回归**：
   - 将 `brief_content` 与 `time_brief` 在同批合成与隔离 Schema 2 档案下做对照回归；
   - 在非沙箱 Windows 环境补跑 `test_time_runtime.py`、`test_bridge_runtime.py`、`test_agent_reminder_runtime.py`、`test_remote_reminder_v2.py` 与 `tools/check_proactive_schema.ps1`。
