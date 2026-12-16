# IE-1 · 2026-12-17 · Conditional GO

仅限 Windows 隔离 L4，需另行确认桌面空闲。将激活最大化测试窗并移动指针，勿同时使用鼠标。无点击或键入。限本次主屏工作区原点 (0,0)、200% 缩放，Python 不可用优化模式。根目录 PowerShell 执行：

~~~powershell
$run = New-Item -ItemType Directory -Force -Path ("build/ie1/" + [guid]::NewGuid().ToString("N"))
$python = py -3 -c "import sys;print(sys.executable)"
& ./experiments/windows-shell/node_modules/electron/dist/electron.exe "--user-data-dir=$($run.FullName)" --disable-background-networking experiments/windows-shell/edge-lab/lab.cjs $python
Get-Content "$run/trace.jsonl" -Wait:$false
~~~

Main 设置 35 秒超时。观察 trace.jsonl 的 pass 和 done，可关闭测试背景窗中止前台采样。0/1/2 分别为背景、触发窗、面板。归档 ie1-200pct.jsonl 中唯一 probe-error 是 stderr 初始 HWND 记录，前台与背景相同。实测后仅加运行目录、Python 断言保护及更正 stderr 标签，未重复桌面运行。

Electron 45.5.0，1392×810 DIP。初始 4 DIP 窗口实宽 86 px，调整样式仍为 60 px。仅 showInactive 时左侧触发后命中背景。最终用 64 DIP 宿主和 setShape 裁出外侧 4 DIP，距外边 2 px 命中触发窗、10 px 命中背景。面板唤出时临时置顶，隐藏时解除。触发带本身隐藏期置顶并拦截边缘点击，需评估与滚动条、全屏应用冲突。事件驱动，20 ms 采样仅在独立测试探针中使用。

左 372×560、右 420×756、右 460×560、左 460×756 均通过。模拟距边 12 DIP 落点，16 DIP 内吸附。进入至展开结束 416–422 ms，离开至隐藏 516–523 ms。44 次完整尺寸设置及回读一致，14×32 次采样保持背景前台。单次锁定模拟阻止收起。展开仅验证工作区内 24 DIP 位移，收起直接隐藏。

未覆盖跨进程前台、真实拖动与编辑、快速反向、完整滑出、全屏保护、多屏及混合 DPI、托盘找回、休眠、材质像素与合成成本。不可将此实验直接并入产品。IE-2 先独立窗口行为，IE-3 接入前补齐触发区域避让、取消和失效找回，不能持久化临时置顶或过渡坐标。
