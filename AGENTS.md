# Desktop Calendar Engineering Guide

## Repository architecture

- Electron is the only main client. `experiments/windows-shell/product-main.js` and `product_backend.py` are the product entry points. Keep the independent Tk Repair, shared Windows helpers and `desktop_calendar/reminders/`.
- `calendar_core.py` owns the calendar model and rules. `calendar_event_service.py` and `calendar_mutation_service.py` are application service boundaries. `event_commands.py` coordinates event history and Undo. `calendar_runtime.py` composes the same services for headless use.
- `desktop_calendar/storage/` owns the writable SQLite Repository, storage authority, read-only legacy JSON inspection, migration and recovery. `desktop_storage_startup.py` selects the desktop startup path. `desktop_backup.py` connects backups and restore to that boundary.
- `desktop_calendar/assistant/` owns Calendar Agent orchestration, the LLM provider, Operation Plan, Pending and the separate ChatJournal. `calendar_chat_http.py` within that package exposes the local HTTP API. The `desktop_calendar/remote_*.py` modules connect the desktop Worker to the cloud and handle QQ and WeChat channels through the runtime.
- `tests/` contains offline unittest coverage. Windows acceptance scripts in `tools/windows_tests/` and selected `tools/check_*.py` scripts cover native acceptance. `build_release.ps1`, `build_native_notifications.ps1`, `updater.py` and `repair_launcher.py` are Windows build and update entry points.

## Development rules

- Desktop Calendar has one designated client write and integration session at a time. Follow [PROJECT_STATE.md](PROJECT_STATE.md) for the active branch and worktree. Other sessions hand off findings and patches for review.
- Before integrating an existing dirty worktree, take and verify a local backup of its tracked patch, deletions and untracked files. Preserve the source worktree and historical branches. Keep credentials, real calendar data and private deployment details outside the repository.
- Treat the current repository code as the source of truth. Inspect and report the branch, HEAD and working-tree status before edits. Preserve unrelated changes and keep the default branch releasable.
- Push, merge, tag, release or perform destructive Git operations only with explicit authorization. Follow the scope of any authorization already given.
- Preserve compatibility with user data and settings. Reuse existing components and interfaces, avoid unrelated refactoring and obtain approval before adding a necessary dependency.
- Report the files changed, checks actually performed and remaining limitations. Base any expansion of scope on a concrete risk, dependency or failure. Avoid whole-repository audits, redundant checks, lengthy incidental reports and wrapper layers for small tasks. Leave unrelated technical debt outside the task.

## Worktrees and generated artifacts

- Use the repository root worktree on `main` as the sole normal development worktree. One task session owns write access at a time; hand off the branch, HEAD and pending changes before another takes over. Do not create permanent branches or worktrees by default. If an isolated worktree is needed, integrate or archive its results and remove the worktree at handoff.
- Reuse one project build environment. Put disposable testing and packaging output in scoped `build/` directories. Remove unused intermediate artifacts after verification instead of keeping a permanent environment per test.
- Keep the current and previous stable release assets, required RC packages, final acceptance evidence and performance baselines outside the source worktree. Verify recovery backups before removing their source. Keep the daily installed application separate from source launchers and build output.
- Never include real calendar data, credentials or private operational files in automated cleanup. Verify ownership, changes, exclusive commits and retained artifacts before removing a worktree with Git's non-forced commands.

## Architecture and data safety

