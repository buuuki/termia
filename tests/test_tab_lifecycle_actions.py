import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from termia.session_registry import SessionRegistry
from termia.tab_lifecycle_actions import TabLifecycleActions
from termia.tabs import TabsMixin
from termia.terminal_sessions import TerminalSessionsMixin


class TabLifecycleActionsTests(unittest.TestCase):
    def test_connected_tab_waits_for_confirmation_before_disconnect(self) -> None:
        for server_id, detail in (
            (None, "close_local_session_confirm"), ("server", "close_ssh_session_confirm"),
        ):
            with self.subTest(server_id=server_id):
                session = SimpleNamespace(id="tab", page=object(), connected=True, server_id=server_id)
                host = TabsMixin()
                host.session_registry = SessionRegistry([session])
                settings = SimpleNamespace(confirm_disconnect=True)
                host.store = SimpleNamespace(data=SimpleNamespace(app=settings))
                host.t = str
                host.close_tab = Mock()
                confirm = Mock()
                host.tab_lifecycle_actions = TabLifecycleActions(
                    duplicate_session=Mock(), disconnect_session=Mock(),
                    terminate_split_processes=Mock(), confirm_session_action=confirm,
                )

                host.request_close_tab(session.id, session.page)
                confirm.assert_called_once()
                *arguments, accept = confirm.call_args.args
                self.assertEqual(arguments, [session, "close_session_title", detail, "close"])
                host.close_tab.assert_not_called()
                host.tab_lifecycle_actions.disconnect_session.assert_not_called()
                accept()
                host.close_tab.assert_called_once_with(session.id, session.page, disconnect=True)


class DuplicateSessionTests(unittest.TestCase):
    def test_duplicate_session_preserves_ssh_and_local_startup_paths(self) -> None:
        server = SimpleNamespace(id="server")

        class Host(TerminalSessionsMixin):
            def __init__(self) -> None:
                self.store = SimpleNamespace(data=SimpleNamespace(servers=[server]))
                self.opened_server = None
                self.opened_local = False

            def open_terminal_tab(self, selected_server) -> None:
                self.opened_server = selected_server

            def on_open_local_terminal(self, _button) -> None:
                self.opened_local = True

        host = Host()

        host.duplicate_session(SimpleNamespace(server_id=server.id))
        self.assertIs(host.opened_server, server)

        host.duplicate_session(SimpleNamespace(server_id=None))
        self.assertTrue(host.opened_local)

        host.opened_server = None
        host.opened_local = False
        host.duplicate_session(SimpleNamespace(server_id="missing"))
        self.assertIsNone(host.opened_server)
        self.assertFalse(host.opened_local)
