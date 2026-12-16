# Desktop Calendar · DeepSeek Harness plugin

[中文](README.md)

An optional official DeepSeek Harness integration for Desktop Calendar v0.16.1. It is a configuration-only DSH bundle that registers the app's local MCP server tools with DeepSeek Harness.

![A chat assistant exchanges requests with a calendar and its selected day is marked with a check](docs/preview.svg)

- Does not bundle `dcal.exe`, the Python MCP SDK, or any calendar data.
- Does not modify the Desktop Calendar application.
- Uses the `@deepseek-ai/dsh-mcp-client` shipped with DeepSeek Harness; no extra npm dependencies.
- Compatibility target: Desktop Calendar v0.16.1 and DeepSeek Harness 0.2.2-rc.5. Development profiles are not supported.

## Prerequisites

- Windows.
- Desktop Calendar v0.16.1 installed and running. Keep the entire `dcal` directory; do not copy `dcal.exe` alone.
- DeepSeek Harness installed with access to the profile manager on the **Plugins** page.
- A DSH version that includes `@deepseek-ai/dsh-mcp-client`.

## 1. Get the executable path and authorization ID

In Desktop Calendar's Settings Center, open Integrations and create an authorization for an **MCP host**. Copy:

- the absolute path of `dcal.exe`;
- the **MCP authorization ID**: 32 lowercase hexadecimal characters.

The generated command example should look like `dcal.exe --client <MCP authorization ID> mcp`. CLI and MCP authorizations are separate; do not mix them. Use the path shown by the app rather than guessing the install directory. Grant only the scopes you need; omit write scopes if you only want read access.

## 2. Configuration

Copy command and the value following --client from Settings → Integrations in the release client. Use only a trusted local installation. Exit Harness completely, set these two Windows user environment variables and restart it. Alternatively, set them only in the PowerShell session that launches Harness.

~~~powershell
$env:DCAL_EXE = Read-Host 'Absolute path to dcal.exe'
$env:DCAL_CLIENT_ID = Read-Host 'MCP authorization ID (32 lowercase hex characters)'
~~~

## 3. Install

1. Download `DesktopCalendar-DSH-Plugin.zip` from the GitHub Release and extract it.
2. In DeepSeek Harness, open **Plugins** → **Add plugin** → **Install a third-party plugin**, and select the extracted `DesktopCalendar-DSH-Plugin` directory (the directory containing `package.json`, not the ZIP file).
3. Make sure the plugin is enabled. It inserts the `desktop-calendar-mcp` row and uses DSH's built-in MCP client.
4. Open a new session, verify that `mcp__desktop-calendar__*` tools are listed, and ask the agent to check today's schedule.

If the plugin is published in its own Git repository with `package.json` at the repository root, the Git address also works. When it lives in a subdirectory of a larger repository, use the release ZIP or a local directory. If the plugin row reports an error after installation, complete step 2, reload or restart DSH, and open a new session.

## Tools

All tool names carry the `mcp__desktop-calendar__` prefix, for example `mcp__desktop-calendar__events_list`.

| Tool (prefix omitted) | Behavior |
| --- | --- |
| `events_list`, `ddl_list`, `events_get`, `categories_list`, `operations_get` | Read schedules, deadlines, one event with its revision, categories, and operation receipts |
| `events_create` | Creates one event; commits immediately without per-operation desktop approval |
| `memos_create` | Creates one memo; commits immediately without per-operation desktop approval |
| `events_update`, `events_complete` | Submit an edit or completion for desktop approval; the pending request expires after 120 seconds or when the calendar revision changes |
| `operations_cancel` | Cancels a pending edit or completion for this authorization |

Write rules:

- Every write carries a stable, random, 32-character lowercase hexadecimal `operationId`. Updates and completions also require the current `expectedRevision` from `events_get`.
- After an unknown result, query `operations_get` with the original `operationId`; do not retry with a new ID.
- On `conflict` or `stale_cursor`, verify the previous write did not commit and obtain fresh user consent before submitting a new request with a new `operationId`.
- The authorization's scopes determine which read and write tools work; a read-only authorization rejects writes.

