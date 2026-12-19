# 测试入口与验收范围

在仓库根目录执行以下命令。日常默认 L1，依据改动的行为、接口和直接依赖选择测试。

TE-1 起，时间契约和包含它的完整回归需在所用 Python 环境中执行 `python -m pip install --only-binary=:all: --require-hashes -r requirements-time.txt`。下文 `py -3` 可替换成已准备好的项目构建解释器。不要用宿主机时区规则替代固定数据。参见 [TE-1 验证及复现](architecture/te1-time-contract.md)。

| 级别 | 命令 | 范围 | 桌面影响 |
| --- | --- | --- | --- |
| L1 定向测试 | `py -3 tools/run_tests.py -p test_ui_theme.py -k legacy_theme` | 历史主题兼容用例。省略 `-k` 可运行整个文件 | 无 |
| L2 模块回归 | `py -3 tools/run_tests.py -p test_ui_theme.py -p test_dpi_utils.py` | 本次涉及的主题和 DPI 工具。按需重复 `-p` | 无 |
| L3 完整离线回归 | `py -3 tools/run_tests.py --all` | `tests/` 中的离线用例，适用于发布、重大共享变更或明确要求 | 无 |
| L4 Windows 专项 | 仅在授权后执行下述对应验收 | 正式包、通知、升级及 Repair | 可能操作真实桌面与系统资源 |

`--list` 只发现并列出 unittest 测试 ID，例如 `py -3 tools/run_tests.py --all --list`。`-p` 接受文件名和 glob，PowerShell 下请给 glob 加引号。`-k` 按用例名过滤。失败、导入错误或无匹配用例均返回非零。使用较小的范围复现失败，报告 Passed、Failed、Skipped、Not run、Manual review required 和 Archived 的实际状态。

离线入口为每次运行建立临时 APPDATA 和 LOCALAPPDATA，并在本进程拦截真实 Tk 根窗口。原生通知、窗口、对话框、文件选择器、鼠标键盘和远程请求相关的离线行为使用 mock 或合成数据，HTTP 集成使用本机回环。测试需关闭自己的数据库、线程、服务、定时器及子进程。`tests/` 仅用于离线发现，运行器提供额外的配置隔离和 Tk 保护。

## Windows 专项验收

根据任务选一个脚本。运行前说明实际影响并取得授权。参数说明可直接查看脚本或其 `--help`。真实热键、鼠标、键盘和通知需要交互式 Windows 会话。保留开发者当前会话时，使用独立测试桌面。使用隔离的 Windows 会话和一次性安装目录验收 EXE、Updater 或 Repair，旧产物可能使用共享单实例互斥量。只清理该次测试拥有的进程和资源。

保留的专项参数为 `--desktop-script check_direct_schema8_exe`、`check_sqlite_rc_exe` 和 `check_rc_updater_gate`。需附加 `--allow-desktop`，原脚本参数置于 `--` 后。先核对脚本要求的历史包和目标版本。当前 Electron 请按 [M1.2 验收清单](architecture/m1-foundation.md#m12) 及 [Phase 5](electron-phase-5.md) 选择隔离步骤，历史启动器校验值只适用于原候选包。

旧 Tk 主界面 GUI 工具与原生 unittest 已随 e3651ce 基线封存，见[退役索引](architecture/m12-tests.md)。共享界面验收覆盖 Modern 和 Slate，封存主题只验兼容。真实投递与点击定位分别记录。QQ 实机验收另行授权。

## 协议与发布候选专项

`pwsh -NoProfile -File tools/check_proactive_schema.ps1` 使用 PowerShell 7.4 及以上的本地 Draft 2020-12 校验器，验证协商、投递和降级载荷。运行时跨字段约束由端云离线回归覆盖。候选包和后续实机门禁参见 [Windows 候选验收手册](v0.14-windows-rc-qa.md)。

## Live 模型与远程验收

这些命令会访问实际服务。先取得专项授权，并为本次运行明确选择独立 QA 凭据、服务端和数据。`$qaModelConfig` 应预先设置为 QA 在当前 Windows 用户下生成的 `configuration.dpapi` 路径，评测使用合成日历和调用预算。微信探针通过 `CALENDAR_SERVER_URL` 使用指定的 QA 服务。带 `--isolated-test-queue` 的操作还需要该服务的 QA Worker 凭据以及专用测试队列，详见 [微信探针](wechat-b2-probe.md)。

```powershell
py -3 -m tools.calendar_agent_eval --mode live --config $qaModelConfig --cases a01-create-tomorrow --max-calls 6
py -3 tools/wechat_b2_probe.py
py -3 tools/wechat_b2_probe.py --isolated-test-queue
```

## 共享事务与进程边界

按[模块索引](architecture/module-index.md)选择直接受影响的用例。回执、提醒或生命周期同时变更时，可从以下 L2 组合开始。

```powershell
py -3 tools/run_tests.py -p test_calendar_task_plan.py -p test_calendar_batch_delete.py -p test_agent_event_reminders.py -p test_reminder_engine.py -p test_bridge_runtime.py -p test_calendar_repository_contract.py
node --test experiments/windows-shell/test-bridge.js experiments/windows-shell/test-settings.js
```

新协议操作要分别验证回执和效果。覆盖数据相符但没有该操作回执、已有回执但当前数据不符，以及相同操作 ID 重试。Bridge 返回的 persistent 表示支持持久化查询，committedRevision 为空时不能报告成功。提醒写入失败时，视图版本不能前进。若改动影响存储选择或跨服务共享事务，再运行下节对应套件或 L3。

## M1.3-E 存储回归与构建

使用独立临时目录中的 SQLite 档案。模型测试使用 tests/storage_fixture.py 准备合成记录，写入失败注入在实际事务提交或回执查询处。历史格式夹具只生成测试输入，禁止用生产数据回写旧 JSON。

```powershell
py -3 tools/run_tests.py -p test_legacy_reader.py -p test_data_backup.py -p test_backup_recovery_integration.py -p test_desktop_storage_startup.py -p test_storage_lifecycle.py
py -3 tools/run_tests.py -p test_calendar_repository_contract.py -p test_sqlite_calendar_repository.py -p test_offline_downgrade.py -p test_upgrade_snapshot.py
node --test experiments/windows-shell/test-bridge.js experiments/windows-shell/test-bridge-modes.js experiments/windows-shell/test-product-main.js experiments/windows-shell/test-settings.js
node --test experiments/windows-shell/calendar/*.test.mjs
```

正式构建仍从仓库根目录运行 `./build_release.ps1`，使用既有构建环境和 product 模式。检查实际 ZIP、独立 Repair 的校验文件及四个可执行文件的 PyInstaller PYZ 模块表。Runtime 要包含 sqlite_calendar_repository，所有组件均不得携带 json_calendar_repository。保留 Updater 的原件识别、Format 1 保护和安装前快照。历史安装、Repair、受保护凭据和真实程序读取演练须单独隔离，不能用正式目录或日常档案。详见 [M1.3-E](architecture/m1-foundation.md#m13-e)。
