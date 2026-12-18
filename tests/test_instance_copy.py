# SPDX-License-Identifier: GPL-3.0-or-later
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "run_test_instance.sh"


class InstanceCopyTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.config = self.root / "xdg-config" / "termia"
        self.state = self.root / "xdg-state" / "termia"
        self.existing = self.root / "existing"
        self.home = self.root / "home"
        self.temp = self.root / "temp"
        self.launch = self.root / "launch"
        for directory in (self.config, self.state, self.home, self.existing, self.temp):
            directory.mkdir(parents=True)
        self.environment = dict(
            os.environ, HOME=str(self.home), TMPDIR=str(self.temp),
            XDG_CONFIG_HOME=str(self.config.parent), XDG_STATE_HOME=str(self.state.parent),
            TERMIA_TEST_DATA_DIR=str(self.existing), TEST_LAUNCH=str(self.launch),
            PATH=str(self.root) + os.pathsep + os.environ["PATH"], TEST_PYTHON=sys.executable,
        )
        python = self.root / "python3"
        python.write_text("""#!/bin/bash
if [[ $1 != run_termia.py ]]; then
    exec "$TEST_PYTHON" "$@"
fi
printf '%s\\n' "$HOME" "$XDG_CONFIG_HOME" "$XDG_STATE_HOME" "$TERMIA_CONFIG_DIR" "$TERMIA_STATE_DIR" > "$TEST_LAUNCH"
""")
        python.chmod(0o700)

    def invoke(self, *args, rejected=False):
        result = subprocess.run(
            ["bash", str(SCRIPT), *args, "review"], env=self.environment,
            capture_output=True, text=True, timeout=10, check=False,
        )
        if rejected:
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(self.launch.exists())
            self.assertFalse(list(self.temp.iterdir()))
            return None
        self.assertEqual(result.returncode, 0, result.stderr)
        home, config, state, test_config, test_state = self.launch.read_text().splitlines()
        self.assertEqual((home, config, state), tuple(map(str, (self.home, self.config.parent, self.state.parent))))
        root = Path(test_config).parents[1]
        self.assertEqual(root.parent, self.temp)
        self.assertEqual(Path(test_state), root / "state")
        return root

    def test_copy_always_uses_a_fresh_private_profile_and_keeps_source_name(self):
        sentinel = self.root / "sentinel"
        sentinel.write_text("unchanged")
        (self.existing / "config").symlink_to(sentinel)
        (self.config / "notes.json").write_text('{"notes":[]}')
        (self.config / "settings.json").write_text("{}")
        (self.state / "last-session.json").write_text("{}")
        for name in ("connections-history.jsonl", "statistics.json", "debug.log"):
            (self.state / name).write_text("{}")
        for name in ("connections.json", "data.json"):
            with self.subTest(name=name):
                source = self.config / name
                source.write_text('{"servers":[]}')
                source.chmod(0o644)
                first = self.invoke("--copy-current-config")
                second = self.invoke("--fresh", "--copy-current-config")
                self.assertNotEqual(first, second)
                for root in (first, second):
                    cfg, state = root / "config/termia", root / "state/termia"
                    self.assertEqual({p.name for p in cfg.iterdir()}, {name, "notes.json", "settings.json"})
                    self.assertEqual({p.name for p in state.iterdir()},
                                     {"connections-history.jsonl", "statistics.json", "debug.log"})
                    for directory in (root, cfg.parent, cfg, state.parent, state):
                        self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o700)
                    for path in (*cfg.iterdir(), *state.iterdir()):
                        origin = (self.config if path.parent == cfg else self.state) / path.name
                        self.assertEqual(path.read_bytes(), origin.read_bytes())
                        self.assertFalse(path.samefile(origin))
                        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
                self.assertEqual(stat.S_IMODE(source.stat().st_mode), 0o644)
                self.assertEqual(sentinel.read_text(), "unchanged")
                source.unlink()

    def test_no_copy_when_names_are_ambiguous_or_recovery_is_pending(self):
        (self.config / "connections.json").write_text("{}")
        for marker in (
            "data.json", ".profile-restore", ".data.json.configuration-change",
            ".data.json.password-change", ".connections.json.configuration-change",
            ".connections.json.password-change",
        ):
            with self.subTest(marker=marker):
                path = self.config / marker
                path.write_text("{}")
                self.invoke("--copy-current-config", rejected=True)
                path.unlink()

    def test_links_and_special_files_are_rejected(self):
        source = self.config / "data.json"
        source.write_text("{}")
        path = self.state / "debug.log"
        path.symlink_to(source)
        self.invoke("--copy-current-config", rejected=True)
        path.unlink()
        path.symlink_to(self.root / "absent")
        self.invoke("--copy-current-config", rejected=True)
        path.unlink()
        path.hardlink_to(source)
        self.invoke("--copy-current-config", rejected=True)
        path.unlink()
        os.mkfifo(path)
        self.invoke("--copy-current-config", rejected=True)
        path.unlink()
        self.state.rmdir()
        self.state.symlink_to(self.config)
        self.invoke("--copy-current-config", rejected=True)

    def test_fresh_without_copy_keeps_the_profile_empty(self):
        (self.config / ".profile-restore").touch()
        root = self.invoke("--fresh")
        self.assertFalse((root / "config/termia").exists())
        self.assertFalse((root / "state/termia").exists())
