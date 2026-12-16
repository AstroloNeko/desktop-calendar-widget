# Neon · OI-4 前端交接

只负责 v0.16.1 设置中心、授权管理、配对流程和审批展示。开工前确认写入权，读取 AGENTS、PROJECT_STATE、[工具说明](oi3-dcal.md)及[契约](oi2-handoff.md)，核对 main、HEAD 与未提交修改。保留 .gitignore、开发版 main.js 和启动脚本。仅用一次性合成档案与模拟数据，日常开发版已有真实配置。

## 文件与接口

- 可改 experiments/windows-shell/calendar 下设置视图、对应具名 client、类型、局部 CSS 与定向前端测试。复用现有共享控件、语义 Token、Modern / Slate、浅深色与 Solid / Frosted。支持键盘、焦点恢复和长文本，保留拖动区及 no-drag，禁止轮询及引发月历重算。
- **后端已有私有管道，Renderer 尚无授权 API**。先按以下形状做 mock 和独立展示。需要实际接线时由 Astra 提供仅设置窗主帧使用的受控 Main / preload 适配。不得自行开放通用 IPC、直接访问回环 HTTP、读取文件或修改认证、Runtime、Repository 和审批机制。
- `toolsState({}) → {agent,listening,grants:[{id,kind,label,scopes}]}`。agent 为内置推理开关。listening 表示共享监听状态，不能用来判断 MCP 是否已连接。按 cli / mcp 分组展示授权，授权存在也不代表宿主在线。无授权默认关闭，无独立 MCP 总开关 API。如需总开关交回 Astra。
- `toolsAgent({enabled}) → {ok}`。关闭保留 QQ 确定性查询与提醒。申请授权 `toolsGrant({kind,label,scopes}) → {id}`。名称限 1–48 个字母数字、下划线、空格、点或连字符。最多 16 份授权。仅显示授权 ID、启动说明与命令示例，不展示密钥。可执行文件绝对路径由 Main 提供，禁止猜测安装目录。
- `toolsRevoke({id}) → {ok}` 或 `{id,revoked:true,cleanupRequired:true}`。撤销前说明在途及回执影响，区分权限失效与文件清理失败。提交后重读状态，失败或超时不自动重试。区分未授权、加载中、离线、监听异常、已授权及结果未知。

## 交互与验收

1. 权限默认不勾选。events.read、categories.read、events.create、events.update、events.complete、memos.create。修改与完成须同时有日程读取。备忘录单独提醒仅能新增、不能读取或撤销。
2. 区分 CLI 与 MCP 授权，分别给配置示例。容量上限每授权 4096 个写入登记，轮换前核对未决操作。禁止复制内部 Token。
3. 高风险最终审批由 Electron Main 原生框负责，默认拒绝，120 秒有效。可设计来源、目标、差异、过期、拒绝、取消、已核验或未知的展示稿。**不得把 toolsDecision、票据或最终批准按钮交给普通 Renderer**。需改变可信交互时提交 Astra 审核。
4. 用 mock 验证独立开关、权限依赖、拒绝、断线、撤销和无障碍。完成类型检查、定向测试和前端构建，报告未接通项。真实第三方宿主及 RC 归 Astra 的 OI-5，最终人工验收及发布归产品负责人。
