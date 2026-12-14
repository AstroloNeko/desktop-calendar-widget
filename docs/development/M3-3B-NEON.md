# Neon · M3.3-B 天气胶囊实施 Prompt

Neon，用户明确授权移交后，请接手主工作树，仅实施 M3.3-B 界面、刷新调度和定向验证。先核对 main、HEAD、工作树及此文档所在提交，阅读根目录 AGENTS.md、PROJECT_STATE.md、ROADMAP.md 和 [weather-api.ts](../../experiments/windows-shell/calendar/weather-api.ts)。依规范保全 .gitignore 及已有修改。M3.2 已 GO，保留 9365967 的 Compact / Global 外观、快录、备忘录与三档窗口几何。M3.4 延期至 v1.0.x。

## 展示与授权

- 在 Compact 和 Global 顶栏复用一个轻量 WeatherCapsule。Compact 展示天气图标和摄氏温度，Global 空间充足时加城市，窄栏收敛。悬停与无障碍文本说明城市、天气、数据时间和来源。只在 visible 为 true 时显示。隐藏后回收空间，不留占位、不弹错误通知，不影响无边框拖动或按钮命中。
- 沿用 Modern / Slate × Light / Dark、现有 SVG、语义 Token、共享控件和 tw: 前缀。无动画轮询、Frosted 或新依赖。不改主窗口尺寸、DPI、桌面层和布局密度。
- 在独立设置中心的现有页面增加开关与城市选择。默认关闭。首次开启仅进入选择流程，明确提示搜索词会发给 Open-Meteo，保存后查询使用所选城市近似坐标，服务商可见出口 IP，城市偏好进入备份。不要获取设备定位、自动猜测城市或把备忘录与日历内容作为查询。
- 在首次搜索前展示隐私说明。用户主动点击搜索或按 Enter 才联网，兼容中文 IME，不逐键查询。显示城市名、地区与国家或地区代码辅助区分。用户确认候选且保存成功后才算开启。关闭无需重新搜索。标明 [Open-Meteo](https://open-meteo.com/) 天气数据、[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 及城市数据来源 [GeoNames](https://www.geonames.org/)，说明温度取整与天气代码转换。遵守现有外链安全边界，不开放任意 URL。

## 契约

仅使用 window.calendarWeather。独立 client / hook 管理 IPC、过期响应和定时器，组件只渲染状态。禁止 Renderer 直连网络或另存城市与天气。

1. weatherState() 只读，不联网。version 是当前服务配置令牌，重启、保存或换档后重新取。observedAt 是 Unix 秒，temperature 是摄氏整数，condition 的枚举与 isDay 见类型文件。
2. 仅独立设置窗具备 weatherSearch({version,query}) 和 saveWeather({version,choice})。查询限 64 个可打印字符，最短间隔 2 秒，一次最多 5 项。新搜索使旧候选失效。choice 用原始候选令牌，空字符串表示关闭。不要传坐标。weather_busy、weather_search_failed 在设置内提示稍后重试。weather_invalid_choice、weather_stale 要重新读取并选择。execution_uncertain 或断线不得盲重放。恢复换代后须重新确认城市。
3. Compact / Global / 设置窗均可订阅 onChanged(callback)，返回取消函数。事件无载荷，收到后重读状态。先订阅再读，避免用迟到的 loading 覆盖 ready。隐藏、卸载清理订阅和定时器，重新显示及唤醒时重读。勿刷新日历或为天气触发整页重渲染。
4. 服务端没有永久轮询。主视图可见时展示有效缓存，首屏完成约 3 秒后如 due 则 weatherRefresh({version})。该方法立即返回状态，网络在后台完成。loading 等事件，disabled 不调度，ready 与 offline 按 retryAfter 秒安排一次检查，到期先重读再按需刷新。避免零延迟循环。所有主视图隐藏时不主动刷新。切换城市或关闭后丢弃旧结果，避免同一状态重复请求。
5. Python 合并并发天气查询，正常间隔 30 分钟，故障按 5、15、30、60 分钟退避并尊重 Retry-After。10 秒为业务等待上限，不能保证中断底层 DNS 或套接字，超时结果被隔离。缓存最多 16 KiB，存于本机 DesktopCalendarWeather 下按档案路径摘要隔离的目录，实验模式使用临时目录。用户保存偏好会产生 presentation 变更，普通刷新只发 weather.changed。

## 验收

A0 三城市公开坐标实测中默认网络 5 秒预算仅 6/18 成功，Python 10 秒预算 6/6 成功。仅代表当次网络，A 采用 Unix 时间参数，最终联调另验。使用替身与假时钟测试禁用零请求、授权、搜索歧义、超时、切城、关闭、断网隐藏、恢复、隐藏重挂、计时器与订阅清理。核对四套 Solid、Compact 372/420/460 DIP、Global 窄宽布局和温度极值。验证输入、切日、备忘录、AI 与天气更新相互隔离。执行定向前端测试、TypeScript 和普通 Production 构建。

真实桌面与联网另行授权。不要修改 Python、Bridge 权限、数据架构或正式版本号。发现阻断先报告证据及最小方案。更新文档、建立独立本地提交，交付启动退出方式及人工清单，实测前 Pending Acceptance。停止，不推送、不发布、不进入 M3.4。
