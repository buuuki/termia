# Regression Checks and Protected Behaviors

## Official add-on installation

- With an empty isolated plugin directory, install each official add-on from
  Add-ons, activate it and save. Verify its actions become available without
  restarting and the terminal remains usable while the window is open.
- Install Diagnostics, Statistics, SCP, SFTP and DNS Lookup from the
  `v0.1.0.dev1` catalog. Then start with the four published `v0.1.0.dev0`
  add-ons and reinstall each through Add-ons. Exercise saved enabled and
  disabled choices, verify the old versions remain active until restart,
  and confirm that the new versions retain those choices after restart.
  DNS Lookup has no published `v0.1.0.dev0` package.
- Check cancellation, download and checksum errors, read-only profiles,
  concurrent windows and staged replacement after restart. Verify third-party
  add-ons and saved enablement choices remain available.
- With a signed catalog fixture, open Add-ons during a delayed refresh.
  Preserve unsaved activation choices and keep installed add-ons manageable.
  List new compatible entries after refresh, omit incompatible downloads,
  and require an explicit install action. With the network unavailable,
  show the complete verified cache and its last successful refresh date.
- With a test add-on that implements `prepare_close()`, reject disable and
  application shutdown while a synthetic save is failing. Keep the editor
  open and the saved enabled choice intact. Allow the save and retry both
  operations. An add-on without the hook must close normally.

## Status bar reveal button

- In System, Light, Dark and Retron, hide and reveal the status bar in local
  and split terminals. Check that the reveal button aligns with the hide button
  and uses matching sizing and hover states, without a focus border or glow.
- Repeat with a customized Retron button profile and verify the reveal button
  remains free of the profile's button glow.

## Local command completion

- Start an isolated instance with `SHELL=/bin/bash scripts/run_test_instance.sh --fresh`.
  Confirm **Customize local prompt** is enabled by default and open two local Bash panes.
- With one pane's status bar hidden, run `sleep 3; false` there and focus the
  other pane. Check for six red pulses on the tab, pane border, and revealed
  status bar. The tab and bar retain a red ! until the affected pane regains
  focus, then the bar returns to its hidden state.
- Repeat with an initially visible bar and `sleep 3; true`. Check for a green
  ✓ and confirm that the bar stays visible after returning to the pane.
- Run a command while its pane stays focused and check that no alert appears.
  Repeat the unfocused case on another tab and check that only its tab alerts.
- Launch `SHELL=/bin/bash scripts/run_test_instance.sh prompt-opt-out`,
  disable **Customize local prompt**, and save. Close the instance and rerun
  the same command to check that the setting stays off and new Bash terminals
  keep their native prompt. Start another fresh instance with
  `SHELL=/bin/dash scripts/run_test_instance.sh --fresh` on Ubuntu and
  confirm the local terminal launches Dash.

## Desktop launcher instances

- In an isolated GNOME laboratory, install the source launcher with
  `./scripts/termia-setup.sh install`. Open Termia from the application grid,
  then right-click its icon and choose New instance. Check the dock too.
- Both processes must stay open; the second must be read-only when sharing
  the first process's profile. Ordinary activation must still work. Check
  EN/ES/CA action labels and repeat with the Debian launcher after installation.
- Ctrl+click and middle-click behavior depends on the desktop/dock; record
  those results separately from the explicit New instance action.

## Connections sidebar width

- Launch `scripts/run_test_instance.sh issue-464-width` with an isolated,
  reusable profile. Reveal the sidebar, change its width, close Termia and
  run the same command again. Reveal the sidebar and verify width restoration.
- Check native pointer and keyboard resizing without an imposed 280-pixel
  minimum or 25% maximum. Drag to the left edge to collapse the sidebar to
  zero, then drag back to reveal it. Both children allow native shrinking.
  Drag past both limits and return without releasing: the separator must
  remain stable at each limit and follow the pointer again within its range.
- Check every toolbar button remains complete in System/Light/Dark/Retron,
  EN/ES/CA and larger desktop fonts when enough width is available; deliberately
  narrowing a pane may clip its contents. Shrink and expand the window: temporary
  constraints must not replace the preferred width. Hide/show retains it.
- Changing General preferences must not reset either sidebar width. A read-only
  instance must not write them. Connections startup remains hidden; the Notes
  sidebar retains its independent width and starts hidden on tool invocation.

## Local saved passwords

