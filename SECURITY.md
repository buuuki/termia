# Security

## Stored credentials

On the 0.6.7 development branch, Termia stores saved SSH and local-terminal
passwords in `~/.config/termia/data.json`. Earlier versions use
`connections.json`. Protect both files if both exist.

In `Security` preferences, choose plain text or encryption. We recommend
encryption for connections and notes. With encryption enabled, Termia asks for
the master password at startup. If it is lost, Termia cannot recover the encrypted
connection data. The file is written with permissions `0600`, but you should
still not publish, commit, or share it. Prefer SSH keys where possible. A
per-server startup command is also stored with connection settings and runs
automatically on each session start. Treat it as executable configuration; do
not put secrets in it. Exported connection files can contain these commands as
well as passwords, so handle them as sensitive files.

Avoid editing or synchronizing a profile while it is open. Before changing
the master password, Termia checks the saved connections and notes. A storage
mode change also checks preferences. A detected external change or an
unverifiable revision blocks the operation and further writes in this instance.
Preserve any external changes and reopen the profile before trying again.
If preferences change before unlock, reopen the profile before editing.
If notes cannot be loaded, the profile becomes read-only. Restore access
and reopen the profile before editing notes or rotating the password. Export outside the profile and its migration snapshots.
Keep an independent backup. These checks cannot exclude concurrent writers.

Only profiles already using obfuscation offer it as a legacy option. Anyone
with access to an obfuscated file can decode it without a password. Once you
save another mode, you cannot select obfuscation again. Importing an older
obfuscated connection file preserves the destination mode and master password.

Notes are stored separately in `~/.config/termia/notes.json` and follow the
connection storage protection mode selected in Security preferences. Notes may
contain sensitive information; file permissions are restricted to the current
user. Configuration exports containing notes follow the source profile's
protection. Anyone with the file can read plain or obfuscated notes. Enable
encryption before exporting sensitive content. Older standalone encrypted
Notes files require their original export password. Protect pre-replacement
backups as carefully as the original notes.
Notes are never executed or sent to SSH sessions by Termia.
Connection history in `~/.local/state/termia/connections-history.jsonl` can
contain host names, user names, and session metadata, but not terminal commands
or output. Keep it private as well.

The configured password shortcut, `Ctrl+P` by default, sends the saved SSH
or local-profile password directly to the active terminal process, with an optional
trailing `Enter`. Each pane uses its own saved connection or local profile;
unsaved local terminals have no saved password. It does not use the clipboard
or detect whether sudo or another program is requesting a password. Enable it only on trusted desktops and
use it only when the terminal is waiting for a password.

## Configuration transfers

Export only the categories you need. A single JSON file can contain saved
passwords, private key paths, snippets, startup commands and shell settings.
An encrypted source uses its current master password for the export. Plain
text and legacy obfuscation offer no protection against someone who can
read the file. Keep the export private and transfer the password separately.
Private key files, add-on code and activation choices stay on the source.

Import only trusted files. Opening an encrypted file does not establish who
created it. Review commands and connection targets before using the imported
data. Termia preserves the destination's saved-password shortcut, its enabled
state and automatic Enter setting, even with legacy preferences. Enable
encryption at the destination before importing if passwords must stay encrypted.

