# Storage schema migrations

Termia stores connections, notes, settings, statistics, and connection history
in separate local files. Each format carries an explicit schema version where
the format is an object or event payload. External-plugin enablement uses
separate text markers, described below, without a schema version.

## Compatibility policy

- Unversioned files are treated as schema `0` and are migrated to the current
  schema when loaded and subsequently saved.
- The oldest supported format is the unversioned legacy format shipped before
  schema versioning was introduced.
- Schema migrations must preserve user data and remain in the code while that
  legacy format is supported.
- Removing a migration requires a documented support-policy change and a
  major release or explicit user-data migration plan.
- Files with a schema newer than the application understand are rejected and
  backed up through the existing recovery path; Termia must not silently
  discard fields from a future format.

## Current schemas

### External-plugin preferences

The runtime stores each choice in
`CONFIG_DIR/plugins/<plugin-id>-addon.disabled`. `CONFIG_DIR` respects
`TERMIA_CONFIG_DIR`; otherwise it uses the XDG configuration directory's
`termia` subdirectory. Despite the historical filename suffix, the file can
record either state:

| File contents after trimming whitespace | Meaning |
| --- | --- |
| `enabled` | Request activation |
| `disabled` or empty | Request deactivation |
| File absent | Use the installed manifest's `default_enabled` value |

Other contents or read failures report a plugin-state error and prevent
automatic activation. Reading does not rewrite, back up or rename the marker.
These scalar markers are not schema-0 JSON documents and do not use the
connection/settings migration or recovery machinery.

Explicit activation changes write `enabled` or `disabled` followed by a newline
to a private temporary file in the same directory, flush and fsync it, then
atomically replace the marker. This is atomic per plugin, not across all tools.
The optional-tools dialog prevents saving from read-only or encrypted-locked
profiles. The runtime itself does not own the connection store's write guard.

Disabling retains the marker even if closing the plugin fails. Removing plugin
files preserves the saved choice; a retained marker allows the runtime to show
the missing plugin. Reinstalling the same identifier restores that choice.
`TERMIA_DISABLE_PLUGINS=1` blocks loading without changing the saved preference.

Installed code is separate from preferences: it lives in the XDG data
directory's `termia/plugins` subdirectory, overridden by `TERMIA_PLUGINS_DIR`.
Changing that code directory does not move preferences. Configuration
transfers exclude both the activation markers and installed code. Install
compatible, trusted plugin packages separately on the destination.

The laboratory launcher alone copies legacy
`tools/addon-lab/profile/config/*-addon.disabled` markers into its
`config/termia/plugins` directory when the destination does not exist. It
preserves the source and does not overwrite newer choices. Normal application
startup does not perform that laboratory migration.

No connection, settings or notes schema changes are required. Versions without
external-plugin support do not interpret these choices. Keep the markers when
downgrading if the choices must survive a later return to plugin support.

### Retron appearance profile

`CONFIG_DIR/themes/retron.json` is a separate schema-2 document containing
`current`, `presets` and `active_name`. Each appearance retains the schema-1
`theme`, `accent`, `common` and `components` structure. The collection stores up
to 32 named configurations and the active appearance in one atomic write, within
a 2 MiB file limit. Names are NFC-normalized, 1–64 characters, unique ignoring
case, and contain no control characters; they are data, never filenames.
`active_name` is null for an unnamed appearance or names a matching saved preset.
The file respects `TERMIA_CONFIG_DIR`. Appearance values remain validated colors,
bounded numbers, enumerated states/styles and up to three shadows per state.
CSS, selectors, URLs and resources are not accepted. The Retron library stays
local. The terminal appearances category contains reusable terminal profiles,
which are independent of Retron presets.
Existing settings and their schema do not change.

Legacy schema-1 files retain their 64 KiB limit and load as the current unnamed
appearance without writing. Explicit Save, Save as, Rename or Delete writes
schema 2, preserving the current appearance and the remaining configurations.
Back up this file before downgrading to a single-profile checkout: that reader
rejects schema 2 and disables saving rather than overwriting it. Earlier versions
without a Retron editor ignore the file. Standard application themes remain usable.

