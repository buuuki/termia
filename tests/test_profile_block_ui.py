# SPDX-License-Identifier: GPL-3.0-or-later
import unittest
from types import MethodType, SimpleNamespace
from unittest.mock import Mock

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from termia.app import TermiaWindow
from termia.i18n import translate_key
from termia.keybinding_preferences import KeybindingPreferencesMixin
from termia.profile_transaction import ImportTargetChanged, ProfileRecoveryError
from termia.security_preferences import SecurityPreferencesMixin
from termia.tabs import TabsMixin


class ProfileBlockUITests(unittest.TestCase):
    def test_enable_encryption_clears_both_entries_before_closing(self):
        for response, failure in (
            (Gtk.ResponseType.CANCEL, None),
            (Gtk.ResponseType.OK, None),
            (Gtk.ResponseType.OK, ImportTargetChanged()),
            (Gtk.ResponseType.OK, ProfileRecoveryError()),
        ):
            with self.subTest(response=response, failure=failure):
                host = SecurityPreferencesMixin()
                host.t = str
                host.toast_label = Mock()
                host.refresh_translated_chrome = Mock()
                host.store = SimpleNamespace(update_connection_storage_mode=Mock(side_effect=failure))
                first, second = Mock(), Mock()
                first.get_text.return_value = second.get_text.return_value = "synthetic"
                dialog = Mock()

                def closed(first=first, second=second):
                    first.set_text.assert_called_once_with("")
                    second.set_text.assert_called_once_with("")

                dialog.destroy.side_effect = closed
                host.on_master_password_response(dialog, response, first, second, Mock())
                dialog.destroy.assert_called_once_with()
                if response == Gtk.ResponseType.CANCEL:
                    host.store.update_connection_storage_mode.assert_not_called()
                else:
                    host.store.update_connection_storage_mode.assert_called_once_with("encrypted", "synthetic")
                if failure is not None:
                    host.toast_label.set_error.assert_called_once()

    def test_open_keybindings_form_reports_the_current_write_block(self):
        for recovery, message in ((False, "profile_changed_on_disk"), (True, "profile_recovery_failed")):
            with self.subTest(recovery=recovery):
                host = KeybindingPreferencesMixin()
                host.t = str
                host.toast_label = Mock()
                host.ensure_writable = MethodType(TermiaWindow.ensure_writable, host)
                host.store = SimpleNamespace(
                    read_only=True, recovery_pending=recovery, profile_stale=not recovery,
                    encryption_locked=False, update_keybindings=Mock(),
                )
                dialog = Mock()
                host.on_keybindings_settings_response(dialog, Gtk.ResponseType.OK, [], {})
                host.store.update_keybindings.assert_not_called()
                host.toast_label.set_error.assert_called_once_with(message)
                host.toast_label.set_label.assert_not_called()
                dialog.destroy.assert_called_once_with()

    def test_main_title_preserves_a_single_local_name_and_read_only_state(self):
        host = Mock()
        host.t = lambda key: translate_key(key, "es")
        host.store = SimpleNamespace(read_only=False, encryption_locked=False)
        host.sync_window_title_with_visible_session = MethodType(TabsMixin.sync_window_title_with_visible_session, host)
        local = SimpleNamespace(detached_window=None, server_id=None, title_locked=True, title="Local", panes={})
        remote = SimpleNamespace(detached_window=None, server_id="ssh", title_locked=True, title="SSH", panes={})
        host.session_registry.sessions.return_value = [local]
        TermiaWindow.refresh_translated_chrome(host)
        host.set_title.assert_called_with("Local")
        host.store.read_only = True
        TermiaWindow.refresh_translated_chrome(host)
        host.set_title.assert_called_with("Local (Solo lectura)")
        for sessions in ([], [remote], [local, remote]):
            host.session_registry.sessions.return_value = sessions
            host.sync_window_title_with_visible_session()
            host.set_title.assert_called_with("Termia (Solo lectura)")
        remote.detached_window = Mock()
        host.session_registry.sessions.return_value = [local, remote]
        host.sync_window_title_with_visible_session()
        host.set_title.assert_called_with("Local (Solo lectura)")
        self.assertEqual(local.title, "Local")
        remote.detached_window.set_title.assert_not_called()
