# Changelog

## Unreleased

### Added

- Add a localized What’s new dialog for announced releases, available from
  Help. Bundle optional demonstrations and keep acknowledgement per version
  and profile. Present a compact lateral list with the five gesture
  demonstrations first. Show details and demonstrations alongside the list in
  the same window, with the feature description above its demonstration.
  Summarize terminal, configuration and add-on
  changes in text, including fixes for redrawing, sidebar actions and exports (#650).
  Record all five demonstrations with compact native Termia panes at
  1120 × 660, showing the actual gestures and status-bar reveal without
  enlarging the dialog. Give the videos contrasting outlines to distinguish
  their bounds, and document the reproducible developer renderers. Include the
  detached-pane fold animation, terminal actions, and the remaining user-facing
  refinements identified in the release review. Explain the changed behavior and
  how to find each text-only feature; illustrate selected entries with native
  screenshots, without adding playback controls. Keep What’s new in an
  non-modal window in front of Termia so users can try features while watching a demo.
  Wait briefly for the main window's monitor assignment at startup on multi-monitor desktops.
  Release the native media and close the viewer when its owner closes, without
  acknowledging an undisplayed release.

- Animate detached panes folding into the status bar and expanding back to
  their previous height with a gentle start and stop over 320 ms.
  Press the button during motion to reverse direction
  when GTK animations are enabled. Lock the folded window size while keeping
  the status bar draggable. Dim the maximize icon on a transparent background
  while preserving all three window controls' positions. Keep
  the status bar hide button at the trailing edge when detaching a pane (#662).

- Fold the terminal content of a detached split from its status bar while
  keeping the session live. Restore the previous height or re-dock the
  same terminal from the compact window. Keep folded windows compact when
  focus moves to another window on GNOME Wayland (#655).

- Drag an attached live terminal pane by its status bar, hover another tab, and pick
  a destination pane and split edge to move it.
  SCP transfers and SFTP windows opened from that pane follow it.
  Pane swaps and split targets share a green preview, and the visible
  destination tab is marked while dragging a pane or a whole tab.

- Drop a whole terminal tab or an individual split on the desktop to detach
  it on desktops that accept the drop.

- Add a launcher option for isolated manual reviews with synthetic data.

- Add an input lock and a minimize button to the terminal status bar. Minimized
  splits stay alive in their tab. Use the tab's grid menu to restore one or drag
  it to a split in another tab. The grid briefly highlights when a split is
  minimized.

- Provide disconnect or reopen, snippet execution, terminal appearance,
  and minimization in the terminal status-bar options menu.

- Show the destination and a live line count before multiline paste. Use the
  target pane's font and colors in the editable preview (#646).

- Transfer notes and categories through configuration import and export.
  Read legacy Notes exports and back up existing notes before replacement (#629).

- Add reusable terminal profiles with inherited colors, font, status bar and
  local prompt settings for saved SSH connections and local terminals.
  The preview explains that split separator settings apply to all profiles.
  Each pane's status bar uses its appearance profile's text and background colors.
  The terminal context menu shows Default, the active profile, or Custom for
  the selected terminal. Saving a new profile selects it in that terminal (#630).
  Terminal preferences can remove a profile and return its assignments to Default,
  or restore the active theme's default terminal colors and the default font.
  Reserve built-in appearance names and distinguish existing saved profiles
  that share a name with a built-in option.
  Keyboard regression coverage exercises the native Enter action in the new profile form.

- Ask for confirmation before deleting a saved SSH connection or local terminal
  profile (#619).

- Document the experimental add-on API 2 with a runnable example (#625).

- Allow installed add-ons to be uninstalled on restart from the Add-ons window, preserving profile data and preferences (#627).

### Changed

- Place the main menu before the new-tab button in the header, so the new-tab
  action is closer to the session tabs.

- Open the main window at 744 × 416 logical pixels by default (#657).

- Use a title-bar gray for the Tools and Minimized Terminals menus in Dark
  mode. Share the lighter highlight across Termia menus, including Notes
  and SFTP, and selected options in dropdowns.

- Use a dark gray default for the split-pane separator.

- Soften the highlight that shows where a dragged terminal tab will be placed.

- Isolate connection history in tests, strengthen update, Notes and terminal
  lifecycle checks, and consolidate overlapping regression cases (#644).

- Preview the sections replaced by a connections import, including local
  password protection and notes that will become personal. Protect open
  editors and cancel if the saved profile changes during review (#629).

- Recommend encryption in Security and show legacy obfuscation only while
  active. Preserve support for obfuscated imports and recover interrupted
  storage mode changes across connections, notes and settings (#636).

- Normalize omitted SSH passwords when saving connection records.

- Show add-ons in cards, open Run snippet in an independent window, and display the category form above the category list (#627).

- Use connection terminology for editing and deleting saved SSH connections,
  and remove the ellipsis from Create SSH tunnel.

- Update the roadmap for the published 0.6.6-beta and active 0.6.7-dev branch (#622).

### Fixed

- Show matching SSH connections directly in the tunnel manager's native list.
  Search by name, user, host, port and group path; keep the selected connection
  when it still matches, and show a clear empty state without enabling Start.

- Set `TERM=xterm-256color` for embedded local and SSH terminals regardless of
  the launcher's terminal type (#656).

- Restore minimized terminal panes by dragging them to a split edge in the
  same or another tab. Update the dock preview as the pointer changes edges
  on GNOME Wayland.

- Detach live terminal panes, including the only pane in a tab, from their
  status menu on GNOME Wayland. The detached pane has window controls in
  its status bar and no visible title bar. Drag its connection dot to dock it
  into a split, or drag the status text or empty space to move the window.

- Keep a terminal tab or detached window open when a process cannot be
  signalled. Record subsequent SFTP activity under the current tab after a move.

- Clear the green destination highlight when a terminal pane move or tab
  merge is accepted.

- Check that a tab page is still attached before removing it from the main
  window and simplify the checks for moving a split.

- Keep terminal submenus unhighlighted on pointer opening and use the lighter
  Dark-mode selection color when navigating them by keyboard.

- Restrict saved SSH tunnel passwords to a single request from the tunnel's
  own authentication helper (#642).

- Preserve external edits before saving Notes drafts during import. Request
  a fresh review after local saves and keep existing exports intact when
  pending notes cannot be saved (#629).

- Protect notes, external preferences, migration copies and recovery files.
  Reject non-text shortcuts and unverified reuse of server counters. Keep
  read-only feedback consistent and isolate test profile copies (#629).
- Stop protection changes on stale profile files. Explain shortcut conflicts
  and read-only states. Cover retries and external edits in regression tests
  and simplify the related validation and test code (#629).
- Keep password shortcuts and automatic Enter local. Block unverified SSH
  links in workspaces and snippets. Preserve the originals before migrating
  to `data.json` and stop recovery on conflicting edits. Add regression tests
  for these cases (#629).
- Prevent incomplete connection exports from overwriting backups after a failed
  load or pending profile recovery. Healthy read-only instances can still export (#634).
- Keep SSH and SCP passwords out of process environments and arguments (#632).
- Reject unrelated connection imports and preserve existing backups on failed
  exports. Keep live panes protected after SSH failure, ignore stale split
  dialogs and allow failed local panes to close independently. Keep saved
  passwords out of manual SSH authentication and retain split layouts when
  cloning SSH connections. Add regression tests for these cases (#632).
- Preserve terminal appearance assignments in read-only exports and inherited
  settings in profiles saved from a pane. Keep custom font shortcuts local to
  the pane, list profiles and snippets in the clear confirmation, and report
  migration and export size limits. Add regression tests for these cases (#630).
- Keep conflicting add-on operations from being staged across instances and show rejected snippet sends in the preview (#627).
- Open sidebar context menus on button release to avoid a GTK warning when changing selection (#621).

### Removed

- Retire the bundled desktop and upgrade test environments. Keep updater
  checks in the application test suite (#638).

## 0.6.6-beta - 2026-12-09

Integrated beta since `0.6.5-beta`. This release adds the signed add-on catalog
and the external Notes editor, and includes SSH, SCP, and profile storage fixes.
Back up your profile before upgrading. Preparation, validation, and publication
are tracked in [#613](https://github.com/buuuki/termia/issues/613).

### Fixed

- Deliver delayed local profile startup commands only to the shell started for that attempt.

- Release finished terminal process identities during normal use.

- Bound SCP subprocess output buffering during preparation and transfer.

- Bind Git updates to the exact release tag reviewed before application.

- Update connection history incrementally and batch terminal shutdown events.

- Restore the previous session in visible tab order and respect the live tab and split limits.

- Preserve malformed profiles and session snapshots while loading valid entries.

- Clean up verified terminal descendants after the session leader exits naturally.

- Finish terminal and transfer cleanup when saving session data on exit fails.

- Recover encrypted profiles after an interrupted master password change.

- Preserve connections and personal notes if replacing the configuration fails.

- Save connections and settings atomically using private temporary files.

- Validate saved SSH endpoints before starting connections and SCP transfers.
  Show validation errors in the connection editor with a theme-aware warning color.

- Keep SSH session credentials bound to the connection attempt and destination.
  Pass only the server name to the terminal exit callback.

- Keep verified catalog results available when saving the local copy fails,
  and preserve keyboard focus when Add-ons refreshes its list (#585).

- Clear incomplete signed add-on replacements on restart so installation can
  be retried while keeping the installed version (#585).

- Fit the Add-ons window to the initial catalog and keep built-in descriptions
  when a catalog entry omits them (#585).

### Added

- Trace SFTP operations, disconnect failures, and split swaps in debug logs (#606).

- Add signature verification and offline storage for the official Add-ons
  catalog (#585).
- Discover and install compatible add-ons, including Notes, from the official
  signed catalog. Show the previous verified list when offline (#585).

- Offer DNS Lookup in the built-in Add-ons catalog (#598).

- Show success and failure indicators on unfocused local Bash tabs and panes
  when the customized prompt is enabled (#588).

### Changed

- Update the release documentation for the signed add-on catalog, the external
  Notes editor, and profile compatibility when upgrading or rolling back (#613).

- Move the Notes editor to an external add-on while retaining profile storage,
  encryption and backups in Termia (#594).

- Pin the official Add-ons catalog to the published `v0.1.0.dev1` preview
  (#598).

- Allow external add-ons to save pending work before disabling or quitting
  Termia (#596).

- Separate the Notes interface from profile storage in preparation for an
  external add-on (#594).

- Enable the customized local Bash prompt by default and honor the selected
  shell when starting a local terminal (#591).

- Refine tab highlighting, simplify header and server-list icon buttons, and
  align the main window controls across appearance modes (#588).

- Clarify where to check out `termia` and `termia-plugins` when developing or
  testing add-ons (#586).

## 0.6.5-beta - 2026-12-03

Integrated beta since `0.6.4-beta`. Diagnostics, Statistics, SCP and SFTP are
distributed separately. Back up your profile before upgrading. Preparation,
validation and publication status are tracked in [#582](https://github.com/buuuki/termia/issues/582).

### Added

- Show the development cycle, branch and short commit in About for source
  checkouts (#565).

- Add a searchable SSH tunnel manager for local port forwarding from saved
  connections, available from Tools and the connection menu (#563).

- Merge live terminal tabs into split panes with a drop preview, preserving
  their nested layouts and running processes (#561).

- Discover, download and install official add-ons from a resizable, non-modal
  Add-ons window, with checksum verification (#554).

- Swap live split panes through configurable directional shortcuts or by
  dragging the pane name in its status bar, using a preview of that bar (#316).

### Fixed

- Require a connection choice when the SSH tunnel search has multiple matches (#582).

- Isolate simulated notification timer IDs from GLib in tests (#580).

- Limit saved SSH tunnel passwords to the authentication phase (#572).

- Keep About responsive while it reads checkout details from Git (#570).

- Keep the active Retron appearance if saving a profile fails (#568).

- Make the SCP cancellation test independent of real process sessions (#556).

- Align the terminal status bar reveal button with the hide button and remove its focus glow (#552).

- Remove the extra frame around the keyboard shortcut list (#550).

- Hide the terminal status bar close icon to prevent accidental disconnects (#547).

- Flush pending external Statistics data when a terminal session ends (#538).

### Changed

- Use lightweight CI checks for documentation-only pull requests (#559).

- Record the closure of the Notes movement observation (#489).

- Show plugin names without the External suffix in Add-ons (#545).

- Distribute the SFTP explorer separately and apply activation on Save. Keep
  authentication, worker operations and transfer cleanup in Termia (#543).

- Keep SFTP shutdown state and worker inspection in the host service (#543).

- Route SFTP views through named operations and create the worker service in
  the host connection adapter (#543).

- Keep SFTP endpoint credentials and host-key persistence behind the
  connection adapter (#543).

- Pass an operation endpoint and owner ID to the bundled SFTP launcher (#543).

- Distribute the SCP upload UI as a contextual external plugin. Keep host key
  decisions, credentials and transfer cleanup in Termia; disabling SCP cancels
  its transfers while preserving SFTP (#540).

- Distribute Statistics as an external plugin. Preserve profile data and the
  previous activation choice, apply activation on Save, and include the plugin
  in combined CI tests and coverage (#538).

- Pin external Diagnostics sources in CI, run host and plugin integration suites,
  and verify combined coverage inventory with separate totals (#536).

- Separate Diagnostics sources, packaging and plugin tests into the local
  `termia-plugins` tree; retain host contract tests and require both suites
  for combined integration and coverage validation (#536).

- Include external Diagnostics production modules in line and branch coverage
  and document separate application/plugin reporting (#536).

- Cover external-plugin Save/Cancel, locked profiles and partial-failure retry
  in the optional tools dialog regression tests (#536).

- Define experimental API 2 for trusted external plugins, separate Diagnostics
  distribution, lifecycle contracts and in-process security limits (#536).

- Document separate Diagnostics distribution and manual installation for
  existing users in English, Spanish and Catalan (#536).

### Refactored

- Share the initial selection helper across the main, tab and sidebar menus (#578).

### Removed

- Remove unused Notes and dialog methods and test their supported UI actions (#576).

- Remove the obsolete BuiltInTools adapter and verify legacy preferences through
  the active plugin configuration path (#574).

- Remove the bundled Statistics UI and collector and move their coverage to
  the external plugin. Connection history retains its duration formatting (#538).

- Remove the duplicate built-in Diagnostics implementation; retain its Core
  context contract and run sampler/window regression tests against the external
  plugin sources (#536).

## 0.6.4-beta - 2026-11-15

Maintenance since `0.6.3-beta`. Publication status and validation limits are
tracked in [#532](https://github.com/buuuki/termia/issues/532).
At publication, the GTK/Wayland crash (#499) and Notes observation (#489)
remained open.
Back up settings before upgrading: older clients reject the new terminal
status-bar reveal preference and may recover terminal preferences using defaults.
Restore compatible pre-upgrade settings before downgrading; see
[storage compatibility](docs/STORAGE_MIGRATIONS.md#schema-inventory).

### Changed

- Clarify candidate versus published README instructions in EN/ES/CA, theme
  behavior, isolated-profile copy limits and downgrade compatibility. Update
  analyzer and laboratory branch guidance, sidebar/statistics ownership notes
  and the third-party component inventory (#532).

- Require a documented review of current project guidance before every release,
  including prereleases, and block publication on important documentation errors
  (#532).

- Prepare source/package metadata and release guidance for `0.6.4-beta` (#532).

- Set notification backgrounds to 75% opacity while preserving their theme
  colors and leaving text and icons unaffected by background opacity (#530).

- Use regular button styling for snippet creation and category filters in
  the snippet manager, and enable native GTK frames for the snippet list,
  command preview and command editor (#528).

- Integrate terminal status bars with terminal colors and accessible icon
  actions. Group bar visibility and the optional reveal arrow in Terminal
  preferences (#526).

- Simplify Notes draft-search formatting, bind color-drop test callbacks to
  their own results, and format local-profile details through a mapping to
  avoid an unrelated shell-execution analyzer warning (#524).

- Share drag-destination highlighting between server groups and Notes tree
  destinations, using the theme selection color, matching permanent inner
  spacing, and clearing recycled row state.

- Remove the additional 6px left inset from the Notes editor contents while
  retaining the notebook's sidebar spacing.

- Use a transparent Notes list background in Light, Dark and System appearance
  to match the surrounding window, preserving row highlights and Retron styling.

- Make the Notes toolbar frame border transparent without changing its width,
  preserving Retron's dedicated frame styling.
- Add 8px above the Notes toolbar and hide the selected tab's border and shadow
  in Light, Dark and System appearance, retaining its background and Retron styling.
- Show a theme-colored separator above the Notes editor while its toolbar is
  visible in Light, Dark and System appearance, reserving its width when hidden.
- Make Notes toolbar button and font-size control borders transparent in Light,
  Dark and System appearance, preserving their dimensions and Retron styling.

- Increase the multiline paste preview's initial size to 600 × 400 while
  retaining native resizing and editable command confirmation (#518).

### Fixed

- Prevent split dividers from clipping lower status bars or intercepting their
  buttons, and remove extra status-bar gaps in standard themes while retaining
  Retron's separate spacing (#526).

- Match Notes insertion cursor colors to the configured text color, keeping
  the cursor visible on the default dark editor background in Light mode (#524).

- Reject native RGBA color drops in the Notes editor before GtkSourceView's
  color insertion handler, retaining color chooser buttons and text receivers.

- Use GTK's built-in theme for explicit Light/Dark appearance even with a dark
  desktop theme, restoring desktop theme selection for System and Retron (#522).

- Expose a localized New instance action in source and Debian desktop launchers
  so GNOME can explicitly launch another Termia process (#520).

- Remember connections and Notes sidebar widths between sessions using native
  GTK resizing, without additional fixed minimum widths or percentage caps.
  Allow dragging the separators to the edges to collapse either pane and
  remove deferred corrections during connections-sidebar dragging (#464).

## 0.6.3-beta - 2026-11-12

Publication, annotated tag and fresh public asset checks verified in #508.

Integrated beta delivery prepared in #508. This release includes the paste
and Notes interaction changes as a release-specific PATCH scope exception.
At publication, the reported GTK/Wayland crash (#499) and broader Notes
movement investigation (#489) remained open; this delivery did not claim to
resolve them.

### Changed

- Focus Paste by default in multiline paste confirmation and allow editing
  its text before sending it to the original terminal pane (#500).

- Open Notes from Tools, hide its sidebar on each management invocation and
  start Termia with the connections sidebar hidden; retain manual toggles
  and remove the obsolete startup visibility preference (#503).

- Require basic environment details in bug reports and provide commands
  to collect versions without installing tools (#501).

- Record bounded pointer-event diagnostics on Notes category drag test
  timeouts to investigate intermittent CI failures (#489).

### Fixed

- Handle process disappearance during proc stat reads in terminal cleanup
  tests without masking other read errors.

- Keep native pointer motion active until GTK starts category drags in the
  Notes regression test, preserving its deadline and assertions (#489).

- Reopen manually ended local and SSH terminals retained as the only pane;
  use process-specific local actions and status labels, preserving split
  removal and automatic tab closure. Avoid accessing a removed original pane
  when the remaining split exits (#505).

- Validate GitHub draft asset URLs against their release's temporary identifier,
  retaining canonical published links and all integrity checks (#496).

## 0.6.2-beta - 2026-11-09

Publication documentation and release links finalized in #494.

### Added

- Add Retron text-field appearance controls for normal, focused and disabled
  entries, including saved borders, backgrounds and glows (#492).

### Fixed

- Reduce the original Retron text-field cyan focus outline to 1px, retaining
  its 2px offset (#492).

- Render Retron window-control frames on their compact native images rather
  than full-height click targets, with consistent spacing and saved button
  appearance overrides (#492).

### Added

- Add a native titlebar Tools grid replacing the separate Retron editor button,
  with a shared local diagnostics window separating Termia and child resources.
  Sample every five seconds only while open; record bounded history only while
  its section is expanded (#492).

Prerelease since `0.6.1-beta`, including the integrated Retron theme/editor,
terminal protections and interaction fixes (#492). Connection storage upgrades
to schema 4; retain a pre-upgrade backup before downgrading. See
[storage compatibility](docs/STORAGE_MIGRATIONS.md#schema-inventory).

### Changed

- Set the default Retron window background to 75% opacity (25% transparency),
  preserving explicit appearance-profile overrides.

### Refactored

- Share Retron palette, frame and glow defaults between the base theme and
  appearance profiles, preserving rendered styles and saved configurations (#486).

### Added

- Open the Retron editor from a native header button, sharing the existing
  editor window with General preferences and following theme and language
  changes and the connection-unlock overlay (#486).

- Add a Retron-only visual appearance editor with shared and per-component
  border, background and glow settings, reversible live previews and an
  independent atomic profile store. Preserve standard themes, native alerts,
  Notes preferences and terminal sessions (#486).

- Save, select, rename and delete named Retron appearance configurations.
  Protect unsaved changes when switching, retain the original Retron preset,
  and preserve existing single-profile settings when upgrading storage (#486).

### Fixed

- Keep GTK events processing between sidebar click sequences in regression
  tests, allowing native click timeouts to expire on GTK 4.22 (#492).

- Preserve Retron editor checkbox focus and scroll position when toggling
  appearance overrides, updating inherited values without rebuilding the form.

- Open terminal context menus on right-button release and ignore releases with
  other mouse buttons held, preventing mouse input loss after combined clicks
  on Wayland.

- Give the independent Retron editor native minimize/maximize/close controls
  and an automatically hiding scrollbar with a 40px content end margin,
  keeping override checkboxes reachable; use native sliders with lighter
  handles and tracks and visible values for numeric appearance properties (#486).

- Enclose dialog content and action buttons in one shared Retron panel,
  preserving action behavior and the separate native message-alert style (#484).

- Add subtle outer-frame feedback while holding native GTK title handles;
  preserve native movement and exclude message alerts (#484).

- Paint the Retron window canvas once at 50% opacity and reduce the default
  outer halo to 2px blur at 5% opacity; preserve opaque panel and control colors
  (#484).

- Narrow the initial Notes tree pane and its search minimum; slim the Retron
  divider and give the appearance toolbar equal 8px gaps below the tabs and
  above the editor; retain an 8px tabs-to-editor gap when the toolbar is hidden,
  including on restart (#484).

- Make the Retron Notes tab container transparent, use directional toolbar
  toggles, and unify the window, header, tree, editor, toolbar and tab frames
  with the tree's 1px inset line and focus intensity. Round all four Notes tab
  corners like connection tabs (#484).

- Remove an unused variable from the Retron secondary-window regression test
  and align clipboard security guidance with the default selection-copy setting
  (#484).

- Extend Retron frames and native control colors to secondary windows; style
  Notes, snippets, SFTP, history, preferences and update-log containers with
  shared scoped roles, preserving standard themes and saved editor colors.
  Correct the native ListBox CSS node selector and cover provider removal (#484).

- Soften the Retron main-window and focused-terminal borders and halos,
  retaining a visible focus distinction without changing their geometry (#484).

- Make Retron terminal status bars compact capsules with subdued cyan
  borders, saved terminal colors and retro monospace text. Keep halos around
  the shell area only and retain status actions and keyboard focus indicators (#484).

- Use uniform 8px Retron gaps around the main content and between sidebar,
  tabs and terminal panes; match the main window border to the rounded,
  softly lit terminal frames while retaining native resize handles (#484).

- Round Retron terminal containers with native GTK clipping and soften
  focused-terminal and active-tab borders and halos (#484).

- Confine research panel, tab, menu and preview styling to Retron; restore
  System/Light/Dark spacing and states. Add terminal content insets and soften
  the Retron main header border without a halo (#484).

- Hide split-separator lines and backgrounds in Retron, retaining native
  resize interaction and existing separator dimensions between pane borders (#484).

- Make both the outer tab-controls and inner tab-bar backgrounds transparent
  in Retron, preserving individual tab states and existing spacing (#484).

- Separate the native main header, server sidebar and terminal tabs with scoped
  panel borders and spacing; retain the sidebar resize handle and theme the
  multiline-paste preview without changing pasted text or confirmation (#484).

- Align native confirmation alerts with Retron using colored borders,
  matching header colors, content insets and compact action buttons; cover
  both headerbar and non-headerbar GTK titlebars, including backdrop (#484).

- Apply the Retron palette to flat and framed buttons, remove inherited
  button background images and define checked/disabled colors (#484).

- Unify terminal-container, terminal/Notes tab and native menu interaction
  styling with subdued inactive borders, focused-pane lighting and distinct
  keyboard focus, using GTK theme colors or the opt-in Retron palette (#484).

- Preserve keyboard activation after delayed search notifications and keep
  group/section selection visible; allow explicit group folding while
  filtering (`#474`).
- Increase right spacing in Keyboard Shortcuts to prevent the expanded
  overlay scrollbar from overlapping clear buttons (`#475`).
- Keep keyboard input in the real local shell after double-clicking a saved
  profile, deferring native activation until the event finishes and preserving
  deliberate focus changes; cover repeated pointer activation (`#473`).
- Keep Save/Rename workspace dialogs compact by removing the redundant
  required-field marker, explanation and duplicate spacing above the buttons
  while preserving empty-name validation (`#477`).
- Normalize optional local-profile passwords and format regression-test
  imports to resolve static-analysis blockers (`#471`).
- Isolate synthetic process identities in the root-pane exit test from host
  process/session metadata to avoid environment-dependent CI failures (`#468`).
- Let terminal applications receive split-focus keys when no focus move is
  possible; use Ctrl+Shift+Arrow defaults and migrate legacy defaults once
  without replacing custom, disabled or conflicting assignments (`#456`).
- Close the main-menu Import/Export submenu on pointer leave and clear its
  initial and stale pointer highlights while preserving keyboard navigation (`#466`).

### Added

- Choose and reset the Retron container-border color in General preferences
  with a native color picker; preserve border geometry, intensity, other
  themes and semantic status colors (#484).

- Show each terminal pane's connection name and a colored, translated session
  indicator in its status bar. Keep process/error details in tooltips and
  retain names across disconnects, retries and tab renaming (#484).

- Save terminal foreground/background colors independently for each app theme.
  Retron starts with Solarized text on the sidebar's dark background;
  existing terminal color controls customize
  the selected theme and update open panes (#484).

- Research a fixed Retron interface theme with opaque dark surfaces, 1px
  borders, 10px corners and subtle active-pane/tab lighting; keep terminal colors independent
  (`#484`).

- Add automatic copying of completed terminal selections, enabled by default
  for new/missing preferences while preserving saved disabled choices, with a
  success notification and character count. Preserve manual copying and
  native deselection (`#463`).

- Confirm terminal pastes containing line breaks by default, with a read-only
  preview and safe cancellation. Add a General preference to disable the
  protection; include middle-button primary-selection pastes (`#462`).

- Save an optional local-terminal profile password and send it to the active
  pane with the saved-password shortcut; preserve it on clone and export.
  Upgrade connections to schema 4 (`#471`).

- Add a native private SSH key picker to connection forms and clarify password
  storage options, including master-password encryption (`#461`).
- Add an Ubuntu 24.04 GNOME Docker laboratory with native remote
  login, persistent profiles, source snapshots, a GTK panel, pinned test tools
  and English/Spanish/Catalan guides; validate native Wayland/RDP login and
  preserve Ubuntu 26 independently (`#459`).

### Changed

- Rename the research theme from Dark Glow to Retron in the interface and
  documentation, retaining existing saved preferences and internal IDs (#484).

- Separate Termia and snippet shortcut sections with a native GTK separator
  (`#475`).
- Make Keyboard Shortcuts an independent, non-modal, resizable window with
  buttons showing full combinations; preserve compact snippet controls
  (`#468`).
- Move note Save, Delete and Close actions from the editor footer into its
  native tab menu, add Clone, and retain autosave status and modification time
  (`#457`).
- Reduce Notes status-row vertical margins to give the editor more space,
  retaining the shared action-area spacing and horizontal insets (`#457`).

## 0.6.1-beta - 2026-11-02

Maintenance since `0.6.0-beta.4`; this remains a prerelease.

### Changed

- Use a transparent PNG logo in About, preserving the original artwork and
  avoiding a runtime SVG-loader requirement for that dialog (`#452`).
- Open main-menu Import/Export as a native side submenu with its pointing
  arrow (`#452`).
- Keep selectable labels unselected when focused, preserving manual text
  selection and keyboard navigation throughout Termia; remove the obsolete
  About dialog text-selection override (`#452`).
- Fit Data Locations to its contents without scrolling, with monospaced paths
  and top-aligned row labels and status (`#452`).
- Widen snippet management, bound its preview layout and limit newly saved names
  to 30 characters while preserving existing longer names (`#452`).
- Simplify the English, Spanish and Catalan READMEs, retaining the screenshot
  and essential installation and security guidance (`#452`).
- Review update dependencies before applying Git or Debian updates, with one
  native authorization for APT refresh/installation, verified package staging,
  runtime checks, cancellation and recovery of an already-updated clean checkout
  (`#428`). Published beta.4 clients require a manual first transition.
- Simplify updater status and dependency actions, retain selectable bounded live
  installation output, and use **Update Termia** as the final action (`#428`).
- Replace 27 deprecated GTK dialogs and 13 text selectors with modal windows and
  native dropdowns; preserve actions, stored values and lifecycle handling. Match
  the Notes workspace background to its surrounding window (`#335`).
- Remove confirmed unused Notes/sidebar/snippet/updater state, obsolete projection
  calculations, 23 translation keys and unread test bindings. Simplify reviewed
  expressions while retaining active callbacks and stored-data behavior
  (`#421`, `#437`, `#439`, `#441`, `#443`, `#445`, `#447`, `#449`).
- Keep individually reviewed low Bandit findings visible and tied to exact
  occurrences and validated context; retain blocking checks for new findings
  (`#428`).

### Fixed

- Use absolute executables in the Ubuntu 26 RDP configurator and record four
  individually reviewed low Bandit findings without weakening checks (`#454`).
- Dismiss the main menu with one outside click after leaving Import/Export,
  preserving submenu keyboard navigation (`#452`).
- Keep shared dialog buttons and Escape working when GTK recreates their Python
  window wrapper, including on Ubuntu 26 (`#452`).
- Advance snippet selection/variables to preview with Enter, then send the
  explicitly confirmed command once (`#433`).
- Filter repetitive GTK symbolic-mask debug messages in the isolated launcher,
  preserving other diagnostics, process identity and exit status (`#443`).
- Stabilize native Notes drag tests and callback fixtures without hiding
  warnings or weakening checks (`#413`, `#417`).

### Development and validation

- Prepare source/package metadata and release documentation for `0.6.1-beta`
  (`#452`, `#454`).
- Add release-asset consistency checks and prepare the `0.6.1-dev` maintenance
  line with unnumbered beta delivery conventions (`#422`, `#424`, `#426`).
- Extend isolated Wayland lifecycle diagnostics and the optional Ubuntu 26
  GNOME/RDP laboratory, language support, launchers and updater trials
  (`#419`, `#430`). Historical fixtures do not validate this final release.
- Harden updater laboratory inputs, executable paths, downloads and temporary
  permissions. Keep raw runtime evidence and personal data out of Git history
  (`#428`, `#430`).

## 0.6.0-beta.4 - 2026-10-25

Beta prerelease; release validation and limitations are tracked in `#386`.

### Added

- Measure unittest line and branch coverage with the existing private GTK test
  runner, console/HTML reports and CI artifacts, without a minimum threshold (`#398`).

- Run pinned Ruff and Bandit checks in CI, showing existing findings and
  blocking new diagnostics or failed analysis against the Git baseline (`#390`).

- Publish the observable Ubuntu/XFCE KVM laboratory with real sudo/polkit
  upgrade trials, generated synthetic credentials, per-stage evidence and
  English, Spanish and Catalan reproduction guides (`#383`).

- Publish a portable Docker laboratory with a browser desktop, optional Zenity
  manager, runtime-generated SSH fixtures and lifecycle/memory/visual probes.
  Include matching English, Spanish and Catalan setup guides, allowlisted build
  contexts and privacy regression coverage (`#377`).

- Assign a keyboard shortcut to a saved snippet in its compact editor or in
  keyboard preferences. Share assignments by snippet ID, reject conflicts,
  respect the focused pane's scope, and retain variable prompts and final
  preview confirmation. Copies start without shortcuts (`#330`).

- Nest note categories by dragging within their Personal/server scope, or
  return groups to the root via the scope header. Preserve notes and editor
  tabs, reject cycles and cross-scope drops, and back up older notes files
  before upgrading to schema 3. Add Expand all / Collapse all controls with
  search revealing matching notes and their ancestors (`#331`, `#332`).

- Open the snippet manager as an independent GTK window so terminals remain
  usable while snippets are managed. Fit fixed-size category tiles into the
  available width and wrap them into additional rows, align Create snippet to
  the left, place category actions below Back to snippets, and label the return
  action clearly (`#346`).

- Allow each saved SSH server to run a configured command after authentication
  and keep the remote session open with an interactive shell (`#344`).

- Add a hideable notes toolbar with persistent font, size, text color, and
  background preferences and optional line numbers for the plain-text editor.
  Use the requested dark editor and gutter colors. Open
  the modeless notes window in front of its parent while retaining minimize and
  maximize controls. Keep the compact toolbar's scrollbar clear of its buttons
  and its visibility independent of the smaller-font notes list (`#328`).

- Add a dedicated Disconnect action to the SFTP browser, keep Cancel and
  Reconnect SFTP separate, and align all three actions to the right (`#315`).

- Allow changing the master password for encrypted connections and notes,
  verifying the current password and restoring original files if re-encryption
  fails (`#314`).

- Move saved servers between sidebar groups, nested groups, and Ungrouped by
  dragging, without changing their identities or open sessions (`#299`).
- Add restart-applied switch controls for the bundled Statistics and SFTP add-ons.
  Disabled add-ons are omitted from their menus without deleting stored data
  (`#304`).
- Add right-click note actions for editing, cloning, and deleting; cloning saves
  a new note with the same content, category, and server association (`#289`).
- Add a separate notes workspace with standalone and server-linked notes,
  categories, autosave, protected import/export, backup-before-replace
  behavior, and isolated test-profile copying (`#289`).

### Changed

- Prepare source version `0.6.0-beta.4`, Debian version `0.6.0~beta.4-1`,
  translated feature summaries and package-build instructions for final release
  validation; publication remains pending the review in `#386`.

- Organize Help into translated sections covering current workflows and show
  the user's configured application shortcuts (`#369`).

- Keep the terminal tab strip as an explicitly approved composition of GTK
  boxes, buttons, a scrolled window and a stack. Share available tab width,
  preserve theme-derived selection and hover colors, and retain detached
  windows, split panes and lifecycle callbacks (`#374`; supersedes the terminal
  Notebook trial from `#360`).

- Use a native GTK tree model, expanders, list view, and single selection for
  connections, preserving nested groups, search, context actions, expansion
  state, and private server-to-group drag targets. Keep the original sidebar
  background and highlight only rounded icon/title blocks (`#360`).

- Use `Gtk.TreeListModel`, `Gtk.TreeExpander`, and `Gtk.ListView` for the Notes
  tree while retaining nested groups, search, drafts, scope navigation, menus,
  and private drag targets (`#360`).

- Use `Gtk.Notebook` for Notes editor tabs, including native selection,
  reordering, and overflow with rounded tabs, a window-matched header, and a
  theme-derived highlight alongside GTK's blue underline on the selected tab
  while keeping drafts, save guards, and tab actions (`#360`).

- Use GtkSourceView 5 for native Notes line numbers while preserving plain-text
  content, saved visibility, and editor colors; install its runtime dependency
  on supported distributions (`#360`).

- Document the standard GTK control policy and inventory, including the
  confirmation required before introducing custom replacements and the
  existing Core/add-on architecture boundaries (`#360`).

- Use native GTK menus for local-terminal profiles, saved workspaces, terminal
  actions and their Split/Tab submenus, and the tab overflow selector. Preserve
  long titles, scoped dispatch, optional actions and submenu leave-to-close
  behavior; retire the obsolete sidebar menu-row builder (`#360`).

- Use standard GTK popover menus with native arrows for the main menu and
  notes import/export, retaining component-owned actions, optional statistics
  visibility, and write restrictions (`#358`).

- Add a local sandbox test runner with private Xvfb and D-Bus services so the
  complete GTK and SFTP suite can run without a desktop session. Use software
  rendering to avoid DRI3 warnings from the virtual display (`#300`).

- Store notes as plain text and retain only appearance controls in the notes
  toolbar. Preserve existing note content literally, including Markdown-looking
  characters; use round GTK window controls and normal-weight note titles (`#328`).

- Document separate prerelease and stable patch workflows, including the
  criteria for declaring a stable release (`#322`).

- Let built-in System, Light, and Dark appearance inherit GTK colors for
  menus, dialogs, buttons, text, selection, and error feedback. Keep only
  Termia layout rules and terminal-specific colors (`#302`).

- Render note, category, and tab context actions as standard GTK menu rows
  rather than custom framed buttons, with a uniform GTK foreground and no
  unintended initial focus outline (`#302`).

- Use shared eight-pixel spacing and sixteen-pixel insets around dialog action
  areas through the shared dialog-actions helper, including Save workspace
  (`#302`).

- Reuse the shared action-area layout in the independent Notes workspace
  footer (`#302`).

- Apply the shared dialog action layout to note renaming, category editing, and
  password prompts (`#302`).

- Apply the shared action layout to SFTP file selection, prompts, confirmations,
  and the Cancel/Reconnect row (`#302`).

- Apply the shared dialog action layout to Connection History and both
  Statistics dialogs (`#302`).

- Apply the shared action-area spacing and insets to the master-password
  unlock panel, note properties and export-protection windows, and update
  window (`#302`).

- Use standard GTK styling for the Clear history action instead of the
  destructive-action emphasis (`#302`).

- Reduce the bottom inset below the connection-history list while preserving
  the shared dialog action layout (`#302`).

- Apply the shared dialog action layout to the encryption-activation and
  update-install confirmation dialogs (`#302`).

- Replace the Personal/Servers selector and server dropdown with a hierarchical
  notes tree: Personal categories, then servers with notes and their categories.
  Keep categories scoped to their owner, omit empty Uncategorized groups, and
  identify note ownership in tabs. Number new note titles independently by
  scope. Select the existing title when renaming, keep the new-note action in
  the header while the list is hidden, and compact the note Properties window
  (`#309`). Eliminate excess Properties spacing and do not auto-select the first
  note when navigating the tree. Enable server
  creation controls only after a server is selected. Keep servers with saved
  empty categories and the active server scope in the tree, showing unsaved
  drafts under Uncategorized without persisting them. Match notes menus and
  Properties to the main menu's theme-aware surface (`#309`). Size the
  Properties window to its natural content height and inset the bottom Close
  button to eliminate excess blank space; prevent automatic selection of the
  title value. Reduce the outer vertical spacing and pad the details text
  inside its contrasting panel (`#309`).

- Document the initial Core and built-in add-on boundaries, their known pilot
  couplings, and the `app.py` composition-root exception (`#306`).

- Show the selected server in the notes window title instead of a small in-view
  scope label, and keep the general notes title for the unscoped workspace
  (`#289`).
- Replace the note editor's misleading Cancel button with Close tab, using the
  same save, discard, or keep-editing flow as the tab close icon (`#289`).
- Mark the active notes tab with a thin, full-width dark-blue underline without
  side glow; align notes search with the writing area and balance their divider
  insets (`#289`).
- Delineate the notes writing area with a theme-aware background, border, and
  comfortable text insets (`#289`).
- Replace the separate note-category manager with Add category and New note
  buttons together above search, plus folder-row actions for renaming,
  duplicating, and deleting categories; align Add category with the title-bar
  list toggle (`#289`).
- Start or resume an unsaved note draft when opening the notes workspace and
  size note properties to their content; make the notes tab scrollbar slim and
  translucent (`#289`).
- Mark source checkouts on the active development line as
  `0.6.0-beta.4-dev` (`#297`).
- Allow the notes list to collapse, keep multiple note editors open in tabs,
  preserve the active editor when its note list is empty, retain server
  associations, and let the list fill the available vertical space (`#289`).
- Open notes in a scoped list-and-editor view; keep import/export in the general
  manager and size note search for useful text (`#289`).
- Put note search above the sidebar's category groups and group the list toggle
  with the Import/Export overflow menu on the left of the notes window title
  bar (`#289`).
- Move the notes-list toggle outside the collapsible pane so hiding the list
  removes it completely and align the tab and editor left edges when the list
  is hidden (`#289`).
- Group personal notes under expandable category folders and linked notes in a
  virtual Server notes folder; search across all groups and align the note-tab
  bar with its editor when the list is hidden (`#289`).
- Compact note rows to one line, show server names beside linked note titles,
  add a read-only Properties dialog with metadata and content counts, reduce the
  list/editor gap, and suppress the tab bar's drag target outline (`#289`).
- Remove the separate note preview: selecting a note leaves the editor intact,
  and double-clicking opens or activates its editor tab (`#289`).
- Display note timestamps in local time without fractional seconds while
  retaining the full stored timestamp precision (`#289`).
- Replace note titles and metadata selectors in the editor with an automatically
  named draft and a plain text area; save non-empty edits automatically, while
  leaving empty drafts unpersisted (`#289`).
- Highlight the active note tab and allow open note tabs to be reordered by
  dragging, matching terminal-tab behavior (`#289`).
- Name new notes “New note” without an identifier; allow renaming from note
  tabs and list context menus, and move notes between categories by dragging
  them onto category folders (`#289`).
- Integrate note-tab close icons into the tab card, matching terminal tabs
  (`#289`).
- Always autosave non-empty note edits; close saved note tabs immediately, and
  ask whether to save or discard when closing a modified tab.
  Remove the Done action and give the modeless notes window normal window
  controls (`#289`).
- Explain plain-text and password-encrypted note exports directly in the export
  choice, and clarify that the export password is separate from local storage
  protection (`#289`).

### Fixed

- Recognize the approved quality baseline during the initial main promotion,
  with immutable ancestry checks and continued blocking of later diagnostics (`#406`).

- Declare Git as a Debian build dependency so update tests can run in a clean
  package-build environment without adding a runtime dependency (`#402`).

- Update CI checkout, Python setup and artifact actions to Node.js 24 releases
  while preserving the existing quality checks and coverage reports (`#400`).

- Distinguish credential-related UI message identifiers from persisted
  authentication fields, removing 34 Bandit false positives without changing
  displayed text, translations, saved settings or shortcut action IDs (`#396`).

- Compare Bandit dictionary-password findings by their individual key/value
  entries so unrelated edits do not reclassify existing findings as new.
  Preserve detection of changed entries and additional duplicates (`#393`).

- Ask for encrypted connection-import passwords, allow retry/cancellation,
  and retain the target profile's password, storage protection and notes (`#392`).
  Display password feedback using the theme's normal text color.
  Use the equivalent functools.cache decorator for translation caching.
  Name dialog messages for the unlock operation to distinguish UI text from credentials in static analysis.
  Skip import-dialog widget tests when no graphical display is available.

- Bound connection and notes file sizes, decoded content and encryption work.
  Preserve rejected originals and disable editing until recovery and restart
  instead of treating resource limits as corrupt-file recovery (`#392`).

- Reconnect the original SSH or failed local pane in place without closing
  sibling splits, replacing their layout, or cancelling unrelated transfers.
  Ignore obsolete terminal timer callbacks after retries (`#388`).

- Isolate the shutdown termination test from host process sessions so synthetic
  session IDs cannot cause environment-dependent failures (`#383`, `#385`).

- Fail Docker laboratory diagnostics when resource cleanup fails or visual
  probes leave terminal processes running; cover cleanup outcomes and reject
  previously completed manifests with cleanup errors (`#377`).

- Keep connection headers expandable without selecting them, retain compact
  rounded object selection and remove pressed-row inset shadows. Add native
  arrows to tab/server/group menus, clear initial menu highlighting, restore
  terminal-menu keyboard focus after VTE click handling, and close nested
  Split/Tab menus without hiding and reopening their parent (`#380`).

- Document the local Docker design, memory and lifecycle laboratory, including
  source provenance, safe operation and the validated menu/focus findings
  (`#380`).

- Release closed SFTP windows and dialogs after their workers stop, disconnect
  owned native signals without colliding with widget actions, and discard the
  traceback retained by Paramiko's optional Invoke import error (`#375`).

- Release retired tab/pane signal handlers without dropping pending process-exit
  accounting, defer split focus until mapping, and cover native widget lifetimes
  (`#374`).

- Restore the approved terminal tab strip with an automatically hiding horizontal
  scrollbar and a persistent native overflow menu refreshed only when opened.
  Retain private drag reordering, edge scrolling, active-tab reveal and the
  laboratory tab appearance (`#374`).

- Propagate mandatory setup-check failures so source upgrades install missing
  dependencies instead of reporting false success; cover setup failures and
  document Debian/Git Docker compatibility trials on Ubuntu 24.04 and 26.04
  (`#371`).

- Keep focus on the clicked terminal or split pane when opening its context
  menu and pasting; render configured Copy, Paste and New tab shortcuts using
  GTK accelerator syntax, including custom and disabled assignments (`#369`).

- Limit sidebar selection colors to a rounded icon/title block with horizontal
  padding instead of highlighting the entire row (`#360`).

- Keep floating tab drag previews at the full exterior tab size and original
  grab point, with the original translucent selection tint and opacity; only
  dim the source tab left in the bar. Retain existing reorder thresholds (`#360`).

- Restore the connections sidebar's original background and place Reattach to
  main window directly below Show/Hide status bar in detached terminals (`#360`).

- Reduce terminal-tab label padding and remove the native header's dark bottom
  border for a more compact tab bar. Suppress the dark bottom shadow when
  hovering inactive terminal tabs, reduce the gap between tabs, and give close
  buttons a larger circular hover (`#360`).

- Investigate GTK Notebook drag timing with deferred moves and isolated
  overflow stress coverage (`#360`); the final terminal strip uses the approved
  GTK box/stack composition instead of Notebook, retaining private dragging,
  edge scrolling and stale-drop guards (`#374`).

- Keep Notes GTK tests safe in headless CI while retaining GtkSourceView
  integration coverage on a private display (`#360`).

- Keep Notes category rows alive until a left-button drag can start, restoring
  category moves into other groups in the native tree (`#360`).

- Defer Notes tree selection and context-menu opening until GTK finishes the
  right-click event, avoiding a crash when targeting another note (`#360`).

- Restore terminal input after leaving the native Split or Tab submenu and
  dismissing the terminal context menu with an outside click (`#360`).

- Use a standard GTK menu for groups and subgroups, preserving scoped start,
  subgroup creation, editing and confirmed deletion, write restrictions and
  popup lifetime across tree rebuilds (`#360`).

- Use a standard GTK menu for servers, Favorites and Recent connections,
  retaining scoped actions, optional SFTP visibility, write restrictions and
  sidebar scrolling while rejecting stale targets (`#360`).

- Use a standard, reusable GTK menu for note categories, retaining scoped
  rename, duplicate and delete actions, keyboard access and write restrictions
  across tree rebuilds (`#360`).

- Use a standard, reusable GTK menu for saved-note list actions, preserving
  note targets across row rebuilds and saves, click anchoring and storage
  permissions (`#360`).

- Use a standard GTK menu anchored to the right-click position on note tabs,
  preserving rename permissions, focus and popup lifetime around dialogs, and
  rejecting stale targets (`#360`).

- Anchor the terminal-tab context menu to the right-click position and use a
  standard GTK menu, retaining tab actions and rejecting stale targets (`#360`).

- Reduce the snippet manager's default width by 25% to 795 logical px while
  retaining its three columns, actions, and resizable layout (`#330`).

- Open the snippet editor at a compact, resizable 600 × 560 logical px size,
  constrain selectors with long labels, and restore the manager's previous
  size after saving, cancelling, or closing the editor (`#355`, `#330`).

- Wait for the previous SFTP service to finish cleanup before reconnecting,
  retry a failed backend close once off the UI thread, and report exhausted
  cleanup without discarding unresolved resources or polling indefinitely.
  Keep a single exit handler across local/SSH split retries and ignore exits
  from inactive or removed panes (`#319`).

- Retain verified terminal process-group identities through tab disconnection,
  closure, and application shutdown, including forced cleanup after the leader
  exits. Observe SCP/SFTP cleanup for a bounded period, and report failed or
  timed-out cleanup without marking it successful. Reuse captured identities
  when terminal-exit callbacks run, release expired uncertain sessions, and
  track the refreshed SCP identity through cancellation (`#351`).
- Select SFTP directories with one click so they can be downloaded, and open
  them with a double-click or keyboard activation (`#326`).

- Use neutral, theme-aware required-field markers and hints in connection and
  workspace forms, explain the marker in the workspace dialog, and use normal
  menu text for deleting servers, local terminals, and workspaces (`#342`).

- Use standard GTK controls in the independent Notes window, restore it before
  presenting, and defer server-menu activation until after popover focus settles
  on Wayland. Preserve reusable notes and application shutdown (`#339`).

- Keep terminal tabs, note tabs, and saved-note rows private during drag-and-drop
  so text fields cannot insert their internal IDs. Preserve tab reordering and
  moving saved notes between categories. Skip the two widget integration checks
  when no graphical display is available (`#329`).

- Apply the shared action-area insets once in the startup master-password panel,
  reduce excess button spacing, and show neutral error text while retaining its
  reserved message row (`#336`).

- Show a line number on a newly created empty note line immediately after
  pressing Enter, and apply the dark editor background on a fresh profile
  (`#328`).

- Focus the notes editor after the Notes window opens (`#328`).

- Preserve custom tab titles when saving and restoring the previous session (`#324`).

- Prevent dragging a saved server onto the sidebar search field from inserting
  its internal ID as search text (`#299`).

- Let System appearance inherit GTK menu, popover, and note-properties surfaces
  instead of combining a forced light Termia menu with dark desktop controls.
  Derive GTK's dark variant from GNOME's actual system scheme instead of a
  fixed false preference, and update it when GNOME changes while Termia is
  open. Keep isolated test profiles from overriding GTK and GNOME
  configuration (`#311`).

- Show the export/import password prompt correctly with GTK 4 password fields
  instead of calling an unsupported placeholder method (`#289`).
- Keep note-tab close controls independently clickable after saving by avoiding
  nested GTK buttons (`#289`).
- Keep server-note opening responsive, add an explicit Save action and safe
  discard for incomplete drafts, and keep custom/test notes files beside their
  connection files
  (`#289`).

### Refactored

- Keep the SFTP explorer independent from terminal windows and scope its modal
  prompts to SFTP. Coalesce progress updates, show per-file MB and recent MB/s
  with accumulated MB in a tooltip, format file-list sizes in B/kB/MB/GB,
  reject unexpected byte counts, classify
  failures without exposing backend details, preserve connections when cancelling ordinary
  prompts, and observe asynchronous cancellation/cleanup before reconnecting
  (`#327`).

- Move aggregate statistics recording behind a narrow session observer and
  isolate SFTP launching from terminal-session orchestration (`#304`).

### Removed

- Drop write-only terminal session/pane timer-ID fields while retaining all
  GLib timer scheduling and lifecycle callbacks (`#367`).

- Remove the unused dialog-button `last` parameter and test-only note-search
  and singular host-key parsing helpers; exercise the active presenter and
  plural parser instead (`#367`).

- Remove the legacy Notes list renderer, row/header builders, old row-context
  handler and orphaned category CSS; migrate their behavior checks to the
  native GTK tree (`#367`).

- Retire test-only custom Notes menu helpers and the old tab-overflow click
  handler with their three obsolete tests; retain native-menu coverage (`#367`).

- Remove confirmed unused Notes helpers, the superseded prompt settings method,
  an unregistered session-disconnect handler, unused imports and orphaned menu
  CSS; record the evidence and deferred cleanup candidates (`#367`).

## 0.6.0-beta.3 - 2026-09-30

Changes merged after `0.6.0-beta.2`. This release introduces reusable command
snippets and category management, alongside fixes and documentation updates.

### Added

- Add reusable command snippets with scoped storage, category search, explicit
  variable entry, and mandatory command preview before terminal execution
  (`#270`).
- Add persistent snippet-category management, including empty categories,
  renaming, duplication, and non-destructive deletion (`#288`).

### Fixed

- Keep category-tile selection inside the rounded card instead of highlighting
  its square FlowBox wrapper (`#288`).
- Fix category listing visibility and preserve category selection when creating
  snippets (`#288`).
- Reuse persistent snippet windows and suppress selection callbacks while
  rebuilding lists, avoiding native GTK/Gallium lifecycle crashes and hangs
  during repeated editing and execution (`#270`).
- Treat normal nonzero remote SSH shell exits as clean closures instead of
  incorrectly offering reconnection (`#285`).

### Changed

- Publish the 0.6.0-beta.3 application and Debian package versions, and clarify
  the package description as a terminal workspace and SSH connection manager
  (`#295`).
- Document configuration compatibility across versions and recommend backups
  and isolated test profiles (`#293`).
- Redesign snippet management as a three-column view with category counts,
  snippet lists, and a read-only command preview; place category and snippet
  creation actions above their columns, with selection guidance beneath the
  list, while retaining global search and category creation from the editor
  (`#288`).
- Simplify the Manage snippets header and group its actions by purpose (`#288`).
- Remove the redundant Manage categories heading and add a footer Cancel action
  that returns to snippet management (`#288`).
- Show persistent categories as uniform icon tiles with snippet counts in the
  category-management view (`#288`).
- Keep “snippet” terminology in the Spanish and Catalan interface and docs
  (`#288`).
- Migrate connection storage to schema 2 for command snippets, preventing older
  versions from silently discarding snippet data (`#270`).
- Mark the active source checkout as `0.6.0-beta.3-dev` for the next release
  development cycle (`#284`).
- Clarify the beta.2 feature list and release status in the root and localized
  README files (`#282`).

## 0.6.0-beta.2 - 2026-09-17

Changes merged after `0.6.0-beta.1`.

### Added

- Add About-based update checks, verified Debian downloads and explicit
  installation, and guarded Git release updates through independent adapters
  with cancellable preparation (`#274`).
- Add a native SFTP explorer with an isolated transport/service/UI architecture,
  directory navigation, uploads/downloads, progress, cancellation, and confirmed
  file operations without changing terminal layouts or SCP behavior (`#269`).

### Fixed

- Keep saved-password preference sensitivity independent from the close-confirmation setting, require its keybinding to be configured, and explain unavailable options (`#272`).

### Changed

- Clarify the active `0.6.0` beta cadence in `ROADMAP.md`.
- Document release-development branches and keep `main` aligned with published
  releases (`#275`).
- Mark the active source checkout as `0.6.0-beta.2-dev` until the next release
  is prepared (`#277`).

## 0.6.0-beta.1 - 2026-09-15

Changes merged after `0.5.0-beta.3` (released 2026-07-30).

### Changed

- Match the split-pane drag area background to the configured terminal background.

### Added

- Add a validated per-transfer SCP destination prompt, defaulting to
  `/tmp/.termia`, with non-destructive destination checks, safe remote command
  quoting, and phase-specific failure feedback (`#256`).
- Add severity icons to in-app information, success, warning, and error notifications.
- Add configurable `Ctrl+Arrow` keybindings for directional focus navigation
  between local and SSH split panes, with a scrollable shortcut editor (`#218`).
- Preserve custom tab titles and per-pane local working directories in saved
  workspaces, with safe fallback for unavailable paths and no SSH path capture
  (`#214`).
- Add a terminal preference to enable or disable the audible bell, disabled by
  default (`#207`).
- Restore the previous tabs and split layouts on startup after explicit user
  confirmation, using a private snapshot containing only saved connection
  references (`#184`).
- Add a General preference to enable previous-session restoration, disabled by
  default (`#184`).

### Fixed

- Isolate SCP process trees, cancel them safely from every window-close path,
  prevent late transfer phases, and distinguish cancelled outcomes from errors
  with privacy-safe lifecycle diagnostics (`#253`).
- Open the SCP file selector correctly from saved-server context menus while
  preserving session-window ownership for terminal context actions (`#251`).
- Keep connected and failed sibling splits open when closing an original pane
  that is waiting for reconnection (`#249`).
- Remove explicitly disconnected original split panes and clear completed local
  and SSH process identities before later window or application cleanup (`#247`).
- Restore hidden workspace tabs' split proportions when GTK first allocates
  them so every pane is visible without requiring interaction (`#245`).
- Preserve ancestor divider positions and split only the selected pane 50/50
  when adding a terminal to an existing nested layout.
- Avoid showing the same SSH disconnected notification twice when closing an
  active tab.
- Treat managed terminal exits during application shutdown as intentional,
  suppress reconnect notifications, and avoid duplicate forced termination
  requests (`#233`).
- Inspect SSH known-host files asynchronously so connection and SCP startup
  cannot block the GTK interface while `ssh-keygen -F` runs (`#230`).
- Match OpenSSH known-host resolution for non-standard SSH ports to avoid false
  new-host prompts when a compatible entry is stored without the port (`#258`).
- Add an explicit SCP fingerprint dialog for unknown endpoints, with visible
  identity details, confirmation-gated known_hosts persistence, and safe
  cancellation (`#260`).
- Use one native Termia password dialog for SCP fallback authentication instead
  of repeated system SSH_ASKPASS prompts, while keeping the password in memory
  only for the active transfer (`#262`).
- Bind session-specific dialogs, confirmations, terminal preferences, and SCP
  flows to the detached window that initiated them (`#226`).
- Keep a detached window's native and header titles synchronized when its tab
  is renamed, and bind the rename dialog input to that window (`#224`).
- Transfer focus safely before collapsing nested split layouts so closing a
  pane does not leave stale `GtkPaned` focus state (`#219`).
- Prevent Enter in the server filter from reopening a stale selection that is
  absent from the current search results (`#216`).
- Create detached sessions as normal application windows instead of transient
  windows so GTK exposes native minimize, maximize, and close controls while
  preserving tab restoration on close (`#209`).
- Show the tab overflow selector only when the visible tab titles exceed the
  available tab-strip width (`#211`).
- Apply the audible-bell preference through the supported VTE API and expose it
  independently in General preferences (`#207`).
- Apply audible-bell changes immediately to already open terminal panes after
  saving General preferences (`#207`).

### Changed

- Expand split regression coverage across progressive one-to-four-pane layouts,
  every insertion direction, odd sizes, and deferred GTK allocation (`#243`).
- Define `0.6.0-beta.1` as a stabilization checkpoint, prioritize SCP maturity
  before the first stable release, and allow stable pre-1.0 releases while
  reserving `1.0.0` for the long-term compatibility milestone.
- Make closing a detached window close its session, and provide an explicit
  action to reattach the live session to the main window (`#228`).
- Make debug logging focus on privacy-safe Termia lifecycle events, retain
  actionable GTK warnings, and capture Python stacks on fatal signals (`#221`).
- Unify Terminal appearance and local Prompt preferences in one dialog with a
  compact shared live preview, while preserving running shell environments (`#205`).
- Streamline repository maintenance guidance and validation output while
  preserving required test coverage (`#200`).

### Fixed

- Group concurrent application notifications so later events do not hide
  earlier feedback, and report every changed General preference without
  emitting messages for unchanged settings (`#203`).
- Align header and sidebar action buttons, clarify their creation tooltips, and
  mark local-terminal profile creation with a terminal-plus icon (`#197`).
- Enforce a 32-pane total workspace limit without prompting for valid
  workspaces (`#192`).
- Keep the split-connection search dialog open when Enter is pressed without a
  matching saved connection (`#191`).
- Show the startup master-password prompt as a modal layer inside the Termia
  window so it cannot appear on a different monitor, while keeping the locked
  window movable through its header bar (`#182`).
- Preserve split-divider positions when showing or hiding a pane status bar
  and allow status labels to ellipsize instead of forcing pane width (`#189`).

### Added

- Keep up to 40 terminal tabs reachable at normal window widths with a compact
  horizontal overflow strip, automatic active-tab reveal, and a complete tab
  selector (`#199`).
- Limit open terminal tabs globally to 40, including detached tabs; reject
  oversized workspace or group batches before starting processes, and show
  application notifications through a visible temporary overlay (`#195`).
- Save named multi-server workspaces from the sidebar and reopen their tabs,
  independent SSH/local split panes, and split layout safely (`#185`).
- Search saved SSH and local-terminal profiles by keyboard when opening a
  connection in a split (`#187`).

## 0.5.0-beta.3 - 2026-07-30

Changes merged after `0.5.0-beta.2` (released 2026-07-29).

### Fixed

- Toggle the selected pane's session status bar from the terminal context menu
  with translated show and hide actions (`#178`).
- Show a `Close` action automatically for failed panes awaiting reconnection,
  allow them to be removed without retrying, and keep split separators narrow
  when pane status bars are visible (`#174`).
- Preserve translated action tooltips for writable sidebar icon buttons while
  retaining read-only and locked-connection explanations when disabled
  (`#170`).
- Open the configured startup local terminal after cancelling encrypted
  connection unlocking, including in read-only instances (`#172`).

### Added

- Allow split panes in the same tab to connect independently to different
  saved SSH servers or local terminal profiles, with pane-specific status,
  actions, history, statistics, reconnect state, and process cleanup (`#174`).

### Changed

- Synchronize the Spanish and Catalan feature documentation for independent
  split-pane connections (`#176`).

## 0.5.0-beta.2 - 2026-07-29

Changes merged after `0.5.0-beta` (released 2026-07-20).

### Added

- Add Debian packaging metadata, a downloadable `.deb`, and Pyproject build support to install Termia on Ubuntu 24.04 or newer with its desktop icon (`#155`).
- Close tabs with a middle mouse click (`#141`).
- Add an opt-in Debug mode in General preferences and a `--debug` launcher option for GTK/VTE rendering, storage-lock, encryption, and read-only diagnostics (`#125`).
- Add a keyboard shortcut to focus the server filter (`#95`).
- Add keyboard navigation shortcuts for the sidebar and tabs (`#97`, `#99`).
- Add a safety confirmation before starting large server groups (`#89`).
- Allow creating subgroups from the group context menu (`#91`).

### Fixed

- Stop Debug mode from enabling GSK renderer frame statistics that flood the system log, and format structured GLib diagnostics as readable text (`#162`).
- Finalize stale connection-history entries from an earlier Termia process as interrupted instead of leaving them in progress (`#151`).
- Terminate isolated VTE process groups when disconnecting sessions or closing Termia to avoid orphaned terminal and SSH children (`#148`).
- Keep Debug output in Termia's state log instead of forwarding it to stderr/syslog, and show its path in the Debug preference tooltip (`#135`).
- Fix moving a tab to a new window by preserving the previous tab order when selecting the next focused session (`#137`).
- Reset the main menu to its top-level view after closing the Import/Export submenu (`#134`).
- Re-enable write-capable sidebar actions after encrypted connections are successfully unlocked.
- Keep the Debug mode checkbox enabled in General preferences when password shortcut options are present.
- Refresh write actions after encrypted connections are unlocked so preferences and configuration actions are not left disabled.

### Changed

- Define a consistent Termia prerelease and Debian package revision policy (`#166`).
- Add persistent multi-connection session workspaces to the planned roadmap (`#164`).
- Reorder the README feature and setup sections to highlight embedded terminals, split workspaces, SCP uploads, encrypted storage, and quick-start instructions.
- Add and promote an optimized Termia screenshot across the main README, localized documentation, and roadmap.
- Make isolated test profiles clone the current Termia history, statistics, and debug log along with configuration.
- Document the required managed-process cleanup behavior for future VTE features.
- Document the supported Python, GTK, GDK, and VTE runtime baseline and retained compatibility guards.
- Rename the saved-password shortcut settings to avoid implying that Termia executes `sudo`.
- Unify the setup commands and dependency checks (`#93`).
- Synchronize translation catalogs and add automated catalog consistency validation (`#101`).

### Refactored

- Pass tab-triggered terminal lifecycle operations through an explicit callback contract (`#158`).
- Introduce an explicit terminal session registry instead of sharing the `open_tabs` dictionary between window mixins (`#156`).
- Replace the connection history view mixin with an explicitly composed dialog.
- Replace the statistics view mixin with an explicitly composed statistics dialog.
- Pass terminal context-menu actions through an explicit callback contract composed by the application window (`#139`).
- Pass main-menu feature actions through an explicit callback contract composed by the application window (`#132`).
- Extract statistics dashboard metrics and ranking into an explicitly injected, GTK-independent presenter.
- Extract connection-history filtering and display formatting into an explicitly injected, GTK-independent presenter.
- Document the state, services, cross-mixin calls, and dependency hotspots that make up the current `TermiaWindow` mixin contracts.
- Introduce explicit schema versioning and named migrations for connections, settings, statistics, and history files (`#122`).
- Establish an automated unit-test and GTK smoke-test baseline (`#103`).
- Simplify sidebar row state and introduce a normalized sidebar projection (`#105`, `#115`).
- Make history persistence injectable and expose history recovery messages (`#107`).
- Extract SCP file transfers, terminal command/process helpers, split panes, terminal views, and preference sections into focused components (`#109`, `#111`, `#113`, `#117`, `#119`).

## 0.5.0-beta - 2026-07-20

### Added

- Add encrypted connection storage protected by a master password (`#84`).
- Show the locations of Termia's data files from the application menu (`#88`).
- Add a connection history view with JSONL persistence and a Recent sidebar section (`#61`, `#62`).
- Add configurable local terminal profiles, split-layout presets, and local terminal profile cloning (`#64`, `#67`, `#68`).
- Import saved passwords from Ásbrú YAML (`#72`).
- Add favorites to the sidebar and server editor (`#55`).

### Changed

- Bump the application version to `0.5.0-beta` and update the beta-exit roadmap (`#80`, `#82`).
- Customize split separator styling and keep split tabs active while panes remain (`#74`, `#76`).
- Improve terminal context-menu handling and defer menu callbacks safely after popovers close (`#70`, `#74`).
- Focus the previous tab after closing the current tab (`#78`).
- Translate application theme choices and improve multilingual UI coverage (`#52`, `#55`, `#59`).

### Fixed

- Keep the split separator color valid after configuration changes (`#86`).
- Close a split tab after its final pane exits (`#57`).

## 0.4.0-alpha - 2026-06-29

### Added

- Add manual terminal keybinding capture (`#49`).
- Add server file upload via SCP (`#51`).

### Changed

- Migrate UI translations to gettext and bump the application version to `0.4.0-alpha` (`#52`).
- Rename the Spanish language label (`#52`).

### Fixed

- Fix terminal menu separator colors in split panes (`#52`).
- Fix terminal function-key handling (`#52`).

## 0.3.0-alpha.1 - 2026-06-19

### Changed

- Start new installations with the session status bar hidden by default.
- Use JetBrains Mono with the Polaris terminal palette by default.
- Use a white local prompt color by default.
- Add a start-group context action (`#44`).
- Allow secondary Termia instances to run in read-only mode (`#41`).
- Refactor terminal session setup to share terminal, status-bar, and page construction across local, SSH, and split terminals.
- Simplify app settings persistence by passing an `AppSettings` object instead of positional booleans.

### Fixed

- Fix tab closing when split panes remain after a terminal exits (`#43`).
- Refine split separator styling.

### Removed

- Remove placeholder update methods and unused state/imports that did not affect runtime behavior.

## 0.2.0-alpha.1 - 2026-06-14

### Added

- Initial Termia SSH connection manager with server groups, local terminals, tabs, and embedded VTE terminals.
- Add configurable terminal keybindings and terminal tab actions (`#15`, `#26`, `#35`).
- Add terminal split panes (`#37`).
- Add separate application settings storage and configurable connection-storage security options (`#17`, `#19`).
- Add optional local statistics and disable statistics by default (`#21`, `#23`).
- Add system-language detection and English, Spanish, and Catalan documentation.
- Add SSH reconnect prompts, close-on-exit preferences, startup sidebar settings, and server-tree navigation.

### Changed

- Improve terminal font, prompt, tab, sidebar, statistics, and embedded-terminal UI.
- Preserve server-tree expansion state and support group-name searching.
- Improve dependency checks and installation diagnostics.
- Switch the project license to GPL-3.0-or-later.

### Fixed

- Fix recursive group deletion and server validation (`#5`, `#7`).

### Refactored

- Split the application into focused models, stores, helpers, views, and window mixins to establish the current architecture.

## Initial development (0.1.0, untagged) - 2026-06-03 to 2026-06-13

- Introduce Termia with application version `0.1.0` and establish the
  source-checkout launcher, dependency checks, documentation, and issue
  templates. No `0.1.0` or `0.1.0-alpha.1` Git tag exists; the earliest tag in
  the repository is `v0.2.0-alpha.1`, and the first GitHub release is
  `v0.3.0-alpha.1`.
