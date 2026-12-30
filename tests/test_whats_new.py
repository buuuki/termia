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
            self.assertEqual(len(preview.summary.features), 13)
            self.assertEqual(
                [feature.clip for feature in preview.summary.features if feature.clip is not None],
                ["minimize", "move-split", "detach-tab", "detach-split", "fold-pane"],
            )
            self.assertEqual(len(preview.summary.fixes), 6)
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


class FeatureOrderTests(unittest.TestCase):
    def test_preview_list_puts_five_demos_then_lock_and_profiles(self):
        ordered = whats_new.ordered_features(whats_new.PREVIEW_SUMMARY.features)
        self.assertEqual([feature.title for feature in ordered], [
            "whats_new_minimize", "whats_new_move", "whats_new_detach_tab",
            "whats_new_detach_split", "whats_new_fold", "whats_new_lock", "whats_new_profiles",
            "whats_new_status_actions", "whats_new_paste", "whats_new_transfer", "whats_new_snippets",
            "whats_new_addons", "whats_new_delete",
        ])

    def test_static_illustrations_are_packaged_without_becoming_videos(self):
        illustrated = [feature for feature in whats_new.PREVIEW_SUMMARY.features
                       if feature.illustration is not None]
        self.assertEqual({feature.illustration for feature in illustrated},
                         {"lock", "profiles", "paste", "transfer", "addons"})
        for feature in illustrated:
            with self.subTest(feature=feature.title):
                self.assertFalse(whats_new.has_demo(feature))
                self.assertTrue((whats_new.ASSETS / f"{feature.illustration}.png").is_file())

    def test_ordered_features_keep_empty_and_single_summaries(self):
        self.assertEqual(whats_new.ordered_features(()), ())
        feature = whats_new.Feature("title", "detail")
        self.assertEqual(whats_new.ordered_features((feature,)), (feature,))


class AnnouncementDialogTests(unittest.TestCase):
    def test_lateral_detail_switches_media_without_resizing_or_acknowledging(self):
        Gtk = whats_new.Gtk
        if not Gtk.init_check():
            self.skipTest("GTK display unavailable")
        parent = Gtk.Window()
        self.addCleanup(parent.destroy)
        acknowledge = Mock()
        announcement = whats_new.WhatsNew(
            "0.7.0-beta", True, False, whats_new.PREVIEW_SUMMARY,
        )
        dialog = whats_new.build_dialog(parent, lambda key: key, announcement, acknowledge)
        self.addCleanup(dialog.destroy)

        def descendants(widget):
            yield widget
            child = widget.get_first_child()
            while child is not None:
                yield from descendants(child)
                child = child.get_next_sibling()

        dialog.present()
        self.assertFalse(dialog.get_modal())
        self.assertIs(dialog.get_transient_for(), parent)
        self.assertTrue(dialog.get_destroy_with_parent())
        listing = next(widget for widget in descendants(dialog)
                       if isinstance(widget, Gtk.ListBox))
        detail = next(widget for widget in descendants(dialog)
                      if widget.get_name() == "whats-new-inline-detail")
        self.assertEqual(listing.get_selected_row().get_index(), 0)
        self.assertTrue(listing.get_mapped())
        first = next(widget for widget in descendants(detail)
                     if isinstance(widget, whats_new.DemoViewer))
        self.assertIsNotNone(first.stream)
        description = first.get_prev_sibling()
        self.assertIsInstance(description, Gtk.Label)
        self.assertEqual(description.get_text(), whats_new.ordered_features(
            announcement.summary.features)[0].description)
        first_aspect = next(widget for widget in descendants(first)
                            if isinstance(widget, Gtk.AspectFrame))
        self.assertAlmostEqual(first_aspect.get_ratio(), 1120 / 660, places=5)
        self.assertIsInstance(first_aspect.get_child(), Gtk.Frame)
        self.assertTrue(first_aspect.get_child().has_css_class("termia-whats-new-video-frame"))
        initial_size = dialog.get_default_size()

        listing.select_row(listing.get_row_at_index(5))
        self.assertIsNone(first.stream)
        self.assertIsNone(first.controls.get_media_stream())
        self.assertFalse(any(isinstance(widget, whats_new.DemoViewer)
                             for widget in descendants(detail)))
        screenshot = next(widget for widget in descendants(detail)
                          if widget.get_name() == "whats-new-screenshot")
        self.assertIsInstance(screenshot.get_child().get_child(), Gtk.Picture)
        self.assertIsInstance(screenshot.get_prev_sibling(), Gtk.Label)
        self.assertFalse(any(isinstance(widget, Gtk.MediaControls)
                             for widget in descendants(detail)))
        self.assertTrue(listing.get_mapped())
        self.assertEqual(dialog.get_default_size(), initial_size)

        listing.select_row(listing.get_row_at_index(1))
        second = next(widget for widget in descendants(detail)
                      if isinstance(widget, whats_new.DemoViewer))
        self.assertIsNot(first, second)
        self.assertIsNotNone(second.stream)
        second_aspect = next(widget for widget in descendants(second)
                             if isinstance(widget, Gtk.AspectFrame))
        self.assertAlmostEqual(second_aspect.get_ratio(), 1120 / 660, places=5)
        self.assertEqual(dialog.get_default_size(), initial_size)
        listing.select_row(listing.get_row_at_index(len(announcement.summary.features)))
        self.assertIsNone(second.stream)
        self.assertTrue(listing.get_mapped())
        acknowledge.assert_not_called()

    def test_missing_screenshot_preserves_text_only_feature(self):
        if not whats_new.Gtk.init_check():
            self.skipTest("GTK display unavailable")
        feature = whats_new.Feature("title", "detail", illustration="missing")
        self.assertIsNone(whats_new.screenshot_viewer(feature, lambda key: key))

    def test_demo_stop_releases_native_media(self):
        Gtk = whats_new.Gtk
        if not Gtk.init_check():
            self.skipTest("GTK display unavailable")
        feature = whats_new.PREVIEW_SUMMARY.features[0]
        demo = whats_new.DemoViewer(feature, lambda key: key)
        self.assertIsNotNone(demo.stream)
        self.assertIsNotNone(demo.controls.get_media_stream())
        self.assertTrue(demo.stream.get_muted())
        demo.stop()
        demo.stop()
        self.assertIsNone(demo.stream)
        self.assertIsNone(demo.controls.get_media_stream())
        self.assertIsNone(demo.video.get_paintable())

    def test_independent_viewer_does_not_outlive_its_owner(self):
        Gtk = whats_new.Gtk
        if not Gtk.init_check():
            self.skipTest("GTK display unavailable")
        parent = Gtk.Window()
        parent.present()
        self.addCleanup(parent.destroy)
        acknowledge = Mock()
        announcement = whats_new.WhatsNew("0.7.0-beta", True, False, whats_new.ReleaseSummary())
        dialog = whats_new.build_dialog(parent, lambda key: key, announcement, acknowledge)
        self.addCleanup(dialog.destroy)
        dialog.present()
        self.assertTrue(dialog.get_mapped())
        parent.destroy()
        self.assertFalse(dialog.get_mapped())
        acknowledge.assert_not_called()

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