Missing profiles inherit the existing `app.dark_glow_border_color` in memory.
Loading never writes. Save writes a private temporary file, flushes it and
atomically replaces the profile under the existing instance write guard.
Read-only/locked instances may preview but cannot save. Invalid, oversized,
unknown-field and future-version files remain untouched; saving is disabled
until the incompatible file is recovered outside the running instance.
External file changes also prevent overwriting. Retain a copy before recovery.
Unknown schema versions are protected from overwriting.

Save updates the active configuration; Save as adds a unique name and keeps the
editor open. Both persist the selected appearance and establish the cancellation
baseline. Rename and confirmed Delete persist collection changes immediately,
without saving pending appearance edits. Deleting the active name retains its
appearance as unnamed. Preview, selection and Apply are temporary until saved;
Cancel, Escape, close and shutdown revert to the opening or last-saved appearance.
Switching away from an edited draft requires Save, Discard or Cancel. Cancel does
not undo saved names or deletions. Restore defaults changes the draft to the
immutable original Retron preset, without resetting Terminal/Notes settings or other themes.
An explicit Retron content background overrides those settings only while active.

### Changes to an open profile

For each file, Termia remembers the directory entry and target metadata on
load or after a confirmed write. Direct saves compare the published bytes
with the intended bytes before trusting their revision. A verified rollback
during a protection change refreshes only the restored paths. The revisions
live in memory. Journal formats and stored schemas are unchanged.

Changing the master password checks the saved data and notes, including an
absent notes file. Changing storage mode also checks settings. A stale or
unknown revision stops the operation before writing and makes the window
read-only. A replacement with identical contents can also trigger this guard.
Reopen the profile and inspect the on-disk files before trying again.
After a failed import, reopen the profile even if the previous contents
were restored. Restoring a file can change its identity on disk.
If recovery is pending, follow the journal instructions below.

### Master password change recovery

