import json
import os
import sys
import tempfile
import unittest
from contextlib import closing, contextmanager
from pathlib import Path
from unittest.mock import Mock, patch

from termia.models import AppSettings
from termia.plugin_preferences import read_preference, saved_plugin_ids
from termia.plugin_runtime import PluginRuntime
from termia.stores import ConnectionStore

CODE = """API_VERSION = 2
class Controller:
    def __init__(self):
        self.opened = False
        self.closed = False
        self.fail_open = False
        self.fail_close = False
    def show(self, language):
        if self.fail_open: raise RuntimeError("synthetic opening failure")
        self.opened = True
    def close(self):
        if self.fail_close: raise RuntimeError("synthetic closing failure")
        self.closed = True

def create(**capabilities):
    return Controller()
"""


class PluginRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.initial_modules = set(sys.modules)
        self.temp = tempfile.TemporaryDirectory(prefix="termia-plugin-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "plugins"
        self.profile = Path(self.temp.name) / "profile"
        self.package = self.root / "sample/src/sample"
        self.package.mkdir(parents=True)
        self.entry = self.package / "__init__.py"
        self.entry.write_text(CODE)
        self.manifest = self.root / "sample/plugin.json"
        self.data = {
            "id": "sample",
            "name": {"en": "Sample"},
            "version": "0.1",
            "icon": "computer-symbolic",
            "module": "sample",
            "capabilities": [],
            "api_version": 2,
        }
        self.save_manifest()
        self.state = self.profile / "sample-addon.disabled"

    def tearDown(self):
        for key in tuple(sys.modules):
            if key.startswith("termia_plugin_") and key not in self.initial_modules:
                del sys.modules[key]

    def save_manifest(self):
        self.manifest.write_text(json.dumps(self.data))

    def runtime(self, **kw):
        return PluginRuntime(self.root, self.profile, {}, **kw)

    def saved(self, value):
        self.profile.mkdir(exist_ok=True)
        self.state.write_text(value)

    def test_session_events_follow_saved_activation(self):
        self.data["capabilities"] = ["session_events"]
        self.save_manifest()
        self.entry.write_text(CODE + """
def record(self, event, value):
    self.last_event = (event, value)
Controller.on_session_event = record
""")
        runtime = PluginRuntime(self.root, self.profile, {"session_events": 1})
        runtime.set_enabled("sample", True)
        instance = runtime.plugins["sample"].instance
        runtime.publish_session_event("connection_started", "sample-server")
        self.assertEqual(instance.last_event, ("connection_started", "sample-server"))
        runtime.set_enabled("sample", False)
        runtime.publish_session_event("duration_finished", 3.0)
        self.assertEqual(instance.last_event, ("connection_started", "sample-server"))

    def test_explicit_choices_without_loading_plugins(self):
        self.assertIsNone(read_preference(self.state))
        self.assertFalse(self.profile.exists())
        self.saved("")
        missing = self.profile / "absent-addon.disabled"
        missing.write_text("enabled\n")
        (self.profile / "bad.id-addon.disabled").touch()
        (self.profile / "catalog.json").touch()
        self.assertEqual(list(saved_plugin_ids(self.profile)), ["absent", "sample"])
        self.assertIs(read_preference(self.state), False)
        self.assertIs(read_preference(missing), True)
        self.assertNotIn("termia_plugin_sample", sys.modules)

    def test_bad_marker_only_blocks_its_own_plugin(self):
        self.saved("invalid")
        (self.profile / "absent-addon.disabled").write_text("enabled")
        with (
            self.assertLogs("termia.plugin_runtime", level="ERROR"),
            closing(self.runtime(legacy_defaults={"sample": True})) as runtime,
        ):
            self.assertEqual(runtime.plugins["sample"].problem, "addon_state_failed")
            self.assertIsNone(runtime.plugins["sample"].instance)
            self.assertTrue(runtime.plugins["absent"].requested_enabled)
        self.assertEqual(self.state.read_text(), "invalid")

    def test_saved_disable_overrides_previous_profile_choice(self):
        self.assertTrue(self.runtime(legacy_defaults={"sample": True}).plugins["sample"].requested_enabled)
        self.saved("disabled")
        self.assertFalse(self.runtime(legacy_defaults={"sample": True}).plugins["sample"].requested_enabled)

    def test_application_uses_legacy_settings_until_plugin_choices_are_saved(self):
        from termia.app import TermiaApp

        for identifier in ("sftp", "statistics"):
            directory = self.root / identifier
            package = directory / "src/sample"
            package.mkdir(parents=True)
            (package / "__init__.py").touch()
            (directory / "plugin.json").write_text(
                json.dumps({**self.data, "id": identifier}),
                encoding="utf-8",
            )

        root = Path(self.temp.name)
        settings_path = root / "settings.json"

        def open_store():
            return closing(ConnectionStore(
                root / "connections.json",
                settings_path=settings_path,
                statistics_path=root / "statistics.json",
                lock_path=root / "instance.lock",
                history_path=root / "history.jsonl",
                notes_path=root / "notes.json",
            ))

        @contextmanager
        def open_runtime(store):
            app = TermiaApp()
            # Keep real activation and persistence while the plugin loader
            # tests cover importing executable packages.
            with (
                patch.object(PluginRuntime, "_create", side_effect=lambda _: Mock(spec=["show", "close"])),
                patch("termia.app.PLUGINS_DIR", self.root),
                patch("termia.app.PLUGIN_SETTINGS_DIR", self.profile),
                patch.dict(os.environ, {"TERMIA_DISABLE_PLUGINS": "0"}),
            ):
                app.initialize_plugins(store)
                with closing(app.plugins) as runtime:
                    yield runtime

        def active_ids(runtime):
            return {identifier for identifier, plugin in runtime.plugins.items() if plugin.instance is not None}

        with open_store() as store, open_runtime(store) as runtime:
            self.assertEqual(active_ids(runtime), {"sftp"})

        settings_path.write_text(json.dumps({"app": {"statistics_enabled": True}}), encoding="utf-8")
        with open_store() as store:
            with open_runtime(store) as runtime:
                self.assertEqual(active_ids(runtime), {"sftp", "statistics"})
            store.update_optional_tools(statistics_enabled=True, sftp_enabled=False)
            store.update_app_settings(AppSettings(theme="system"))
            store.data.statistics.connections = 4
            store.save_statistics()

        with open_store() as store, open_runtime(store) as runtime:
            self.assertEqual(active_ids(runtime), {"statistics"})
            runtime.set_enabled("statistics", False)
            runtime.set_enabled("sftp", True)

        with open_store() as store, open_runtime(store) as runtime:
            self.assertEqual(active_ids(runtime), {"sftp"})
            self.assertTrue(store.data.app.statistics_enabled)
            self.assertFalse(store.data.app.sftp_enabled)
            self.assertEqual(store.data.statistics.connections, 4)

    def test_new_plugin_is_disabled(self):
        runtime = self.runtime()
        self.assertFalse(runtime.options("en")[0][3])
        self.assertNotIn("termia_plugin_sample", sys.modules)
        self.assertFalse(self.profile.exists())

    def test_activation_and_disable_persist(self):
        runtime = self.runtime()
        runtime.set_enabled("sample", True)
        instance = runtime.plugins["sample"].instance
        runtime.show("sample", "es")
        self.assertTrue(instance.opened)
        self.assertEqual(self.state.read_text().strip(), "enabled")
        runtime.set_enabled("sample", False)
        self.assertTrue(instance.closed)
        self.assertEqual(self.state.read_text().strip(), "disabled")
        self.assertFalse(runtime.options("en")[0][3])

    def test_similar_identifiers_load_independent_packages(self):
        identifiers = ("mi-plugin", "mi_plugin", "mi_hplugin")
        for identifier in identifiers:
            directory = self.root / identifier
            package = directory / "src/sample"
            package.mkdir(parents=True)
            (package / "__init__.py").write_text("from .identity import IDENTITY\n" + CODE)
            (package / "identity.py").write_text(f"IDENTITY = {identifier!r}\n")
            manifest = {**self.data, "id": identifier, "default_enabled": True}
            (directory / "plugin.json").write_text(json.dumps(manifest))

        runtime = self.runtime()
        self.addCleanup(runtime.close)
        modules = []
        instances = []
        for identifier in identifiers:
            with self.subTest(identifier=identifier):
                plugin = runtime.plugins[identifier]
                self.assertEqual(plugin.problem, "")
                self.assertIsNotNone(plugin.instance)
                self.assertEqual(plugin.loaded_module.IDENTITY, identifier)
                modules.append(plugin.loaded_module.__name__)
                instances.append(plugin.instance)
                runtime.show(identifier, "en")
                self.assertTrue(plugin.instance.opened)
        self.assertEqual(len(set(modules)), len(identifiers))
        self.assertEqual(len({id(instance) for instance in instances}), len(identifiers))
        runtime.set_enabled(identifiers[0], False)
        self.assertTrue(instances[0].closed)
        self.assertTrue(all(not instance.closed for instance in instances[1:]))

    def test_saved_activation_loaded(self):
        self.saved("enabled")
        runtime = self.runtime()
        self.addCleanup(runtime.close)
        self.assertIsNotNone(runtime.plugins["sample"].instance)

    def test_legacy_disabled_marker_preserved(self):
        self.data["default_enabled"] = True
        self.save_manifest()
        self.saved("")
        self.assertFalse(self.runtime().options("en")[0][3])

    def test_blocked_launch_preserves_choice_without_import(self):
        self.saved("enabled")
        option = self.runtime(blocked=True).options("en")[0]
        self.assertEqual(option[2], "addon_launch_disabled")
        self.assertTrue(option[3])
        self.assertFalse(option[4])
        self.assertNotIn("termia_plugin_sample", sys.modules)

    def test_incompatible_manifest_can_be_disabled(self):
        self.data["api_version"] = 999
        self.save_manifest()
        self.saved("enabled")
        runtime = self.runtime()
        self.assertEqual(runtime.options("en")[0][2], "addon_incompatible")
        self.assertTrue(runtime.options("en")[0][4])
        runtime.set_enabled("sample", False)
        self.assertEqual(self.state.read_text().strip(), "disabled")

    def test_missing_code_can_be_disabled(self):
        self.entry.unlink()
        self.saved("enabled")
        runtime = self.runtime()
        self.assertEqual(runtime.options("en")[0][2], "addon_missing")
        runtime.set_enabled("sample", False)
        self.assertFalse(runtime.options("en")[0][3])

    def test_missing_manifest_retains_saved_choice(self):
        self.manifest.unlink()
        self.saved("enabled")
        runtime = self.runtime()
        self.assertEqual(runtime.options("en")[0][2], "addon_missing")
        runtime.set_enabled("sample", False)
        self.assertEqual(self.state.read_text().strip(), "disabled")

    def test_malformed_metadata_does_not_abort_host(self):
        self.manifest.write_text("not-json")
        self.saved("enabled")
        runtime = self.runtime()
        self.assertEqual(runtime.options("en")[0][2], "addon_metadata_failed")
        runtime.set_enabled("sample", False)

    def test_module_api_rejected(self):
        self.entry.write_text(CODE.replace("API_VERSION = 2", "API_VERSION = 999"))
        self.saved("enabled")
        runtime = self.runtime()
        self.assertEqual(runtime.options("en")[0][2], "addon_incompatible")
        self.assertNotIn("termia_plugin_sample", sys.modules)

    def test_unsupported_capability_rejected_before_import(self):
        self.data["capabilities"] = ["unknown"]
        self.save_manifest()
        runtime = self.runtime()
        self.assertEqual(runtime.options("en")[0][2], "addon_incompatible")
        self.assertNotIn("termia_plugin_sample", sys.modules)

    def test_import_failure_can_be_disabled(self):
        self.entry.write_text('raise RuntimeError("synthetic import failure")')
        self.saved("enabled")
        runtime = self.runtime()
        self.assertEqual(runtime.options("en")[0][2], "addon_load_failed")
        runtime.set_enabled("sample", False)
        self.assertEqual(self.state.read_text().strip(), "disabled")

    def test_close_preflight_preserves_activation_and_allows_retry(self):
        with closing(self.runtime()) as runtime:
            runtime.set_enabled("sample", True)
            plugin = runtime.plugins["sample"]
            instance = plugin.instance
            instance.prepare_close = Mock(return_value=False)

            self.assertIs(runtime.shutdown_blocker(), plugin)
            with self.assertRaisesRegex(RuntimeError, "not ready to close"):
                runtime.set_enabled("sample", False)

            self.assertTrue(plugin.requested_enabled)
            self.assertEqual(self.state.read_text().strip(), "enabled")
            self.assertIs(plugin.instance, instance)
            self.assertFalse(instance.closed)

            instance.prepare_close.return_value = True
            self.assertIsNone(runtime.shutdown_blocker())
            runtime.set_enabled("sample", False)
            self.assertEqual(self.state.read_text().strip(), "disabled")
            self.assertTrue(instance.closed)
            self.assertIsNone(plugin.instance)

    def test_close_preflight_exception_blocks_shutdown(self):
        with closing(self.runtime()) as runtime:
            runtime.set_enabled("sample", True)
            plugin = runtime.plugins["sample"]
            plugin.instance.prepare_close = Mock(side_effect=RuntimeError("synthetic save failure"))

            with self.assertLogs("termia.plugin_runtime", level="ERROR"):
                self.assertIs(runtime.shutdown_blocker(), plugin)

            self.assertFalse(plugin.instance.closed)

    def test_close_failure_keeps_disabled_preference(self):
        runtime = self.runtime()
        runtime.set_enabled("sample", True)
        instance = runtime.plugins["sample"].instance
        instance.fail_close = True
        with self.assertRaises(RuntimeError):
            runtime.set_enabled("sample", False)
        self.assertEqual(self.state.read_text().strip(), "disabled")
        option = runtime.options("en")[0]
        self.assertFalse(option[3])
        self.assertEqual(option[2], "addon_cleanup_pending")
        self.assertIs(runtime.plugins["sample"].instance, instance)
        instance.fail_close = False
        runtime.close()

    def test_open_failure_does_not_abort_host(self):
        runtime = self.runtime()
        runtime.set_enabled("sample", True)
        instance = runtime.plugins["sample"].instance
        instance.fail_open = True
        runtime.show("sample", "en")
        self.assertTrue(instance.closed)
        self.assertEqual(runtime.options("en")[0][2], "addon_open_failed")
        runtime.set_enabled("sample", False)

    def test_failed_persistence_does_not_enable(self):
        runtime = self.runtime()
        self.profile.write_text("synthetic obstruction")
        with self.assertRaises(OSError):
            runtime.set_enabled("sample", True)
        self.assertIsNone(runtime.plugins["sample"].instance)
        self.assertFalse(runtime.plugins["sample"].requested_enabled)

    def test_shutdown_closes_active_plugin(self):
        runtime = self.runtime()
        runtime.set_enabled("sample", True)
        instance = runtime.plugins["sample"].instance
        self.assertIsNone(runtime.shutdown_blocker())
        runtime.close()
        self.assertTrue(instance.closed)
        self.assertIsNone(runtime.plugins["sample"].instance)


if __name__ == "__main__":
    unittest.main(verbosity=2)