- Before upgrading a real profile, close Termia and keep an offline copy of
  its configuration and state directories. See
  [data file migration and downgrade](STORAGE_MIGRATIONS.md#data-file-migration-and-downgrade).
- Launch `scripts/run_test_instance.sh --fresh`. Create and edit a local profile
  with a synthetic password, check native visibility controls and the storage
  warning, save/reopen, clear the password, and cancel an edit. Check EN/ES/CA.
- Enable the saved-password shortcut. Use a synthetic non-echoing input prompt
  in a local terminal; verify Ctrl+P sends the exact password, with and without
  optional Enter. Never put real credentials into an echoing shell prompt.
- Repeat with two saved local profiles and mixed local/SSH pane identities;
  only the focused pane receives its own password. No real SSH host is needed
  for automated pane identity tests. Check missing/deleted profiles, unsaved
  local terminals, empty passwords, exited panes and a disabled shortcut.
- Clone a local profile and restart. Export/import plain, obfuscated and
  encrypted synthetic profiles; confirm passwords survive without changing
  the selected protection mode. Legacy profiles load with empty passwords,
  read-only loading preserves original bytes, and future schemas are rejected.

## Connection private SSH key selection

- In an isolated profile, create and edit a connection: use the folder button
  beside Private SSH key to select a synthetic local file. Confirm its path
  fills the editable entry; cancellation leaves the previous path unchanged.
- Save and reopen the connection to confirm the path persists. Cancel the form
  and confirm no connection changes are saved. No SSH connection is needed.
- Check EN/ES/CA, keyboard access and light/dark themes. The wrapped SSH and
  local password warnings and Security help should recommend encryption and
  avoid presenting obfuscation as a new choice.

## Storage resource rejection

- Import an encrypted connection export from the menu. Verify the native
  password dialog, empty/wrong-password retries, cancellation and successful
  import. Preserve current notes and the target profile's protection/password,
  including when the imported file uses a different password. Recheck write
  permission and file budgets after the dialog opens, before changing data.
  Empty/wrong-password feedback must use the normal theme foreground color.

- Use an isolated profile (`scripts/run_test_instance.sh --fresh`); never use
  real credentials or notes for rejection tests.
- Verify ordinary plain, obfuscated and encrypted connections and notes still
  load, export and import, including older supported schemas.
- Verify an over-budget synthetic file produces a storage-limit warning,
  disables editing, preserves original bytes, and creates no `.invalid-*`
  replacement. Repeated loading and password attempts must keep it protected.
- Check a schema 4 profile that fits the budget before migration but exceeds
  it in schema 5. The first instance must start read-only. Export from both
  instances and verify the limit warning, original bytes and previous backup.
  `tests.test_config_actions.ConnectionExportTests` uses a reduced budget.
- Close the instance, restore a compatible synthetic backup and restart;
  verify editing becomes available. Do not run excessive KDF work: automated
  boundary tests substitute small budgets or mock derivation.

This document lists Termia behaviors that should be preserved during code changes. A change may intentionally modify one of these behaviors, but the impact must be explicit, reviewed, and documented.

## Configuration transfer and recovery

Use separate synthetic source and destination profiles, including a populated
destination with overlapping IDs. Keep their master passwords distinct.
Never connect to a real server or run an imported startup command.

- In English, Spanish and Catalan, open **Import/Export → Export configuration**.
  Check six choices without Notes and seven with Notes installed, enabled or
  disabled. Start with an empty selection. Confirm stays disabled
  until a category is selected. Test SSH connections and groups, local terminals,
  workspaces, snippets and categories, terminal appearances and preferences,
  individually and together. Check the file contains only selected data.
- Export from plain, legacy obfuscated, encrypted and healthy read-only
  profiles. Verify that only encrypted exports require the source master
  password. Cancel the file chooser, simulate write failure and try a protected
  profile path. Preserve the existing file. Check successful exports use `0600`.
- Export Notes together with another category while a draft is pending.
  Verify the export includes the saved draft and the editor stays open.
  Repeat with a draft save failure. Verify that Termia cancels the entire
  export, preserves any existing destination file and keeps the unsaved text
  in the open editor.
- Open **Import configuration**. Check available categories start selected,
  list counts show current and incoming values, and Cancel has focus. Cancel
  and reopen to verify no change. Import into each storage mode. Preserve
  destination protection and apply changes without an automatic restart.
- Import older connection JSON and a standalone preferences file. Omitted
  and unchecked lists must survive. Selected lists replace existing records,
  including when explicitly empty. Verify persistence after reopening.
  Import standalone plain and encrypted legacy Notes exports with the add-on
  enabled, disabled and absent. Reject unrelated JSON without changing data.
- Import current and legacy preferences with different saved-password
  shortcuts. Preserve the destination key combination, enabled state and
  automatic Enter option. Test both initial states and shortcut conflicts.
  At confirmation, a duplicate shortcut must produce a specific warning in
  EN/ES/CA and leave every selected category unchanged. Malformed shortcut
  data must still produce an invalid-file warning.
  Verify snippet shortcuts transfer only with snippets and preferences.
- Import only a workspace or server-scoped snippet pointing to a local SSH
  connection. Match the ID, host, user and port against the file, allowing a
  display-name change. Vary each endpoint field and omit the source record.
  Block unverified reuse. Reject a connection-only import that would reconnect
  an orphaned workspace by ID. With per-server statistics, reject replacing a
  counted server with a different endpoint under the same ID.
- Check warnings for unavailable workspace panes, missing appearance profiles
  and notes that will become personal. Verify missing snippet targets block
  import. Test Notes enabled, disabled and absent. Preserve note text and
  detach notes and categories when their server is removed.
- Check read-only, locked and incomplete destinations, a visible snippet
  manager and affected open terminals or editors. Block unsafe imports.
  Change a destination file after preview and confirm the edit survives.
- With a draft pending, change the destination notes file externally before
  confirming a Notes import. Check that Termia blocks writes before saving
  the draft, preserves the external edit and keeps the editor and draft open.
- Repeat in a writable profile without external edits. Let Termia save the
  draft during confirmation. Verify it preserves the draft, applies none of
  the selected categories and prompts for a new import. Reopen **Import
  configuration** without restarting Termia and check the updated counts.
- In isolated profiles, replace valid connections, notes or settings after
  loading and before changing storage mode. Repeat with connections and
  notes before changing the master password. Include missing files and a
  dangling link. Keep external edits intact, create no journal and reject
  writes until reopening. A password change alone must leave settings intact.
  Retry after a verified rollback and after the application's own saves.
- Distinguish stale data, pending recovery and a second instance through
  the read-only badge, tooltips and notifications. Check password entries
  are cleared when the blocked operation closes the form.
- Simulate an unreadable notes file and failed rescue copy during unlock.
  Restore access and try rotating the password. Keep the original encrypted
  notes and connection files. Edit settings before unlock and verify the
  edit survives. Check the warning, badge, window title and an already-open
  shortcuts window. Inspect both activation fields after a blocked save.
- Reject non-string shortcut values before applying any selected list.
  Remove a counted server, reopen and try importing its ID with a new host.
  Reject the second import. Keep the counters unchanged.
- Try exporting to recovery markers, journals of either generation and
  migration snapshots, including through links. Verify a normal restart.
  Test the profile copy helper with synthetic data, an existing destination,
  conflicting data files, links and pending recovery.
- Interrupt a multi-file change. Verify rollback and startup recovery skip
  originals and undo matching writes. Edit, remove or redirect an already
  written file before rollback. Preserve the external change and recovery
  journal and block further writes. Check the recovery warning on restart.
  Edit the first file during a successful last write. Verify that Termia
  detects the mismatch before committing. Recover at the original paths. Check
  recovery of older `TERMTXN1` and `TERMROT1` journals separately.
- Start with only `connections.json`. Check the first writer recovers legacy
  journals before saving the available originals in `.before-data-<id>/`
  and migrating to `data.json`. Check `0700` for the directory, `0600` for the
  copies and the `COMPLETE` marker. Compare original bytes in all storage modes.
  A secondary instance must neither migrate nor create a snapshot. Keep an
  existing `data.json` intact. Simulate a failed snapshot, a failed hard link
  and an interruption before removing the old name. Preserve the original.
  With both names present, including two links to one file, or mixed data
  and journals from both generations, verify startup stops without choosing
  between them. Never use an incomplete snapshot. Rehearse a downgrade on
  an isolated compatible copy.

## Change Policy

When a requested change touches a protected behavior:

- Prefer an implementation that preserves the existing behavior.
- If preserving it is not possible, explain the tradeoff before changing it.
- If the behavior must change intentionally, update this document and the user-facing documentation if needed.
- Before completing the change, run the automated checks and manually verify the affected behavior.

Protected behavior does not mean the code cannot change. It means regressions should not happen silently.

For UI changes, consult the [GTK control policy and inventory](GTK_CONTROLS.md).
Use a standard GTK control when one is appropriate. Before replacing one with a
custom composition, or implementing a standard control's interaction in custom
code, report the reason, alternatives, and affected behavior and obtain explicit
requester confirmation. Preserve the relevant checks below for both existing
and proposed controls.

## Protected Behaviors

### Retron visual editor

The editor is now available from the titlebar Tools grid. Also check that grid's
mouse/keyboard activation, arrows, Tab, Enter, Space, Escape, second-click and
outside dismissal at small, maximized and restored window sizes. Repeat in
System/Light/Dark/Retron and EN/ES/CA; only Retron offers the appearance editor.

For the external Diagnostics implementation, launch
`python3 tools/addon-lab/run.py` with its isolated laboratory profile and the
sibling `termia-plugins` sources (or explicit `TERMIA_PLUGINS_DIR`). Repeat
with `python3 tools/addon-lab/run.py --without-addon`: Diagnostics must be absent
and ordinary terminal operations must remain available. No remote host is needed.
In the enabled run, disable and re-enable Diagnostics through optional tools and
Save; verify that disabling closes its window and stops monitoring.

Open diagnostics from two application windows: both must use the same independent
window and aggregate their sessions. Split/close local terminals and verify VTE
counts and separate main/child CPU, resident memory, threads and descriptors.
CPU requires two samples; unavailable values display a dash. History retains at
most 60 samples only while expanded. It starts collapsed and inactive; expanding
starts a new capture, collapsing stops recording and buffer updates. While
reading/scrolled back, new samples must not jump to the bottom or reset the
selection; repeat when old rows expire at the 60-sample limit. Current metrics
continue refreshing with history collapsed. Close during sampling and reopen: timers/workers must stop with
no late UI updates. Closing diagnostics must preserve terminals and main windows.
Recheck header controls, VTE focus, menus, tabs and splits. No remote host is needed.
Verify the header left actions: sidebar, main menu, new tab. Open the menu and
check that the new-tab button still opens a local terminal.
Run the host checks with
`python3 scripts/run_sandbox_tests.py tests.test_tool_launcher tests.test_diagnostics_contract tests.test_plugin_runtime`.
Run the plugin's window, sampling, translation and packaging checks separately:
`python3 scripts/run_sandbox_tests.py discover -s ../termia-plugins/termia_plugins_tests -t ../termia-plugins`.
Both suites are required for plugin integration changes; missing external sources
must fail validation. Neither suite replaces the other.


- Launch `scripts/run_test_instance.sh retron-editor-486`, select Retron in
  General and save. The titlebar appearance button and the Retron appearance
  action in General preferences open one non-modal editor; repeated activation
  focuses that same window. The titlebar button is hidden in other themes and
  disabled while the connection-unlock overlay is active.
  Verify English, Spanish and Catalan, keyboard navigation and small screens.
- Hover and drag the editor's vertical scrollbar: verify that its expanded
  control remains clear of the override checkboxes, including at the bottom of
  the form and with a narrow window. Preserve native overlay scrolling.
- Enable numeric overrides and verify light slider handles and readable tracks
  in normal, hovered, dragged and keyboard-focused states. Disable overrides:
  the controls must look subdued and remain noninteractive.
- Toggle color, numeric, style and glow override checkboxes with the mouse and
  Space. Focus must stay on the same checkbox, ordinary rows must not jump or
  scroll, and disabled controls must display their inherited values. Toggle
  glow visibility repeatedly; preserve checkbox focus and normal Tab navigation.
- Customize a common border and then override one component/focus state.
  Exercise line styles, corner radius, background alpha/gradients and three
  inner/outer glows. Uncheck overrides to inherit. Disable all glows. Native
  alert styling and the editor itself must remain readable and unaffected.
- Apply without saving, then Cancel, Escape or close: restore exactly the
  opening appearance. Turn automatic preview off and verify Apply still works.
  Save, close Termia and relaunch the same command: the profile must survive.
  Restore defaults then Cancel, and repeat with Save.
- Save two distinct configurations with Save as, switch between them and Original
  Retron, then Save and restart. Verify the selected saved appearance survives.
  Test duplicate names ignoring case, empty/long names and a legacy single-profile
  file. Loading alone must not migrate it; a successful save preserves its values.
- Modify a selected configuration and switch: exercise Save, Discard and Cancel,
  with automatic preview enabled and disabled. Save as keeps the editor open and
  establishes a new cancellation baseline. Failed saves keep the draft and selector.
- Rename a configuration while appearance edits are pending, then Cancel: the new
  name persists but unsaved appearance edits do not. Confirm/cancel deletion of the
  active profile; confirmation keeps its appearance as unnamed. Original Retron
  cannot be renamed or deleted. Reopen after each operation and check EN/ES/CA.
- Close the editor/application with a name dialog or confirmation open. Reopen;
  no orphan modal window, pending confirmation or callback may remain. Read-only
  and externally changed files must reject every collection mutation safely.
- With an unsaved draft, switch to System/Light/Dark. Previews suspend,
  custom CSS is removed, the draft is suspended and standard themes keep their
  appearance. Open secondary windows in each theme, then return to Retron.
- Review Notes and existing/new/split/detached terminals: an explicit Retron
  background overrides only appearance, retains text/ANSI colors, and reverts
  to their separate saved preferences outside Retron. Confirm scrolling,
  resizing, native title movement, focus and active terminal input/output.
- Repeat open/edit/close cycles; no retired editor, pending preview timeout or
  extra display provider may remain. Check failed saves and synthetic corrupt,
  future-version and read-only profiles without overwriting their files.

Focused automation:
`python3 scripts/run_sandbox_tests.py tests.test_retron_profile tests.test_retron_editor`.

### Shared dialog panel frame

- In Retron, open General preferences and verify that one panel frame encloses
  both the options and Save/Cancel buttons, with no separate inner frame. Check
  aligned horizontal insets, keyboard focus, Save, Cancel and Escape. Switch
  between Retron and System/Light/Dark and reopen General; the shared frame is
  exclusive to Retron. Native message alerts must retain their separate style.

- Open both New connection and Edit connection in Retron. Their single panel
  must also enclose all fields, the credential warning and Cancel/Save. Exercise
  Cancel, Escape, validation, Save and the private-key picker with synthetic
  data. Existing fields, credentials and selected groups must be preserved.

- Repeat the single-frame check for Terminal and Security preferences, groups,
  local profiles, workspace names, tab names, Notes/category forms, optional
  tools, SFTP/SCP prompts, split-connection selection, history, statistics, Help
  and Data Locations. Their content and complete action row must stay inside
  the same panel. Check narrow/tall layouts, keyboard focus and closing or
  cancelling without saving. Use only synthetic data for credentials and
  transfer prompts; no real remote connection is required for a layout review.

### Retron title-hold feedback

- Hold the primary mouse button on an application-owned GTK titlebar and move
  the window. Verify the outer frame brightens slightly without changing size,
  then returns immediately on release. Repeat a stationary hold, Escape during
  movement, hide/close, theme switching and application shutdown; no highlight
  or timer may remain. Test main, Notes, detached and secondary windows.
- Check titlebar buttons, menus, double-click maximization and keyboard window
  movement retain their native behavior. Buttons must not trigger the highlight.
  Message alerts must retain their original style. Verify real Wayland/X11
  compositor behavior separately; server-owned title decorations outside the
  GTK surface cannot produce this application-side visual state.

### Retron canvas transparency

- With Retron and a default or custom border color, compare focused and unfocused
  terminals: both scroller borders must be 1px, at 35% opacity without focus
  and 50% with focus. Focus also adds the existing exterior halo (3px blur,
  5% opacity). Verify nested splits and
  detached panes, preserving terminal colors and the other container borders.
- On a composited desktop, select Retron and put the window over contrasting
  backgrounds. Verify that the darkest canvas uses 75% opacity, with no second
  dark canvas layer; panels, controls, text and configured terminal backgrounds
  must retain their own opacity. The default outer halo has 2px blur at 5%
  opacity; inactive windows have no halo. Check rounded edges, menus, secondary
  windows, native alerts, Notes frame overrides and detached terminals. Switch
  to System/Light/Dark and verify the Retron transparency is removed. A private
  render can verify alpha values but does not establish desktop compositing.

### Project License

- Termia must remain licensed as GNU GPL-3.0-or-later unless the project owner explicitly requests a license change.
- The `LICENSE` file, README license section, About dialog license metadata, and third-party notices must stay consistent with the GPL project license.
- New project-owned assets, including bundled icons, must use the same GPL project license unless a different compatible license is explicitly documented.

### Main Toolbar Icons

- At startup, the connections sidebar must be hidden before the first frame,
  for either legacy show-sidebar setting. Reveal, resize, hide and reveal it
  with its header button; preserve width and terminal/session restoration.
  General preferences must not expose the obsolete startup visibility option
  or change current sidebar visibility when saving unrelated preferences.

- Main toolbar action icons are protected UI decisions and must not be changed without explicit user approval.
- The local/new terminal tab action icon and sidebar toggle icon must remain stable unless a change is requested directly.
- Header actions must retain the same six-pixel spacing as sidebar actions and
  align with the sidebar's content inset when the sidebar is visible.
- The sidebar local-terminal profile action must show a terminal icon with a
  small plus badge; the main-toolbar new-tab action must retain
  `tab-new-symbolic` without that custom badge.
- If a toolbar icon is changed intentionally, document the previous icon name, new icon name, and reason in the commit message or related issue.

### Tabs

- Connection group/section headers must be selectable during native tree
  navigation. Content clicks select/focus and toggle a header once, including
  double clicks; Enter toggles the selected header without opening a connection.
  Keep selection compact and rounded, without an inset pressed-row shadow.
- Main, tab, server, group and terminal menus must open without the initial
  selected highlight while preserving visible Up/Down keyboard navigation.
  Test actual right-button press/release on VTE, not only programmatic popup:
  VTE must not reclaim focus from the menu. Repeat in a split and detached
  window. Enter must activate once; Escape and outside clicks must dismiss.
- Leaving terminal Split/Tab submenus must close only the nested panel, retain
  the same visible root/menu model, and restore parent focus. Right/Left must
  enter/leave submenus without breaking later outside-click dismissal.
  Tab/server/group context menus retain GTK's native pointing arrow.
- Open terminal Split and Tab submenus with the pointer. The first entry must
  have no highlight until the pointer reaches an entry. Open each submenu
  with Right instead: its first entry must receive keyboard focus, and in
  Dark mode the selected entry must use the same lighter gray as hover.
  Verify Up/Down, Enter and Escape after opening either way.
- Open main-menu Import/Export, return to its parent with Left or the pointer,
  then click outside once: both menus must close. Repeat after reopening and
  verify submenu actions close both menus before presenting their dialogs.
- Open Import/Export with the pointer: its first action must not be highlighted
  automatically. Move from its row into the panel: it must remain open. Leave
  both the row and panel: only the submenu must close after a brief delay.
  Repeat after reopening; Right/Left, Up/Down, Enter and Escape must still work,
  with a visible selection when navigating by keyboard. Closing the whole menu
  during the delay must not leave a timer that closes a newly reopened panel.
- Open Import/Export with the keyboard, move down through its actions and back
  with Left/Right, and repeat: the first action must not retain a second
  highlight after focus moves to another action.
- In Dark appearance, compare the main menu and Import/Export with the Tools,
  Minimized Terminals, terminal and tab menus. Hovered items and keyboard
  selection in native menu items must use the same lighter gray.

- Repeatedly open and close local/SSH tabs and split panes. Retired sessions,
  native VTE widgets, pages and tab labels must become
  collectible after exit accounting finishes. Preserve history/statistics,
  reconnect controls for retained panes, private tab dragging, sibling sessions
  and optional SFTP cleanup. Exercise detached/reattached tabs and close the
  application with live connections and an active transfer. Compare settled
  memory across repeated cycles; distinguish allocator warm-up from retained
  objects rather than requiring identical RSS values.
  Create a split in a background tab and close it before showing it; then
  create another, show it, and verify the new pane receives focus only once.

- Focus a sidebar control, then right-click a terminal or split and choose
  Paste. Press Enter: input must reach that terminal, not activate the sidebar
  or its toggle. Repeat in a detached window. Preserve VTE selection and any
  shell-owned paste highlighting rather than forcibly clearing it.
- Terminal context menus must show the current Copy, Paste and Tab → New tab
  assignments. Change and disable them in keyboard preferences, reopen the
  menu, and verify updated labels or no label for a disabled assignment.
  Other commands must not display unrelated shortcuts (split focus is not
  split creation). Check keyboard activation and menu dismissal still work.

- General preferences: confirm multiline pastes is enabled by default and
  survives Save/restart. Paste single-line and LF/CR/CRLF text using the
  configured shortcut, Shift+Insert, the context menu and middle-button primary
  selection in local/SSH panes and detached windows. Single-line text pastes
  directly; any line break, including a trailing break, requires confirmation.
  Paste must receive initial focus. Enter with Paste focused confirms; Enter
  inside the editable preview inserts a newline. Tab/Shift+Tab navigate
  between the editor and buttons. Edit/remove text and verify confirmation
  sends the current buffer exactly once, preserving whitespace and line
  endings, even if the clipboard changes. Leave an empty buffer: send nothing.
  Cancel, Escape and window close must discard edits and send nothing. Keep
  clipboard/primary contents unchanged and use VTE's bracketed paste handling.
  Closed, reconnected or reparented panes must not receive a pending paste.
  Confirm focus returns to the original pane if it is still valid.
  Disable the option and repeat; native paste must remain available. With
  protection enabled, middle-click is reserved for paste even in applications
  with mouse reporting; review that documented compatibility tradeoff.
- In a split with distinct pane profiles, check that the preview identifies
  the target as local or shows the SSH connection name, `user@host` and port.
  It describes the pane managed by Termia. Shell prompts and further SSH hops
  inside the shell must not change the label. Check the 680 × 460 initial size
  request, resize the window and verify the editor expands and the buttons
  remain accessible on small screens. Add and remove lines and check the
  footer count, including one line and zero for an empty buffer.
  In all modes compare the font, size and colors with the target pane. Expect
  an opaque background even with terminal transparency, 16px inner margins,
  4px between lines, an 8px corner radius and an 8px gap above the footer.
  Check the black 1px border in System, Light and Dark. In Retron check the
  accent border, selection contrast and both scrollbars.

- General preferences: automatic selection copying is enabled by default
  for new profiles and older settings without the option. An explicitly
  saved disabled value must remain disabled. Select text by drag/double/triple click in local/SSH panes and
  detached windows, and verify clipboard text plus a success notification with
  the Unicode character count (including spaces and line breaks). Do not copy
  partial selections while dragging. A plain click must remove the highlight
  while retaining the copied text. Empty/deselected or retired panes must not
  replace the clipboard or report success. Verify singular/plural messages in
  English, Spanish and Catalan, preference persistence, manual copying and
  independent saving of copy, paste-confirmation and Debug settings. When
  disabled, selecting text must leave the standard clipboard unchanged.
- Terminal tabs, note tabs (including drafts), and saved-note rows must offer
  only their distinct private drag formats. Drag each onto the server filter,
  notes search, note editor, and another application's text field: no internal
  ID may be inserted. Ordinary typing, paste, and dragging real selected text
  into editable fields must still work. Reject foreign drags, wrong formats,
  deleted objects, and stale asynchronous drops without moving other objects.
- Reorder terminal and note tabs after these rejected drops, and move saved
  notes between categories and Uncategorized. Retain active selection, content,
  server associations, keyboard order, and read-only/locked-storage guards.
- Connection and local terminal tabs must remain visibly and reliably reorderable
  with left-button private drag in the approved GTK tab strip. Reject GTK's
  built-in notebook drag format and foreign/private-format drags from other windows.
- Left-clicking a tab title must select that session without stealing focus from the terminal after selection.
- Moving the pointer over the active tab must leave its selected background
  unchanged. An inactive tab must receive a softer, theme-derived hover on its
  outer tab surface, without another hover background on the inner label.
  Hovering an inactive terminal tab must not introduce a dark bottom line.
  The active terminal tab must have no native blue underline; its highlighted
  background is the selection indicator. Check focused/unfocused windows in
  System, Light, and Dark appearance. Check the inactive, hovered and selected
  backgrounds at 3%, 6% and 13% opacity respectively.
- Terminal tabs must retain compact vertical spacing, readable titles and usable
  close buttons, without a dark bottom border beneath the tab strip.
- In System, Light and Dark, tab close buttons must retain a circular dark
  hover without stretching.
  The drag icon must use the source tab's paintable with the laboratory
  theme-selection tint and 72% opacity. Reordering must preserve the selected
  session. Retain 7 px vertical label padding and 4 px between neighboring tabs.
- Attached tabs must share the available header width equally, shrinking as
  more tabs are opened until the readable minimum requires horizontal scrolling.
  Retain this layout after reordering, detaching and reattaching.
- In a detached terminal, Reattach to main window must appear in the first
  context menu immediately below Show/Hide status bar, outside the Tab submenu.
- The connections list background must match the surrounding sidebar in light
  and dark appearance. Selection must highlight only the icon/title block with
  slightly rounded corners and space before/after its content, not the whole
  row. Check short/ellipsized long names and keyboard selection changes.
- Drag a tab and pause over another tab to reveal it while the strip order
  stays fixed. Check that the visible destination tab receives the same green
  highlight as during a pane drag and loses it after the drag. Drop on the
  strip to reorder, or move into the terminal and drop on the highlighted
  half to merge. Check each edge and cancel an
  in-progress drag. The private drag ID must never reach terminal input.
- Merge a tab with nested splits into a pane of another split tab. Check
  divider proportions, focus, existing shell state, and exit or disconnect
  of an individual moved pane. Verify workspace layout capture and the pane
  limit when merging. Leave a third tab open and switch between the remaining
  tabs after the merge. The green destination highlight must stay cleared.
- Drag an attached pane by its status bar and hover another tab in the main window
  until it opens. Only the visible destination tab must have a green drag
  highlight, and after the drop it must retain the normal selected style
  if more than one tab remains. Switch away and back to verify that the
  green destination highlight stays cleared. Over a destination pane, check
  that each of its four edges uses the same green half-pane preview as a whole-tab drag
  and inserts the pane on that edge. Repeat with several splits. Release
  over the tab label or cancel with Escape: the source pane must stay in
  place, the original tab should be selected, and the preview must clear.
  Verify attached panes still drag from the status text, timer and empty space.
  Detach and reattach one, then repeat the same full-bar drag after reattachment.
  Only an independently detached pane uses the connection dot exclusively for docking.
  Verify menu and button activation with both pointer and keyboard. Repeat with the
  original pane, a nested split, and a single-pane tab. Check that the same
  shell and output survive, the source layout fills the gap, the last pane
  removes its old tab, and a full tab does not accept a drop.
  In a mixed SSH tab, open SCP and SFTP from separate panes. Move one pane
  and confirm that closing each tab cancels only the transfer or explorer
  owned by that tab. Repeat with both add-ons disabled and check shutdown.
- Minimize a live split using the minimize icon in its status bar. Its
  sibling fills the available space and the tab shows the grid with the
  minimized count, even if it is the only tab. Activate a row to restore the
  same terminal and divider. Repeat with nested splits and two minimized
  panes. Verify the last visible pane cannot be minimized, and closing or
  moving the last visible pane restores a surviving minimized pane.
- Drag a minimized row from the grid menu to a visible pane in its own tab.
  Repeat with another tab by hovering its label before moving over its panes.
  The grid menu must close when dragging starts. Move across several edges
  and panes before releasing. The green preview must follow the pointer, and
  the same terminal must appear at the final edge with the minimized count
  reduced. A full tab may receive its own minimized panes, but it must reject
  a pane from another tab. After Escape or a rejected drop the original
  terminal must remain minimized and the preview must clear. Immediately
  reopen the grid and drag the same row again. Repeat several times, moving
  across multiple edges before each cancellation. Each new drag must start
  immediately, the final drop must move the same terminal, and the console
  must remain free of GTK drop-target warnings and criticals. Check on GNOME
  Wayland, including keyboard activation of a row, detaching a tab with
  minimized panes, and closing the owning tab.
- With at least twelve tabs overflowing a narrow window, drag one repeatedly
  across the visible tabs, pause at both strip edges to scroll, leave the header
  and return, then drop. Repeat in both directions without GTK aborts. Scrolling
  must stop on leaving, ending, dropping or closing the dragged tab. Stale
  asynchronous drops must not move closed/detached sessions or override a newer
  drag. Check final order, selected session and content. Intermediate movement
  must not refresh the overflow list; reopen it to verify the committed order.
- Drag logic must keep tab order, Ctrl+PageUp/Ctrl+PageDown navigation, and close-next-focus behavior aligned with the visual tab order.
- Right-click tab actions must keep working: duplicate, detach, and rename.
- On Wayland, detach a tab with live nested splits from its context menu.
  On a desktop that accepts the drop, repeat by dragging the tab to the
  desktop. The new window must retain its title bar, split arrangement, and
  output.
  Cancel with Escape and try an invalid drop in Termia. Check that the tab
  stays attached and that ordinary tab reorder and merge still work.
- Choose Detach pane from the three-dot menu of a live terminal, using both
  the pointer and keyboard. Repeat on Wayland with Desktop Icons NG enabled.
  With several panes the sibling must stay in the tab. With only one pane
  the original tab must leave the main window. The same shell must remain
  active, and inactive or already detached panes must hide the action.
  Where the desktop accepts drops, also detach both kinds of pane by
  dragging them there.
- Verify that the detached pane has no title bar. Move it from the status text,
  timer and empty area of its status bar. Check edge and corner resizing, the green outline
  pulse, and the minimize, maximize/restore, and close controls in its status
  bar. To re-dock, drag from the connection dot, hover a main-window tab, and
  drop on its highlighted split edge. Verify the same shell and output move
  into the tab, the detached window closes, and SCP or SFTP follows the pane.
  Check SFTP diagnostics and cancellation in the destination tab. Repeat
  with Escape, a full target, and SSH add-ons disabled. On GNOME Wayland with
  Desktop Icons NG, verify that detaching and reattaching through the menus
  remain available regardless of whether the desktop accepts a drop.
- In a detached window, activate Reattach to main window directly from the
  terminal context menu. For an individually detached split, also try the
  status-bar options menu. Reattaching through a menu returns the same live
  session to the main tab strip as a tab.
- In GNOME Wayland, resize a floating detached split and fold its content using
  the status-bar button. With GTK animations enabled, the bottom edge should
  rise smoothly toward the bar and descend smoothly when restoring. Reverse
  both movements with the button and check for jumps. Change focus and try
  restoring or re-docking before it ends. Verify the restored pane remains
  visible at its original height when floating. With animations disabled,
  folding and restoring should appear immediate. The window must shrink to its controls without a blank
  terminal area. Try resizing the folded window from its bottom edge and a
  corner. Its size must stay fixed while its status bar still allows moving
  it. Compare the three control positions before and after folding in two
  themes. Maximize should remain visible but disabled while folded, including
  on double-clicking the window handle. Check minimize and close still work.
  Unfold it, verify native maximize and restore, resize both dimensions and
  repeat the fold/unfold cycle. Re-dock and verify the window controls disappear
  from the attached pane.
  Restore by keyboard and verify the previous height, shell,
  scrollback and input lock. Leave the first split folded, focus a second
  detached split, and fold it too. Both windows must stay compact when they
  lose focus, with no blank area below either status bar. Unfold both and
  check their original heights, including a height set by dragging a window
  edge. With status-bar visibility
  and its reveal preference disabled, verify the detached bar can still be
  revealed and the folded content can always be restored. Try maximizing and
  tiling before and after folding. Re-dock a folded split by menu and by drag,
  and verify it arrives visible with any active transfers. Cancel a drag and
  try a full destination. Both must leave the source folded and recoverable.
  Check native minimize, maximize and close, including canceling close.
- The close button must only close the intended tab and must not make accidental closure too easy.
- Closing a tab must focus the terminal in the next active tab when one exists.
- Closing a detached window follows the terminal-close flow. Confirming it
  closes only that session, and canceling it leaves the detached window open.
  If a termination request fails, retain the window or tab, its transfers, and
  the process identity so closing can be retried.
- The global 40-tab limit must count detached tabs and reject individual or
  batched openings before starting any terminal process; closing a tab must
  immediately restore one available slot.
- Application notifications must appear in a visible temporary overlay and
  hide automatically without blocking terminal input.
  In Light, Dark, System and Retron, check the 75%-opaque background over
  terminal output: text and icons must retain their own opacity, remain
  readable, and severity borders must remain visible.
- Notifications triggered while the overlay is visible must remain grouped in
  arrival order, including repeated messages, and each new message must restart
  the hide timer instead of replacing earlier feedback.
- Duplicating an SSH tab must open a new SSH connection to the same server.
- Duplicating a local terminal tab must use the same local-terminal startup path as opening a new local terminal, including prompt settings.

### Terminal Sessions

- Local terminals must start in the user's home directory unless a future setting explicitly changes it.
- Local terminal prompt customization must apply to newly opened and duplicated local terminals.
- Start a local terminal profile with a startup command, then exit its shell before
  the command is sent and quickly restart the same pane. Verify the replacement
  shell receives only its own startup command, once. Repeat in a split pane.
- SSH sessions must not send commands automatically unless a non-empty startup
  command was saved for that server. Run it only after SSH authentication, never
  into a password or host-key prompt, and keep the session interactive after it
  finishes. Verify normal, split, duplicated, restored, and reconnected sessions.
- Command snippets must be stored locally and run only after explicit selection,
  variable entry when required, and confirmation of the final preview. Their
  command text and variable values must never be written to debug logs.
- Category buttons and Create snippet use regular button styling (neither
  uses suggested-action highlighting). The snippet list, command preview and
  command editor use native scroller frames; the category scroller does not
  gain a frame. Existing Retron content-frame styling remains applicable.
- Snippet management must open with three visible columns: compact categories
  with counts, a snippet list, and a read-only command preview. The preview and
  Edit/Duplicate/Delete actions must remain empty or disabled until a snippet
  is selected. Category rows must remain uniformly sized, including long names
  and empty categories. Selecting a category filters the list; typing in search
  must search across all categories, even after a category was selected.
  Its default size is 900 × 560 logical px; all three columns and their actions must fit in every UI
  language. Manual resizing and returning from the editor must preserve the
  user's chosen manager size.
  New and edited snippet names allow at most 30 characters. Preserve longer
  stored names on loading and opening the editor; require shortening before
  saving. Long preview titles must wrap within the column without widening the window.
  Search spans the top alone; Manage categories appears above the category
  column, Create snippet above the list, and a modest Command preview label
  above the read-only preview. The selection hint appears beneath the list
  until a snippet is selected, including below No matching snippets when the
  list is empty. A category-filtered list shows snippet names only; global
  search and the execution picker retain
  category-qualified names. Category creation from the editor remains available.
  Adding from a category must preselect it, and uncategorized snippets must
  remain selectable even when other categories exist. Category management must
  preserve empty categories, rename all contained snippets, duplicate them
  with new IDs, and move them to Uncategorized on confirmed deletion. The
  category-management page must have no repeated heading; All categories
  remains at the top of the manager's category filter, while Back to snippets
  and Cancel return to the three-column snippet manager. Category management
  must place Add, Rename, Duplicate, and Delete directly below Back to snippets,
  with Cancel alone at the bottom right. It must show uniform icon tiles with
  names and snippet counts (including zero) in 170 × 112 logical px frames.
  Resizing the window must not change those frame dimensions. The grid uses as
  many columns as fit and wraps onto additional rows when the window narrows.
  Selecting a tile enables Rename, Duplicate, and Delete. Create snippet must
  align with the left edge of the snippet list.
  The selected highlight must follow the rounded tile rather than the square
  outer cell, while keyboard focus remains visible in light and dark themes.
- Snippet variable values must be shell-quoted as individual arguments, and a
  snippet selected in the execution search must advance to its preview with
  Enter. Enter in a variable field must open the preview without sending;
  Enter on the focused preview action must send once. Reopening the picker
  must restore the selection action, with no sending when no item is selected.
  Closing or cancelling the picker must disable its default action.
  Group-scoped snippets must apply to servers in that group and its nested
  subgroups. Invalid or deleted scope targets must never broaden a snippet to
  global availability.
- Snippet shortcuts must use the same assignment in the editor and keyboard
  preferences, retain the compact editor, and reject conflicts or stale edits
  from another window. Require Ctrl, Alt, or Super; ordinary typing and
  unmodified function keys must continue to reach the terminal. Reset defaults
  clears snippet shortcuts; cancelling either form must preserve assignments.
  Shortcuts apply only to a focused, connected, active terminal pane within
  the snippet's scope, including splits and detached windows. Variables and
  final preview confirmation remain mandatory; pressing the shortcut alone
  must never send a command. Recheck availability before sending if the
  snippet or its target was removed while the preview was open. Renaming
  preserves assignments, duplication does not copy them, and deleting a
  snippet or its scope target removes its assignment. Locked/read-only guards
  must protect edits, and locked credentials must prevent shortcut execution.
- Repeatedly opening, cancelling, and reusing snippet management and execution
  flows must reuse their existing windows and remain responsive during window
  resizing; these flows must not accumulate top-level GTK surfaces.
- Creating, editing, or duplicating a snippet must open a compact, resizable
  editor (600 × 560 logical px by default) with compact category, scope, and
  target selectors. Long labels must not widen the window. The command field
  must retain useful editing space, including while creating a category.
  Saving, cancelling, or closing and reopening must restore the manager's
  previous size, including a size chosen manually by the user.
- The snippet manager must use a standard independent GTK window: opening it
  must leave the main window and terminal sessions usable. Closing it with the
  window controls or its Close button must hide the reusable window; reopening
  must restore the manager view without creating another surface. The execution
  picker must be independent and allow use of other windows. A preview must
  remain bound to its original terminal process even after switching tabs.
  Disconnect and reconnect the original pane while the preview is open and
  verify Send refuses the replacement process and shows the error in the
  preview even when the main window is hidden. Shutdown destroys both snippet
  windows. In category management the name field and buttons appear under
  the category actions and above the category list.
- SSH fingerprint prompts must remain visible and interactive in the terminal.
- Known-host inspection must prefer the configured endpoint (`host` on port 22
  or `[host]:port` otherwise), then mirror OpenSSH's non-standard-port fallback
  to `host` without modifying any known_hosts file. A genuinely unknown host
  must still show the interactive fingerprint prompt.
- Starting a password-backed SSH connection or SCP transfer must leave the
  interface responsive while the SSH known-host lookup completes.
- `Send files to server` must open its selector from both a saved server's
  sidebar context menu and a terminal context menu; the latter must use its
  owning main or detached window, and cancelling either selector must be safe.
- When SCP targets an unknown endpoint, it must show an explicit dialog with
  host, port, key type, and SHA-256 fingerprint. Accepting must save the key
  only after confirmation and continue the transfer; cancelling must leave
  known_hosts unchanged. The flow must work from both sidebar and terminal
  context actions.
- When no saved password is available, SCP must suppress system SSH_ASKPASS,
  try public-key authentication first, and show one native Termia password
  dialog only when key authentication fails. The entered password must be
  reused for preparation and copying without being logged or persisted.
- After local file selection, SCP must prompt for a per-transfer absolute remote
  destination defaulting to `/tmp/.termia`; invalid, relative, control-character,
  and parent-traversal paths must not start host inspection or a child process.
- SCP must only verify that the remote destination already exists and is a
  directory; it must never create a missing destination as an implicit side
  effect of sending files. Its remote `test -d` command must remain compatible
  with shell builtins and safely quote the absolute destination operand.
- Remote destinations containing spaces or shell metacharacters must remain one
  argument, must not gain literal shell-quote characters in SFTP-mode SCP, and
  must never execute as shell syntax. Transfer failures must safely identify
  whether remote preparation or file copying failed without exposing raw output.
- Cancelling an SCP transfer, closing its progress window, closing its owning
  detached window, or closing Termia must stop the isolated transfer process
  tree without starting a later phase, emitting duplicate outcomes, or leaving
  `sshpass`, `ssh`, `scp`, or `setsid` descendants behind.
- An SCP transfer started from a terminal belongs to that terminal session, not
  its current window: detaching the tab and then closing it, or closing the tab
  while still attached, must cancel the transfer and close its progress dialog.
- SCP diagnostics may record only lifecycle phase and outcome; they must not
  contain passwords, server identities, usernames, or selected paths.
- Failed SSH connections must leave the tab usable and show the reconnect prompt.
- With disconnect confirmation enabled, fail the original SSH pane and request
  tab closure. Cancel and check the other panes are still running. In an
  isolated launch test, verify only automatic authentication receives the
  synthetic saved password, both in the original pane and in splits.
- Let a tab close while its split selector is open. Accept the stale selection
  and check no child starts. In a separate split, run `exit 1` in the original
  local pane and close it independently. Verify its sibling stays usable.
- Clone a saved SSH connection with a grid layout and check the clone retains
  the layout after restarting.
- With automatic tab closure disabled, manually end the only local/SSH
  terminal. After its child exits, the menu and status-bar button must offer
  Open terminal / Connect and start exactly one new process in the same pane.
  Repeat using a named local profile and the last remaining pane from a split.
  Local states must read Starting / Running / Finished in EN/ES/CA; local
  active actions and confirmation must say End terminal, not Disconnect.
  Repeated cycles must retain output and not duplicate exit accounting.
  During termination, reopening must not start another process. Cancelling
  SSH startup and reopening must ignore the old host-key lookup callback.
  With automatic tab closure enabled, disconnect must still close the tab.
  Disconnecting a pane with siblings must still remove only that pane.
- The reconnect prompt must be readable on both light and dark terminal backgrounds.
- Pressing Enter on a failed SSH tab must reconnect to the same server.
- Reconnecting the original SSH pane must preserve its tab, detached window,
  sibling process identities, nested split sizes and unrelated transfers.
  Repeat with the server unavailable and then available; retry a failed original
  local terminal without replacing the tab. Each attempt must produce only one
  history/statistics result and one effective timer per pane, including retries
  before an older timer's next tick. Closing during pending startup must prevent
  a late child spawn; final shutdown must still clean up all managed processes.
- With the startup local-terminal preference enabled, cancelling the
  encrypted-connections unlock dialog must open exactly one generic local
  terminal in writable and read-only instances; disabling the preference must
  open none, and a successful unlock must not create a duplicate.
- Exiting an SSH session with `exit` must only close the tab when the relevant preference is enabled, and only after the last terminal in the tab has exited with no split panes remaining.
- An SSH shell that exits after a failed or cancelled remote command (for
  example, cancelling `sudo` and then running `exit`) must follow the same
  clean-close behavior. OpenSSH transport/authentication failures (exit status
  `255`) and signalled SSH children must instead retain the reconnect prompt.
- Exiting a local shell must follow the configured local terminal close behavior.
- Exiting a split shell with `exit` must remove only that split pane and keep sibling panes usable.
- Every split pane must retain its own SSH or local-profile identity, process,
  status bar, reconnect state, history entry, statistics, and context actions.
- Retry the same failed local and SSH split at least three times. Each exit
  must produce exactly one history result, statistics notification and reconnect
  transition. An extra exit for an inactive or removed pane must be ignored;
  sibling panes and the managed-process cleanup path must remain unaffected.
- Disconnecting one pane must terminate only its managed process; closing the
  tab or Termia must terminate all pane processes.
- In a local terminal, replace the shell with a test process whose child runs
  in a separate process group and ignores SIGTERM and SIGHUP. Disconnect the
  pane or close its tab. After the 500 ms forced-cleanup grace period, both
  processes must have stopped even if the VTE leader exited first. Unrelated
  terminals must remain running.
- Explicitly disconnecting the original/first pane of a multi-pane local or SSH
  tab must remove and collapse that pane just like any later split, keep sibling
  panes usable, and clear its process identity so detached-window, tab, and
  application shutdown never signal the completed process again.
- Closing an original/first pane that is waiting to reconnect must remove only
  that pane while any connected or failed sibling remains; the whole tab closes
  only when its final pane is closed.
- Directional split actions must duplicate the selected pane, while `Open
  connection in split…` must allow a different saved SSH or local-terminal
  profile and enforce the 16-pane limit. Its connection selector must filter
  saved SSH and local profiles by their useful details and support `Up`,
  `Down`, and `Enter` from the search field.
- When close-on-exit is enabled, a split tab must close after the last pane exits regardless of whether the original terminal or a split exits last.
- Closing Termia must terminate every process group in the isolated VTE session for active SSH, local-terminal, and split-pane sessions without signalling unrelated processes.
- In an isolated VTE session, let its leader exit normally while a synthetic
  child in a separate process group remains. Verify that Termia cleans up the
  child and leaves a separate unrelated session running. Repeat with pidfd
  unavailable to exercise the waitid fallback.
- In repeated terminal open/close cycles, verify that the host releases the
  identities of exited processes without waiting for application shutdown.
  A live descendant must remain tracked until it exits.
- Close Termia while terminal leaders have exited but captured child processes
  remain. Cleanup must use the captured process birth identities, terminate the
  remaining owned groups, and avoid signalling a process that reused a PID or
  session ID. Once all processes are gone, terminal-exit callbacks and expired
  uncertain identities must not produce a false 30-second shutdown timeout.
- With session restoration enabled, reorder tabs, detach one, then close and
  reopen Termia. Verify that restoration follows the visible order and appends
  detached tabs. Repeat with 32, 33 and 40 tabs, including nested splits, and
  verify the snapshot keeps each layout. A larger snapshot must restore only
  the tabs that fit and report how many were skipped.
- Inject a write failure when saving the sidebar or the session snapshot at
  shutdown. Verify that Termia reports the failed save, cleans up processes and
  transfers, and exits. A failed snapshot replacement must preserve the previous
  saved session.
- Close Termia with SCP and SFTP cleanup pending. Shutdown must wait for
  verified completion or a bounded deadline, then report failed or timed-out
  cleanup as unverified rather than successful. Repeat with SFTP disabled and
  confirm ordinary SSH shutdown remains functional.
- In a local synthetic SCP subprocess, drain large stdout and stderr streams.
  Verify that stderr retains a bounded tail, authentication failure is detected
  across read boundaries, and cancelling an active reader stops the operation.
- Cancel SCP immediately after launch, including before its isolated session
  identity was initially captured. Cleanup must retain the refreshed identity
  and stay pending while its captured children remain after the leader exits.

### Focus and Keyboard

- Double-click a saved local profile, wait for the shell prompt and type
  without clicking inside the terminal. Input must reach that shell, with no
  existing tabs and with existing tabs, including repeated double-clicks.
  Enter in the shell must not reopen the profile from the sidebar. Preserve
  keyboard activation with Enter. Moving focus elsewhere before a deferred
  activation completes must cancel that pending activation.
- `Ctrl+PageUp` and `Ctrl+PageDown` must switch between tabs.
- After keyboard tab switching, focus must return to the terminal, not the tab label.
- After closing a session, focus must move to the active terminal automatically.
- Terminal shortcuts such as font size increase/decrease must not break normal terminal input unexpectedly.
- Open Keyboard Shortcuts and type in a terminal while leaving it open. Confirm
  it is independent, non-modal and resizable, with complete long combinations
  visible in its buttons without stretching them across the available space.
  Check EN/ES/CA, small screens and light/dark.
  Capture, clear, restore defaults and cancel must preserve existing behavior;
  Save applies valid changes and still rejects duplicates and stale edits.
  Returning to a terminal during capture must cancel capture without changing
  the shortcut. Close Termia and confirm no shortcut window remains. Check that
  the snippet editor retains its compact shortcut control.
- `Ctrl+F` must show the server sidebar, focus the server filter, select its current text, and not reach an embedded terminal.
- `Ctrl+Shift+B` must toggle the server sidebar without changing the `Ctrl+F` behavior.
- `F10` must open and close the main menu. Other unmodified function keys, including `F6`, must still reach the embedded terminal.
- Main-menu Import/Export must open beside the main menu, retain its existing
  actions and write guards, and support pointer and keyboard navigation. Closing
  and reopening the menu must leave that submenu closed.
- `Ctrl+Shift+T` must open a new local terminal without changing the existing tab-navigation shortcuts.
- `Ctrl+F6` and `Ctrl+Shift+F6` must cycle focus forward and backward through the visible server list, tab bar, and active terminal, skipping unavailable regions.
- In horizontal, vertical, nested, and 2x2 split layouts, use the configured
  `Ctrl+Shift+Arrow` defaults to move to the nearest pane in each visual direction.
  At an outer edge or in a single terminal, focus must stay put and the key must
  reach the terminal. Custom shortcuts must follow the same rule; disabled
  shortcuts must pass through. In tmux with its default prefix, use `Ctrl+B`,
  then `Ctrl+Arrow` to resize a tmux pane by one cell without moving Termia focus.
- With synthetic old settings, confirm old `Ctrl+Arrow` defaults migrate once
  to `Ctrl+Shift+Arrow`; custom/disabled bindings and occupied destinations are
  preserved. Save/restart and confirm deliberately reassigned old shortcuts
  are not migrated again. Read-only loading must not rewrite settings.
- After selecting a visible server-list item, `Up`, `Down`, `Home`, `End`, and `Enter` must navigate or activate visible groups, servers, favorites, recent servers, and local terminal profiles. Keyboard navigation must scroll just enough to keep the selected item visible. These keys must still reach the VTE while a terminal has focus.
- The selected group, subgroup, or server must use a single consistent sidebar selection highlight; selecting a new item must clear the previous highlight. Starting navigation from the server filter must focus the selected row, GTK expander focus must not create a second selector, and `Up` must never leave the list for the sidebar action buttons while an earlier visible row exists. GTK must automatically scroll the focused row into view, while terminal focus must keep sidebar navigation disabled.
- Type a server query and immediately press Down before the search delay
  expires. Wait, then press Enter: exactly the selected connection must open
  and its terminal must receive focus. Repeat with changing queries, existing
  tabs, and the same server in Recent, Favorites and its ordinary group.
- In the native connections tree, use GTK disclosure keys (`Shift+Right`,
  `Shift+Left`, `+`, and `-`) and pointer disclosure on nested groups. Collapsing
  a parent must retain its children's expansion preferences. Search must reveal
  matching descendants without changing expansion preferences. Allow manual
  folding while filtering; clearing search must restore the previous state.
  Expand/collapse all must include hidden
  descendants. Keep workspace, local, Recent, Favorites, and Ungrouped sections.
- Scroll a large connection list until rows are recycled. Open server and group
  context menus on a different selection and verify the clicked identity.
  Rebuild/filter the tree during a pending private drag: stale row targets and
  delayed menu openings must be rejected, including read-only/locked guards.
- Dragging a saved server from its regular sidebar row onto a group, subgroup,
  or Ungrouped must change only its saved group assignment. Ungrouped remains
  visible as a drop target when empty. Reject invalid, unchanged, external,
  read-only, and locked drops. The server filter must reject these drags
  without inserting the server ID as search text. Do not launch a connection or
  disturb open sessions, favorites, history, workspace references, keyboard
  navigation, existing click/context-menu behavior, group expansion, or scroll.
  Group-scoped snippet availability follows the server's new group.

### Context Menus and Popovers

- Right-click on servers, groups, terminals, and tabs must show context menus at the expected location.
- Select a saved connection, then right-click a different connection or a local
  terminal profile. Hold the button briefly. On release the sidebar menu must
  open at the click position and act on the clicked item without a GTK
  `Broken accounting of active state` warning.
- The terminal-tab context menu must anchor to the right-click position within
  the tab, including after horizontal tab-strip scrolling. Check the left,
  middle, and right of tabs and near window/screen edges; GTK may adjust the
  popup to keep it accessible. Duplicate, Move to new window, and Rename must
  target the clicked tab even when another tab is active. Dismiss/reopen the
  menu repeatedly and confirm no stale popup remains; if the target closes or
  detaches before dispatch, its pending action must do nothing.
- Note tabs offer Rename note, Delete note, Clone note, Save note and Close tab.
  Save, Clone and Delete activate the clicked tab before using existing flows;
  a failed previous save must prevent changing the target. Close acts directly
  on the clicked tab. Unsaved drafts disable Clone and Delete; read-only or
  locked storage disables mutations while retaining Close. Revalidate pending
  targets and permissions after popup dismissal. The editor has no Save,
  Delete or Close buttons; saved status and modification time remain visible.
- The note-tab context menu must follow the right-click position and rename
  the clicked saved note or draft even when another tab is active. Rename must
  be disabled for read-only or locked storage. Dismiss/reopen with Escape and
  activate Rename by mouse and keyboard; preserve draft content and focus in
  the rename dialog. Closing or replacing the target, closing Notes, or losing
  write access before deferred dispatch must not open a stale rename dialog.
  Saving or cancelling Rename must leave Notes usable; reopen the menu on
  another tab without GTK warnings or crashes. Reuse one hidden popup and
  release it when the Notes workspace shuts down.
- Opening dialogs from popovers must close or defer the popover first to avoid GTK grabbing-popup hangs.
- The saved-note list menu must offer Edit, Rename, Clone, Properties and
  Delete at the click position, preserving the target if selection rebuilds
  its row. Only Properties is enabled in read-only storage; locked storage
  disables every command. Recheck permissions and note identity before
  deferred dispatch. Exercise all actions on synthetic notes, cancel deletion,
  rename/save/reopen, and hide/show or filter the list; no stale row, popup or
  dialog may survive. Notes owns and reuses the popup until workspace shutdown.
- Context menus must not cause sidebar scroll jumps or horizontal scroll movement.
- Note category menus must use native GTK entries for Rename, Duplicate and
  Delete in the clicked category's Personal/server scope. Check right-click
  anchoring and keyboard opening with Menu or Shift+F10, Escape and reopening.
  Read-only or locked storage disables all three actions. A pending command
  must be rejected if its category disappears, permissions change, Notes closes
  or the list panel is removed. Rebuilding the tree must preserve a valid
  scoped target. Cancel and save category dialogs, then reopen the reusable
  menu without GTK warnings; release it only at workspace shutdown.
- Context menu actions must operate on the selected/right-clicked item, not a stale selection.
- The terminal context menu must show `Show session status bar` when the
  selected pane bar is hidden and `Hide session status bar` when it is visible;
  toggling it must not change sibling panes or the global default.
- Terminal context menus must keep the translated `Split` submenu above the `Tab` submenu, with a visual separator before the split actions.
- Terminal context-menu submenus must share the same hover behavior: open on pointer movement over the submenu row, stay usable while moving into the submenu panel, close when leaving the row and panel, and never close the whole terminal menu unexpectedly.
- Terminal menus must use native nested GTK menu models. The shared leave
  controller must close only the child submenu when the pointer leaves both
  its entry and its panel; the main menu must remain usable. After opening
  `Split` and `Tab` without selecting an action, click the terminal background:
  the menu must disappear and a further click must reach the terminal. Repeat
  after reopening the menu and with `Escape`. Cancel a dialog
  and reopen a submenu, including from detached windows and non-active split
  panes. Removed/replaced panes, closed sessions and shutdown must reject any
  pending command. Optional SFTP, statistics and snippet entries must follow
  their injected callbacks; server actions must resolve the current server.
- Local-terminal profile and saved-workspace menus must retain their existing
  action order, read-only restrictions and the clicked saved object. Recheck
  object existence and permissions before delayed dispatch. Exercise all
  commands on synthetic objects, including workspace deletion cancellation,
  repeated reopening after list rebuilds and switching between menu kinds.
- The native tab overflow menu must retain visual tab order and full long
  titles, wrapping them within the popup and indicating the active session.
  Selecting a removed or detached session from an older popup must do nothing.

### Server Tree

- Compare valid drag destinations in the server tree and Notes tree under the
  same theme: both use the theme selection color at 24% opacity, a 1px inset
  outline and 4px corners. Both destination containers retain 2px vertical and
  6px horizontal padding even outside a drag, keeping the outline away from
  their contents without resizing when highlighted. Check that the highlight clears on leaving the
  destination, cancelling, dropping, and rebuilding/recycling Notes rows.
  Include note-to-category and category-to-category/scope moves; preserve
  existing acceptance rules and check Light, Dark, System and Retron.

- Server, Favorite and Recent connection menus must share native GTK entries
  anchored to the click. Preserve favorite toggling, Connect, View notes, Edit,
  Clone, Send files, optional Browse files (SFTP), and Delete on the clicked
  server. In read-only mode disable only mutations; locked storage rejects all
  commands. Recheck the server, permissions, shutdown state and optional SFTP
  availability before dispatch. Escape/reopen and opening a dialog must leave
  the reusable menu and sidebar scroll position intact across row rebuilds.
  Group and workspace menus retain their existing behavior.
  Open Delete connection from a regular connection, Favorites and Recent, with
  a different connection selected. The native alert must name the clicked connection.
  Cancel, Escape and Enter on the default Cancel button must keep it. Confirm
  Delete connection and verify only the named connection disappears from all
  sidebar views and the confirmation message names it. If access becomes
  read-only or locked while the alert is open, Delete connection
  must leave the saved connection intact. Check the dialog in EN/ES/CA.

- In the local terminal profile menu, Delete local terminal must name the
  clicked profile in the native alert. Cancel, Escape and Enter on the default
  Cancel button must keep the profile. Confirm Delete local terminal and verify
  only that profile disappears while any open terminal keeps running. If the
  profile disappears or storage becomes read-only or locked while the alert is
  open, confirmation must leave the other profiles intact. Check EN/ES/CA.

- The icon-only sidebar actions for creating a group, server, or local terminal
  and for expanding or collapsing all groups must expose their translated
  action tooltips. Write actions must show the read-only or locked-connections
  explanation only while disabled and restore their action tooltip when
  enabled again.
- Creation tooltips must distinguish opening an immediate local terminal from
  creating an SSH connection or a reusable local-terminal profile.
- Groups and subgroups must preserve expanded/collapsed state when editing servers or refreshing the list.
- Group and subgroup context menus must use native GTK entries for Start,
  New subgroup, Edit and Delete, anchored to the click. Start must retain the
  current descendant-server selection, tab-capacity checks and confirmation
  above ten connections. Read-only storage allows Start but disables mutations;
  locked storage disables all commands. Revalidate the group and permissions
  before deferred dispatch. Cancel and accept dialogs using synthetic groups,
  preserve unrelated groups, and reopen after tree rebuilds without stale
  targets or scrolling jumps. Switching between server and group menus must
  keep their targets and cached popups independent until window destruction.
- The server tree must not jump to the top when selecting or right-clicking entries.
- Filtering must include matching servers, groups, and subgroups.
- Group server counts must include servers inside subgroups.
- Servers should display only their name in the tree, with connection details in the tooltip.

### Configuration and Data

- Existing combined `connections.json` files must migrate application and
  terminal settings into `settings.json` without losing data. New plain
  `data.json` writes contain connection data, local terminals, workspaces,
  snippets and terminal appearances. Keep preferences in `settings.json`.
- Open Security on plain and encrypted profiles. Only plain text and encryption
  should appear, with encryption recommended and the current mode selected.
- Reopen a synthetic obfuscated profile. Verify the legacy option is selected,
  cancellation keeps it active, and groups, servers, passwords, private key
  paths and notes survive. From separate copies, save each other mode, restart
  and verify that obfuscation is no longer offered.
- Import an obfuscated connection file into each mode. Reopen and verify the
  destination mode and any existing master password still apply.
- Interrupt a storage mode change before each file replacement and before
  confirmation. A read-only instance must leave recovery pending. On writable
  restart, verify the original connections, notes and settings are restored.
  Files that were absent before the change must remain absent.
- Encrypted connection storage must require a master password on startup, preserve groups, servers, passwords, and private key paths after unlock, allow canceling activation before setting a password, and never silently recover data if the master password is lost.
- Changing an encrypted profile's master password must verify the current
  password and re-encrypt both connections and notes. The new password must
  unlock both files and the old password must unlock neither. Cancelling,
  entering a wrong current password, or failing either file write must preserve
  both original files; read-only instances must reject the action. Interrupt
  the change before each profile replacement and before confirmation. Reopen
  the profile and verify the previous password unlocks both original files.
  A secondary read-only instance must leave pending recovery untouched.
- The startup master-password prompt must be an in-window modal layer rather
  than a separate desktop window, so it always stays inside Termia on single-
  and multi-monitor desktops and blocks the underlying controls until it is
  unlocked or cancelled. Window-management actions must remain available so
  the locked window can still be moved, minimized, maximized, or closed.
- The startup unlock panel must apply the shared action-row insets only once:
  Cancel/Unlock use 16 px bottom/right insets and 8 px between buttons. Keep
  form padding separate, retain the error-message row when empty, and render
  its text with the normal theme foreground rather than the red error class.
  Check readability in light/dark themes, failed and successful unlock, Enter,
  Escape, cancellation, and focus without using real credentials in tests.
- Import/export configuration must preserve groups, subgroups, servers, SSH user, port, host, password, and private key path where available.
- Importing Asbru configuration must not add unwanted suffixes such as `- copy`.
- Launching a second Termia process must open a separate window and leave the new instance in read-only mode instead of writing shared config files concurrently.
- On writable startup, unfinished history records from an earlier Termia process must be finalized as interrupted; a read-only secondary instance must leave them unchanged.
- A healthy read-only instance must allow connections and configuration
  export while blocking edits, imports, clears, preference saves and
  statistics writes.
- In English, Spanish and Catalan, verify that clearing configuration names
  appearance profiles, snippets and their categories and defaults to Cancel.
  Cancel must preserve the data. Confirming must remove even unassigned
  appearance profiles and retain notes.
- Passwords are currently stored in the JSON file by explicit project decision; warnings and documentation must remain accurate until storage changes.
- Security preferences must clearly warn before enabling encryption that Termia will ask for the master password on every startup and that lost master passwords cannot be recovered.

### Notes

- Install the Notes package manually in an isolated profile, enable it in
  Add-ons and save. Check the launcher and both the personal and server menus.
  Confirm the commands disappear on disable or removal and that reinstalling
  and enabling Notes restores access to the existing notes.
- With a save error and an unfinished draft, try disabling Notes and quitting
  Termia. Verify both operations preserve the draft and can be retried after
  the save error is corrected.

- Open Tools → Notes in System/Light/Dark/Retron and EN/ES/CA. Confirm
  the existing manager is reused, with its sidebar hidden before presentation
  on every invocation, including the main-menu and server-context paths.
  Reveal and resize the sidebar, invoke management again and reveal it once
  more: preserve its width, editor tabs, autosave and scope. Merely switching
  focus must not hide a manually revealed sidebar. Recheck locked/read-only
  profiles and failed editor saves; no pending text may be lost.

- In the native Notes tree, use pointer and keyboard disclosure on personal,
  server, and nested category rows. Select and open saved notes and drafts;
  with one note open and selected, right-click a different note. Repeat across
  Personal and server scopes, after scrolling and rebuilding the list. Right-click
  a category too.
  The menu must act on the visible target, and selection must follow GTK rows.
- Drag a category into another in the same Personal/server scope, move its
  subtree to another parent, and drop it onto the scope header to return it
  to the root. Check indentation, drop highlighting, restart persistence,
  unchanged notes and open editors. Starting a drag must not first toggle or
  rebuild the source category row. Reject self, descendant, cross-scope,
  external, encrypted-locked, and read-only drops without mutation. Category
  drags must offer only the private format, never insert names or IDs into text.
- Rename a parent and check its children stay attached. Delete a group and
  check its children move up one level while its own notes become Uncategorized.
  Duplicate a nested group and check its own notes are copied beside it.
- Use Expand all / Collapse all above search with empty, large, personal,
  server, and nested trees. Keep selection, editor tabs, and drafts intact;
  both controls remain usable in read-only mode. Search must reveal matching
  notes and ancestors even after Collapse all; clearing search restores the
  chosen expansion state. Individual expanders remain usable.
- Load an existing schema 1/2 notes file and verify groups start at the root.
  On its first save, check the original backup is created before the schema 3
  replacement. Repeat with plain, obfuscated, encrypted, and read-only storage;
  verify a failed backup/write or an invalid hierarchy preserves original data.

- The notes toolbar must sit below the native `Gtk.Notebook` tabs and remain restorable from the
  notebook header toggle when hidden. Toolbar visibility must not move the notes list
  or search entry. Their vertical position stays fixed independently of the editor.
  When horizontal scrolling is needed, reserve space below the controls instead
  of covering them. Keep toolbar controls compact and list text slightly smaller.
- In Retron, verify the Notes tab container is transparent while individual tabs
  retain their active/inactive states. The toolbar toggle points up when visible
  and down when hidden, including after restart. Check the editor and toolbar's
  rounded borders at all four corners, with and without focus and at narrow
  window widths. Compare the tree, editor, toolbar, tabs, headerbar and outer
  frame: each uses the same 1px inset line (35% without focus, 50% with focus),
  10px corners and no exterior halo. Notes tabs must have all four corners
  rounded like connection tabs; selection and hover must not add a stronger
  border or halo. Scroll in both directions, change editor colors, switch
  to System/Light/Dark and back, and verify text, line numbers, selection,
  keyboard focus, tab reordering and autosave remain usable.
- Open Notes with its saved tree width (280px only when no preference exists),
  without a fixed search-entry minimum. Resize, hide/show, close/reopen Notes
  and restart Termia with the same profile: the width must be retained.
  Drag the Notes separator to zero and back without using the toggle button.
  Check that small widths are saved and read-only instances do not write them.
  In Retron, drag the 4px divider in both directions and hide/show the tree;
  its last width must be restored. Check that the toolbar has equal 8px gaps
  below the tabs and above the editor, including after hiding and
  restoring the toolbar. With the toolbar hidden, the tabs-to-editor gap must
  also be 8px. Restart with the toolbar hidden and verify that gap is retained.
  Resize the window and verify controls remain usable.
- Notes are plain text. Verify that typing and saving preserves Markdown-looking
  punctuation such as `**`, `#`, and backticks, along with Unicode, spaces, and
  line breaks. Existing note content must remain unchanged when opened and saved.
  Opening Notes must focus the active editor after the window is presented.
- The notes toolbar must contain only appearance controls and must not alter
  note text. Font family, size, foreground, background, line-number visibility,
  and toolbar visibility must remain persistent preferences across restart and
  unrelated preference changes. The editor defaults to a white foreground on
  `#001B33`; line numbers default on and use `#0065BF` on `#000D1A`. Existing
  custom editor colors must remain unchanged. Check the default colors with a
  fresh isolated profile before any appearance setting has been saved. In
  read-only instances, appearance changes may apply for that session but must
  not persist.
  In Light mode, focus the editor and verify the insertion cursor is white on
  the default dark background. Change the text color and verify the cursor
  follows it; repeat in Dark, System and Retron with contrasting custom colors.
  Drag each toolbar color button onto the note text: the color drop must be
  rejected without inserting text or producing GTK criticals or invalid-iterator
  warnings. Clicking either button must still open its chooser and apply the
  selected color. Verify ordinary text drag-and-drop within the editor and from
  another text field, copy/paste, and typing still work. Repeat with multiple
  note tabs, all appearance modes, and Ubuntu 24/26 GTK environments. External
  RGBA color drops must also be rejected; this does not disable the buttons'
  native drag behavior or modify other editors.
  The notes window must be an independent, modeless application window using
  the same standard GTK title controls as the main window, including theme
  colors, hover/pressed feedback, transitions, and desktop button order. Reopen
  it after minimizing and after closing it, via the main menu and a server
  context menu; it must regain focus without remaining minimized. Verify on
  Wayland that closing the server popover does not reclaim focus from Notes.
  Selecting the main window must allow it in front of Notes. Closing Notes
  must preserve its reusable workspace; closing Termia must save and destroy
  Notes through the existing shutdown path. Note-list titles must use normal
  font weight. Verify
  that line numbers align with logical lines while editing, wrapping, and
  scrolling; after pressing Enter, the new empty line must be numbered before
  any text is entered. Verify that the native GtkSourceView gutter changes width
  as the note crosses 9 and 99 lines, and that the toggle persists. Hide/restore
  the toolbar, restart and confirm preferences persist, and check keyboard
  navigation, narrow windows,
  light/dark themes, encrypted storage, and notes export/import with punctuation
  preserved literally.

- Notes and categories must persist in `notes.json`, separately from
  `data.json`. Changing connection storage mode must protect notes using
  the same selected mode and master password.
- The notes workspace must be modeless and reusable: keep it open while
  switching focus to and typing in an embedded or detached terminal.
- The notes window must provide normal minimize, maximize, and close controls.
- The notes writing area must remain visibly distinct from the surrounding
  workspace, with a readable background and border in both light and dark
  themes; text must not sit directly against the edge.
- Notes must autosave non-empty text changes without a separate autosave
  preference. A completely empty draft must not be persisted. If an existing
  note is emptied, its prior saved content must remain intact until an explicit
  non-empty edit is saved or the note is deleted.
- Keep the notes-list toggle and New note button,
  in that order, on the left side of the notes window title bar. Hiding the
  list must remove the pane and category button, while New note remains
  available; align the tab and editor left edges. Restoring the list must
  return it to its
  previous width and restore a small, visible inset beside the divider
  (about 6 px).
  Place the Add category icon above global search and the category-grouped note
  tree in the sidebar. Keep it aligned with the list toggle. Both New note and
  Add category must remain usable when no categories exist.
  Search must span all categories, and there must be no category filter
  dropdown. Keep search at a stable vertical position when toggling the toolbar,
  and keep the same 6 px inset on both sides of the list divider at the default
  and resized sidebar widths. Check both scopes omit transfer actions.
  Selecting the Servers root or expanding a category must not automatically
  select a note or populate the editor. Disable category/note creation at the
  Servers root with no server selected, and enable both when a server branch is
  selected. Preserve an explicit note selection during list refreshes.
  Server associations must remain intact when editing saved notes. In a
  read-only instance, opening
  a note must still allow reading
  and selecting its text without enabling edits.
- The sidebar must show a hierarchical tree: Personal contains personal
  categories; Servers contains servers with notes or saved categories, plus
  the currently selected server scope, with its categories and notes beneath
  it. Omit other servers without notes or categories. Server branches should start collapsed so
  large server collections do not flood the list; search must find servers by
  name as well as notes by title, body, or category. Selecting a server or
  personal category sets the creation scope without mixing categories. Scope
  changes preserve open tabs and drafts. Categories are scoped independently,
  so the same name can exist personally and on multiple servers. Show persistent
  empty categories only in their own scope; show Uncategorized when that scope
  has uncategorized notes or an active unsaved draft. Show each empty draft as a
  temporary New note row beneath its scope's Uncategorized category; do not
  persist it until it contains text. Category rows must expand/collapse and accept
  drag-and-drop; dropping updates only the note and its open tabs. Rows fit on
  one line; note rows show titles, while server rows identify their server.
  New note titles are numbered
  within the selected scope (New note, New note 2, etc.). Tabs show a
  personal/server icon; hovering or focusing a server-note
  tab identifies its server. Keep the notebook tabs and editor aligned when the
  sidebar is hidden. Tab close icons must appear inside the tab card and remain
  independently clickable.
- Note editors must support multiple open tabs. New note titles are numbered
  within their scope (“New note”, “New note 2”, and so on). The active tab
  must have a theme-derived highlighted background and retain GTK's blue
  selection underline; inactive tabs remain distinct and GTK keyboard focus
  remains visible. Tabs must be reorderable by
  dragging without changing note content or saved associations. Right-click an
  open tab and a note in the sidebar; each menu must offer Rename, and renaming
  must persist while updating all open tabs for the same note. Opening a note
  already in a tab
  must activate that tab rather than opening a duplicate. Switching tabs must
  preserve each note's title, content, category, server association, and dirty
  state; autosave and explicit Save must only affect the intended note. Closing
  an incomplete unsaved draft must require confirmation. Closing a clean tab
  using its close icon must close only that tab, including immediately after
  saving; closing a dirty tab must offer Save and close,
  Close without saving, and Keep editing. Switching between unsaved draft tabs
  when the persisted note list is empty must keep the newly selected editor
  visible without requiring a second click.
- Main-menu notes management must show the complete tree, with a search field
  wide enough for roughly 30 letters. Opening notes
  from a server must expand its tree branch. In the
  general view, omit servers without notes or saved categories; when opening a
  specific server with no notes, include that server and its active draft.
  Opening the hidden notes window must focus a new empty draft for the selected
  scope, or resume an existing draft for that scope without adding a duplicate.
  Re-presenting an already visible window must not add a draft; read-only
  instances must not create drafts. Empty drafts must remain unpersisted.
  Search belongs above the note tree in the sidebar, below the category button.
  New-note numbering
  must be independent in Personal and each server scope. Empty
  views must show a useful message instead of a disabled editor. Single-clicking
  a note must only select it; double-clicking opens its editor in a tab,
  activating an existing tab instead of duplicating it. Selecting another note
  must not replace or visually disagree with the active editor. Verify the idle
  workspace explains that double-click opens a note.
- Verify standalone notes and server-linked notes can be created, searched,
  edited, and deleted. Create a category with the button above search, then
  right-click its folder row to rename, duplicate, or delete it. The context
  menu must also open with Menu or Shift+F10 while the row button has focus.
  Uncategorized and Server notes must not have category-management menus.
  Existing categories persist; duplicating a category duplicates its notes
  with new IDs; deleting a category moves its notes to Uncategorized. Renaming
  or deleting a category must update already-open note tabs without restoring
  the old category on the next autosave.
- Right-click notes in the list and confirm the menu offers Edit, Rename,
  Clone, Properties, and Delete. Properties must remain available in read-only
  mode and show title, category, associated server or Personal notes, creation
  and modification dates in local time without fractional seconds, line and
  character counts, and UTF-8 content size. The Properties window must use its
  natural content height, with Close in a bottom row inset from the edges and no
  large blank area beneath it. Check that the details text has padding inside
  its contrasting background and that the outer top and bottom margins are
  compact.
  Opening Properties must not briefly highlight Delete or select the title
  value. Keep the bottom inset compact. The title bar and outer frame use the
  menu surface, while the inner details panel uses the window surface in both
  light and dark themes.
  Clone a note and verify the copy
  has a new identity, a “(copy)” title suffix, the same content/category/server
  association, and is saved immediately.
- Verify the note, category and tab context menus use the same
  theme-aware popover surface and button treatment as the main menu.
- Rename an open note tab and confirm the current title is selected in the
  rename field so typing replaces it immediately.
- Toggle the notes list off and on; verify the toggle stays at the far left of
  the title bar and the new-note button remains beside it. The list pane and
  category button disappear completely; the category button returns above
  search when the list is restored. While hidden,
  the left edges of the note tabs and editor must align; restoring the list
  returns its previous width and the
  normal content inset. Confirm the overflow menu follows the list toggle,
  contains Import and Export in the general view, and is hidden in server-scoped
  notes. With several notes, verify the list fills the panel height and shows
  multiple rows before scrolling. Open
  enough note tabs to overflow and confirm that GTK's notebook arrows make
  every tab reachable without obscuring titles in light and dark themes.
  Open two existing notes and one draft in
  tabs; verify the close icon is visually inside each tab and works
  independently. Switch among the tabs while editing,
  reorder them by dragging, and verify each retains its own content without a
  colored outline around the entire tab bar. Confirm
  opening an already open note activates its existing tab, and Save/autosave
  affect only that note. Closing a clean tab must close only that tab. Close a
  dirty tab and test Save and close, Close without saving, and Keep editing.
  The tab menu's Close tab action must follow the same behavior as the tab's X;
  neither can undo changes that were already saved automatically.
  Confirm the active tab highlight follows the selected note. With no saved
  notes, switch between multiple unsaved drafts and verify each editor appears
  on the first click. Hide the sidebar and verify the tab row and text editor
  share the same left edge.
  While editing one note, right-click another and confirm edits are saved before
  its context menu opens and the clicked note remains selected.
- Edit an existing note and create a new note; confirm autosave status and
  modified timestamp update, and that the list sorts by most recently modified.
  Displayed dates must use local `YYYY-MM-DD HH:MM:SS` format without the `T`
  separator or fractional seconds; stored timestamps must retain their original
  precision.
  Confirm new note titles are numbered within their scope (“New note”,
  “New note 2”, etc.), and there are no title,
  category, server, or autosave-toggle controls in the editor. Start typing and
  verify content saves automatically. Leave a new draft empty and verify no
  record is created. Empty an existing note and verify its previous saved text
  remains until explicitly deleted or non-empty content is restored.
  Drag a note onto another category and onto Uncategorized; verify list grouping
  updates and an already-open editor keeps the new category after autosaving.
  Confirm the tab menu Save action persists server-linked notes even before the
  autosave delay. Close an incomplete draft tab and confirm Keep editing
  preserves it while Close without saving removes only that draft.
  Open server notes from a sidebar context menu and confirm the notes window
  receives focus after the popover closes and remains modeless.
  Confirm a long category name stays within its folder row and does not widen
  the notes sidebar.
  Force a save failure and confirm the editor retains the unsaved text when
  switching notes or closing the notes window.
- Delete a server, delete a group containing servers, clear connection
  configuration, and replace connections through import. Notes must be kept;
  associations to removed servers become personal notes.
- Export notes and categories alone and with SSH connections through Export
  configuration. Check source profile protection. Import without the add-on,
  then reopen with Notes enabled. Verify content and category hierarchy.
  Keep verified SSH links only. Exercise missing source records and a reused
  ID pointing to another endpoint. Unverified links must become personal.
- Reject wrong legacy export passwords, malformed data and future schemas
  without changing local files. Cancel or deselect Notes to preserve content.
  Before replacement check the backup retains the original protection.
  Simulate backup failure and confirm all selected categories stay unchanged.
- Test notes in plain, obfuscated, encrypted, and read-only configurations;
  do not expose note text in logs or terminal input.
- `scripts/run_test_instance.sh --copy-current-config <profile>` must copy
  `notes.json` into the isolated profile without changing the original file.
  The test profile must redirect only Termia data, preserving the desktop GTK
  configuration and appearance.
- The test launcher must suppress only GTK DEBUG messages whose complete text
  is `snapshot symbolic icon using mask`. Preserve other debug messages, all
  warning/error levels, stderr, the reported application PID and its exit code.

### Application Appearance and Themes

- Protected appearance selection: Light and Dark use the corresponding
  variants of GTK's built-in theme, independently of the desktop theme name.
  System follows the desktop appearance; Retron retains its own borders,
  shadows and glow. No mode changes global desktop settings. Altering this
  contract requires specific prior confirmation under
  [AGENTS.md](../AGENTS.md#protected-appearance-selection), even when a task
  appears to request it; generic implementation approval is insufficient.
- With a dark desktop theme, select Light and verify a light interface; select
  Dark and verify a dark interface. Return to System and verify the desktop
  appearance is restored. Switch to Retron and back, including with Notes,
  detached windows and dialogs open: Retron styles must appear only in Retron.
  Preserve saved terminal and Notes editor colors and the desktop's settings.
- General preferences links to the Retron editor. Customize a common border,
  Save and restart; supported component frames must retain the saved override.
  Component overrides take precedence and native alerts retain their separate
  appearance. Restore defaults is reversible until Save; Cancel and read-only
  rejection must preserve the saved profile. System/Light/Dark must retain
  their base CSS. Switching away and back must retain the Retron profile.
- Retron research borders, shadows, menu/tab states and panel spacing must
  disappear on switching to System/Light/Dark. Restore the sidebar's 12px
  margins on all sides, including with existing windows and panes open.
  In Retron, the main header has a subdued border and no halo. Terminal
  content has 8px horizontal and 6px vertical padding, without changing its
  configured background or foreground. Check selection, scrolling, cursor
  visibility and nested split resizing with dark and light terminal palettes.
  Paste-preview spacing must stay consistent across modes without altering text.
  Terminal containers have 10px rounded corners with native GTK clipping;
  existing and new panes must restore ordinary overflow when leaving Dark
  Glow. Confirm no character, cursor, status control or scrollbar is cut off,
  including nested splits and detached windows. Active terminal/Notes tabs
  use 75%-opacity backgrounds, 65%-opacity borders and an 8%-opacity, 3px halo;
  inactive tab hover uses a 25%-opacity background by default.
  Keyboard focus outlines remain distinct. Focused-terminal and active
  main-window borders use 50% opacity and their halos use 5% opacity with
  3px blur; inactive borders remain 35%. Tab emphasis retains 65%/8% values.
  Retron uses 8px content insets and gaps between the sidebar and terminal
  region, terminal tabs and panes, adjacent tabs and split panes. Sidebar and
  terminal-region tops align below the header; a visible tab strip occupies
  its own row above the terminal. Check hidden sidebar/tab controls as well.
  Retron resize handles occupy the 8px gap independently of the saved
  separator thickness; other themes restore their configured line and sizing.
  The main window has a 1px cyan border, 10px corners and the subdued terminal
  halo, dimmed on backdrop. Check window-edge resizing, titlebar dragging,
  maximize/restore and keyboard navigation without clipped controls.
- Configured application colors and theme styling must remain consistent after UI changes.
- System follows GNOME's active appearance, while Light and Dark request the
  corresponding GTK variant. None of these built-in modes may impose a
  Termia-specific menu, dialog, button, text, selection, or error color.
- Header bar, main menu, configuration menu, statistics menu, popovers, sidebars, tabs, buttons, selected rows, warning text, and dialogs must remain readable in light, dark, system, and any custom app themes.
- Tab colors, borders, spacing, close button contrast, selected tab state, and hover/active states must remain visually clear.
- Context menus and popovers must use readable foreground/background colors and must not inherit terminal colors.
- Required asterisks in server, local-terminal, and split-connection
  forms must match normal label text. The explanatory hint in server and
  local-terminal forms must remain readable as secondary text. The
  single-field Save/Rename workspace dialogs must omit both the asterisk and
  that explanation, remain compact in EN/ES/CA and both light/dark themes, and
  use a single 16-pixel gap above the action row. Retain empty-name validation,
  Save/Cancel and Enter/Escape behavior.
  Sidebar Delete connection, Delete local terminal, and Delete workspace
  actions must use normal menu text while real validation errors retain their
  error styling.
- Sidebar group/server selection colors must remain readable and must preserve the distinction between folders/groups and server entries.
- New CSS rules must be scoped to Termia classes where practical and must not unintentionally override GTK/VTE internals.
- In System/Light/Dark, split pane dividers have two visual parts that must be
  checked separately:
  - The thin visual separator line uses the configured split-separator color
    (gray `#535860` by default) and configured thickness. It must remain
    distinct from the drag area and must not be replaced by the terminal
    background color.
  - The wider native drag area is transparent and adds no layout gap beyond
    the line thickness. Side-by-side splits extend it 4px each way; stacked
    splits extend it 8px above the line. Dragging must remain usable, while
    clicks at the top of lower status-bar buttons must activate the buttons.
- In Retron, split separators must have transparent backgrounds and
  transparent borders, including hover, with no colored separator line. Pane
  borders must remain distinct and the underlying canvas must show through.
  Use an 8px separator with no border, margin or padding in Retron and
  preserve native mouse/keyboard resizing in nested splits.
  Verify configured colors reappear after switching to System/Light/Dark;
  Retron uses a fixed 8px gap independently of the thickness preference.
  The settings preview still shows the configured color and thickness.
- Split dividers must remain readable on both light and dark themes. Confirm
  that the thin configured line remains visible without an opaque drag-area
  band in System/Light/Dark.
- Showing pane status bars must not enlarge either the thin separator line or
  the draggable area; narrow panes may ellipsize the connection name while
  keeping the connection dot, timer and actions usable. Compare status-bar
  height, dot colors and dot/text tooltips across running, starting and
  finished states in standard themes and Retron.
- In Retron, status bars use the terminal's saved foreground/background
  with secondary labels and compact native buttons, a capsule outline at
  1px/35%-opacity cyan and no active-state fill or halo. Labels/buttons use
  Ubuntu Mono with DejaVu Sans Mono/monospace fallbacks, without changing the
  shell font. Check capsule corners, 8px below the bar and equal status
  padding in single/split panes. The rounded focus border encloses the terminal
  scroller only. Check dark/light custom terminal colors, Hide, contextual Disconnect,
  timer/status updates and keyboard focus, including nested and detached panes.
  Showing/hiding the bar must retain divider positions and terminal focus.
- Live panes and failed split panes show no close icon in the bar. Verify
  Disconnect and End local terminal in the context menu, and the reconnect
  button when the last pane is retained after a manual disconnect.
- In all themes, each status bar shows a colored dot, a translated session
  state and its saved connection/profile name. Verify yellow while starting,
  green once the child process starts and muted on exit/disconnect/failure.
  SSH green indicates an active client process, not verified authentication;
  the tooltip must state that authentication may still be pending. Check
  startup failures, retries and mixed nested local/SSH panes independently,
  including a closed root with a live sibling. Renamed tabs and automatic
  directory titles must not replace saved connection/profile names. Names
  containing markup characters must display literally. Full names, PID and
  errors belong in tooltips; language changes must refresh all open labels,
  including disconnected panes. Retired panes must not receive UI updates.
- Swap two live panes in the same tab by dragging their status bar and using
  configured shortcuts. The swap target uses the same green tint and border
  as the split preview, covering the whole target terminal area. Check the
  drag image, including the state and timer. The tint should clear on drop
  or cancellation.
  Check nested dividers, retained focus, running
  terminals and workspace restoration. Cancel a drag over another tab,
  a divider or the source pane. Check that VTE text selection still works.
- Showing or hiding a pane status bar must preserve the existing position of
  every affected split divider.
- Standard-theme bars must touch lower/right split dividers without clipping,
  outer gaps or a blue focus stripe. Check custom light/dark terminal colors.
  The × action precedes ↑ (Hide); retained finished panes use a reconnect icon.
  Check translated tooltips, keyboard activation and focus indication.
- Terminal preferences contains default bar visibility and the reveal-button
  option; General no longer contains the former. With a hidden bar, ↓ reveals
  only its pane and returns focus to VTE. Disable the reveal option and check
  existing/new panes, nested splits and detached tabs; the context menu must
  still reveal the bar. Restart to check persistence. Saving unrelated Terminal
  or General options must retain individual pane visibility.
- Adding a split inside an existing nested layout must preserve every ancestor
  divider and divide only the selected pane approximately 50/50, allowing a
  one-pixel difference for odd dimensions.

### Terminal Appearance

- Open Terminal preferences, create a named appearance, and change its font
  size, background, status bar and Bash prompt. Switch between the profile and
  Default to verify that each keeps its edits. Save the named profile and verify
  Default retains its settings. Cancel discards drafts.
- Change a Default setting and verify that the named profiles which inherit it
  follow the change. The split separator color and thickness are edited in
  Default and apply across the app. Verify that the note below the preview
  explains this with Default and with a named profile selected. A new named
  profile starts with inherited values, including when created while another
  named profile is selected.
- In New appearance, type the name and press Enter with focus still in the
  name field. The dialog closes and selects the new appearance once.
  An invalid or duplicate name keeps the dialog open, and Escape discards
  the new appearance.
- Use the **+** button to create a named profile. Select a saved profile assigned
  to one SSH connection and one local terminal, then use the trash button and
  check the name and both assignment counts. Cancel the confirmation and verify
  the profile remains. Confirm removal and cancel the preferences window to
  verify the deletion was discarded. Repeat and save. Both assignments must
  use Default, including after reload, and unrelated profiles must remain assigned.
- With **Default** selected, verify the trash button is disabled. Choose
  **Reset terminal settings…** and confirm. Only the font, size, and terminal
  text and background colors for the active theme return to their defaults.
  Cancel to discard the reset or save to apply it. Verify the colors for other
  themes and the split separator, status bar and prompt settings are preserved.
- In New appearance and Save as profile, try Default, Por defecto, Per
  defecte, Custom, Personalizada and Personalitzada, including mixed case
  and extra spaces.
  The reserved-name message keeps the dialog open. A previously saved
  profile with a reserved name keeps its assignments and shows a
  “saved profile” suffix in the appearance selectors.
- Assign the named appearance to a saved SSH connection and a saved local
  terminal. Open a mixed split and a detached window. Changing the appearance
  must update fonts, colors and status settings in the matching panes without
  restarting their processes. Saving an unrelated setting must preserve a manual
  status bar toggle. Start a new local Bash for a changed prompt. Verify that
  Default follows the active theme while named overrides retain their values.
- In System, Light, Dark and Retron, open a split with two different profile
  backgrounds and text colors. Each status bar keeps its own row and uses its
  pane's colors. Verify focus styling, the Hide and reveal controls, and that
  switching one pane's assigned appearance back to Default restores its bar
  colors while the other pane keeps its profile.
- Open **Appearance of this terminal…** from a single-terminal tab and from
  each pane in a split. The editor shows the target's current colors, font
  size and status options. Apply an edit in one pane and check the other pane
  and Default retain their settings. Reopen the editor before closing the
  terminal to check the applied values, and open a fresh terminal to check
  that it still follows its assigned profile.
- In the contextual editor, apply **Default** or select and apply a saved profile.
  Reopen it and verify that the selector shows the applied choice. Change a color
  or font size, apply it, and reopen to verify that **Custom** and the edited values
  are shown. Select the profile again to restore its values. Check that the other
  panes and the saved profile keep their settings.
- In the contextual editor, select **Save as profile…** to the right of
  **Profile**, enter a unique name
  and press Enter. Reopen the contextual editor and verify that the saved name
  is selected. The profile also becomes available in the connection editor.
  Change a Default color that the new profile inherits and check the pane
  follows it. Explicit profile colors and pane edits must survive reopening.
  Existing connections retain their assignments. Cancel discards the contextual draft.
- Opening Terminal from the main menu selects Default. The contextual editor
  keeps the split separator and Bash prompt controls disabled.
- Restart and reconnect to check that assignments persist. Export terminal
  appearances together with connections and local terminals, including an
  unassigned appearance. Repeat export from a read-only second instance.
  Import into writable profiles in each storage mode. Check assignments
  survive and schema 4 profiles start with Default.

- Each application theme saves its own terminal text/background colors.
  Retron starts with Solarized text on the sidebar surface (`#839496` on
  `#182231`), preserving any previously saved pair; legacy standard
  themes start with the existing terminal colors. Change colors in Terminal
  preferences, switch themes and restart: each pair must remain independent,
  including for open splits and detached tabs. General preference changes
  must preserve all pairs. Switching themes must not send commands, restart
  shells or reconnect SSH.
  Read-only loading must apply the active pair without rewriting settings.
- Terminal foreground, background, font, font size, ANSI palette, and prompt settings must apply to new terminal sessions.
- The audible terminal bell must be disabled by default, and its preference
  must apply to newly opened and already open VTE terminals.
- Terminal foreground/background color changes must not affect app menus, header bars, sidebars, dialogs, or tab chrome.
- Terminal palette changes must preserve readable ANSI colors for common output such as directories, executables, warnings, errors, and prompts.
- Reconnect and warning messages printed inside VTE must remain readable on both light and dark terminal backgrounds.
- Prompt color customization must remain visible with the configured terminal background.
- Terminal appearance and local prompt settings must share one preferences
  dialog and one live preview showing prompt, command output, and ANSI colors.
- The standard Terminal preferences window must show its appearance controls,
  shared preview, and prompt controls together without requiring vertical scrolling.
  The labelled appearance and font selectors share the same width. Font size
  has its own label and aligns with the right-hand controls. The status bar
  options and preview are inside the appearance frame, below the palettes.
- Saving prompt settings must never inject commands into running local shells
  or SSH sessions; changes apply only to new and duplicated local Bash terminals.
- Give two panes the same 20 pt profile and a third the 13 pt default.
  Press `Ctrl++` in the second pane. Only that pane should change to 21 pt
  and the notification should show 21. Press `Ctrl+-` to return to 20 pt.
  Press `Ctrl++` in the third pane and check that Default and all panes
  inheriting its size change to 14 pt. Reopen the saved profile at 20 pt.
- LS color customization must continue to reduce overly bright directory/file colors.
- Tab labels should show short and medium names without unnecessary truncation, and provide a tooltip with the full title.
- The terminal tab strip must keep tabs at a readable width and use an overlay
  horizontal scrollbar that hides automatically when idle. It must never widen
  the window or collapse/change the selected server-sidebar width.
- The tab overflow control must list every attached tab in visual order, show
  full titles, indicate the active tab, and support keyboard activation.
- Reuse one native overflow popover. Refresh its entries only when opening it;
  selection, title changes and intermediate drag moves must not rebuild it.
  Open it after a reorder, rename, close and detach to verify the current list.

### Connection History

- Searching connection history must remain case-insensitive and match server names, hosts, users, results, details, timestamps, and formatted durations.
- Hiding local terminals must preserve SSH entries and the current search filter.
- History rows must keep translated connection kinds and results, server or local-terminal names, endpoints, details, and durations.
- Clearing history must refresh the open dialog without retaining stale entries.

### Statistics

- Statistics collection must remain lightweight and should not continuously write to disk on every keypress.
- Statistics must be disabled by default and must not record command or keystroke counters, even when enabled.
- Disabling Statistics from **Add-ons** must stop new aggregate connection
  and duration counters from being recorded after Save.
- Global and current-run connection counters must remain separate.
- Per-session statistics must correspond to the selected terminal pane.
- Statistics remains disabled by default. When it is off, its main and terminal
  menu actions must be absent, and no aggregate statistics writes may occur.
- The SFTP browser remains on by default. Disabling it must hide both sidebar
  and terminal-menu actions without disabling SCP or changing saved credentials.
- SFTP activation changes take effect on Save. Disabling it closes its explorers
  and cancels their transfers without stopping SCP.

### External SCP uploads

- Check Send files in the saved server and SSH terminal menus with SCP
  enabled, disabled and absent. Changing the saved choice updates menu actions.
- Cancel during file selection, destination entry and process execution.
  Closing an owner session must cancel its transfers. Disabling SCP must
  cancel SCP transfers only. Verify that SFTP remains available.
- Exercise fingerprint rejection, password cancellation and invalid paths using
  synthetic fixtures. The external regression uses local substitute commands.

### Optional tools

- In an isolated profile, verify Statistics menu actions change on Save and
  retained data survives removal and reinstallation. Toggle SFTP, save, and
  verify the server and terminal menus reflect its saved choice.
- With Statistics enabled, open and close local, SSH, and split panes; verify
  connection counts, duration counts, current-run counts, and shutdown flushes
  without duplicate records. Repeat with Statistics disabled and verify no
  counters change.
- With SFTP enabled, open it from both server and terminal context menus;
  closing the owner session must still cancel its transfer. Disabling it must
  not affect SCP or terminal operation.

### Add-on uninstall

Check that only installed add-ons show an uninstall action. Confirm an uninstall
and keep using Termia before restarting. With more than one process using the
same plugin directory, close them all. On the next start the installed files
move to the system Trash and the profile keeps its data and activation choice.
Verify the official package can be installed again. If moving to Trash fails,
the installed add-on stays available and its row reports that the operation can
be retried on restart.

With two writable instances sharing the plugin directory, start downloading a
reinstall in one and confirm an uninstall for the same add-on in the other
before the download finishes. The reinstall must report the pending uninstall
and leave the installed package usable until restart. Repeat with the reinstall
already staged and verify that the uninstall cannot be scheduled.

## Manual Regression Checklist

### Local SSH tunnels

- Open **Tools → SSH Tunnels** and filter several saved connections by name,
  user, host, SSH port and group path, including multiple search terms. Results
  are immediately visible in a scrollable native list. Check that a unique
  match is selected, ambiguous matches require a choice, and a still-matching
  selection survives refining or clearing the search. **Create SSH tunnel**
  preselects the connection from the sidebar and clears the previous filter.
  With no results, check the empty-state message and disabled **Start tunnel**;
  replace it with a query matching several rows and choose explicitly. Use
  Down/Up and Enter to navigate from the search without starting a tunnel.
- With a trusted test SSH server and an HTTP service available from it, forward
  a free local port and request the service through `127.0.0.1`. Verify that
  the listener binds only to that address. Repeat with the port occupied and
  with an untrusted SSH server. Both failures should appear in the manager.
- With a synthetic saved password, verify forwarding after authentication
  resources have been released. Repeat with key authentication. Check that bad
  authentication, stopping while connecting, startup timeout, and application
  shutdown leave no temporary authentication helper.
- Run `python3 scripts/run_sandbox_tests.py tests.test_ssh_tunnels` on Linux
  with local Unix sockets available. Verify that an unrelated process or an
  unverifiable request receives no password, the tunnel's own helper can
  still authenticate once, and a repeat request fails before readiness.
- Hide and reopen the nonmodal window and close a terminal tab while the
  tunnel is active. The forward should keep working until stopped. Verify
  the port is released on **Stop tunnel** and when quitting Termia.

### About updates

- Confirm the installation type is shown for Git, .deb and unknown installs,
  including when no update is available. After preparation, confirm the top
  status names missing dependencies and explains automatic installation only
  when available, or lists all verified requirements when ready. Test English,
  Spanish and Catalan, light/dark appearance and
  small windows; retain selectable text and readable layout.
- In a disposable Ubuntu 24.04/26.04 fixture, omit GtkSourceView 5. Download
  and review must leave the checkout unchanged. Confirm there is no manual
  dependency installation button. Missing names must appear at the top, with
  assisted installation offered when available. Missing requirements and
  unavailable assisted installation must keep the update pending. Once all
  requirements are verified, require explicit Update Termia before applying.
  Use the same final action label with or without missing dependencies; preserve
  assisted installation only for the missing-dependency case.
  Closing while waiting must discard staging without changing the checkout.
- Repeat assisted Git installation with real polkit acceptance/cancellation,
  package-manager failure, a busy package manager and failed runtime probes.
  Apply only after verification; do not claim success after errors. Confirm
  .deb uses APT's transaction and verifies installed version and dependencies.
  Start the Debian trial with empty APT lists: refresh must precede installation.
  For assisted Git and Debian, require one native authorization covering both
  APT operations. Cancelling it must start neither operation; a failed repository
  refresh must not reach installation. Reject invalid/symlink packages before
  APT and verify that changing the original download during refresh cannot
  alter the protected package installed by the helper. Do not cache passwords.
  Do not run privileged installation trials on the developer's host.
- Cover changed/invalid plans, altered package bytes, changed checkout, and
  close/cancel during preparation/application. Accept legacy numbered beta
  identifiers, unnumbered beta and cross-PATCH maintenance within MAJOR.MINOR;
  reject development updates and automatic prereleases for stable users.


- Open About and use Check for updates. Verify the bundled PNG logo has a
  transparent exterior; preserve version, license, issue link and native dialog appearance. Check keyboard access,
  light/dark themes, and English/Spanish/Catalan. Terminal and split geometry
  must remain unchanged; opening About alone must not query the network.
- Delay the checkout lookup. About must open with the application version while
  the main window stays responsive. Apply Git details when the lookup succeeds.
  Close and reopen during a lookup; a late result must not update a closed
  dialog or replace the new dialog's result. Keep the application version when
  Git fails or times out.
- Run from the development branch: no downgrade to beta.1 is offered and the
  About version matches the development cycle. Verify an issue branch from
  that cycle shows the same version, its own name and short commit. A detached
  development checkout shows only the short commit beside the version. An
  installed release and its detached release tag show the published version.
  When testing updates, confirm the
  checkout restriction is explained. Verify no-update, offline, timeout,
  malformed metadata and newer compatible release states using injected clients.
- Check numeric legacy beta ordering, unnumbered beta maintenance and
  beta-to-stable progression in the same MAJOR.MINOR series. Stable users must never be offered prereleases automatically.
- In a disposable clean release checkout, prepare an official tag and confirm a
  fast-forward. Repeat with dirty, development, detached non-release and divergent
  checkouts: refuse without resetting or stashing user files. A fetch may leave
  a tag, but cancellation before application must not alter the working tree.
  In a local Git fixture, verify preparation resolves the selected annotated
  tag without changing `FETCH_HEAD`. If the selected tag moves before applying,
  verify Termia refuses the update and keeps the checkout at its original commit.
- In a disposable Debian installation, verify a compatible package's digest,
  package identity, version and architecture. Reject missing/wrong digests,
  truncated/oversized downloads and downgrades before requesting authorization.
  Confirm installation through the desktop authentication agent and separately
  cancel authorization; check missing tools and a busy package manager.
- Cancel a download and close/reopen the dialog during checks; suppress late
  callbacks and remove partial downloads. A second profile must not start a
  concurrent job. Once package installation starts, let APT finish even if Termia
  closes, retain its temporary package until then, and restart manually.
- Verify debug logs contain only update lifecycle events, not downloaded bodies,
  command output, credentials or paths. Existing connection data is untouched.

### Native SFTP explorer

- Repeatedly open and close SFTP, including its first opening in a fresh process.
  After workers stop, native window/control/dialog references must be released
  and the host must unregister each explorer exactly once. Keep the original
  optional-dependency error available without retaining its import traceback.
  Verify both password-prompt dismissal and explorer closure with a prompt open.
  Reconnect and cancellation must remain usable until permanent closure;
  unsuccessful worker cleanup must retain host ownership for shutdown checks.

- Single-click a directory: it must remain selected in the current path and be
  downloadable. Double-click it to navigate inside. Use arrows to focus a row
  and Enter to open a directory; activating a regular file must not navigate.
- Check file-list sizes around the 1000-byte, MB and GB boundaries, including
  empty files. Units adapt to the size without changing the original byte count
  or the existing MB/MB/s transfer indicators.
- Open an isolated profile with `scripts/run_test_instance.sh --fresh`. During
  a long transfer, return to the terminal window, type into a local terminal,
  switch tabs and move SFTP behind the main window. Confirm that an SFTP-only
  modal prompt does not grab unrelated windows and that no transfer is stopped
  merely by moving focus. Check both sidebar- and pane-owned explorers.
- Transfer mixed trees with empty files/directories and many tiny files. Check
  the current filename, per-file MB, recent MB/s and completed-file count.
  Accumulated operation MB appear in the tooltip without being repeated in the
  bar. Confirm the speed continues across files, reacts to slower progress and
  resets for a new operation, including empty files and zero elapsed time.
  The whole-tree total is deliberately unknown; no pre-scan is
  required. The final completion state must be delivered even if intermediate
  progress is coalesced, without flooding the GTK loop.
- Simulate early EOF and sources growing beyond their expected size; neither
  may report success. Remove a partial failed local file while retaining earlier
  completed files/directories. Byte counts do not prove checksum integrity.
- Check safe messages for existing destinations, permissions/read-only targets,
  missing paths, timeouts, disconnection, unsupported files and space/quota
  errors where the server supplies a recognizable code. Cancel rename/delete
  prompts and verify the original status and live connection are retained.
- Use slow synthetic connection/close operations to verify that cancellation
  and disconnect leave GTK responsive. No queued progress or success may appear
  after cancellation, and reconnect stays disabled until both operation and
  close workers have exited. Repeated close is safe; setup that creates its
  transport after the first cancel must be closed again. A 30-second cleanup
  warning is an unverified result, not proof that a blocked OS call terminated.
- Reconnect an idle explorer while its synthetic backend closes slowly. No
  replacement backend may be created before the previous service is verified
  stopped. Repeated reconnect requests must create only one replacement, and
  closing/cancelling the explorer while waiting must cancel the queued reconnect.
  Queued old-service callbacks must not update the replacement window state.
- Inject a synthetic backend close failure: cleanup gets one automatic retry
  on the same close worker, without blocking GTK or starting concurrent closers.
  A successful retry permits reconnect/closure. A second failure must show a
  translated cleanup-failed message and keep reconnect disabled. The window's
  periodic monitor must stop; even if the window is hidden, retain its host
  registration and report failed/pending cleanup accurately during application
  shutdown. Never report successful resource release on failure or timeout.

- From the saved-server menu and from each SSH pane of a mixed split, open
  `Browse files (SFTP)` and check the correct endpoint. Terminal size, divider
  positions, application CSS, and existing SCP actions must remain unchanged.
- Check passwords, SSH-agent/default keys and explicit private keys. Reject an
  unknown fingerprint and verify no key is saved; accept a verified fingerprint
  and reconnect. A changed known key must be refused, without an accept option.
- Navigate and refresh, including paths with spaces. Upload multiple files and
  nested directories, download them and compare contents. Existing destinations
  must be refused without truncating data, including symbolic-link destinations.
- Create and rename directories. Confirm deletion only affects the selected
  file or empty directory. Symbolic links must not be followed in recursive
  transfers, and nonempty directories must not be recursively deleted.
- Cancel during connection and transfer. Reconnect explicitly and repeat the
  operation; no old callbacks may affect the new session. Partial remote files
  or newly created directories may remain, as explained by the status message.
- Confirm Cancel, Reconnect SFTP, and Disconnect appear in that order on the
  right. Cancel is available only while busy; Reconnect SFTP is available when
  idle; Disconnect remains available in both states. Disconnect while idle and
  during a transfer; each must close the SFTP window and transport, suppress
  late callbacks, and leave unrelated SSH sessions usable.
- Close the explorer, its owning tab (also after detaching), and Termia during
  a transfer. Confirm the SFTP transport closes and no worker remains after the
  bounded network timeout. Unrelated terminals and sidebar-owned explorers must
  remain usable when closing a different tab.
- Check light/dark themes and English/Spanish/Catalan labels. Verify remote
  errors do not expose credentials or private paths in debug logs. A read-only
  Termia instance must not persist passwords or alter connection configuration.

### Existing application behavior

Before merging changes that touch UI, terminals, tabs, or configuration, verify:

- Filter for one server and open it with Enter. Type a different query and
  immediately press Enter; only the first server in the current results may
  open. Repeat with a query that has no matches and confirm nothing opens.

- Open Termia and confirm a local terminal opens if the preference is enabled.
- Open two local terminals and reorder their tabs with the mouse.
- At 1280, 1366, 1920, and 2560 logical pixels, open enough tabs to overflow
  with the sidebar visible and hidden. Confirm the horizontal overlay scrollbar
  and down-arrow selector are available while needed, the window and sidebar widths remain unchanged,
  and every tab is reachable from the strip and overflow control.
- With exactly two tabs whose titles fit, confirm the overflow selector is
  hidden. Reduce the window width or lengthen a tab title until the strip
  overflows, then confirm the selector appears; restore the width and confirm
  it hides again.
- At each target width, confirm the active tab is revealed after opening,
  closing, keyboard navigation, overflow selection, drag reordering, resizing,
  and toggling the sidebar.
- Right-click a tab, move it to a new window, repeat with another tab, and restore both detached windows to the main window.
- Move a tab to a new window and confirm its title bar shows the configured
  GNOME minimize, maximize, and close controls. Minimize and maximize it
  without closing the session, then close the detached window and confirm the
  tab returns to the main window.
- Duplicate a local terminal and confirm the custom prompt is applied.
- Open two SSH sessions and duplicate one of them.
- With 39 tabs open, confirm one additional local or SSH tab opens; with 40
  open, confirm individual tabs are rejected with an explanation. Confirm a
  workspace or server group that would exceed 40 is rejected in full, without
  starting a partial batch, and that detached tabs count toward the limit. The
  rejection notification must be visible and hide automatically.
- Close a tab and confirm focus moves to the next terminal.
- Middle-click a tab and confirm it follows the configured close confirmation and moves focus to the next terminal.
- Right-click a terminal and open the context menu.
- On Wayland, verify the terminal context menu opens on right-button release.
  Hold left then right, and right then left; release in both orders. Repeat
  quickly and with pauses, then verify sidebar/header buttons, terminal text
  selection, normal/double right-clicks and outside-menu dismissal still work.
  A release while another button is held must not open a context menu.
- From the terminal context menu, confirm the translated `Split` submenu appears above `Tab` and is separated by a thin divider.
- Select `Open connection in split…`, search a saved server by name, host, and
  user, then use `Up`/`Down` and `Enter` to open the selected connection.
  Search for a value with no matches and confirm `Enter` keeps the dialog open
  with the query intact.
- Confirm terminal context-menu actions still work: disconnect, show and hide
  the selected pane's status bar, copy, paste, terminal appearance, session
  statistics, file transfer, all split directions, and all Tab submenu actions.
- Drag a horizontal split divider away from the centre, then show and hide its
  pane status bar from both the context menu and `Hide` button; the divider
  must remain at the chosen position and long status titles must ellipsize.
  In System/Light/Dark, the line must keep its configured color and thickness
  while the wider drag area remains transparent and usable.
- In System/Light/Dark, change the terminal background in
  Terminal preferences and save it. Confirm that no opaque strip remains next
  to the separator. Change separator thickness and verify that the reserved gap
  matches the line, with an additional transparent 8px native drag area.
- Starting from one pane, create the second, third, and fourth panes. Before
  every insertion, move all existing dividers away from their defaults. Repeat
  the sequence as needed to cover left, right, up, and down. Confirm each new
  split divides only the selected pane approximately 50/50, every previous
  divider remains fixed, and every new pane opens a working shell.
- Repeat the progressive one-to-four-pane check with local and SSH connections,
  including a nested split with an odd-sized selected pane. Confirm the
  one-pixel difference is the largest imbalance and the terminal prompt is not
  repeatedly redrawn while the connection starts.
- Save and reopen a workspace containing several tabs with nested local and SSH
  splits. Visit every restored tab and confirm all left/right and top/bottom
  panes are visible immediately, without opening a context menu, while saved
  divider proportions remain intact.
- From an SSH pane, use `Open connection in split…` to open a different SSH
  server and then a saved local terminal; verify each pane's status bar, PID,
  elapsed time, saved-password action, SCP target, statistics, and history.
- Start an SCP upload and cancel it once while preparing the remote directory
  and once while copying. Repeat by closing the progress window and by closing
  its owning Termia window; confirm a single cancelled outcome and no transfer
  processes remain. Complete one password-backed and one key-backed upload and
  confirm success, then force a remote failure and confirm an error outcome.
- Upload to the default destination and to a custom absolute path, including a
  path with spaces. Reject an empty path, a relative path, a `..` segment, and a
  pasted newline while keeping the destination dialog open and starting no
  SSH/SCP process.
- Select a missing but otherwise valid absolute destination and confirm that the
  transfer reports it as unavailable without creating it on the remote server.
- While a terminal-owned SCP copy is active, detach its tab and close the new
  window; repeat by closing an attached tab. Confirm both paths cancel the copy
  and close its dialog, while a sidebar-started transfer is unaffected by
  closing an unrelated terminal tab.
- Disconnect one mixed-connection pane and confirm its siblings remain usable.
- In attached and detached tabs with at least three panes, explicitly disconnect
  the original/first local and SSH pane. Confirm it disappears, the remaining
  split fills the space, focus stays usable, and later window/application close
  reports no failed or duplicate termination for the disconnected process.
- Open several SSH and local-terminal tabs with mixed split panes, use the
  sidebar save-workspace button, name the workspace, and confirm it appears
  with a grid icon in the `Workspaces` section.
- Open the saved workspace and confirm it recreates the expected tab order,
  connection identities, split orientations, and usable split panes as new
  terminal processes. Confirm its context menu can update, rename, duplicate,
  and delete it, while write actions are disabled in a read-only instance.
- Rename a tab, change the working directory independently in two local split
  panes, save the workspace, and reopen it. Confirm the custom tab title and
  both local directories are restored. Remove one saved directory and confirm
  that pane falls back to its normal startup directory without blocking the
  rest of the workspace. Confirm SSH panes do not persist a remote directory.
- Confirm a workspace with 32 total panes opens directly without confirmation,
  while saving, updating, duplicating, or opening one with more than 32 total
  panes is rejected without starting terminal processes or deleting the saved
  workspace.
- Trigger a failed SSH connection in a split, press Enter, and confirm only that
  pane reconnects to its own server, its status bar remains usable, and its
  action returns from `Close` to `Disconnect`.
- Trigger a failed SSH connection in a split and confirm its status bar appears
  automatically with a `Close` action; use it and confirm the failed pane
  closes without reconnecting while its sibling remains usable.
- Start with a failed original SSH pane, add both failed and successfully
  connected SSH splits, and close the original pane. Confirm only that pane is
  removed, every sibling keeps its own state, and the tab remains open.
- Trigger a failed connection in a tab with only one pane and confirm its
  automatically displayed `Close` action closes the tab.
- Confirm a seventeenth pane is rejected without changing the current layout.
- Run `exit` inside a split pane and confirm only that pane disappears while the sibling pane keeps focus and remains usable.
- Open an SSH session, a local terminal, and a split pane; close Termia and confirm their local child processes do not remain after a brief grace period.
- Right-click a server/group in the tree and open the context menu.
- Edit a server and confirm collapsed groups stay collapsed.
- Drag a saved server between root groups, a nested group, and Ungrouped while
  that section is empty; confirm counts, saved assignment after restart, and
  group-scoped snippets. Try the current group, a filtered sidebar, a collapsed
  destination, and read-only/locked instances. Verify regular clicks,
  double-click connection launch, right-click menus, keyboard navigation,
  expanded groups, scroll position, and open sessions still behave correctly.
- Search for a group, subgroup, and server in the sidebar filter.
- Confirm the Recent section appears above Favorites, shows the 10 most recently connected servers without duplicates, and updates after new SSH connections.
- Open connection history, search for an SSH server, toggle local-terminal entries, and confirm row contents remain unchanged.
- Open statistics and confirm the four metric cards, current-run count, duration values, ranked servers, counts, and progress bars remain correct.
- Open every main-menu action and every Connections File submenu action, confirming each still opens or runs the intended feature after the popover closes.
- Open Import/Export, close the menu with `Esc` or its menu button, and confirm reopening starts at the top-level menu.
- Open Preferences from Configuration and confirm the app does not hang.
- Save unchanged General preferences and confirm no setting-change notification
  appears. Then change Theme, Language, Debug mode, and several switches
  together; confirm every changed setting appears once, with its translated
  value, in the same notification panel.
- Start a second Termia process and confirm it opens as a separate window with the read-only badge visible.
- With encrypted connection storage, start Termia on each monitor in turn and
  confirm the master-password prompt is rendered inside the Termia window;
  move the locked window between monitors, verify that underlying application
  controls are blocked, and confirm that successful unlock and cancellation
  work in writable and read-only instances.
- Open a local terminal, a saved SSH connection, and a mixed split layout in
  several tabs, then close Termia. Reopen it and confirm that the restore dialog
  appears (after unlocking encrypted connections when enabled), restoring the
  tab order, saved identities, split directions, and divider positions as new
  processes. Confirm terminal output and the old processes are not restored.
- Rename one of those tabs before closing Termia and confirm its custom title
  appears on the matching tab after choosing `Restore session`.
- In a fresh profile, confirm `Restore the previous session when Termia starts`
  is disabled in `General`; create and close sessions, reopen Termia, and
  confirm no restoration prompt appears. Enable it, repeat the close/reopen
  flow, and confirm the prompt and restoration are available.
- Choose `Start fresh` in the restore dialog and confirm normal startup behavior
  continues, the same snapshot is not offered again, and the configured startup
  local-terminal preference still works. Delete one saved connection before
  restoring and confirm the unavailable tab is skipped with a notification.
- Start a second read-only Termia instance while a snapshot exists and confirm
  it never modifies or deletes the snapshot; close the writable instance and
  confirm the snapshot remains restorable.
- In the read-only instance, confirm add/edit/delete/import/clear/preferences actions are disabled or rejected, while connecting and exporting still work.
- Switch between available app themes and confirm header, menus, sidebars, dialogs, selected rows, and tabs remain readable.
- In the Retron research checkout, select General → Theme → Retron and
  save. Verify opaque surfaces, 1px borders, 10px corners, soft lighting on
  focused panes/active tabs and visible keyboard focus. Check existing/new Notes and preference windows,
  detached tabs and menus; notification borders must follow severity.
  Switch back to System/Light/Dark with those windows open and verify that the
  fixed interface palette is removed and each theme's saved terminal colors
  are loaded. Restart to check preference persistence. Notes editor colors,
  split layout, terminal focus and read-only guards must remain unchanged.
  Automated theme tests have not been run in this phase.
- For #484 region separation, inspect maximized/restored windows in
  Retron: the main header keeps native centering, drag and window
  controls, with a 1px contour and 8px gaps to the outer frame and body. Check
  sidebar child alignment at 10px horizontal padding, all four panel edges,
  hidden/shown sidebar, remembered width, narrow/wide resizing and the native
  separator's full mouse/keyboard resize area. Check that removing its lines
  causes no intense doubled borders. Verify 8px between visible tab controls
  and the terminal stack with one/many tabs, overflow and nested splits.
  Switch to System/Light/Dark and confirm the research frame, spacing and
  resize-handle overrides disappear, restoring the native/base styling.
- For #484 paste-preview styling, use synthetic multiline text with long
  lines, leading/trailing spaces, tabs, LF/CRLF, Unicode and literal escape
  characters. Inspect theme surface/selection colors, both scrollbars, text
  margins, warning/button separation, narrow/resized dialogs and keyboard
  navigation. In a safe local receiver verify the exact displayed text
  (original or edited) reaches only the intended pane after confirmation; Cancel/Escape/close
  and invalidated targets must paste nothing. Do not normalize the sample or
  run arbitrary shell commands while inspecting control sequences. These
  runtime checks remain pending and do not replace existing paste safety checks.
- For #484 native alerts, inspect restoration after unlocking a synthetic
  saved workspace and deletion of a synthetic note. In Retron check the
  cyan 1px border, matching dark header, 16px top content inset, footer insets,
  compact action heights, readable EN/ES/CA text and keyboard focus. Verify
  restore/skip, deletion/cancel, Enter, Escape and window close retain their
  existing outcomes. Include unsaved-note/close/import alerts affected by the
  same native selectors, inactive windows, wrapping and System/Light/Dark.
  Check headerbar and non-headerbar `.titlebar` decorations in focused and
  backdrop states: background `#182231`, text `#EDF3F8`, no inherited gradient.
  Check client-side header rendering separately from window-manager titles.
  These checks remain pending; do not use real credentials or destructive data.
- For #484 buttons, select Retron and inspect ordinary action buttons, toggles,
  dropdown/menu inner buttons and dialog buttons. Verify normal `#1C2A3C`, hover
  `#23364B`, pressed/checked `#29475A`, disabled `#182231`, suggested `#264C3A`, destructive
  `#5A2C37`, readable symbolic icons and independent keyboard focus. Check
  disabled actions cannot activate and that switching back restores native
  System/Light/Dark button colors. Visual/runtime checks remain pending.
- For #588, inspect titlebar icons and the six server-list toolbar buttons
  in System, Light, Dark and Retron. Check icon hover/press feedback against
  the titlebar and sidebar colors, keyboard focus, and disabled actions in
  read-only mode. Compare Tools–Minimize and Minimize–Maximize spacing when
  all three controls are present. In Retron, check terminal and Notes tab
  close buttons and the terminal tab list selector, including with a
  customized Buttons profile. Check titlebar icons on a secondary window.
- For #484, check System/Light/Dark/Retron with individual terminals and
  nested horizontal/vertical splits. Verify subdued inactive pane/tab borders,
  brighter focused panes, active terminal/Notes tabs and separate keyboard
  outlines. Check first/last terminal cells, selection, scrolling, resizing,
  split-divider drag areas, tab reordering, close targets and overflow. Inspect
  main/context/submenus and dropdown rows with mouse and keyboard, including
  selected, pressed and disabled items; check icon/text contrast and clipped
  shadows. These checks remain pending until explicitly performed.
- Change terminal foreground/background/palette and confirm only VTE terminal colors change, not the app chrome.
- Open Terminal preferences and change appearance and prompt controls together;
  confirm the shared preview updates both, appearance updates all open panes on
  save, and prompt changes appear only in a newly opened or duplicated local Bash terminal.
- At the default Terminal preferences size, confirm the shared preview remains
  visible while changing the font family and size, and controls use compact natural widths.
- Open General preferences, enable the audible terminal bell, and press Tab in
  a shell where completion produces a bell; disable it again and confirm the
  same action is silent. Verify the default is disabled in a fresh profile.
- Confirm terminal ANSI colors, prompt colors, and the reconnect prompt are readable on both light and dark terminal backgrounds.

### Help

Open the main menu's Help action and check section headings, scrolling,
readable wrapped text, Close, and configured/disabled shortcut labels in
English, Spanish and Catalan. Reopen after editing keyboard preferences;
the list must reflect the latest values. Check small window sizes and
light/dark appearance. Start an isolated instance with
`scripts/run_test_instance.sh --fresh`.

### What’s new

- Launch `scripts/run_test_instance.sh --demo` from the checkout. The launcher
  copies the official synthetic profile and starts the full application with
  its usual add-ons. Dismiss the development preview and reopen it from
  **Help → What’s new**.
- In English, Spanish and Catalan, check the lateral list and displayed
  version. The five demos appear first, then Input lock and Reusable
  profiles, followed by the other six features and a row listing fixes.
- Select a feature: its description appears above the optional demo in the fixed
  right-hand viewer in the same window. Check previous/next navigation,
  keyboard selection, native player controls and resizable panes. Switch
  video → text-only → a different video: the old stream must stop, the new
  one begins at the start, and the window size and list remain unchanged.
  On a smaller monitor, verify that both panes can scroll. Selection must
  not acknowledge the release. At startup, check that What’s new appears in
  front of the main window without blocking it. On a multi-monitor desktop,
  launch Termia on each monitor and verify placement relative to the main
  window. With What’s new open, focus the main window,
  open and use a local terminal without closing the viewer, and return to it.
  Help → What’s new raises the existing viewer instead of creating duplicates.
  Closing the main application disposes of the viewer and its media. Select Input lock, Reusable profiles, Improved
  paste preview, Import and export data and Manage add-ons: their screenshots
  appear below the localized
  instructions, without any playback controls. Missing screenshots leave the
  instructions readable. Check Close, Escape and title-bar dismissal.
- With GTK media playback, verify that each clip plays on selection. Without a
  decoder, check its packaged still image. With both assets missing, the
  description remains readable without a player. Repeat offline.
- Using a release candidate with the exact announcement version configured for
  that build, exercise a fresh profile and an upgrade from the previous release
  through the source and Debian entry points. Verify that unlocking and the
  workspace restore prompt take priority. Dismiss with Close, Escape or the
  window close action. Relaunch the **same** profile and confirm the dialog
  stays closed. Open it again from Help. Check that an independent profile
  and a newer announced version each get their own initial notice. A read-only
  profile can open the dialog from Help without saving acknowledgement.
- Repeat offline and with the local summary absent. The dialog must remain
  usable with the installed version and official release notes link. Verify
  the link targets the exact release and opens only when activated. Check that
  the built Debian package contains the same WebMs, still images and compiled
  catalogs as the source distribution.

## Automated Checks

### Setup and upgrade compatibility

When code has advanced to the selected release while the older process remains
open, rechecking must offer dependency review rather than a dirty-checkout error.
Only a clean main/tag checkout exactly at the selected official release qualifies;
never relax checks for local edits or development branches. Verify assisted
installation and manual rechecks with a missing GtkSourceView binding. Update
windows must allow access to Termia's terminals during manual installation.
Copy diagnostic text using normal selection/copy shortcuts, finish verification,
then close all Termia windows and reopen. No manual-dependency button or generated
command list should appear. Content and confirmation windows use
`configure_dialog_content`; action rows use the shared action-area helper.


In About → Check for updates, verify Installation details expands to show live
APT/Git output while the spinner stays active. Status, installation-type and
confirmation text must support GTK selection and normal copy shortcuts without
a dedicated setup-copy button. Opening the dialog must focus Check for updates
without automatically selecting the version text. Content and actions must align using shared
dialog insets rather than nested padding.
Selecting text and copying with Ctrl+C must match the displayed text,
remain available after an error, and a new check must clear the log. Keep the log
read-only and bounded to 65,536 characters; no output may be used as executable
input. Confirm stderr is visible, ANSI controls are removed, URLs are hidden
even across pipe-read boundaries, and large output does not queue unbounded GTK
callbacks. Cancellation must still stop preparation, not an applying package
transaction; destroyed windows must not receive output. Check EN/ES/CA text.
Use a real GNOME session for Ubuntu's native authentication dialog; a terminal
polkit agent does not validate that interaction.

Missing Python/GI, SSH or sshpass dependencies must make `run_checks()` fail
when invoked as an `if` condition. Setup must install missing dependencies,
recheck them, and never create a launcher or report successful installation
after a package-manager or post-install verification failure. Optional font
fallback must remain non-blocking.

The focused check is:

```bash
python3 scripts/run_sandbox_tests.py tests.test_setup_script
```

When packaging, dependency detection or source updates change, repeat the
affected Debian and Git upgrade scenarios on Ubuntu 24.04 and 26.04. Use
isolated installations with synthetic profiles. Include a missing dependency
to exercise installation and rechecking. Keep setup off the developer's host
because it can invoke sudo and install packages. Validate official release
assets, HTTPS transport and desktop authorization separately at release time.

### Release asset validation

Run `python3 scripts/run_sandbox_tests.py tests.test_release_assets` when changing
release checks. Cover draft/published state, approved digest, asset cardinality,
source/tag agreement, prerelease state, README links and release instructions.
Follow the draft and public-download gates in `VERSIONING.md`; a successful
check of a local snapshot does not publish or certify later remote changes.

### Standard automated commands

For #335, run `python3 scripts/run_sandbox_tests.py tests.test_dialog_widgets`
and the affected dialog, preference, Notes, snippet, tab and reconnect tests.
Existing forms use shared modal windows and native dropdowns. Check Save/Cancel,
Enter/Escape, window close, focus return, unchanged selection IDs after reopening,
duplicate labels and empty/rebuilt models. Test light/dark and EN/ES/CA, including
read-only states and optional tools enabled/disabled; no real SSH is required.
The migrated paths must not emit Gtk.Dialog/ComboBox deprecations; retain other
diagnostics rather than suppressing warnings globally.

CI also runs `python3 scripts/check_static_analysis.py --base <base-ref> --head <head-ref>`
with the pinned tools in `requirements-ci.txt`. Validate changes to this gate
with `python3 scripts/run_sandbox_tests.py tests.test_static_analysis` and a
real comparison. Existing and individually reviewed findings must remain visible;
unreviewed new occurrences and tool/report/history/review-evidence errors must
fail. Follow `STATIC_ANALYSIS_REVIEWS.md`: exact approved low Bandit cases may
stop blocking, with no blanket exclusions. Verify duplicate occurrences, changed
guards or severity, stale entries, unsafe paths, invalid schemas and deleting an
existing registry cannot pass. Removing entries while their findings remain
must also fail; committed comparisons must ignore a dirty local
registry. Preserve the raw introduced count and report reviewed/blocking counts.
Line shifts must not create new findings,
and duplicate findings, renamed files, deleted files and suppression comments
must not bypass comparison. The first legacy-base promotion must require the
documented immutable adoption/release/head ancestry, report its effective base,
and reject missing or divergent history and warnings reintroduced after the
approved release baseline. Ordinary comparisons must retain their original
base. See the local setup in `CONTRIBUTING.md`.

While iterating on code, run the affected test module and syntax-check the
touched Python files. Use non-verbose output by default; rerun only a failing
module or case with `-v` when its detailed output helps diagnose the failure.

After a code implementation is stable and before opening the PR, run at minimum:

```bash
python3 scripts/run_sandbox_tests.py
python3 -m py_compile run_termia.py scripts/compile_translations.py scripts/run_sandbox_tests.py src/termia/*.py tests/*.py
bash -n scripts/termia-setup.sh
scripts/compile_translations.py --check
```

Run the test command from the repository root inside the Codex `termia_tests`
workspace sandbox. That profile needs local TCP socket access for the synthetic
SFTP transport, Xvfb, and D-Bus. The runner requires `Xvfb`, `xauth`, and
`dbus-daemon`; it creates temporary home, Xauthority, display, and session-bus
files, then removes them after the test process exits. It uses its own X11 and
D-Bus services, not the developer's desktop session. It selects software
rendering because the virtual display has no DRI3 device. To run a specific
module, pass its name after the script, for example:

```bash
python3 scripts/run_sandbox_tests.py tests.test_sftp_protocol tests.test_optional_tools_ui
```

The usual `dbus-run-session -- xvfb-run` wrappers require Unix sockets and may
fail with `EPERM` in this sandbox. A plain `PYTHONPATH=src python3 -m unittest
discover -s tests` remains available on unrestricted developer systems. CI uses
the same private runner with Coverage.py. If the runner
reports missing commands, install the corresponding system packages before
retrying. If it cannot start a local display or bus, confirm that the active
Codex profile permits loopback TCP sockets before changing the tests.

For a fresh line/branch coverage baseline, use the commands in
[Contributing: Coverage with unittest](../CONTRIBUTING.md#coverage-with-unittest).
Keep unittest and its existing test modules and runner. Coverage subprocess
measurement must include the child test process, preserve the unittest exit
status and keep GTK/SFTP resources isolated. Confirm all Termia, Diagnostics,
Statistics, SCP, SFTP and DNS Lookup production modules appear in the combined reports, including
those never imported. Use the separate plugin checkout's combined coverage
procedure; the standalone host measurement covers only `src/termia`. Report separate application/plugin totals and the combined
result; retain the plugin measurement when its sources move. Review terminal/VTE
cleanup, orphan handling, SSH/SFTP shutdown, GTK signal disposal and add-on
enabled/disabled paths. Record gaps and skipped tests without adding a minimum
percentage or treating unexecuted/native code as verified.

If translations changed, run `scripts/compile_translations.py` before its
`--check` mode. Do not repeat an unchanged successful command. If subsequent
edits can affect a check's coverage, rerun that check; repeat the complete suite
only when the later change warrants it.

For documentation-only changes, validate the affected documentation, links,
and documented command availability without running unrelated application
tests.

When practical, add targeted tests for pure logic such as prompt templates,
config migration, import/export, and statistics.

The automated equivalent runs in GitHub Actions for code pull requests and
pushes to `main`. Documentation-only pull requests run lightweight checks
and comparative static analysis.

### Updater download checks

Run `python3 scripts/run_sandbox_tests.py tests.test_updates.DownloadTests`
with synthetic responses. Verify the release client rejects unofficial URLs,
redirects to untrusted hosts and downgrades to HTTP. Check that valid downloads
match the approved SHA-256 digest. Reject incorrect digests, oversized responses
and truncated files. Remove partial downloads and preserve existing files.

### Direct update preparation (#428)

Download and review must prepare the update in the existing updater window
without an intermediate confirmation. Preparation must not install packages or
advance the source checkout. Show each pending dependency once, record successful
preparation only after verification and dependency checks, and retain log output
on failure. Never apply a Git update with missing requirements; for Debian, retain
APT dependency resolution and final installed-version/runtime verification.

Dependency summaries and installation output appear in installation details,
with missing or verified requirements named in the top status. Do not display
manual installation commands or add a separate Copy commands or Copy log button.
The log supports selection and Ctrl+C; a new check clears it.
Verify that collapsing installation details keeps footer
actions at the bottom, and dependency buttons do not stretch on window resize.

## Retron secondary-window coverage (#484)

- Launch `scripts/run_test_instance.sh --fresh`. Compare System, Light and Dark
  before and after Retron with Notes, snippets, preferences and detached
  terminals open. Repeat with windows opened after each transition.
- Check focused/inactive window borders, native titles, panels, selections,
  scrollbars, switches and keyboard focus. Resize windows and inspect clipping.
- Preserve customized Notes/VTE colors. Check snippets' edit/preview pages,
  multiline paste, history, connection forms, security prompts and native alerts.
- Exercise statistics and SFTP enabled/disabled with synthetic data; check
  updater logs with fixtures without contacting release hosting services.
- Portal dialogs may retain the desktop theme. Record this separately from
  in-process GTK dialogs. Run
  `python3 scripts/run_sandbox_tests.py tests.test_styles tests.test_app_theme tests.test_theme_windows` for automated
  provider/scope checks; these do not replace the visual review.
