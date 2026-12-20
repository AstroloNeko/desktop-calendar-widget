# TE-1B · 时间与外部日历兼容边界

承接 [TE-1](te1-time-contract.md)（927032d）。本文优先于旧草案中的冲突二次确认、双平台同时首发及固定视图入口。范围为[纯时间契约](../../desktop_calendar/time_contract.py)和[离线示例](../../tests/test_time_interop.py)，不注册命令、联网、建表或迁移。保留十二条安全不变量。

## 1 · 截止

| deadline_mode | v2 deadline 输入 | 计算与移动 |
|---|---|---|
| none | null 或 `{"mode":"none"}` | 无日期、时钟或时区 |
| fixed | `{"mode":"fixed","date":"2028-02-29","time":"18:00","zone":"Asia/Shanghai"}` | 只有该模式由用户直接维护截止日，平移工作周期或块均不改变 |
| linked_end | `{"mode":"linked_end","time":"18:00","zone":"Asia/Shanghai"}` | 必须有日期范围。deadline_date 是 Python 只读派生值，不接受 UI、Provider 或工具指定日期，即便值相同也拒绝 |

后两种都可省略 time 和 zone 表示纯日期。deadline_time 为 HH:mm，含 00:00 与 23:59，有时刻必须带 IANA 区域。沿用 TE-1 的 date / local 简写表示 fixed。只在解析得到的日期上解析时钟，DST 空洞拒绝，折返需明确 fold，跨日期重算不能套用失效的 fold。没有时刻不补 23:59。

linked_end 取最后有效日，独立工作块不参与计算。连续跨度取包含末日。工作日输入 startDate + workdayCount（1–365），由后端注入 Store.is_workday，保留原始起点和计数，按调休、节假日及请假重算，不能从范围包络猜测有效日。日期政策变化后须按新修订重新解析、失效预览并复核提醒。未提供判断规则拒绝。解析对象是快照，不能代替原始规则。

历史 end_as_ddl=true 表示普通或紧急多日事项的最后有效日截止。旧 event_type=ddl 即使该旗标为假也有截止，单日通常 fixed，多日或跳过非工作日需保留原末日计算。无截止的普通事项不自动转 DDL。has_time=false 的占位时间不是真实分钟。旧时区缺证据不可猜测。TE-2 转换前逐条核对旧有效日、提醒键、时刻及完成状态，不从类型直接批量改写。

## 2 · 日期与时段

本地日期输入 [startDate,endDate] 两端含，普通 date 与 allDay 共用，单日 date 简写仍有效。TE-1 endDateExclusive 也可输入，两种末日字段互斥。内部和云端边界为 [start,end+1 个自然日)，回读减一自然日。例 2 月 28–29 日导出至 3 月 1 日零点，不加固定 24 小时。2201-01-01 仅可作排他边界。Google 全天用 date，精确用 dateTime，不混填。Outlook 全天 isAllDay=true，两端同区午夜。精确时段按真实瞬间半开，不做加一天。单点无默认时长。

双向转换保留同一账号、日历、eventId，成对替换起止字段并清除旧形态，不能改 Google eventType 来模拟。合成示例是转换后的资源快照，非直接可提交的 PATCH。真实 API 的清除方式、条件写入和回读留待接入测试。非连续工作日不导出为整段忙碌。

## 3 · 忙闲

普通日期和单点 free，全天默认 free，块默认 busy。兼容旧 busy 布尔，禁止与 availability 并写。free / busy / tentative / out_of_office / working_elsewhere / unknown 对应 Graph free / busy / tentative / oof / workingElsewhere / unknown。仅 free 可按确定空闲处理，旧 busy 读值对其他状态保守返回真，不代表原始状态均为 busy。Google 仅投影 transparent / opaque，保留原值及基线，丢失时复核。v0.18 UI 不铺开多态选项。

## 4 · 冲突

完整合法的普通重叠只做行内提示，可直接保存，不为重叠单独弹窗。半开相邻无冲突，重叠布局独立于忙闲。超截止、范围不全、授权、版本、幂等、外部独立人工审批与系列例外仍按 TE-1，禁止借此绕过。自动排期不得将未知当空闲。未接写入服务。

## 5 · 身份与抑制

逻辑 1:N，按档案、提供商、账号、日历隔离。稳定本地主 ID + 原始实例 ID + 角色 + 块或片段 ID 对应外部 ID、版本、上次共同基线和抑制状态。角色有 primary、deadline、工作块、分段及远期 task。分段没有独立业务写权。无物理表。

远端确认删除派生节点只记对应角色墓碑，主事项、其他节点及完成状态不变。仅本地用户显式关闭后重新开启该节点展示，或显式重建并核验成功，才解除抑制。普通改名、改期、补删时刻、重连、失败重试均不能解除。主事件删除或权限不明需核对，不级联删本地。部分成功按已有绑定续办，结果未知先回查，禁止盲目重建。

## 6 · 投影规则

默认 A，单主事件。标题最多极简前缀，绝不拼动态日期。截止说明放 description 和 Google extendedProperties.private，结合版本及共同基线核对，禁止解析标题决定业务状态。改名、删除标记不影响 DDL 或完成，元数据丢失或两端矛盾须复核。Outlook 独立等价适配。

B 仅限跨日或安排与截止分离，且有分钟级截止、用户开启并未抑制。附属短事件空闲、静默，示例取截止前 5 分钟，非本地耗时或已定规格。Google 关闭默认提醒并清空覆盖，Outlook 关闭 isReminderOn。独立精确 DDL 用主事件本身。多块、间断工作日需明确投影，无法无损表达先拒绝，不能只取第一块。改字段不替换主资源类型或身份。

## 7 · 离线证据

测试覆盖日期互转、同 ID 正反转换及拒绝混填、工作日变化、固定和联动、DST、忙闲、重叠、补删分钟、抑制和重建、标题与元数据丢失。合成映射只验证约定和反例，不证明真实服务接受、持久化抑制或跨设备一致性。参考 [Google Events](https://developers.google.com/workspace/calendar/api/v3/reference/events) 和 [Graph event](https://learn.microsoft.com/en-us/graph/api/resources/event?view=graph-rest-1.0)。

## 8 · 交付边界

v0.19.0 先 Google 专属日历双向闭环，真实排期观察数周后评估 Outlook。Tasks / To Do 另行评估，须先验证客户端时分往返、同日三重展示和单一提醒来源。默认不创建任务副本。详见[路线图](../../ROADMAP.md)。

TE-2 最小首步建议只做旧金样 → 新值 → 旧语义对照与升级拒绝矩阵，先证明可无损表达或可明确拒绝，再评审 Schema、转换与恢复。未开始。

### 2026-12-20 离线记录

首轮 19 项中 18 通过，1 项合成 Store 清理误用 close。改用内存日期策略，复用 Store.is_workday、event_dates、event_end_date，不实例化 Store。最终运行 test_time_interop.py 10 项和 test_time_contract.py 10 项，20/20 通过，进程审计钩子禁止 SQLite 连接。后者的 test_reviewed_v017_contract 依赖临时库，首轮已通过，最终无库轮未重跑。未执行 L3、真实云端或升级演练。

[独立预备材料](../../experiments/te-prep/README.md)仅供后续评审。
