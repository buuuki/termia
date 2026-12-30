# Termia

Termia is a GTK 4 terminal workspace and SSH connection manager for Linux.
It brings local and remote sessions, saved workspaces, and file transfers
together in embedded VTE terminals.

This README describes `0.6.6-beta`. Follow validation and publication
in [#613](https://github.com/buuuki/termia/issues/613).

![Termia showing multiple embedded SSH terminal sessions](img/termia-screenshot.png)

[Español](docs/README.es.md) · [Català](docs/README.ca.md) · [Roadmap](ROADMAP.md)

## Features

- Local and SSH terminals with tabs, split panes, and detachable windows.
  Use `Ctrl+Shift+Arrow` to move between Termia panes; `Ctrl+Arrow` remains
  available to terminal applications such as tmux.
- **Customize local prompt** is enabled by default for local Bash. When a
  command finishes out of focus, the tab, pane border, and status bar pulse.
  A green ✓ or red ! stays visible until you return to that terminal.
- Connections organized in nested groups, favorites, and recent connections.
  Deleting a saved connection requires confirmation.
  The connections sidebar starts hidden; use its header button to show it.
  Connections and Notes remember their sidebar widths between sessions.
  Their native separators can be dragged to either edge to collapse a pane,
  without fixed minimum widths or percentage caps.
- Native private SSH key file picker when creating or editing a connection.
- On the 0.6.7 development branch, create reusable profiles with **+** in
  **Terminal** preferences. Customize text and background colors, the font, the status
  bar or the local Bash prompt. Each untouched setting inherits **Default**.
  Assign the profile when editing an SSH connection or saved local terminal.
  Right-click a terminal and choose **Appearance of this terminal…** to adjust
  its colors, font size or status bar for that terminal. The selector shows
  **Default**, the active profile, or **Custom** for edits in that terminal.
  **Save as profile…** selects the new profile in that pane. It keeps the
  selected profile’s visual overrides and your edits. Other settings continue
  to follow **Default**.
  With a custom font size, `Ctrl++` and `Ctrl+-` resize only the focused pane
  for the current session. With an inherited size, they change **Default**
  and all panes that inherit its size.
  In **Terminal** preferences, the trash button removes the selected profile
  and returns its assignments to **Default** when you save. With **Default**
  selected, you can reset the font and the active theme's terminal colors.
  To transfer these profiles, select **Terminal appearances** along with
  the connections or local terminals that use them. Clearing the configuration
  removes all appearance profiles, snippets and snippet categories. Notes are kept.
- Deleting a saved local terminal profile requires confirmation.
- Optional saved passwords for local terminal profiles. Enable the saved-password
  shortcut in preferences and press `Ctrl+P` (default) when `sudo` requests it;
  the active pane receives its own saved password, with optional Enter.
  The shortcut does not detect password prompts. Storage follows Security
  preferences; see [storage compatibility](docs/STORAGE_MIGRATIONS.md) before upgrading.
- Saved workspaces and optional restoration of the previous session.
- Drag an attached terminal by its status bar. Drop it on another pane in
  the same tab to swap places, or pause over another tab until it opens and
  drop on the highlighted edge to move the terminal there as a split.
  Directional swap shortcuts can be assigned in keyboard preferences.
- Use **Minimize terminal** in the status bar to hide a split while its
  session keeps running. Open the grid icon on its tab and select the terminal
  to restore it, or drag it from that menu to a split edge in the same or
  another tab.
- Merge terminal tabs by dragging the source tab and pausing over the
  destination tab. Move into the terminal and drop on the highlighted edge.
  Running sessions and nested splits move together. Drop on the tab strip
  to reorder tabs, or drop the tab on the desktop to open it in a separate
  window with its title bar.
- Choose **Detach pane** in a live terminal's three-dot menu to move it to
  its own window. If it is the only pane, its tab leaves the main window.
  You can also drop the pane on the desktop if the desktop accepts the drop.
  To dock it into an existing tab, drag the connection dot to the highlighted
  split edge. Drag the status text or empty space in the bar to move the window.
- Use **Fold terminal content** in the status bar of a floating detached
  split to keep the session running in a compact window. Use **Restore
  terminal content** to recover its previous height. You can also re-dock
  the split while folded.
- Per-pane status bars show the connection name and a colored session-state
  indicator; process and error details are available in the tooltip.
  Local terminals show Starting, Running or Finished and use End terminal /
  Open terminal. After manually ending the only terminal in a retained tab,
  Open terminal (local) or Connect (SSH) starts a new session in that pane.
  Disconnecting a split still removes it; automatic tab closure is unchanged.
  The three-dot menu offers End terminal or Disconnect. The ↑ icon hides
  the bar and the circular arrow opens or reconnects a finished session.
  A detached pane has no title bar. Its status bar has window controls
  to minimize, maximize or restore, and close. Tooltips name each action.
  When hidden, ↓ in the terminal's upper-right corner reveals that pane's bar.
  Terminal preferences contains default bar visibility and the reveal-button
  option (enabled by default).
- Automatic copying when terminal selection finishes, enabled by default
  and configurable in General preferences. A success notification reports the character
  count, including spaces and line breaks, once the clipboard accepts the text.
  Click elsewhere in the terminal to clear the highlight without losing the copy.
- By default, Termia asks before pasting text with line breaks. You can change
  this in General preferences. Check the destination before pasting. The preview
  identifies the local pane or shows the SSH connection name, `user@host` and
  port. Termia cannot detect further SSH connections opened from the shell.
  The resizable editor uses the pane's font, size and colors. The line count
  updates as you edit. Choose Paste to confirm. It has initial focus.
  Enter in the editor inserts a newline and Tab moves to the buttons.
  Cancel or Escape sends nothing. With protection enabled, Termia treats
  middle clicks as paste even in terminal applications that handle mouse events.
- SCP uploads and a native SFTP file explorer with transfers and cancellation.
- Reusable command snippets with categories, scope, variables, and shortcuts;
  commands are previewed before sending them.
- Personal and server-linked notes with autosave, categories, and import/export.
  Install and enable the Notes add-on to open **Tools → Notes**.
  Termia retains your saved notes when the add-on is disabled or removed.
  The notes sidebar opens hidden each time and can be shown with its header button.
  Right-click a note tab to rename, delete, clone, save, or close it; the editor
  retains its save status and modification time.
  The insertion cursor follows the editor text color. Use the toolbar color
  choosers to change colors; dragging a color onto note text does not insert it.
- Local connection storage with optional master-password encryption.
- [Selective configuration transfer](#configuration-transfer) between Termia
  profiles and a separate option to import connections from Ásbrú YAML.
- Connection history and optional Statistics and SFTP add-ons.
- Configurable appearance, keybindings, and English, Spanish, and Catalan UI.
  Keyboard Shortcuts opens independently so terminals remain usable; changes
  apply on Save, and its buttons show full combinations.

**Retron** is available under **General → Theme**: solid dark
surfaces, subtle colored 1px borders, 10px corners and soft active-pane/tab lighting.
Light and Dark use GTK's built-in theme variants; System follows the desktop.
These choices do not change desktop settings. Each app theme saves
its own terminal text/background colors; Retron starts with Solarized text
on the sidebar's dark background (`#182231`).
Use Terminal preferences to change those colors for the selected theme at any
time. Notes editor colors remain independent. Retron adds terminal content padding and a subdued
main header without a halo.

Titlebar and server-list icon buttons use icon feedback without a surrounding
frame. Retron applies the same treatment to tab close buttons and the tab list
selector. Selected tabs have a stronger fill than tabs under the pointer.

With Retron active, use **Tools → Retron appearance editor** in the titlebar grid or
**General → Retron appearance editor** to open the same visual editor.
**Text fields → Focused component** controls entry and numeric-field borders and glows.
Customizing the focus border replaces the fixed cyan outline; keep a visible
border or glow for keyboard navigation. Notes uses its separate component.
Set a common style or customize a component and state;
check a property's box to override its inherited value. Borders, solid/gradient
backgrounds and up to three glows update live. Apply is temporary; Save persists
the profile. Use **Save as…** to keep a named configuration and continue editing.
The Configuration selector offers saved profiles, the current unnamed appearance
and Original Retron. Save updates the selected named profile; switching with
unsaved edits offers Save, Discard changes or Cancel. Rename and confirmed Delete
update the saved collection immediately; deleting a profile keeps the current
appearance. Up to 32 profiles can be stored, with unique names of 1–64 characters.
Cancel, Escape and closing the editor undo appearance changes since opening or
the last Save/Save as; they do not undo saved names or deletions. Restore defaults
is reversible until saved. Original Retron is always available.
The editor remains readable and native alerts retain their separate appearance.
Standard themes are unaffected. Terminal backgrounds are solid, with no blur or
ANSI-palette changes; an explicit Retron background temporarily overrides the
separate Terminal/Notes preference while Retron is active. See
[profile storage](docs/STORAGE_MIGRATIONS.md#retron-appearance-profile).

Retron also styles secondary window frames and shared Notes, snippets, SFTP, preferences
and update-log containers. Notes editor colors remain independent; native desktop portal
dialogs may retain the system theme.

Diagnostics, Statistics, SCP, SFTP, DNS Lookup, and Notes are distributed
separately. Open **Add-ons** and choose **Download and install**.
Termia verifies the catalog signature and checks the package against the signed
checksum. Enable the add-on and click **Save** to use it immediately. Reinstalling
an existing add-on stages its replacement until restart and preserves its
activation preference. In development builds, use the trash button to schedule
an installed add-on for removal. You can continue using Termia until you restart.
Termia then moves the installed package to the system Trash and keeps profile
data and activation preferences.

The previous `0.6.5-beta` offered Diagnostics, Statistics, SCP, and SFTP from a
built-in list and included its own Notes editor. To use the external Notes
editor in `0.6.6-beta`, install and enable **Notes** from **Add-ons**.
DNS Lookup needs the local `dig` command for DNS and `whois` for WHOIS.

The window remains usable alongside terminals and can be resized. Plugins run
with Termia's permissions. Only install trusted plugins.

With the plugin installed and enabled, the titlebar **Tools** grid opens
**Termia diagnostics**, an independent
window shared by the windows of the same application process. It separates CPU,
resident memory, threads and file descriptors of Termia and its local children,
and lists sessions, VTE terminals and SSH clients. Monitoring runs only while
open, approximately every five seconds. History is off while its section is
collapsed (the default); expanding it starts a new capture of up to 60 readings
in memory. Collapsing it stops recording and updating that panel. It never
contacts or measures remote servers. CPU uses 100% per core; summed resident
memory can count shared pages multiple times. SSH clients do not prove remote
authentication/connectivity. Possible orphan detection covers retained process
identities and children observed while monitoring, not all historical processes.
Unavailable values show a dash. No commands, environment variables or credentials
are collected and the tool does not terminate processes.

With SCP enabled, **Send files to server** appears in server and SSH terminal
menus. Disabling it cancels pending selections and uploads. Statistics preserves
its saved preference and history when disabled or removed.

### SSH tunnels

Open **Tools → SSH Tunnels**, or right-click a saved SSH connection and choose
**Create SSH tunnel** to preselect it. Search by connection name, user, host, SSH port or group. Matching connections
appear directly in the list, with their endpoint and group path. Select one
when several match. Enter a free local port and the destination host and port, then select
**Start tunnel**. If a web service is listening on port 80 on the SSH server
itself, enter destination `127.0.0.1:80` in the two destination fields and
local port `8080`. Once active, open `http://127.0.0.1:8080` on your computer.

The local listener is reachable only from your computer. The SSH server opens
the connection to the destination and must allow TCP forwarding. Termia uses
the saved connection details and OpenSSH's default known-hosts files and
requires the server key to be trusted already. It supports saved passwords
and explicit, default, or agent-provided keys. OpenSSH configuration files,
including options such as `ProxyJump`, and interactive authentication prompts
are outside this tool's scope.

Closing the tunnel window or a terminal tab leaves the tunnel running. Select
**Stop tunnel** or quit Termia to close it. Tunnels are cleared on exit.

## Release status

The download and tag commands below apply once `0.6.6-beta` is published.
Until then, use the [`0.6.5-beta` release page](https://github.com/buuuki/termia/releases/tag/v0.6.5-beta).
See the [changelog](CHANGELOG.md#066-beta---2026-12-09) for changes since that
release. The [GTK/Wayland crash #499](https://github.com/buuuki/termia/issues/499)
remains under observation.

Before upgrading, close Termia and make a backup of your profile. Verify the
activation of the add-ons you use after upgrading. If you need to return to the
previous release, keep a separate copy of newer data and restore the
pre-upgrade backup. See [storage compatibility](docs/STORAGE_MIGRATIONS.md#schema-inventory)
for older versions and format-specific limitations.

## Install on Ubuntu 24.04 or newer

Debian package:
[termia_0.6.6.beta-1_all.deb](https://github.com/buuuki/termia/releases/download/v0.6.6-beta/termia_0.6.6.beta-1_all.deb).

```bash
sudo apt install ./termia_0.6.6.beta-1_all.deb
```

APT installs the required dependencies, desktop launcher, and icon.
Launch **Termia** from the applications menu or run `termia`.

### Run from source

```bash
git clone https://github.com/buuuki/termia.git
cd termia
./scripts/termia-setup.sh install
python3 run_termia.py
```

The setup script checks runtime dependencies and installs a user-local launcher.
It supports Debian/Ubuntu/Linux Mint, Fedora, and Arch package managers.
Restart Termia only after setup succeeds; rerun setup if you move the checkout.
Use `./scripts/termia-setup.sh uninstall` to remove its launcher while keeping data.

Right-click Termia's icon in GNOME's dock or application grid and select
**New instance** to open another process. When sharing the same profile, the
second instance is read-only. Existing source installations must rerun
`./scripts/termia-setup.sh install` to update the launcher.

In General preferences, **Light** and **Dark** use GTK's built-in appearance,
independently of the desktop theme. **System** follows the desktop; **Retron**
uses its own styling. This does not change the desktop's settings.

### Runtime requirements

Python 3.10+, GTK 4, GtkSourceView 5, and the GTK 4 VTE namespace `Vte 3.91`.
Termia is tested on Ubuntu 24.04 and 26.04. Ubuntu 22.04 and earlier
do not provide the required GTK 4 VTE runtime.

## Updates

**`0.6.0-beta.3` and `0.6.0-beta.4` require a manual first upgrade to a later PATCH version.**
Back up your profile, close Termia, and install the new .deb over the old one.
There is no need to uninstall first.

For a clean source checkout, after the release tag is published:

```bash
git status --short
git fetch https://github.com/buuuki/termia.git tag v0.6.6-beta
git merge --ff-only v0.6.6-beta
./scripts/termia-setup.sh install
```

Stop if the first command lists local changes or the merge cannot fast-forward.
Complete setup before restarting; see
[storage compatibility](docs/STORAGE_MIGRATIONS.md) before downgrading.

About opens with the application version. In a development checkout, it then
shows the development version, branch (when available) and short commit once Git
responds. Published installations show the release version.

From 0.6.1-beta, **About → Check for updates** detects newer beta/RC maintenance
within the same MAJOR.MINOR series, including later stable releases.
Stable installations are offered stable releases only.

The updater verifies downloads and reviews dependencies before installation.
Supported Git and Debian installations can use native administrator authorization
for required packages. Automatic Git updates require a clean release checkout on
main or its release tag; development branches and local changes need manual updates.
Unsupported cases retain the official release link. Let an installation finish,
then restart Termia; it does not update Debian-only rebuilds of the same app version.

## Help and isolated testing

In the left side of the main header, the sidebar, main menu and new tab buttons appear in that order. Open **Help** from the main menu for workflows and your configured shortcuts.
Choose **What’s new** in Help to see the installed version, feature and fix
summaries, and the release notes link. Select a feature in the lateral list
to read what changed and how to find it, and view an available demonstration or screenshot in the same independent window, while continuing to use Termia. An announced release opens the dialog
once per writable profile after you install or upgrade. Summaries and bundled
demonstrations work offline. The full release notes link opens the browser.
Manage Statistics and SFTP in **Add-ons**. Activation changes apply on **Save**.
Install the SFTP explorer through **Add-ons** as described above. The explorer follows
your previous SFTP preference until you save a plugin choice. Disabling SFTP
closes its explorers and cancels their transfers.

To try a checkout with an empty profile, or a separate copy of selected data:

```bash
./scripts/run_test_instance.sh --fresh
./scripts/run_test_instance.sh --fresh --copy-current-config review
```

Copying always creates a fresh private destination, even without `--fresh`.
It ignores `TERMIA_TEST_DATA_DIR` and refuses linked files, conflicting
data generations and pending recovery. Avoid editing the source during copying.

Both commands create a new isolated profile and leave your usual profile unchanged.
The second copies connections, notes, settings, connection history, statistics
and the debug log from the standard XDG locations. It does not copy saved Retron
appearance profiles or the previous-session snapshot, and it does not use
`TERMIA_CONFIG_DIR` or `TERMIA_STATE_DIR` to locate the source profile.
Copied files may contain credentials and private data. Isolation of the profile
does not prevent connections to saved servers; use synthetic data for trials.
The launcher prints the profile's configuration and state paths. These files
remain after closing Termia; remove the disposable profile when no longer needed.
Read
[CONTRIBUTING.md](CONTRIBUTING.md) for development checks and diagnostics.

## Configuration transfer

On the 0.6.7 development branch, open **Import/Export → Export configuration**.
Select one or more categories for a single JSON file. You can select SSH
connections and groups, local terminals, workspaces, snippets and their
categories, terminal appearances, and application and terminal preferences.
An unlocked, complete profile can export even in a read-only window.
Encrypted exports use the source profile’s current master password.
Plain text and legacy obfuscation leave the contents readable without a key.

In a writable destination, choose **Import/Export → Import configuration**.
Enter the source password if prompted. All available categories start selected.
Review the counts and warnings, then uncheck anything you want to keep.
**Each selected list replaces the local list. An empty list clears it.**
For example, importing two connections over ten leaves two. The destination
keeps its storage mode, master password and saved-password shortcut settings,
including the key combination, enabled state and automatic Enter.

When transferring a workspace or snippet linked to an SSH connection, export
the connection too. You can uncheck connections on import to reuse a local
one if its ID, host, user and port match. If Termia cannot verify that match,
export again with the original connections included. Missing appearance
profiles can fall back to **Default** after a warning.

Export outside the profile and its migration copies. If preferences change
while Termia waits for the password, reopen the profile before editing.
If notes failed to load, restore access and reopen before rotating the password.
When importing preferences, shortcut values must be text. Retained statistics
prevent reusing a removed server's ID if its identity cannot be verified.

Installing Notes adds a seventh choice for notes and categories, even when
the add-on is disabled. Select it alone or with other categories. Include
the original SSH connections to verify server links. Notes and categories
without a verifiable link become personal.

When exporting Notes, Termia saves pending drafts and keeps the editor open.
If a draft cannot be saved, Termia cancels the entire export.

Save drafts before importing Notes. If Termia detects an external change to
the destination profile before saving a draft, it blocks writes and keeps
the editor open. If Termia itself saves a draft during confirmation, the
preview is out of date. Open **Import configuration** again to review the
updated counts. You can do this without restarting Termia.

**Import configuration** also accepts older standalone Notes exports with
their original password if encrypted, even without the add-on. Termia backs
up existing notes before replacing them. Omit Notes to keep local content.
Notes and categories linked to removed
servers become personal. A configuration export omits history, statistics,
the last session, Retron presets, add-on activation choices, add-on code and
private key files. For full recovery, close Termia and keep a separate copy of
the [configuration and state directories](docs/STORAGE_MIGRATIONS.md#configuration-transfer).

Before migrating `connections.json` to `data.json`, Termia saves local copies
of the available original files. These keep their original protection, even
if you enable encryption later. See [migration and downgrade](docs/STORAGE_MIGRATIONS.md#data-file-migration-and-downgrade)
before opening the same profile with an older release.

## Data and security

Configuration and notes are stored under `~/.config/termia/`; history and
statistics are under `~/.local/state/termia/`. Back them up before upgrading.
Saved credentials and exports may contain readable passwords unless encrypted.
In **Security**, choose plain text or encryption. We recommend encryption
for connections and notes. Keep your master password safe because Termia
cannot recover it.

Before changing protection, Termia checks the files it would rewrite.
If the profile has changed on disk, the window becomes read-only. Reopen
the profile and check the changes before trying again. For a pending
recovery, [preserve the profile and journal](docs/STORAGE_MIGRATIONS.md#configuration-replacement-recovery).

Only profiles already using obfuscation show that legacy option. Obfuscated
data remains readable without a password. Once you save a different mode,
you cannot reselect obfuscation. You can still import older obfuscated
connection files without changing the destination profile’s protection.

Treat saved startup commands and Bash prompt templates in imported
configurations as executable configuration. Termia does not keep a history of terminal commands,
output, or keystrokes. See [SECURITY.md](SECURITY.md) for storage, exports,
and update security.

The SFTP backend supports saved endpoints, SSH-agent/default keys, or passwords;
OpenSSH aliases, ProxyJump, hardware-key providers, and interactive MFA are not
supported. Existing destinations are not overwritten, and partial files or
directories may remain after a cancelled or failed transfer. Verify unknown
host fingerprints before accepting them; changed host keys are refused.

## Build a Debian package

From the repository root on Ubuntu 24.04+ or a compatible Debian system:

```bash
sudo apt build-dep .
dpkg-buildpackage -us -uc -b
```

The package is created in the parent directory as
`termia_0.6.6~beta-1_all.deb`. A local build is separate from the official
release asset and does not necessarily have the same checksum.

## Documentation

- [Contributing and validation](CONTRIBUTING.md)
- [Versioning](docs/VERSIONING.md) and [storage migrations](docs/STORAGE_MIGRATIONS.md)
- [Architecture](docs/architecture/overview.md)

## License

[GNU GPL v3.0 or later](LICENSE). Runtime dependencies are provided separately
by the operating system; see [third-party notices](THIRD_PARTY_NOTICES.md).
