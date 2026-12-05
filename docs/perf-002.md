# PERF-002 · Tkinter / Electron 性能对照

## 基线与状态

本轮已取得实机资源对照和无窗口扩展性基线。统一尺寸、统一结束条件的原生交互对照尚未完成。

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
  npm.cmd exec --offline -- vite build --config $config --outDir $env:PERF002_RENDERER_DIR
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

## 发布前待补

统一 300 项 Slate 原生交互终点仍需完成。下一轮应将输入起点及目标区域的最终画面变化统一到同一采集时钟，固定视图几何和显示器。再测切日、切月、Flow、视图切换、移动及伸缩、连续缩放与拖宽、CRUD、后台状态变化，并记录重复开关窗和较长驻留的进程树变化。当前无可靠 GPU、显存、实际呈现帧时间及热唤起延迟结论。

Phase 5 需要冻结普通 Production 打包配置，验证安装体积、发行包冷启动和原生交互。根据上述实机结果决定万项切月、单事项写入以及 Flow 长尾是否需要在发版前优化。
