# Termia add-on API 2

API 2 is the experimental interface for trusted external add-ons. Add-ons run
inside Termia with its operating-system permissions. See
[ADR-0002](decisions/ADR-0002-trusted-external-plugins.md) for the architecture
decision and [Add-ons](addons.md) for the component contracts.

## Layout and manifest

Place each add-on in its own directory below
`${XDG_DATA_HOME:-$HOME/.local/share}/termia/plugins`, or under the root selected
by `TERMIA_PLUGINS_DIR`. The loader discovers `<id>/plugin.json` and imports
`<id>/src/<module>/__init__.py`. Use relative imports for code in your package.

| Field | Accepted value |
| --- | --- |
| `id` | Matches `[a-z][a-z0-9_-]*` and the add-on directory name. |
| `name` | Map of language keys to nonempty names. Include `en` for fallback. |
| `version` | Nonempty string. Official archives must match their signed catalog version. |
| `icon` | Nonempty icon name string. |
| `module` | Package name matching `[a-zA-Z_][a-zA-Z0-9_]*`. |
| `api_version` | Integer `2`, matching the module's `API_VERSION = 2`. |
| `capabilities` | List of host capability names. Use `[]` when none are needed. |
| `default_enabled` | Optional boolean, defaults to `false`. A saved choice takes precedence. |

## Factory and lifecycle

Export `create(**capabilities)` using the capability names declared in the manifest
as keyword parameters. The runtime rejects unknown capabilities and mismatched API
versions. Return a controller with `show(language)` and `close()`. Support repeat
opening, and stop the add-on's workers and timers and release its windows on close.
Run GTK operations on the main thread.

Add-ons applies activation on **Save** and discards pending choices on **Cancel**.
The host saves activation separately from the installed package and keeps that
choice when the add-on is removed. An optional `prepare_close() -> bool` may block
disable or normal shutdown to let the user retry a failed save. Return `True` to
continue. Any other result or an exception blocks the operation.

Modules remain loaded until process exit. Restart after a manual installation or
code replacement. The signed catalog handles official downloads and stages
replacements for restart. See [Signed add-on catalog](signed-addon-catalog.md).

## Host capabilities

Request only the capabilities the add-on uses. Numeric values are versions of the
named capability.

| Capability | Value or operation |
| --- | --- |
| `attach_window` | Associates a GTK window with Termia's application. The add-on owns its lifetime. |
| `apply_style` | Applies a host style role to a widget. Roles are `panel`, `content`, and `text_frame`. |
| `diagnostics_context` | Returns a fresh diagnostic snapshot as a dictionary. `context` is a compatibility alias. |
| `statistics_data` | Reads and saves profile-scoped statistics aggregates. |
| `session_events` | Version `1`. Implement `on_session_event(event, value)`. See [Statistics](addons.md#statistics) for the event values. |
| `scp_upload_ui` | Version `1`. Supplies contextual SCP views. See [SCP](addons.md#scp). |
| `sftp_explorer` | Version `1`. Supplies a contextual explorer driven by a host operation facade. See [SFTP](addons.md#sftp). |
| `notes_data` | Provides note data and profile-backed editing. Controllers requesting it must implement `show_session(language, server_id)` and `prepare_close()`. |
| `notes_ensure_writable` | Returns whether profile writes may proceed. |
| `notes_show_error`, `notes_show_toast` | Display localized error or status text supplied by the add-on. |

SCP and SFTP are contextual tools. An enabled add-on with a valid module and
neither contextual capability is offered through **Tools**. The host can apply
additional availability rules to its Notes entry.

## Minimal add-on

From the checkout root, create a temporary plugin directory:

```bash
demo_plugins=$(mktemp -d)
mkdir -p "$demo_plugins/api2-demo/src/api2_demo"
```

Save this as `$demo_plugins/api2-demo/plugin.json`:

```json
{
  "id": "api2-demo",
  "name": {"en": "API 2 demo"},
  "version": "0.1.0",
  "icon": "help-about-symbolic",
  "module": "api2_demo",
  "api_version": 2,
  "capabilities": ["attach_window"]
}
```

Save this as `$demo_plugins/api2-demo/src/api2_demo/__init__.py`:

```python
from gi.repository import Gtk

API_VERSION = 2


class Demo:
    def __init__(self, attach_window):
        self.attach_window = attach_window
        self.window = None

    def show(self, language):
        if self.window is None:
            window = Gtk.Window(title="API 2 demo")
            window.set_child(Gtk.Label(label="Hello from a Termia add-on"))
            self.attach_window(window)
            window.connect("close-request", self.on_close_request)
            self.window = window
        self.window.present()

    def on_close_request(self, window):
        self.window = None
        return False

    def close(self):
        if self.window is not None:
            window, self.window = self.window, None
            window.destroy()


def create(*, attach_window):
    return Demo(attach_window)
```

Launch an isolated Termia profile with the example:

```bash
TERMIA_PLUGINS_DIR="$demo_plugins" scripts/run_test_instance.sh --fresh api2-demo
```

Open **Add-ons**, enable **API 2 demo**, and click **Save**. Choose **API 2 demo**
from **Tools**. Its window shows the greeting. Close it and open it again, then
disable the add-on and save. Its window closes and its entry disappears from
**Tools**.