Before replacing data, close Termia and back up the configuration and state
directories together. A selective export omits history, statistics,
Retron presets and the last session. Temporary recovery journals can contain
readable originals. Keep them private and follow the
[recovery instructions](docs/STORAGE_MIGRATIONS.md#configuration-replacement-recovery)
if Termia reports a conflict. Complete recovery at the original paths before
moving the profile. The [pre-migration copy](docs/STORAGE_MIGRATIONS.md#data-file-migration-and-downgrade)
keeps each file’s original protection. Enabling encryption later leaves
earlier plaintext copies readable.

## SSH tunnel authentication

Termia delivers a saved tunnel password at most once through a private local
socket. It checks the peer's Linux credentials and uses `/proc` to verify that
the expected helper runs as a direct child of the tunnel's live OpenSSH
process. If verification fails, the request receives no password. A rejected
request leaves the password available for the intended helper.

The password stays out of process arguments and environment variables.
Termia removes temporary authentication resources when the tunnel becomes
active or startup ends. These checks assume that the local account and the
helper code are trusted. They cannot protect a compromised account.

## Terminal selection clipboard

Automatic selection copying is enabled by default for new profiles and existing
settings without an explicit choice. A saved disabled choice stays disabled;
the option can be turned off in General preferences. When enabled,
completed terminal selections replace the standard system clipboard. Other
applications and clipboard managers may read or retain that text; keep the
option disabled when selecting sensitive terminal output. Termia's copy
notification shows only the character count, not the selected text, and this
feature does not save clipboard contents to Termia's configuration or logs.

## Local statistics

When enabled, Termia stores aggregate connection and session-duration statistics,
including per-server connection counts, in
`~/.local/state/termia/statistics.json`. It does not count commands or keystrokes,
record terminal input or output, or store clipboard contents. Termia stores
saved command snippets in the same data file as connections.
Statistics are flushed at most every 30 seconds while sessions are active, when
sessions end, and when Termia closes.

## Application updates

Update checks are explicit and contact the public GitHub Releases API. GitHub
receives the normal network request (including the client IP), but Termia sends
no saved configuration, SSH endpoints or credentials. Network responses have
size/time limits. Downloads accept HTTPS only and restrict redirects to GitHub's
official release-asset host. The SHA-256 digest comes from the official API over
TLS; this detects corrupt/substituted bytes but is not an independent publisher
signature and does not protect against compromise of the official repository.

Debian packages require a matching digest, package name, application version,
architecture and an upgrade over the installed package. The desktop polkit agent
handles administrator authentication; Termia never collects that password.
Assisted Git and Debian updates use one pkexec authorization for a fixed helper
from the running Termia installation, executed by isolated system Python with
no shell or target-code imports. The helper validates package arguments and
refreshes signed APT metadata before installation; any refresh failure aborts.
For Debian, it rejects symlink/non-regular files and verifies the expected size
and SHA-256 while copying into its own temporary directory before APT runs.
Only the protected copy is installed, and it is removed when the helper exits.
No administrator password is collected or cached by Termia.
APT resolves dependencies and refuses removals. Already-running installations
are not killed when the UI closes. Temporary packages are removed afterwards;
the updater retains a per-user lock across profiles until the operation ends.

The read-only installation log displays a bounded, in-memory tail of verbose
APT/Git stdout and stderr. URLs and terminal control sequences are removed;
local paths and other identifying output can remain, so review copied logs
before sharing. Termia does not persist this log or connect its stream to
authentication input. Commands that return machine-readable metadata are not
included in the log. Administrator authentication stays with the desktop agent.

Git updates only fast-forward clean release checkouts to a tag fetched from the
fixed official HTTPS repository. Preparation resolves the selected tag directly
and leaves `FETCH_HEAD` untouched. Applying the update requires that the tag
still points to the reviewed commit. Requirements are read as bounded declarative
Debian control metadata from the fetched commit; downloaded Python or setup
scripts are not executed with privileges. Only validated package names are
passed to native APT via pkexec after user approval, with removals prohibited.
Package/runtime verification must succeed before changing the checkout. The
update view has no manual-dependency action; missing requirements or unavailable
assisted installation keep the update pending. Packages installed before a later
failure are not rolled back.

Prepared artifacts are retained while awaiting the user's choice, without
holding the cross-profile lock while awaiting a decision. Each worker operation
reacquires the lock; source identity and package digests are revalidated before
application. Closing before application discards staging; once a system
transaction starts it is allowed to finish. They never reset, stash or force-push. Git hooks
are disabled for updater commands. Git configuration is trusted local state;
do not run a checkout supplied by an untrusted third party. The fetched tag may
remain after cancellation, but the working tree is not changed by preparation.

## External plugins

External plugins execute in Termia's process with the same operating-system
permissions. The supplied capabilities limit architectural coupling, not access
to files, credentials or other process state. Only install trusted plugins;
plugin code can crash or block Termia. Compatibility checks and caught Python
exceptions do not provide isolation.

The Add-ons window can install packages from the official signed catalog after
an explicit user action. Termia verifies the catalog using a pinned public
key and checks package checksums against the signed entries. It also checks
manifests and archive contents. Replacements are verified again on restart.
Other plugins may be installed manually while Termia is closed. A checksum
alone does not authenticate a publisher. `TERMIA_DISABLE_PLUGINS=1` prevents external code from loading
without deleting the installed files or saved choices. See
[ADR-0002](docs/architecture/decisions/ADR-0002-trusted-external-plugins.md).

## Reporting a vulnerability

Do not include credentials, private keys, exported configurations, or server
addresses in public issue reports. Contact the repository maintainer privately
for vulnerabilities that could expose user data.