- Keep business rules in Calendar Core and Application Services. GUI, Agent, HTTP and Remote Worker are adapters to those boundaries. Keep rendering and theme tokens out of business logic.
- SQLite is the only active calendar store on this branch. Use the storage lifecycle for legacy JSON compatibility and explicit upgrade. See the [module index](docs/architecture/module-index.md) and [M1 safety invariants](docs/architecture/m1-foundation.md#m1-数据安全硬性验收条件). An activated SQLite profile must never silently revert to JSON.
- Write through the Repository and its transaction boundaries. Keep committed state, operation receipts and Undo consistent. Schema changes require deliberate approval and compatibility review.
- Use synthetic fixtures for destructive tests. Require explicit consent for migration, overwrite or deletion of user data. Preserve unrelated preferences and the separate AI journal and remote bindings.

## Calendar Agent

- Use the LLM for natural-language interpretation and structured plans. Use deterministic code for retrieval, validation, confirmation, execution and verification. Fix deterministic bugs in code.
- Reuse Operation Plan and Pending. Revalidate target identity and revision before executing, reject stale plans, and ensure repeated confirmation cannot apply a change twice. Report success only after the outcome is verified.
- Use scripted providers, synthetic data and test clocks for regression. Keep real model calls bounded and restricted to authorized Live acceptance. Reuse the current orchestration for straightforward changes.

## Theme lifecycle

- Active themes are **Modern** and **Slate**. FA (Frutiger Aero, `frutiger`), Glass (Windows 7 Glass, `aero`, alias `win7_aero`) and Paper (`paper`) are archived. Preserve their source and resources. Exclude them from the user menu and routine visual, layout and GUI testing.
- Historical IDs remain readable. These light palettes resolve to Modern at the desktop boundary without rewriting the saved ID on load. The historical `gemini_reviewing` alias resolves to Slate. Maintain this compatibility with small offline tests.
- Use shared CSS tokens and controls for Electron. Preserve `desktop_calendar/ui/ui_theme.py` for compatibility and Repair. Test the changed component in Modern when presentation verification is needed. Include Slate when shared tokens or visuals are affected and for relevant release acceptance. Reactivation requires restoring the registry entry to active use, updating compatibility policy, adapting the UI and running targeted acceptance.

## Web UI presentation and interaction

- Python owns calendar rules, projections, commands and authoritative data. Keep IPC, cursor validation, subscriptions, caches, shortcuts, confirmation and history in named clients, models, hooks or controllers. Share controls across independent feature containers as each feature ships.
- Put static appearance in CSS and semantic variables for surfaces, typography, spacing, borders, radius, shadow, control states, motion and material parameters. Inline styles are for data and live interaction geometry. Use the existing stylesheet system.
- Keep theme identity, color mode and material independently selectable at the root. Preserve Modern and Slate IDs and compatibility. Themes share business components and state. Future themes can specify supported combinations and defaults.
- Electron Main owns native window materials and solid fallback. Distinguish native material from whole-window opacity and CSS surface alpha. Keep title-bar drag regions explicit and mark controls and schedule gestures no-drag. Changes to native materials require separate platform and performance acceptance.
- Use tabular numbers for dates, times and statistics. Limit blur to measured container surfaces. Keep date cells and schedule items free of backdrop filters. Avoid persistent animation, excess compositing and hidden-view work. Respect reduced motion. Preserve incremental updates and bounded rendering during selection, drag and resize.
- Phase 4G owns visual polish using real Electron windows, legacy theme screenshots and design references. Scope visual changes to CSS, tokens, assets and presentational JSX. Preserve Runtime, IPC, indexes, cursors, notifications and native window behavior. Track existing exceptions for targeted cleanup.

## Shared protocols and release

- Coordinate the shared notification and interaction contracts with the cloud owner. Negotiate additive capabilities explicitly, keep older clients and servers compatible, and validate exact client and cloud commits before release.
- Keep testing packages separate from production release assets. Publish only with explicit authorization and a frozen client/cloud acceptance record. [ROADMAP.md](ROADMAP.md) tracks the release and remaining acceptance tasks.
- Before every formal release, verify consistency between the authoritative application version, README, CHANGELOG, Git tag, release metadata, and update manifest. Do not manually duplicate the current version in documentation unless necessary.

## Testing policy

**Automated tests must not interfere with the developer's normal desktop usage.**

**Do not run the entire test suite by default. Select tests based on the actual change and its risk.**

**Archived themes are excluded from routine visual and GUI testing.**

Run from the repository root. See [testing commands and acceptance requirements](docs/testing.md).

| Level | Scope | Entry point |
| --- | --- | --- |
| L1 Targeted Tests (default) | Changed behavior | `py -3 tools/run_tests.py -p test_ui_theme.py -k legacy_theme` |
| L2 Module Regression | Affected module and direct dependencies | `py -3 tools/run_tests.py -p test_ui_theme.py -p test_dpi_utils.py` |
| L3 Full Offline Regression | Release, major shared changes or explicit full regression | `py -3 tools/run_tests.py --all` |
| L4 Windows / Live Acceptance | Selected native behavior, packaged EXE, real API or remote service | Use the specific acceptance command in the testing guide |

Use `--list` to inspect unittest selection without running cases. Expand L1 only when interfaces, direct dependencies, user data or compatibility warrant it. Report Passed, Failed, Skipped, Not run, Manual review required and Archived separately. Never count unexecuted checks as passed or relax assertions to hide a failure.

Offline tests use isolated APPDATA, temporary Stores and journals, scripted providers, mocks for GUI/Windows boundaries and loopback HTTP where needed. They must not create visible windows, change focus or other windows, send real mouse or keyboard input, open native dialogs or file pickers, register global hotkeys, send desktop notifications, launch the installed calendar, change system settings, access real user data, call a real model or reach production services. Close repositories and database handles, stop servers and threads, cancel timers and clean up only processes owned by the test.

Keep native assertions in L4. Explain the specific effects and obtain authorization before any real desktop interaction or Live call. Scope it to the requested acceptance, even during a release. Use isolated data and credentials and a disposable Windows session for packaged tests that rely on shared operating-system resources. Report native and offline results separately.
