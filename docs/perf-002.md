# PERF-002 · Tkinter / Electron 性能对照

用户已验收通过，性能检查点为 `eab2d02`。后续性能债务已登记至[路线图](../ROADMAP.md#electron-phase-5-后续性能债务)。

## 基线与状态

本轮保留实机资源初测与无窗口扩展性基线，并补齐 300 项 Slate 同尺寸原生对照、窗口显示与隐藏循环及后台驻留采样。

- Tkinter 为本机安装的 v0.14.0，版本文件已核对。标签指向 `2e748831eb882edbad48e230502d5718ee6d6512`，本机 EXE SHA-256 为 `70f158bf55f8ee96febcf49c1abbe46cb5ab3a904ca9ffc479e831662d5addb8`。
- Electron 为 `ec04601ed747285a6b3598c35fc56610e1b767f3` 源码归档，使用项目已有 Electron 二进制和普通 Production renderer。文档交接基线为 `cd85223`。
- 主机为 AMD Ryzen 7 6800H，实机窗口报告 192 DPI。配对档案来自同一份 Slate SQLite 种子，300 个事项、一个习惯，集中月份为 2026 年 8 月。档案互相独立，关闭真实通知及远程凭据。Electron 使用脚本 Agent。

## 300 项 Windows 实机资源

按 Tkinter、Electron 顺序各启动一次独立实例。首个可见且大小超过阈值的窗口由 Win32 枚举，轮询间隔约 20 ms。之后等待 2 秒，可见和隐藏各采样 6 次，间隔约 1 秒。隐藏和恢复直接调用 Win32，只测窗口可见性。两端的 Compact 外框大小存在差异，Windows 坐标也可能受采样进程 DPI 虚拟化影响。

| 指标 | v0.14.0 Tkinter | ec04601 Electron |
| --- | ---: | ---: |
| 首个可见 HWND，单次进程启动 | 2,536 ms | 942 ms |
| 可见空闲 Private Bytes 中位数 | 44.7 MiB | 265.8 MiB |
| 可见空闲 Working Set 合计中位数 | 71.5 MiB | 466.2 MiB |
| 隐藏 Private Bytes 中位数 | 44.7 MiB | 260.7 MiB |
| 隐藏 Working Set 合计中位数 | 71.6 MiB | 461.8 MiB |
| 可见空闲 CPU，约占一个逻辑核 | 0.0% | 1.8% |
| 隐藏 CPU，约占一个逻辑核 | 0.0% | 0.0% |

Electron 可见空闲 Private Bytes 比该轮 Tkinter 多约 221 MiB。Working Set 逐进程相加会重复计共享驻留页。CPU 由进程树累计 CPU 时间之差计算，0.0% 表示该短窗口内读数未递增。首个可见窗口只代表壳出现，两个单次进程启动样本未控制系统缓存，不能据此推断内容就绪、热唤起或最终发行包冷启动。Electron 壳日志有正常退出记录，本轮 Tkinter 样本由采样器结束隔离进程。

## 无窗口诊断

Chrome headless 使用真实 SQLite、Python、stdio Bridge 和回环静态文件服务。普通 Production 去掉 Profiling 别名，Profiling 使用仓库 Vite 配置。Compact 夹具会切换到 Slate。其 30 次切日、6 次切月、6 次改名采用既有脚本的双 `requestAnimationFrame` 边界。表中单位为毫秒。

| 配置 | 同月切日 P50 / P95 | 跨月 P50 / P95 | 单事项改名 P50 / P95 | 末次 DOM 元素 |
| --- | ---: | ---: | ---: | ---: |
| Production 100 | 16.7 / 16.8 | 16.7 / 25.0 | 33.3 / 39.9 | 491 |
| Production 300 | 16.7 / 16.9 | 16.6 / 33.4 | 49.9 / 50.2 | 599 |
| Production 1,000 | 16.7 / 16.8 | 25.0 / 50.0 | 49.9 / 56.9 | 709 |
| Production 10,000 | 16.6 / 18.9 | 217.2 / 433.3 | 191.7 / 208.3 | 728 |
| Profiling 300 | 16.7 / 16.8 | 25.0 / 25.0 | 49.9 / 50.7 | 599 |

300 项 Global 的 10 个 Flow 点击样本，按标准中位数计算，Production 为 22.3 / 137.2 ms，Profiling 为 24.8 / 124.9 ms。10 次的 P95 取最大样本，包含 CDP 往返与两次绘制机会；构建轮次未交替，数值不足以归因于 Profiling。PERF-001 的 Tkinter 记录包含 Tk 调度和 `app.update()`，仅作历史参照。

切日和元素数量扩展良好。万项切月的 6 次换月合计展开 20,949 条事项有效日期，改名虽保持局部投影，端到端延迟仍上升。切月与写入是优先诊断候选；现有数据尚未分解万项写入延迟，也未建立发布阻断阈值。Flow 点击长尾值得在原生工作台复测。

### 架构契约

- 所有 Compact 数据量的同月切日为零业务 IPC，因此无后端日期展开。各档 6 次改名均无整月重建。
- 两种构建的 300 项 Global 夹具中，Flow 点击、切日、改变视口和拖宽均无业务查询。拖宽释放后保存偏好 1 次，Timeline 首屏 32 项，3 次隐藏恢复保留同一 Python 进程。Flow 点击未调用 Python 排道入口。
- 两种构建的 Editor 夹具中，16 次拖动和取消均零 IPC；提交释放产生 1 次预检、1 次写入、1 次事项补丁和 0 次月份重载。边缘伸缩缺乏独立计时。
- 两种构建的 Settings 和 Chat 夹具中，模拟远程状态、提醒配置保存、两条聊天消息均无日历查询或日历中心 DOM 更新。隐藏后对应订阅归零。此处不覆盖实机业务交互 CPU。

## 复跑命令与原始产物

在仓库根目录使用 PowerShell。基准脚本可指定独立 renderer 产物目录。

```powershell
$perf = (New-Item -ItemType Directory -Force build/perf002).FullName
Set-Content "$perf/production.config.mjs" "export default {base:'./',build:{modulePreload:{polyfill:false}}}" -Encoding utf8
Push-Location experiments/windows-shell/calendar
foreach ($flavor in 'production','profiling') {
  $config = if ($flavor -eq 'production') {"$perf/production.config.mjs"} else {'vite.config.ts'}
  $env:PERF002_RENDERER_DIR = "$perf/$flavor"
  npm.cmd exec --offline -- vite build --mode $flavor --config $config --outDir $env:PERF002_RENDERER_DIR
  foreach ($suite in 'compact','global','settings','editor','chat') {
    node bench.mjs "--$suite" 300 > "$perf/$flavor-$suite-300.jsonl"
  }
}
$env:PERF002_RENDERER_DIR = "$perf/production"
foreach ($count in 100,1000,10000) {
  node bench.mjs --compact $count > "$perf/production-compact-$count.jsonl"
}
Pop-Location
```

实机入口需要专项授权。以下示例从已生成的普通 Production 产物和固定提交准备应用，采样器使用已安装的 `psutil`。每次使用新运行目录。

```powershell
git archive --format=zip --output="$perf/ec04601.zip" ec04601
Expand-Archive "$perf/ec04601.zip" "$perf/frozen"
Copy-Item "$perf/production" "$perf/frozen/experiments/windows-shell/calendar/dist" -Recurse
py -3 tools/prepare_perf002.py 300 slate300-repeat
$run = 'build/perf002/runs/slate300-repeat'
py -3 tools/measure_perf002_windows.py tk $run 'E:/文稿/Codes/桌面月历-正式版/DesktopCalendar/DesktopCalendar.exe'
py -3 tools/measure_perf002_windows.py electron $run experiments/windows-shell/node_modules/electron/dist/electron.exe --app "$perf/frozen/experiments/windows-shell"
```

本轮工件在 `build/perf002/`。两个构建及各组 JSONL 保存了基准输出和 Flow 原始点击样本。Compact 既有输出保留统计与计数，缺少逐次样本。实机逐进程样本、应用日志、Electron 壳日志和同源数据库校验值位于 `runs/slate300-v2/`。

## Windows 原生补测

### 同尺寸 Windows 原生交互

两端均为 300 项 Slate，同源种子，Global 月度排期置于同一显示器、同一位置，外框为 2418×1320 物理像素，DPI 为 192。切日在 8 月 4 日和 5 日之间交替，事项点击在同一对排期事项之间交替，切月在 8 月和 9 月交替。内部分栏布局随产品各自样式，采集坐标已对准相应控件。各用例前两次预热，表中单位为毫秒。

| 原生交互 | 每端有效样本 | Tkinter P50 / P95 | Electron P50 / P95 |
| --- | ---: | ---: | ---: |
| 同月切日 | 16 | 442.9 / 503.4 | 101.8 / 112.1 |
| Flow 事项点击 | 16 | 105.5 / 120.5 | 171.8 / 207.0 |
| 连续调整窗口宽度 | 12 | 952.9 / 992.5 | 138.2 / 149.6 |
| 右栏拖宽 | 12 | 646.1 / 849.7 | 186.1 / 197.1 |
| 跨月切换 | 10 | 275.1 / 342.0 | 124.3 / 142.4 |

连续窗口缩放由 Win32 对两端发出同一物理宽度序列，避免依赖不同边框的命中区。右栏使用同样的 80 物理像素拖动距离和节奏。像素采样间隔约 50 ms，表中的稳定时间包含该粒度带来的量化误差。首张校准图被其他窗口覆盖，已删除，后续采集加入前台与命中检查。Tkinter 首批 Flow 的选中样式落在 ROI 外、拖宽手柄起点未命中，相关空样本留档，表格采用重新校准后的有效批次。

原始记录在 `build/perf002/runs/interaction-300-v2/` 和 `interaction-300-v3/`，包含采集时间、ROI、哈希轨迹、预热和拒收状态。Electron 的 Flow 选中反馈在本组慢约 66 ms 中位数，建议后续对该反馈路径分解。另四组交互更快。该实验未为用户体感定义发布阈值，且 P95 可受单批较小样本影响。

移动和边缘调整各执行一次，避免将一次写入当作稳定分布。两端均将 `perf-evt-3` 从 8 月 4 日移动到 5 日并保持 4 天，将 `perf-evt-31` 的右边缘延长一天并保持起始日期。SQLite 前后字段已核对。移动的像素稳定时间为 Tkinter 161.1 ms、Electron 304.3 ms，右边缘调整为 161.4 ms、309.7 ms。记录在 `interaction-300-v3/tk-{move,edge}.jsonl` 和 `interaction-300-v4/electron-{move,edge}.jsonl`。此处适合作为下一轮定位写入和呈现反馈的线索。

### 窗口循环与后台驻留

两端各执行 12 次 Compact HWND 隐藏与恢复，每次状态变化后等 0.5 秒采样。随后连续隐藏 30 分钟，从第 0 秒到第 1,800 秒每 30 秒采样一次，共 61 点。两组驻留部分重叠，CPU 按各自进程树累计时间计算。窗口循环复用原有 HWND，独立设置和聊天窗口的新建及销毁不在这组数据内。

| 指标 | Tkinter | Electron |
| --- | ---: | ---: |
| 显示循环首末 Private Bytes | 46.52 → 46.52 MiB | 276.57 → 244.84 MiB |
| 隐藏驻留首末 Private Bytes | 46.52 → 46.26 MiB | 244.84 → 223.12 MiB |
| 隐藏驻留最后 5 分钟 Private Bytes 中位数 | 46.26 MiB | 223.09 MiB |
| 隐藏驻留末次 Working Set 合计 | 79.25 MiB | 592.39 MiB |
| 隐藏驻留平均 CPU，占一个逻辑核 | 0.11% | 0.15% |

两端进程树 PID 集合保持稳定，未观察到持续私有内存增长。Electron 的驻留成本仍明显较高。Working Set 合计包含共享页重复计数，15 秒以内的活动也不能仅从这些 30 秒间隔快照还原。Electron 记录了正常退出，Tkinter 由采样器结束本轮专用进程。重复的 Electron 调度在独占创建输出文件时被拒绝，未启动第二个进程。原始逐进程记录在 `runs/residency-300/`，汇总为 `native-300-residency-summary.json`。

### Native 补测入口

使用同一份已校验的 300 项 Slate 种子重新建立配对档案。实机采样器新增两种独立入口，均需当轮桌面操作授权。命令沿用上文的可执行文件和 `--app` 路径，并为每组样本准备独立的 `$run`。

- 追加 `--residency-minutes 30 --cycles 12 --sample-interval 30`。逐次保存可见与隐藏样本，然后隐藏窗口每 30 秒采集一次进程树，共 61 个驻留采样点。这里的循环重用原生 HWND。独立聊天、编辑或设置窗的销毁和重建需要单独观察。
- 追加 `--interaction-dir <本轮交换目录>`。让同一 DPI 下的目标窗口处于前台，并对齐两端的物理像素宽高与视图状态。在交换目录新建空文件 `capture.request`，采样器会写入 `calibration.png` 与 `geometry.json`。从校准图确定坐标后原子写入 `scenario.json`，包含 `window_px: [宽, 高]`、`dpi` 和 `cases`。每个 case 包含 `name`、`count`、窗口相对像素矩形 `roi: [左, 上, 右, 下]` 和交替动作 `gestures`。每个动作是由 `[x,y]` 组成的序列。一个点是单击，多个点是按住后依次移动再释放。
- `py -3 tools/summarize_perf002.py <两端 JSONL 路径>` 汇总 P50、最近秩 P95、有效及拒收样本数、私有内存起末峰值与 PID 集合稳定时的累计 CPU 斜率。

计时使用采集进程的 `perf_counter`，从发出鼠标按下到目标区域最后一次可见像素变化，以连续 120 ms 无变化判定结束。保存逐次截取时刻与区域哈希，前两次为预热。拖动时从释放起读取区域，测的是动作总耗时及松手后稳定，拖动中帧时间无此口径。区域应避开闪烁光标、悬停样式和时钟。像素采样受系统截屏频率限制，不能用于证明准确帧延迟。窗口离开前台、几何不符和目标被遮挡均阻止采样。

### 发布判定

本轮未复现性能发布阻断。Flow 选中、排期修改反馈和万项切月仍是后续优化候选。GPU、显存、实际呈现帧时间及热唤起没有纳入有效样本。

用户已接受本轮性能结果及资源开销，PERF-002 为 GO。万项切月、单事项写入及 Flow 与排期反馈延迟列入后续优化候选。Phase 5 在正式 RC 上补测发行体积、冷启动及独立设置窗、聊天窗的创建与销毁。[Phase 5 验收条件](electron-phase-5.md)
