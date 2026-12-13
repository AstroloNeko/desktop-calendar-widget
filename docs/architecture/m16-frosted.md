# M1.6 原生材质验证 · 2026-12-13

**CONDITIONAL GO**。253be61，Windows 11 Build 26300，Electron 45.5.0，主屏工作区 1392×810 DIP，192 DPI。两个独立无边框实验窗口均有真实背景响应。建议 v0.16.0 保持 Solid，v1.0.0 再根据实机验收决定是否提供可选 Acrylic。无须为材质阻塞 Solid。未改正式构建、默认行为或版本。

## 路线与边界

- [Electron API](https://www.electronjs.org/docs/latest/api/base-window#winsetbackgroundmaterialmaterial-windows) 与 [45.5.0 源码](https://github.com/electron/electron/blob/v45.5.0/shell/browser/native_window_views.cc#L1532-L1568) 支持 Windows 11 22H2 起的无框背景扩展。[DWM](https://learn.microsoft.com/en-us/windows/win32/api/dwmapi/ne-dwmapi-dwm_systembackdrop_type) 的 3 对应 transient Desktop Acrylic，2 对应主窗口 Mica。Mica 偏向壁纸采样，不能满足这里实时透出其他窗口的判据。[CSS backdrop-filter](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/Properties/backdrop-filter) 只处理页面合成范围，本实验未用。
- [透明窗口限制](https://www.electronjs.org/docs/latest/tutorial/custom-window-styles#limitations)及 [#49443](https://github.com/electron/electron/issues/49443)、[#47510](https://github.com/electron/electron/issues/47510) 提示透明与圆角风险，Issue 仅作线索。保留默认非 transparent 窗口，构造时指定 backgroundMaterial，Main 用 setBackgroundMaterial 切换 acrylic / none，内容背景 #00000000，HTML 透明，body 用 --bg-window 混色。Dark 仅为实验遮罩。无逐卡滤镜或常驻动画。
- 独立入口 experiments/windows-shell/frosted/run.cjs。两个窗口复用 window_probe.py、tokens.css，不加载正式 Main、React、preload、Runtime 或档案。无业务查询、配置写入和热键注册路径。观察助手只读父进程 HWND 的 DWMWA_SYSTEMBACKDROP_TYPE。非目标平台、低版本、减少透明度、高对比度、整窗 opacity 非 1、调用异常或回读不符均用不透明 Solid。恢复、重新显示和 nativeTheme 更新时重判。系统仍可自行[降低材质效果](https://learn.microsoft.com/en-us/windows/apps/design/style/acrylic)，属性回读不能单独证明最终画面。F 可主动退出材质。

## 本机证据与复验

根目录 PowerShell，使用已安装 Electron 和含 Pillow、psutil 的 python.exe。下列前三条分别独立启动，需保持实验窗口无遮挡，自动测试会短时改变焦点。Esc 退出，自动上限 90 秒，手动 180 秒，启动器另有 15 秒余量。每次生成 build/m16/run-*，不提交浏览器档案或本机产物。

```powershell
node experiments/windows-shell/frosted/run.cjs check
node experiments/windows-shell/frosted/run.cjs bench
node experiments/windows-shell/frosted/run.cjs manual
python.exe -I -B experiments/windows-shell/frosted/verify.py build/m16/run-769dme build/m16/run-8247if
node --test experiments/windows-shell/frosted/policy.test.cjs
python.exe -B -m unittest discover -s experiments/windows-shell -p test_window_probe.py
```

manual 用 F 切材质、T 主题、D 明暗、W 切窗、P 置顶、O 整窗透明度、M 最小化、H 隐藏。实验托盘可唤回或退出。回退只需退出实验，正常启动正式客户端。

run-769dme 存放 global / compact 的 -solid、-frosted、-reverse、-dark.png 和 events.jsonl。后方为另一个独立 HWND 的红蓝硬边条带。前窗保持不变，反转后窗颜色。两种窗口在客户区 y=65 DIP、x=40/110/165 DIP 的红通道均为 Solid 245/245/245、Acrylic 187/223/247、反转 247/221/187。原边界两侧有过渡，DWM 读值从 1 变为 3。截图内缩 10 物理像素，不能判断外缘。run-EB5lsG 补齐 Modern Dark、Slate Light 截图，正式复现脚本已将补测移入 check。没有把八种组合全部跑一遍。

| 项目 | Global | Compact |
|---|---|---|
| Modern Light A/B、反转 | 通过 | 通过 |
| Slate Dark 最小化恢复 | 捕获到材质 3 | 捕获到材质 3 |
| Modern Dark、Slate Light | 各有截图及读值 3 | 同左 |
| 切窗、置顶、整窗 0.8 | 隐藏切出、置顶位存在、降级 Solid | 切入、置顶位存在、降级 Solid |
| 焦点和层级 | 观察到焦点变化 | TOOLWINDOW、前移，失焦 700 ms 两次 SetWindowPos 成功，前台不变，下一 HWND 为桌面宿主 |
| 程序化移动 / 缩放 | 尺寸回到起点，材质保持 | 固定宽度，切换 696/498 请求已发出，移动高度不稳定 |

**原型原始结果（正式路径修复见下节）**。首轮 Compact 以 setBounds 移动，502→503→504 DIP。复测每组明确设为 372×498，稳定后实际 372×499。仅调用 setPosition 24 次，两组均到 372×523。两次路径均发现漂移，停止试错。正式 main.js 含 setPosition 后 resizeCompact 校正，不能据此认定正式版或鼠标拖动有同样问题。M2 前先比对原生拖动、显式目标矩形与实际客户区，避免以回读尺寸循环反馈。暂无已验证修法。

## Compact 高度漂移定向修复

基线 e767f20。Electron 45.5.0 的 [SetPosition](https://github.com/electron/electron/blob/v45.5.0/shell/browser/native_window.cc#L317-L319) 回用 GetSize，[不可缩放窗口的 SetBounds](https://github.com/electron/electron/blob/v45.5.0/shell/browser/native_window_views.cc#L837-L858) 同时重设尺寸约束。192 DPI 下裸 Solid 无框固定窗连续定位六次从 502 增至 508 DIP，客户区从 1002 增至 1014 px。可缩放、关闭 thickFrame 或原生仅移动对照均未累积。正式旧路径在恢复过程中曾短暂读到 697，已有二次校正能回到 696。未确认 Chromium 内部具体舍入点。

正式 main.js 在首次显示前校正，恢复位置时按目标坐标选屏，裁剪至工作区，临时允许缩放并一次写入固定矩形，finally 重新锁定。不改变原型基准、桌面层或置顶策略。

在 Windows 26300、200% 下，隔离窗口直接复用修改后的首次校正调用、restore 和 resizeCompact 函数及原有 compact-style 探针。两组分别从默认展开和已收起启动，隐藏时从 700/502 校正至 696/498 DIP，首次显示与恢复位置后均为 372×696 或 372×498。每组 24 次连续定位、12 次展开收起切换及右下角边界校正通过。每次有效移动只写一次矩形，未调用 setPosition，同位置和越界无效记录未写入。客户区高度分别稳定在 1391/995 物理像素，渲染视口为 696/498 DIP。原始记录在本地 build/m16/dpi/fixed.jsonl，夹具为 fixed.cjs 和 rect.py。另以模拟副屏核对负坐标、工作区高度不足、重复恢复及异常后重新锁定。未运行完整客户端、物理混合 DPI 跨屏或人工拖动。原型裸 API 漂移仍可复现，材质结论保持 CONDITIONAL GO。

## 限时 A/B

采用 run-8247if。首轮 run-EB5lsG 受 Global 失焦和 Compact 几何差异影响，未合并。一次复测脚本启动语法错误，已清理该实例并增加启动前检查。Modern Light、相同三条合成日程、同一进程依次 Solid 和 Frosted。每组稳定 2 秒，约 12 秒 13 点。7 个 Electron 树进程含背景窗、隐藏窗，不含外部启动器和采样助手。CPU 为累计时间差占单核百分比。Private 和 Working Set 为合计中位 MiB，后者重复统计共享页。每组随后 24 次调用，间隔约 32 ms，Global 同时改变宽度。计时至 Main API 返回，不代表帧时间。

| 窗口及材质 | CPU % | GPU 进程 CPU % | Private | WS | 调用 P50 / P95 ms |
|---|---:|---:|---:|---:|---:|
| Global 800×560 Solid | 0.258 | 0 | 244.20 | 481.59 | 2.18 / 2.98 |
| Global Frosted | 0.258 | 0.258 | 289.85 | 482.61 | 2.18 / 2.69 |
| Compact Solid | 0.258 | 0.129 | 304.20 | 484.14 | 2.19 / 2.40 |
| Compact Frosted | 0.129 | 0.129 | 267.92 | 485.73 | 2.17 / 2.74 |

短时未见持续高 CPU，各段 Private 末值低于初值。顺序、缓存和回收会影响结果，不能归因固定内存增量。GPU 进程 CPU 不代表 GPU 利用率或 DWM 成本。未测显存、长期泄漏、实际呈现帧、真实 React 重绘或业务并发。离线策略 2 项、探针 7 项、两组历史产物校验及 Node 语法通过。最后提取策略函数、调整补测顺序和启动检查后只做离线核验。未跑 L3。

## 下一决策点

低成本可复用 policy.cjs 判定、三轴属性和独立验真方法。正式接入成本中等，需统一 Main 生命周期、处理快速切窗和非激活桌面材质、实测客户区、检查正式页面遮罩与透明度偏好。不得把实验 Python 采样进程变成正式轮询。手工待测实际拖动与命中、圆角阴影、闪烁黑框、展开裁剪、反复切窗、托盘隐藏唤回、系统关透明及低版本。Explorer 重启、休眠、物理混合 DPI、真实登录自启均未执行。三项既有人工待办保留。暂停于 M1.6。