Termia journals connections and notes before changing the master password.
After an interruption, close other instances and reopen the same profile.
Following a successful rollback, unlock with the previous password.
The [conflict rules](#configuration-replacement-recovery) also apply here.

### Configuration replacement recovery

A storage mode change, import or configuration reset can update several
files. The private configuration journal covers data, notes and settings.
A successful update becomes active after all writes complete. A read-only
instance leaves interrupted work for the next writable startup.

New `TERMTXN2` journals retain the original bytes and SHA-256 fingerprints of
the destination path, original contents and intended contents. Termia rereads
each changed file before committing. During rollback or startup it skips
files already in their original state and reverses its own writes only
when the destination and new contents still match. If another program edits,
removes or redirects a file in conflict with recovery, Termia preserves the
journal and blocks further writes. Older `TERMTXN1` and `TERMROT1` journals
lack these fingerprints and retain their previous recovery behavior.
These checks detect conflicting edits but cannot prevent other programs
from writing between a final check and a filesystem operation.

Keep the journals private. They inherit the protection of each original file
and may contain readable credentials. If recovery is blocked, close Termia
and preserve the files and journal together before resolving the conflict.
Resolve pending recovery at the original paths before moving the profile.
Reopen the same profile after correcting the storage problem. A leftover
`.profile-restore` from an earlier development build also blocks startup.
Preserve that profile for recovery with compatible software.

### Configuration transfer

**Import/Export** transfers selected categories in one JSON file. The source
profile determines whether the export uses plain text, reversible legacy
obfuscation or encryption with its current master password. Import retains
the destination's storage mode and master password. An installed Notes add-on adds a
seventh export category even when disabled. Import accepts notes and their
categories without the add-on, including legacy standalone exports protected
by an independent password. Existing notes are backed up before replacement.
Include source SSH connections to verify links by ID, host, user and port.
Unverified links become personal. The local notes file remains separate.

History, statistics, the last session, Retron
presets, add-on activation markers, add-on code and private key files are
outside the configuration transfer.

- Connections and groups, local terminals, workspaces, snippets and their
  categories, and terminal appearances use the connection file fields.
  Preferences use `settings` alongside them or a standalone settings document
  when exported alone. Older combined files can include embedded preferences.
- Import offers only categories present in the file. Selected lists replace
  local records, even when empty. Omitted or unchecked lists retain their
  records. Notes and categories linked to removed servers become personal.
  Missing appearance assignments can revert to Default after a warning.
- To reuse an existing SSH connection for an imported workspace or snippet,
  include the original connections in the export and deselect them on import.
  Termia checks the ID, host, user and port. A missing source record or a
  mismatch blocks reuse. A display name alone can change. Importing only a
  connection must not reactivate an orphaned workspace by reusing its ID.
- Preferences retain the destination's saved-password shortcut combination,
  enablement and automatic Enter setting, including with legacy input.
  Select both preferences and snippets to transfer snippet shortcuts.

An import cannot reuse an ID with retained server statistics when the old
endpoint is missing. Shortcut values must be strings. A non-string value
rejects the selected preferences and the other selected lists together.
Export outside the active profile to avoid its reserved journals and snapshots.

For full recovery, close all instances and back up the configuration and
state directories together before updating. Their defaults are
`~/.config/termia/` and `~/.local/state/termia/`. Check **Data locations**
for the active paths. Store a protected offline copy separately and restore
matching directories as a set. Keep private keys separately.

### Data file migration and downgrade

The 0.6.7 development branch uses `CONFIG_DIR/data.json`. Termia stops
opening a profile if both `connections.json` and `data.json` exist, even if
their contents match, or if data files or journals from both generations
coexist. Keep all files, close Termia and make a protected copy of the
whole profile. Compare the sets offline. Resolve any pending recovery at
the original paths and choose a single consistent set before reopening.

If only the old file exists, a read-only instance can use it without migrating it.
Before changing the filename, the writer resolves pending legacy journals
and saves the available originals of `connections.json`, `notes.json`,
`settings.json` and `statistics.json` in `CONFIG_DIR/.before-data-<id>/`.
The directory mode is `0700` and file mode is `0600`. Use only a set marked
`COMPLETE`. The copies retain their original bytes. Plaintext copies remain
readable even if you later enable encryption.

The writer creates `data.json` as a hard link to the original, then removes
the old name. It never replaces an existing `data.json`. If the storage
cannot safely complete the snapshot or create the link, the original stays
in place. A file over the storage limit keeps the profile read-only under
its original name. An interruption between steps can leave both names present.
Follow the conflict procedure above before reopening the profile.

This snapshot covers only the listed files. Prefer the full offline copy
for a downgrade. Older versions can start with an empty connection list
and change note links if they cannot find compatible data. Renaming
`data.json` back does not convert schema 5 to schema 4. Close Termia,
preserve newer data separately and restore a compatible set in an isolated
profile. If recovering the four available originals from a complete snapshot,
put `connections.json`, `notes.json` and `settings.json` in the configuration
directory and `statistics.json` in the Termia state directory. Keep their
original names. Verify the isolated copy with a compatible release before use.

### Invalid connection records and session snapshots

If a connections file contains invalid group, server or local-terminal records,
Termia shows the valid records in read-only mode and keeps the original files
and note associations. Imports with invalid connection records are refused.

Import recognizes legacy plain and encrypted Notes exports separately.
It rejects unsupported formats and documents with no supported categories.
An explicit empty list in a supported category is valid. Export uses a
private temporary file and replaces the destination atomically.

If some tabs in a saved session are invalid, Termia can offer the remaining
valid tabs for restoration. It preserves the original snapshot instead of
overwriting it when closing or clearing that session. Back up or move the
invalid files before restarting with a corrected profile or session snapshot.

### Resource limits and recovery

Configuration import requests the file password when needed. Cancelling or
entering an incorrect password leaves current data intact. Termia validates
the file and its resource limits again when the password is submitted.

Connection and notes readers accept files up to 48 MiB, decoded UTF-8 JSON up
to 32 MiB, and PBKDF2 iteration counts from 100,000 to 2,000,000. Writers keep
the existing 390,000 iterations and reject output exceeding the size budgets
before replacing the destination. These limits do not change the schema.
They apply to plain, obfuscated and encrypted storage and their imports.
Compressed data must contain exactly one complete stream.

If an existing connection or notes file exceeds a limit, Termia preserves its
original bytes and does not rename it as corrupt. Editing remains disabled for
that application instance, including after another load or password attempt.
Imports exceeding a limit are rejected before replacing the current data.

To recover, close Termia, preserve the configuration and state directories
offline, and restore a known compatible backup.
For legitimate large files, obtain assistance to reduce or convert a copy
offline within these limits; do not delete records or edit encrypted envelopes
in place. Restart Termia after recovery. Do not upload files containing
credentials or private notes. Isolated test instances use their own profile.

### Schema inventory

- `data.json` (formerly `connections.json`): object schema `5`; embedded legacy settings and
  statistics are extracted into their dedicated files, schema `2` adds
  locally stored command snippets and persistent snippet categories, and
  schema `3` adds an optional per-server startup command. Existing server
  profiles receive an empty command when migrated; empty categories remain
  stored explicitly. Schema `4` adds an optional local-terminal profile password;
  older profiles receive an empty password. Passwords follow the connection
  storage protection mode. Clones and exports of the corresponding connection
  or local-terminal category include those passwords.
  Schema `5` adds named terminal appearances and optional appearance IDs for
  saved SSH connections and local terminals. A named profile stores only its
  overrides for text and background colors, font and size, status bar options,
  and the local Bash prompt. Missing assignments and omitted fields inherit
  the settings in `settings.json`. Split separator settings remain global.
  The appearances and assignments follow the connection protection mode.
  Select terminal appearances together with the connections and local
  terminals that use them. A read-only instance can export both.
  If a schema 4 file fits the size limits but its schema 5 representation
  exceeds them, startup preserves the original and opens the profile in
  read-only mode. A second instance may first detect the limit during
  export. Termia reports the limit and preserves any existing destination.
  Follow [resource limits and recovery](#resource-limits-and-recovery).
  Writable startup migrates and saves older schemas. Read-only loading
  preserves the originals. The published `0.6.6-beta` reads schema 4 and may
  reject a schema 5 file under the old name. Follow the
  [downgrade instructions](#data-file-migration-and-downgrade).
- `settings.json`: object schema `1`; optional `app.connection_sidebar_width`
  and `app.notes_sidebar_width` remember sidebar widths in logical pixels,
  defaulting to 280. Nonnegative integers are retained without a fixed minimum;
  invalid values use the default. Loading does not write.
  Connections window constraints do not replace the preferred width;
  writable instances save an adjusted preference when hiding the sidebar or
  shutting down. Notes saves its current width when hiding the list, closing
  its window or shutting down; read-only or locked instances do not write it.
  `0.6.3-beta` ignores these two new `app` width fields and discards them when
  saving. This does not apply to unknown fields in the `terminal` object below.
  The width fields require no schema bump.
  Optional `terminal.show_status_bar_button` defaults to `true` when absent;
  loading does not rewrite settings. `app.show_session_status_bar` stays in
  place even though its control moves to Terminal preferences. No schema bump
  is needed to read older settings. Before upgrading to `0.6.4-beta`, retain a
  pre-upgrade settings backup: `0.6.3-beta` rejects `terminal.show_status_bar_button`
  when loading, attempts to move the file to `settings.json.invalid-*`, and
  continues with default terminal settings. This field is written on a normal
  settings save even if its default value was never changed. Before returning
  to `0.6.3-beta`, close Termia and restore compatible pre-upgrade settings,
  retaining newer data separately. The application can still start after this
  recovery, but customized terminal settings may no longer be active.
  Legacy terminal palette and color values
  are normalized by a named migration.
  The local Retron research theme adds the `dark_glow` value to the existing
  `app.theme` string without a schema change. Choose System/Light/Dark before
  opening that profile in an older client, which does not recognize the new
  value and may replace it on save.
  Retron is the display name; the stored `dark_glow` identifier, CSS class and
  existing `dark_glow_border_color` preference retain their compatibility names.
  The rename requires no migration and preserves all per-theme colors.
  Optional `app.terminal_colors_by_theme` maps System/Light/Dark/Retron to
  foreground/background pairs. Older settings seed the three standard themes
  from their existing terminal colors; Retron initially uses Solarized text
  on the sidebar surface (`#839496` on `#182231`). Existing saved pairs,
  including a previous Solarized background, remain unchanged.
  Loading selects the current theme's pair in memory;
  the next normal writable save persists the map. Read-only loading never
  writes or backs up settings solely to initialize these pairs. Invalid entries
  fall back per theme without discarding other valid pairs. Font, size, ANSI
  palette and prompt remain shared settings. Explicit theme color profiles
  bypass the old Solarized-default/font heuristic, retaining chosen fonts.
  The legacy `terminal.foreground` and `terminal.background` fields retain the
  active pair for compatibility. No schema bump is required; older clients
  ignore the optional app field and discard it on saving. Back up settings
  before downgrading to preserve all per-theme customizations.
  Optional `app.copy_on_selection` defaults to `true` for new profiles and
  older settings without this field. An explicitly saved `false` remains
  disabled; invalid non-boolean values remain disabled. Loading the new
  default does not rewrite settings. Preference exports include this choice.
  Older clients can read settings but discard this field on save, so
  check the preference after downgrading and upgrading again.
  Optional `app.dark_glow_border_color` defaults to `#55BAC9`. It accepts an
  opaque six-digit hex color; missing or malformed values fall back to the
  default without discarding the remaining settings. The Retron editor seeds
  its independent profile from this legacy preference; General links to the
  editor instead of maintaining a second border-color control.
  Other themes ignore it; unrelated preference saves preserve it. It adds no
  schema change and is separate from terminal colors and semantic status roles.
  Older clients ignore this app field and discard it on saving, so retain a
  settings backup before downgrading if the custom color must be preserved.
  Optional `app.split_focus_shortcuts_version` defaults to `1` in new profiles.
  Old profiles without the marker migrate only legacy `Ctrl+Arrow` split-focus
  assignments to `Ctrl+Shift+Arrow`. Custom and disabled assignments survive;
  an occupied destination leaves an existing assignment unchanged, or disables
  a missing split-focus assignment rather than creating a conflict. The marker
  is saved with preferences so later deliberate `Ctrl+Arrow` choices survive
  restarts. Read-only loading never writes this migration. The object schema
  is unchanged; older versions may discard the marker on save, so retain a
  settings backup before downgrading and check shortcuts after upgrading again.
  Optional `app.keybindings` entries named `snippet:<id>` assign shortcuts to
  stable snippet IDs. This extends the existing action dictionary without
  changing object fields or the schema version. Old settings have no snippet
  assignments; this snippet extension does not change ordinary action defaults.
  Export includes these assignments only when both preferences and snippets
  are selected. Older versions can still read the file but may discard snippet
  action keys when normalizing or saving settings. For compatibility,
  retain a settings backup before downgrading if these assignments are needed.
  Duplicate snippets receive new IDs and no assignment. Removing a snippet or
  its scope target prunes its assignment on the next connection save. Shortcut
  edits reject conflicts and stale concurrent changes before modifying data.
- `notes.json`: object schema `3`; stores notes and persistent note categories
  separately from connections. Categories carry an optional `server_id` and
  schema 3 adds an optional `parent` category name within that same scope.
  Names remain unique per scope; missing parents and cycles are rejected.
  Schema 2 categories migrate as root-level groups. Before the first save of
  an older schema, Termia backs up the original bytes as `notes.json.backup-*`,
  preserving its encryption or obfuscation. Read-only loading does not rewrite
  or back up files. Older Termia versions cannot read schema 3; restore that
  backup before downgrading, after saving any newer notes via configuration export.
  When a removed server's categories become personal, those incoming groups
  are flattened to avoid invalid hierarchies when names collide with personal groups.
  Schema 1 shared category names migrate to each scope that uses them; unused
  legacy categories remain personal. The notes file follows the connection storage
  protection mode; importing a notes export replaces the file only after
  validation and, when existing notes are present, a backup.
- `statistics.json`: object schema `1`. External Statistics uses the existing
  file through the host profile. Removal and reinstallation retain aggregates.
  A saved plugin activation choice overrides the legacy `statistics_enabled`
  setting; a new profile defaults to disabled.
- `connections-history.jsonl`: each event uses schema `1`; unversioned events remain
  readable and receive the current version when rewritten.
