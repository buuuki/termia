import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from termia import whats_new


class ReleaseAnnouncementTests(unittest.TestCase):
    def installed(self, version, announcement_version, *, preview=False):
        with patch.object(whats_new, "__version__", version), patch.object(
            whats_new, "ANNOUNCED_RELEASE", announcement_version,
        ):
            return whats_new.WhatsNew.installed(preview=preview)

    def test_release_is_acknowledged_on_dismissal_per_version_and_profile(self):
        with tempfile.TemporaryDirectory() as temporary:
            profile = Path(temporary) / "first"
            other = Path(temporary) / "second"
            first = self.installed("0.7.0-beta", "0.7.0-beta")
            upgrade = self.installed("0.7.1-beta", "0.7.1-beta")
            self.assertTrue(first.should_show(profile, writable=True))
            self.assertTrue(first.should_show(profile, writable=True))
            self.assertFalse(first.should_show(profile, writable=False))
            first.acknowledge(profile)
            self.assertFalse(first.should_show(profile, writable=True))
            self.assertTrue(first.should_show(other, writable=True))
            self.assertTrue(upgrade.should_show(profile, writable=True))
            upgrade.acknowledge(profile)
            self.assertFalse(upgrade.should_show(profile, writable=True))
            self.assertFalse(first.should_show(profile, writable=True))

    def test_missing_summary_keeps_the_release_link_and_automatic_display(self):
        release = self.installed("0.7.0-beta", "0.7.0-beta")
        self.assertEqual(release.summary, whats_new.ReleaseSummary())
        self.assertEqual(release.notes_url, f"{whats_new.RELEASES_URL}/tag/v0.7.0-beta")
        with tempfile.TemporaryDirectory() as temporary:
            self.assertTrue(release.should_show(Path(temporary), writable=True))

    def test_development_never_shows_a_stale_announcement(self):
        with tempfile.TemporaryDirectory() as temporary:
            profile = Path(temporary)
            for version, announced in (
                ("0.6.6-beta", None),
                ("0.7.0-dev", "0.7.0-dev"),
                ("0.7.1-beta", "0.7.0-beta"),
            ):
                with self.subTest(version=version, announced=announced):
                    self.assertFalse(self.installed(version, announced).should_show(profile, writable=True))

    def test_demo_cannot_acknowledge_a_published_release(self):
        with tempfile.TemporaryDirectory() as temporary:
            profile = Path(temporary)
            preview = self.installed("0.7.0-beta", "0.7.0-beta", preview=True)
            self.assertTrue(preview.should_show(profile, writable=True))
            self.assertEqual(len(preview.summary.features), 11)
            self.assertEqual(
                [feature.clip for feature in preview.summary.features if feature.clip is not None],
                ["minimize", "move-split", "detach-tab", "detach-split"],
            )
            self.assertEqual(len(preview.summary.fixes), 4)
            preview.acknowledge(profile)
            published = self.installed("0.7.0-beta", "0.7.0-beta")
            self.assertTrue(published.should_show(profile, writable=True))

    def test_failed_write_leaves_announcement_unacknowledged(self):
        with tempfile.TemporaryDirectory() as temporary:
            profile = Path(temporary)
            release = self.installed("0.7.0-beta", "0.7.0-beta")
            with patch.object(whats_new, "atomic_write", side_effect=PermissionError), self.assertLogs(
                whats_new.__name__, level="WARNING",
            ):
                release.acknowledge(profile)
            self.assertTrue(release.should_show(profile, writable=True))


class AnnouncementDialogTests(unittest.TestCase):
    def test_demo_loads_on_expansion_and_releases_media_on_collapse(self):
        Gtk = whats_new.Gtk
        if not Gtk.init_check():
            self.skipTest("GTK display unavailable")
        feature = whats_new.PREVIEW_SUMMARY.features[0]
        viewport = Gtk.Adjustment(upper=710, page_size=710)
        demo = whats_new.DemoExpander(feature, lambda key: key, viewport, 32)
        self.assertIsNone(demo.get_child())
        demo.set_expanded(True)
        self.assertIsNotNone(demo.get_child())
        self.assertIsNotNone(demo.stream)
        self.assertEqual(demo.get_label(), "whats_new_hide")
        demo.set_expanded(False)
        self.assertIsNone(demo.get_child())
        self.assertIsNone(demo.stream)
        self.assertEqual(demo.get_label(), "whats_new_watch")

    def test_native_close_acknowledges_after_the_dialog_is_shown(self):
        Gtk = whats_new.Gtk
        if not Gtk.init_check():
            self.skipTest("GTK display unavailable")
        parent = Gtk.Window()
        self.addCleanup(parent.destroy)
        acknowledge = Mock()
        announcement = whats_new.WhatsNew("0.7.0-beta", True, False, whats_new.ReleaseSummary())
        dialog = whats_new.build_dialog(parent, lambda key: key, announcement, acknowledge)
        self.addCleanup(dialog.destroy)
        acknowledge.assert_not_called()
        dialog.present()
        acknowledge.assert_not_called()
        dialog.response(Gtk.ResponseType.CLOSE)
        acknowledge.assert_called_once_with()
