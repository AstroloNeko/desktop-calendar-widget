# IR-1 · QQ 只读查询交接

2026-12-28 · [IR-0](../architecture/ir0-interaction-restoration.md) 本地检查点 `3387e90`。IR-1 已完成隔离实现和定向验证，等待验收。正式入口仍采用 v0.18.0 行为。

- 仅在合成档案中构造 `RemoteWorker(..., time_queries=True)`。QQ 任务需通过现有账号、路由、v2 协议和命令能力校验。会话与领取任务仍声明原四项只读能力。不得依据这四项能力直接打开新版菜单。
- `remote_time_queries.py` 从同一 TimeRuntime 读取。按发送时刻和档案时区解释相对命令，显式日期不移动。IR-4 通过原有 `text` 传递规范化命令，必须与结构化参数相符。旧端已改写的简报或提醒日期如有跨时区歧义，提示核对。
- `reminders/time_query.py` 只读当前计划及能确定成员、计划时间和相应通道的投递证据。旧记录缺证时提示覆盖有限。下一次提醒只包括仍可投递的未来计划或明确可重试的失败。禁止因查询推进队列。
- 回复使用 `message` 和完整 `reply_text`。列表在完整行之间截断，编号仅供阅读，无动作和可引用目标。隐私模式不返回标题、日期与时间。重传前复核档案世代、隐私设置修订和能力。
- IR-2 再设计可写引用与确认。IR-4 仍需验证实际会话、领取及菜单协商。正式启用留至端云对齐，不能据下列结果推定已经上线。

## 离线证据

项目解释器运行 `tools/run_tests.py`，用 `-p` 分别指定 `test_ir1_time_queries.py`、`test_ir1_reminder_queries.py`、`test_remote_service.py`、`test_remote_interaction.py`、`test_remote_notifications.py`、`test_remote_reminder_v2.py`、`test_time_chat.py`、`test_time_delivery.py`、`test_time_brief.py`。168 项通过，含新增 26 项，失败和跳过均为 0。最初 12 项因临时档案硬链接权限受阻，原断言在普通用户权限下重跑通过。

另对照云端 `5613a06` 与 IR-4 工作区 `qq_render.py` 快照（SHA-256 前缀 `8c6b76beaf09`），32 组合成报文通过解析、回执校验和 Markdown 渲染对照。未运行云端服务。上海时区 12 月 28 日的今天、明天和本周分别与桌面一致为 4、2、5 项。跨午夜值班在今天第 4 项、明天第 2 项、本周第 4 项，均显示 22:00、次日 06:00 和 17:45 截止。恰好零点结束的另一项不计入次日。Windows 已提交、QQ 明确失败的同一提醒，只在 QQ 失败筛选中出现。

本机 `build/ir1-6d92f40/` 留存 `ir1-targeted.log`、`ir1-cards-final.json`、初次失败记录及两份 AGY 交接提示。未运行 L3、真实 QQ、外部模型、桌面或发布验收。
