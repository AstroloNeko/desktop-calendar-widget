# M3.3-C · 正式客户端 Acrylic 复验

## 生效决策 · 2026-12-15 · CONDITIONAL GO

用户接受 Windows 原生 Acrylic 在失焦时呈现纯色。v0.16.0 Experience Revolution 采用 Electron 官方 `setBackgroundMaterial('acrylic')`，Solid 默认、Frosted 可选。取消失焦持续实时模糊门禁。以下原始 NO-GO 仅针对常驻实时模糊要求，保留原实验记录和失败样本。产品要求改变，实测结果未改变。

失焦期间保留 Frosted 选择和 100% 整窗不透明度，交给系统自然退化，不靠抢焦或置顶保持效果。重新聚焦须验证画面恢复，不能只读 DWM 属性。用户切回 Solid 或系统确实不支持材质时，恢复原透明度及控件。正式交付仍须通过[联合验收](../development/v0.16.0-plan.md)。

本版不引入 Windows App SDK Runtime、新 C++ 材质模块或自定义桌面采集渲染器。DesktopAcrylicController + IsInputActive 作为未来 Enhanced Frosted 独立预研候选，真正的 Liquid Glass 另列远期研究。未承诺两者可行性。

## 正式工程接入 · 2026-12-15

- 规划基线 1d139d5。通过 appearanceState / saveAppearance 保存 material，缺失或异常读为 solid，非法写入拒绝。沿用 SQLite 偏好事务，未改 Schema。设置与聊天独立窗保持 Solid。设置页展示主窗口实际材质状态。
- Main 的 window-material.js 统一处理两窗，Windows build 22621 起尝试 Acrylic。受限平台、高对比度、减少透明效果、API 缺失或异常、WindowProbe 读取 DWMWA_SYSTEMBACKDROP_TYPE 失败或非 3 均回退。回退保留请求值并恢复 Solid 透明度。切换后异步探针受代次保护，失焦不写偏好。DWM 标识只证明已配置，系统仍可自行显示纯色。
- 3 项 Python 偏好及投影、1 项构建入口、24 项 Electron Bridge / Main / 设置及 3 项材质控制测试通过。覆盖重开档案、无新增月投影及扫描、双窗回退、过期结果、可访问性变化。沙箱禁止 SQLite 临时硬链接，相关测试在宿主隔离目录重验。TypeScript、Vite 开发及 product 构建通过。未重打发行包。
- 复验入口在 experiments/windows-shell，先构建 calendar 的 product 模式，再运行 `node_modules/.bin/electron.cmd . --compact --m33c --formal-material`。仅专项授权后运行。新建独立临时档案，禁用真实快捷键，65 秒看门狗。使用设置 DOM 事件和主进程窗口操作，无实验 CSS 注入。前两次因隐藏窗口已卸载和 Chromium 颜色表达式假设而中断，改为验证隐藏卸载与可见表面实际 alpha。
- 最终证据 build/m33c/run-4nrk2V/{formal,shell}.jsonl（本地）。192 DPI、Modern 浅色，Compact / Global 均 hr=0、backdrop=3。主表面 CSS 色 alpha 255→217→255，实际整窗 92%→100%→92%。启用、整表保存、直接写入拒绝、切窗、托盘双击事件唤回、切回及退出通过。日志中的透明度写入拒绝是预期的负例。未验证物理托盘点击、四套视觉、实际像素模糊恢复、真机系统限制切换、完整冷启动与 GPU/DWM 成本。保持 CONDITIONAL GO。

## 首轮原始验收结论（历史）

2026-12-15，源码基线 b42f66a。**聚焦窗口有条件可行，常驻桌面 Frosted 交付 NO-GO**。建议不跳过 v0.16.0，继续以 Solid 为默认和发布基线。若产品接受“聚焦时 Acrylic、失焦时纯色”，可单独评审此降级语义，再安排 Neon 适配。未决定正式版本。

## 决策依据

沿用 [M1.6](m16-frosted.md) 的 DWM 检查及合成背景方法。Electron 45.5.0，192 DPI，主工作区 1392×810 DIP。使用现有 main.js 与真实 Compact、Global、设置页、Bridge、Python Runtime、独立空档案。Production 构建 53 模块，10 个产物 SHA-256 与实测 dist 一致。使用源码启动，未验证安装包。无真实服务、热键注册、模拟键鼠或系统设置修改。

