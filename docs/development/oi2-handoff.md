# Open Integration · OI-2 实施记录与 Carbon 交接

2026-12-16，基线 `main` / `5099dbf`。OI-1 GO，OI-2 离线定向验证通过。以当前工作区为准，尚未交付用户可运行的 CLI、MCP 或配对界面。接手前先核对 Git，包括未跟踪文件，保护既有开发版启动和用户修改。不得用含正式凭据的开发档案做接入测试。

## 实施与信任边界

- [业务适配](../../desktop_calendar/open_tools.py)与[本机监听](../../desktop_calendar/tools_http.py)挂在现有 [backend.py](../../experiments/windows-shell/backend.py) 的 BridgeRuntime 上。未授权时不监听。HTTP 请求和私有授权指令通过同一业务执行器排序，从校验到提交不交还队列。撤销生效后排队待办失效，已提交的事务不会回滚。审批等待不占业务线程。恢复前在队列内比较独立备忘录修订并关闭外部准入，再走原停机与档案校验。
- 日程调用现有 saveEvent、应用服务与 History，沿用增量通知和提醒失效机制。外部 Pending 单独保存在内存，不借用聊天会话或开放聊天确认。编辑及完成必须由 Electron Main 原生对话框批准。默认拒绝，单次票据有效 120 秒，绑定调用方、请求、目标与完整游标。拒绝并发弹窗，超长或含双向控制字符的预览拒绝。退出丢弃待办，不自动执行。重启后没有证明的操作返回 unknown。
- 备忘录 B 仅允许 memos.create。仅通知 Global 发生新增，订阅不携带正文，编辑中保留草稿。沿用当前会话、epoch、独立 revision 与 32 条回执。只回本人新增 ID 和 undo=false。必须提示无事项级 Undo。禁止附送正文、查询旧数据或用新 ID 重试未知操作。
- 模型开关控制桌面及聊天 HTTP 新消息和模型轮次。已有请求可能完成。外部工具完全不走聊天编排，QQ quick_query 和提醒不依赖模型开关。旧聊天 HTTP 凭据不能访问新接口。

## OI-3 接线

1. 在独立工具进程中实现一份标准库通信客户端，供 argparse 与官方 Python MCP SDK v1.x stdio 共用。禁止载入 CalendarRuntime、访问数据库、内部配置或服务端授权台账。CLI 接受授权 ID，MCP 宿主只配置可执行文件、子命令与授权 ID。限制 ID 为 32 位小写十六进制，校验凭据 kind 与入口相符。正式档案为 %APPDATA% 下 DesktopCalendar，测试只用显式合成根目录。
2. 从档案 ai-assistant 目录读取 tools-port 十进制端口和本人 tools-<授权ID>.dpapi（文件名中尖括号表示占位符）。按当前 Windows 用户 DPAPI 解密得到 version、client、kind、secret，secret 为 32 字节的 hex。禁止输出秘密。端口文件可陈旧，仅用于发现。使用直连 127.0.0.1 的 HTTPConnection，拒绝代理、重定向和非预期响应。每次 POST 带 Host（含端口）、Content-Type application/json、X-Client 授权 ID、单一 Content-Length。请求上限 32768 字节。无浏览器 Origin。
3. `/tools/v1/challenge` 提交随机 32 位 hex nonce。用解码后的 secret 验证服务端签名 HMAC-SHA256(hex 输出)，输入为 `server:<nonce>:<challenge>`。验证成功后才发送业务数据。挑战值单次使用、10 秒有效。调用 `/tools/v1/call`，X-Challenge 携挑战值，X-Signature 签名输入为 ASCII `call:<challenge>:` 拼接原始 body。响应含 result 和 signature，签名输入为 `result:<challenge>:` 拼接 Python `json.dumps(result,sort_keys=True,separators=(',',':'),allow_nan=False).encode()`。常量时间校验通过后才展示结果。示例见 [test_http](../../tests/test_open_tools.py)。
4. 请求严格包含 version=1、requestId（1–80 字符）、method、args。写入额外带 operationId（随机 32 位小写 hex），首次发送前保留。HTTP 拒绝、超时、断线或验签失败不可推断写入失败。只查询原回执，不自动重放或生成替代 ID。响应状态包括 ok、pending、committed、unchanged、cancelled、expired、unknown 和 error。仅 committed 表明有提交证明，不能据此推断当前记录仍然存在。业务错误看 error.code。MCP stdout 仅协议，CLI 支持 --json。

| method | args | 授权 |
|---|---|---|
| events_list / ddl_list | start、end 必填，最多 366 天，可传 done、limit（默认 50，上限 100）、cursor。翻页保留原参数 | events.read |
| events_get | id | events.read |
| categories_list | 可传 limit、cursor | categories.read |
| events_create | title、date 必填，可传 time、category_id、event_type。日期 YYYY-MM-DD，时间 HH:mm | events.create |
| events_update | id、expectedRevision、patch（上述创建字段的非空子集） | events.read 与 events.update |
| events_complete | id、expectedRevision | events.read 与 events.complete |
| memos_create | content，非空且最多 2000 字符 | memos.create |
| operations_get / operations_cancel | args 内传 operationId，取消仅限未执行请求 | 本授权及原权限 |

expectedRevision 使用读取结果的 revision，不透明且随日历游标变化。每授权最多 4096 次写入登记，不自动淘汰防重放记录。达到上限须先核对未决操作，再由用户轮换授权。每档案最多 16 份授权。相同调用方与操作号遇不同参数拒绝，换授权不继承旧回执。

## 桌面管理与后续验收

OI-4 只通过可信 Main 入口调用私有后端 toolsState、toolsGrant（kind 为 cli 或 mcp、label、scopes）、toolsRevoke（id）、toolsAgent（enabled）。明确展示授权、撤销与无 Undo 警示。轮换先撤销旧授权再配对。toolsDecision 仅 Main 原生对话框使用，不得向 Renderer 或工具暴露。不得把旧聊天 Token 用作工具授权。OI-3 测试可从隔离后端私有管道配对，禁止增加免鉴权测试后门。

OI-2 实测采用临时档案、替身凭据和本机回环。Python test_open_tools、test_bridge_runtime、test_quick_memos、test_bridge_chat、test_calendar_chat、test_remote_interaction、test_reminder_delivery 共 124 项去重通过。Node test-bridge-modes.js、test-bridge.js、test-product-main.js 共 26 项，memo-client.test.mjs 8 项通过。calendar 的 npm run build 通过。实机弹窗仅做替身测试。OI-5 仍须验证真实宿主、DPAPI 配对、更新与 Repair、真实窗口提醒及最终发行体积和冷启动。DPAPI 不能抵御同一 Windows 用户下能解密文件或控制桌面的恶意进程。不得宣称进程级隔离。
