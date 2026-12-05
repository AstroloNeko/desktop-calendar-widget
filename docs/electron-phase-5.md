# Phase 5 · Windows 产品集成

PERF-002 已验收，性能验证基线为 `eab2d02`。沿用既定顺序，先用合成档案演练包内组件、启动和退出，再验证正式档案接管、Windows 原生通知和自启、更新与 Repair、升级中断恢复。候选包和发行包分别验收。

## 隔离候选包

使用仓库当前已有 Electron、npm 依赖及 Python 打包环境。从仓库根目录执行。

```powershell
./tools/build_electron_phase5_qa.ps1 -Python build/v011-rc-env/Scripts/python.exe -Run package-qa-02
```

输出位于 `build/phase5/package-qa-02/DesktopCalendarPhase5QA/`。普通 Vite 构建使用标准 React Production 入口，性能采样可以显式传入 Vite `--mode profiling`。候选包的后端与窗口探针均从该包 `resources/helpers` 启动，分别使用同目录 PyInstaller runtime。Renderer 继续使用包内文件和现有 IPC。

包内入口使用独立 QA 应用名及临时档案 `DesktopCalendarPhase5QA-Agent`。默认启用替身 Agent、远程传输和通知后端。原生冒烟需另行授权。从隔离 PowerShell 会话设置独立 `TEMP` 和 `TMP` 后执行 `DesktopCalendarPhase5QA.exe`，以同样环境运行 `DesktopCalendarPhase5QA.exe --lab-quit` 退出。

### 已验证

- `package-qa-01` 已离线构建。普通 Vite 产物、Electron 可执行文件与两个 Python helper 同包。TypeScript 和 Node 语法检查通过。
- 对包内后端复用了独占租约、并发请求、CRUD、写回执、退出与重连测试。使用 `CALENDAR_QA_BACKEND` 指向包内 `CalendarBackend.exe` 后执行 `node --test --test-name-pattern='one lease' experiments/windows-shell/test-bridge.js`。包内后端另通过 SQLite 启动和一次脚本 Agent 查询。
- 包内窗口探针能启动并拒绝无效 HWND。真实窗口和托盘尚待实机冒烟。

### 后续门槛

- 确立正式档案入口与 Tkinter 互斥，验证迁移同意、备份、旧 JSON / SQLite、DPAPI 凭据、聊天和远程绑定。先用副本测试。
- 在隔离安装中复核原生通知注册、点击与冷暖启动，以及旧开机启动入口的交接。
- 复用现有更新和 Repair 路径，验证包内后端与 DLL 配对、升级中断、恢复及回退。
- 冻结发行包后测量正式安装体积和冷启动。功能性阻断须附复现条件、证据及影响范围。