1. 首轮仅让 html、body、root 透明并将主表面调至 42%。红蓝背景对照中，Solid 两窗逐像素差均为零。Acrylic 下 Compact 每通道平均绝对差为 6.29 / 0.48 / 6.69，Global 仍为零。Global 内层背景遮住了材质。仅对实验窗口改用透明顶栏、画布和侧栏后，Global 为 56.02 / 4.37 / 59.51。未做最终视觉设计。
2. 为控制背景，将窗口置顶后切换至同进程测试背景窗获得焦点，分别测量红色与蓝色背景下客户区的平均红通道减平均蓝通道（8 位色阶）。全部下列样本的实际不透明度为 1，DWM backdrop 均为 3。失焦后两个背景对应的三通道均值完全相同。单凭属性无法判断画面。

| 窗口及原 Solid 偏好 | 聚焦红 / 蓝 | 失焦红 / 蓝 |
| --- | --- | --- |
| Compact 100% | 6.826 / −6.430 | 0.353 / 0.353 |
| Compact 92% | 6.826 / −6.430 | 0.353 / 0.353 |
| Global 100% | 60.132 / −57.888 | 2.436 / 2.436 |

3. 真实桌面归位与上述光学对照分开执行。未置顶 Compact 失焦 700 ms 后两次 SetWindowPos 成功，前台 HWND 不变，保留 TOOLWINDOW。约 119 秒内 7 次采样均失焦、可见标志为真、下一 HWND 为桌面宿主、DWM 返回 3。其他窗口遮挡导致可采点为零，不能证明桌面层持续显示效果。另一次置顶失焦测得 364 个点的红蓝差均值在两种背景下均为 1.04。结论只适用于实测组合，未证明所有 Windows 或所有非激活窗口均有此限制。

## 行为与边界

| 项目 | 结果 |
| --- | --- |
| Compact 三档 | 372 / 420 / 460 DIP 分别展开 756、收起 560 DIP，调用真实日程按钮，aria-expanded 与状态一致。DOM 宽度 371 / 419 / 459，根节点水平溢出 0。 |
| Global | 1080×720 DIP，三轮切入、最小化恢复及托盘双击回调均可见、聚焦、DWM 3。 |
| Compact 置顶 | 置顶、隐藏、托盘双击回调唤回及解除置顶有效。未物理点按托盘。 |
| 透明度 | 实际设置控件为下拉框。实验锁定后控件禁用，偏好 0.92，双窗 1；Solid 恢复后控件启用，偏好及双窗均为 0.92。仅测试运行期切换。 |
| 外观 | 覆盖 Modern Light、Slate Dark、Modern Dark、Slate Light 的部分窗口状态。未逐一验收全部配色与材质组合。 |
| 未验 | 物理拖动、命中及边缘裁剪、瞬时黑框或白闪、混合 DPI、长期资源增长、Explorer 重启与唤醒。 |

## 性能与限制

设计为同一空档案、Modern Light、相同起始尺寸，Compact 移动，Global 移动及缩放。每段采集 16 次 1 秒 Windows GPU Engine 计数器、会话 DWM 与固定进程组 CPU、Private Bytes。取各组有效 3D 引擎最大值的时间中位数，不能当作总 GPU 占用或实际帧时间。DWM 包含其他应用。锁定或失焦组不得用于比较。

本机可读取 GPU Engine 和会话 DWM 计数器。首次性能组在 Compact Solid 阶段失焦并检测到会话锁定，作废。光学测试 Global 92% 组也在抓屏时中断。无有效性能对照时不能推断性能通过。

## 复验与交接

仅限用户授权的可见 Windows 桌面。预先准备普通 Production dist、Electron、Python、Pillow 和 psutil。在 experiments/windows-shell 下运行以下命令，每条独立启动并自动退出。勿在开发版同时运行时使用。测试短时切换焦点，独立目录位于 build/m33c/run-*。普通发行入口与默认开发入口不开启实验。

```powershell
node_modules/.bin/electron.cmd . --compact --m33c
node_modules/.bin/electron.cmd . --compact --m33c --extended
node_modules/.bin/electron.cmd . --compact --m33c --optics
node_modules/.bin/electron.cmd . --compact --m33c --gpu-test
```

光学复验加 --global-only 仅补 Global 92%。默认和光学上限 65 秒，长驻组 240 秒，性能组 160 秒。以 client.jsonl 的 complete / failure / timeout 和 shell.jsonl 的 quit 为准。使用 `python -I -B frosted/check-client.py <运行目录> ...` 核对。保留本机原始证据，run-Y4E2FB 为初测、run-Df33hF 为 Global 表面修正、run-hogorr 为生命周期、run-U3Knfb 为光学对照、run-oPtxQy 为无效性能组。

实验用注入 CSS 和设置页 DOM 锁验证最小接口，正式适配应改用 React 状态与材质 Token、统一处理系统变化和窗口重建。调整遮罩成本可控，但遮罩无法解决失焦后原生背景停止响应。禁止通过强抢焦点、永久置顶或桌面截图模拟材质。正式启用前须另行决策与验证。
