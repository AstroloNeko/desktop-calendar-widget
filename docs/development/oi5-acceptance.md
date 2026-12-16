# OI-5 联合验收 · 2026-12-16

基线 d0d1232，产品冻结 434a5cba0f617924f2cdbca7e9172b3a1f3a8eae。仅独立设置主帧可管理工具，原生决定留在 Main。开发版启动器与本机 main.js 的既有修改须保留，开发工具位于 build/oi5/dist/dcal/dcal.exe。开发配置须带 --dev-profile，正式配置无此参数。无关实验根目录拒绝配对。

## 已验证

- TS 与 Vite、Production renderer 通过。前端 44 项通过（并行 Vite 报 24678 占用），Shell 26 项通过。
- tools/check_dcal.py build/oi5/dist/dcal/dcal.exe --dev-profile 通过。隔离 DPAPI、合成档案、关闭推理，CLI 重复创建仅一次写入，MCP 读取、取消待审批、隔离回执及撤销通过。协议驱动不代替真实宿主。
- 完整 L3 首跑 1297 项，1 跳过。test_cli 六个子例仍按旧四参断言，补断言正式默认 False 与开发显式 True。两个历史测试 git archive 环境缺 GIT_CONFIG_VALUE_0。仅复验进程设 GIT_CONFIG_COUNT=0，四项通过。冻结后仍须完整复跑。

## 两项阻断的原始证据（已修复）

1. 正式 v0.16.0 ZIP SHA-256 86210939d1b6058a42ee562199b1fa9dbc638f2886a6f7e3420fb260bbffa215。提取 9 个 Vite 资源与本轮 Production 对比，6 个旧文件不在 updater.py 已知清单，obsolete_assets 首拒 chat-Dxabe6dv.js。旧客户端会提取目标包更新器。建议补齐核验过的历史文件摘要，保留未知及篡改拒绝。
2. 合成安装目录使用真实 dcal MCP 子进程占用同名目标，copy_payload 已将主程序哨兵从 old 改为 new 后报 WinError 32，关闭子进程后成功。涉及已有 dcal 的同版修复和后续升级。建议覆盖前拦截在用工具并协调启动互斥，提示关闭宿主，不强杀。复现与日志在本机 build/oi5/check_upgrade.py、blockers.log。

## 修复与复验

- 只追加独立核对的正式 v0.16.0 资源名与 SHA-256。未知、篡改、链接仍拒绝。复制前打开现有工具可执行文件的写句柄，预检其余待覆盖工具文件，保持句柄至复制完成。首次安装最后写工具入口。dcal 启动检查安装互斥，MCP 遇更新不写 stdout。独立 Repair 复用目标更新器。
- 11 项定向测试通过。build/oi5/final-lock.log 记录真实候选 dcal 运行时主程序哨兵仍是 old，测试宿主未被终止，持写句柄时拉起失败 WinError 32，退出后复制成功。未承诺所有目录异常原子回滚。
- 最终 L3 使用进程级 GIT_CONFIG_COUNT=0 和 py -3 tools/run_tests.py --all，1301 项通过，166.785 秒。日志 build/oi5/l3-final.log。使用冻结提交的 git archive 独立构建，复用本地依赖。未打包本机未提交启动器改动。
- Windows 隔离设置窗真实 Main / Preload 调用。首次轮询超时仍 pending。第二轮用户选择允许，回执 committed，与脚本预期首次拒绝不符，未执行后续断言。另一次独立拒绝回执 cancelled，事项未完成，GUI 仅收到一次创建通知，撤销后读取被拒。见 live.log。未将第二轮未完成的状态断言算作通过。
- build/oi5/upgrade.log 使用真实 v0.16.0 包内更新模块、离线下载替身及目标 Updater。SQLite 档案、备份、快照来源组件、epoch 和数据重读通过。Repair 包内模块演练主程序损坏及同版重装。三棵安装树与候选一致。未测真实下载、桌面自动重启及 Repair 图形界面。
- 升级后的真实 CalendarRuntime --desktop-stdio 与 dcal，禁用推理、授权、读取合成事项、重启保持、撤销拒绝通过。独立候选 dcal 配隔离 Runtime 通过 CLI / MCP 协议联测，三次 CLI 分类查询 745/377/358 ms，MCP 工具就绪 816/711/760 ms，未清文件缓存。见 rc-dcal.log。
- 独立隔离 DSH_HOME 核查 DeepSeek Harness headless 帮助和配置 Schema，无法确认将重试与工具后续轮次的模型请求合计硬限为三次，按授权边界转人工。未调用真实模型，未修改宿主日常配置。

## 候选与人工门禁

本机目录 build/oi5/434a5cb/build/phase5/rc-352e0e71936e45d185be53ba383351cd/release。ZIP 内 423 文件逐一核对构建目录，Repair 与独立文件相同。含 30 个 SDK 及依赖包的许可资料。包内设置有 calendarTools，无 Renderer 审批决定入口。以下文件均未发布。

|文件|字节|SHA-256|
|---|---:|---|
|DesktopCalendar-win64.zip|248800277|25089ec9319cd76826f94ac5270937459c0f56ded870580f784652a87a65a0fd|
|DesktopCalendarRepair.exe|18257411|f4cbfcc3ac445ae9a8c33ac64b49023d65dd6f564d0082ce1f6980b136e19761|

人工使用隔离合成档案，在设置中心“集成”新建仅日程读取的 MCP 授权，复制配置到临时宿主，关闭内置推理。验证真实宿主能通过 events_list 找到已知合成事项，撤销后查询失败，移除临时配置。禁止上传真实日历。另复核授权后原生允许完成的勾选、增量更新与 Undo。OI-6 需产品负责人单独批准。

## OI-6 · 2026-12-16 · GO

- 产品负责人在 DeepSeek Harness 实机验证 MCP 接入、日程新增、修改、本人审批和回读，确认体验正常。未把该会话称为对最终附件的逐字节验证。
- 通用 ZIP 单独解压，安装到隔离 headless profile 的本地 node_modules 并注册 bundle。Harness 0.2.2-rc.5 加载配置，使用随附 Cordis 表达式解析器、dsh-mcp-client probeServer 及宿主所带 MCP 客户端连接已升级的正式 RC。独立合成档案、禁用内置推理、无内置密钥，发现 10 个工具，读回已知合成标题，只读新增被拒，撤销后重连查询被拒。临时授权已清理。未调用外部模型或操作日常宿主，未重复点击图形安装向导。见本机 build/oi6/proof.log。
- 审核 12 个文件。核对本机 preset 和 MCP 客户端的 MIT 声明，保留版权。两个 !!js 表达式只取路径和授权 ID，拒绝相对路径、网络路径、非 dcal.exe 文件和非法 ID。路径检查不证明程序来源，用户须指定可信安装。无个人路径、开发参数、真实授权 ID、凭据或模型配置。插件不增加主程序依赖。
- 沿用 434a5cb 产品冻结资产，后续仅插件、文档和发布元数据。完整哈希见[发布说明](../releases/v0.16.1.md)。历史阶段尚待第三方验收的结论由本节更新。