## Update

- **Plugin**: download the new release ZIP, turn off and remove the old bundle on the Plugins page, then install the new directory. Local-directory and GitHub installs do not auto-update from the npm registry.
- **After a Desktop Calendar update or repair**: confirm that the path shown in Settings Center still points to `dcal.exe`. Update `DCAL_EXE` if it changed. If reauthorization or a profile reset invalidated the old grant, create a new `DCAL_CLIENT_ID`.
- **After a DeepSeek Harness update**: check that the plugin row is active. If it fails, confirm that DSH still ships `@deepseek-ai/dsh-mcp-client` and supports this bundle's configuration. Verify in a new session.

## Uninstall

1. Turn off and remove `DesktopCalendar-DSH-Plugin` on the DSH Plugins page.
2. Delete the `DCAL_EXE` and `DCAL_CLIENT_ID` environment variables.
3. Revoke the MCP authorization in Desktop Calendar's Settings Center.
4. Fully restart DeepSeek Harness.

Uninstalling does not delete calendar data or the Desktop Calendar installation.

## Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| Activation fails with `DCAL_EXE must be...` or `DCAL_CLIENT_ID must be...` | Missing or non-inherited variable, or malformed ID | Set both variables in the environment that launches DSH and fully restart it; the ID must be 32 lowercase hexadecimal characters |
| `spawn ... ENOENT` | Wrong `DCAL_EXE` path, or only `dcal.exe` was copied without the `dcal` directory | Copy the absolute path from Settings Center and keep the complete `dcal` directory |
| Tools exist but calls return `denied` | CLI authorization used, revoked grant, or a different Windows user/profile | Create an MCP authorization, and update `DCAL_CLIENT_ID` |
| Calls return `unavailable` | Desktop Calendar is not running or is updating | Start the app or wait for the update; if it persists, verify `DCAL_EXE` and the authorization |
| No `mcp__desktop-calendar__*` tools in a session | Plugin disabled, row failed, or an old session was not refreshed | Check the Plugins page, fix configuration, and open a new session; restart if needed |
| `invalid_arguments` | Bad date/time or other schema value, or missing `operationId` | Use `YYYY-MM-DD` and `HH:mm`, and follow the tool schema |
| Update/completion returns `pending` | Waiting for desktop approval; not an error | Approve in Desktop Calendar; call `operations_get` with the same `operationId` to check the receipt |
| Receipt is `expired` | Not approved within 120 seconds, or the calendar revision changed | Re-read the data and submit a new request with a new `operationId` |
| Receipt is `unknown` or the write outcome is uncertain | The request may have been dispatched but cannot be confirmed | Call `operations_get` with the original `operationId`; do not retry with a new ID |
| `conflict` or `stale_cursor` | Stale `expectedRevision` or cursor | Re-read the latest event or list and submit with a new `operationId` |
| `operation_conflict` | The same `operationId` was reused with different content | Use a new ID for every new request; never change an existing request's arguments |
| `busy` | Too many pending approvals | Resolve or cancel pending requests first |

## Security and data

- The plugin only starts your local `dcal.exe` and talks to it over stdio. `dcal.exe` then reaches the running Desktop Calendar through the local loopback bridge. The plugin does not read the calendar database directly or call model APIs.
- The authorization ID is not the DPAPI-protected secret itself, but it is still a local credential identifier. Do not commit real `DCAL_CLIENT_ID` values, personal absolute paths, or profile patches containing them to public repositories or issue trackers.
- Revoking the authorization in Desktop Calendar blocks later calls. Write access is scope-limited; do not grant write scopes when you only need reads.
- The plugin ZIP contains no `dcal.exe`, Python MCP SDK, calendar data, or runtime logs.

## License

This plugin is distributed under the MIT License; see [LICENSE](LICENSE). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for template and resource redistribution notices.

Memos are create-only without event Undo. The host may send results to its model provider. Start read-only, revoke the grant on removal and quit the host before updates or repair.
