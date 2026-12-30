# Demonstration videos

Demonstrate the actual behavior of the documented Termia release. Use short,
silent, legible clips. Reuse reference material and rendering sources; a
concept animation is not a recording or a successful runtime test.

## Reference before rendering

- Identify the release or commit and actual screen, GTK controls, and source
  files governing the interaction. Prefer real Termia with a synthetic
  profile; never include private connections, credentials, or user data.
- Use the default Dark theme (GTK's built-in dark variant; check the current
  application defaults in `src/termia/models.py`). Do not use Retron or invent
  a theme unless the feature specifically requires it.
- Match the original header, compact tab and status-bar heights, spacing,
  borders, fonts, and layout. Include actual title-bar controls, including
  minimize, maximize and close, and all relevant pane actions. Do not add
  fictional buttons or omit controls that the real application displays.
- Use the native symbolic icons, state colors and behavior from the target
  version. For example, the unlocked input icon is
  `changes-allow-symbolic` in green `#318254`; the locked input icon is
  `changes-prevent-symbolic` in ochre `#a37a00`. See
  `src/termia/terminal_sessions.py` and `src/termia/styles.py`.
  Recheck the source if a future version changes these values.
- Preserve the real gesture, cursor, valid drop zones and transition. Do not
  announce unreleased behavior.

## Language and scope

- All visible text within a clip must be English, including example tab names
  (Development, Database), menus, desktop labels, drop hints and incidental text.
- Do not add explanatory captions or instructions inside the video. The
  What's New dialog provides localized descriptions in English, Spanish and
  Catalan. Keep only the real UI text and meaningful terminal examples.
- Animate features that benefit from visible motion: folding/restoring,
  transferring, detaching or reattaching panes and tabs. A simple action such
  as toggling input locking is better explained by translated text and a real
  screenshot identifying the control. For static screenshots, reuse the native
  interface, the same theme and synthetic profile, and English visible UI text.
  Capture a readable area of the actual control or window rather than a mockup.
  Each localized description should state what changed and the exact way to
  access the feature.

## Framing and sequence

- Use compact demo terminal allocations: avoid empty terminal rows and oversized
  splits created solely to fill the screen. Choose an arrangement that shows all
  native controls, without shrinking fonts, cropping, or enlarging What’s New.
- Keep a focused camera zoom around the relevant interaction. Retain enough
  context to understand origin, destination and final state without displaying
  the entire desktop at an unreadable scale. Avoid cropping controls.
- One feature per clip, approximately 9–12 seconds. Hold the final state
  before looping so the restart does not look like the action was undone.
- Preserve session identity and counts throughout. When moving a pane from
  Development (2 → 1) to Database (1 → 2), show the destination and the
  final source count unambiguously. Detaching a tab preserves its panes;
  reattaching a pane preserves its session. Show observable interactions
  instead of asking the viewer to infer invisible actions.

## Assets and acceptance

- Use silent WebM with a matching static poster frame as a fallback. Keep
  a consistent visual scale and use the actual aspect of the clip. The current
  native demonstrations use 1120 × 660 frames, filling the existing viewer.
  Optimize size without losing readable text.
- Preserve originals and reusable rendering sources. Keep intermediate
  materials separate from shipped resources. Do not duplicate unused media.
- Inspect opening, middle, closing and transition frames against the relevant
  Termia reference. Check spelling, language, icons, semantic colors, geometry,
  pointer and session counts. Identify the reference and any approved
  deviation in the handoff.
- Review playback in full Termia using the standard synthetic demo profile.
  Check localized descriptions, missing media/codec fallback, offline
  operation, and source and Debian packaging according to authorized validation.
  Do not treat media inspection as application validation or run automated
  application checks before manual review and explicit authorization.
- The What's New UI uses the shared `DialogWindow` and
  `add_dialog_action_button` / `configure_dialog_content` helpers, with Close
  in the bottom-right action row and an owner-associated non-modal, resizable
  initial 870 × 565 logical-pixel
  window. A native Gtk.Paned holds the Gtk.ListBox on the left and a single
  inline description and demo on the right, with a Gtk.AspectFrame,
  Gtk.Picture and Gtk.MediaControls. Demos appear first; selecting another
  feature stops and releases the previous stream, without resizing the
  dialog or acknowledging the release. Static images use the same framed
  native Gtk.Picture/Gtk.AspectFrame but no playback controls or video-list icon.
  The screenshot's intrinsic ratio is preserved; both panes scroll when necessary.

### Reproduce the static illustrations

The same native controls are captured in isolated Xvfb with synthetic data,
at 2× GTK scale. Use new empty output directories (not the asset directory).
The optional compositor is the same `xcompmgr` used for the video captures.
The Add-ons and export fixtures copy the required plugins from the sibling
`termia-plugins` checkout into temporary directories.

```bash
/usr/bin/python3 scripts/render_whats_new_stills.py lock /tmp/termia-still-lock
/usr/bin/python3 scripts/render_whats_new_stills.py profiles /tmp/termia-still-profiles
/usr/bin/python3 scripts/render_whats_new_stills.py addons /tmp/termia-still-addons
/usr/bin/python3 scripts/render_whats_new_dialog_stills.py /tmp/termia-still-paste paste
/usr/bin/python3 scripts/render_whats_new_dialog_stills.py /tmp/termia-still-export export
```

Review `input-lock.png` (green open and ochre closed lock in actual VTE panes),
`reusable-profiles-choices.png` (native profile selector),
`manage-addons.png` (four complete native cards),
`paste.png` (editable preview with destination and live count) and
`export.png` (the seven actual JSON category choices).
The paste and export dialogs are canceled without executing commands or
exporting data. The production assets are named `lock.png`, `profiles.png`,
`addons.png`, `paste.png` and `transfer.png` respectively. Review new images
before replacing these files; the video assets and their order remain unchanged.

### Palette correction of already rendered clips

For the older original clips (`minimize`, `move-split`, `detach-tab`), use
`scripts/recolor_whats_new.py` to apply the approved native dark colors sampled
from the unchanged `detach-split` reference. This is post-production color
mapping, **not** the missing editable animation source. It changes dark
backgrounds, status bars, tabs and window chrome while retaining the existing
geometry, text, cursor gestures, and green indicators. Never change the reference
clip or run the correction on footage that is already recolored.

The optional developer tool uses system Python with GI/GStreamer VP9, NumPy and
Pillow; it does not add a Termia runtime dependency. For reproducible output,
provide an unpacked directory of the original three WebMs and PNGs and a
separate, empty output directory:

```bash
/usr/bin/python3 scripts/recolor_whats_new.py /path/to/original-assets /path/to/new-assets
```

Compare decoded frames throughout each gesture and verify duration, per-frame
presentation timestamps, dimensions and decoding before replacing the packaged
assets. The original source assets remain in the Git history preceding this
correction.

## Native capture workflow

The five current demonstrations are recordings of the actual Termia application,
not hand-drawn mockups or videos of the developer's desktop. Their editable
sources are the scripts listed below. Run them from the source checkout of the
release being documented. They import the native `TermiaWindow` and use the same
GTK4/VTE implementation that users run.

### Development dependencies

Install the normal Termia dependencies as described in the README. In addition,
the recording tools require Xvfb, xdotool, xsetroot, the Python GObject bindings,
and GStreamer with the X11 source, VP9 encoder, WebM muxer, and PNG encoder.
On Ubuntu/Debian the additional packages are typically:

```bash
sudo apt install xvfb xdotool x11-xserver-utils gstreamer1.0-tools \
  gstreamer1.0-plugins-base gstreamer1.0-plugins-base-apps \
  gstreamer1.0-plugins-good python3-gi
```

`xcompmgr` is optional but recommended for compositing the private display.
If it is already on PATH, the renderers use it automatically. Alternatively,
download and unpack the distribution package into a temporary directory, rather
than installing it system-wide:

```bash
compositor_dir=$(mktemp -d)
(cd "$compositor_dir" && apt download xcompmgr && dpkg-deb -x xcompmgr*.deb extracted)
compositor="$compositor_dir/extracted/usr/bin/xcompmgr"
```

Pass `--compositor "$compositor"` to any renderer if using the unpacked binary.
There is no new runtime dependency in Termia.

### What the renderers do

1. Create a fresh private Xvfb display, 1120 × 660 physical pixels, with
   `GDK_SCALE=2` and a logical workspace of 560 × 330. For individual-pane
   detachment, use a larger logical desktop (720 × 424; 1440 × 848 at 2×)
   and scale the capture to 1120 × 660. This leaves visible space between the
   main window and the separated terminal. Use the actual default
   GTK Dark appearance, Adwaita cursor, Cairo rendering and English labels.
2. Create temporary independent HOME, XDG config/state/data/cache and Termia
   config/state directories. Disable external plugins in the capture only.
   No personal profile or SSH servers are read or contacted. The synthetic
   local shells use short English fixture output (Development, Database,
   logs-01) and real VTE processes.
3. Build the actual Termia window, compactly arrange the panes, then reproduce
   the action through native GTK controls with xdotool mouse input. Use the
   actual widget geometry, not a cursor or UI drawn onto images. The main
   header shows sidebar, menu, new tab in that order. Where relevant, begin
   with the terminal status bars hidden and reveal only the needed bar.
4. For detach gestures, bare Xvfb cannot accept a root-window drop. Use the
   isolated native GTK desktop drop target in the detach renderers. It accepts
   only the application’s existing desktop-drop MIME and completes the native
   drop; Termia's own drag-finished handler creates the detached window. This
   simulates an accepting desktop, not GNOME Wayland's desktop extension.
   The capture harness sets initial detached-window dimensions and positions
   in the private display to keep source and destination visible; it does not
   modify production window behavior. Never represent a rejected gesture as successful or patch the app for filming.
5. Record the private screen and real cursor with GStreamer `ximagesrc`,
   export silent VP9 WebM at 24 FPS nominal, and decode the matching PNG poster.
   Inspect frames, maintain a readable final hold, and verify the actual pane
   or session object/process before and after each gesture.
6. Close the recording instance and private display. All working profile data
   is temporary; the original checkout and user profile remain independent.
   This is profile/display isolation for recording, not an operating-system
   security sandbox or a separate Unix user account.

### Recreate the assets

Run independently into fresh directories (the scripts refuse existing output
files). Using the same screen dimensions does not mean detached windows must
fill the display: leave enough visible desktop for the drag and final state.

```bash
out=$(mktemp -d)
/usr/bin/python3 scripts/render_minimize_demo.py "$out/minimize"
/usr/bin/python3 scripts/render_move_split_demo.py "$out/move"
/usr/bin/python3 scripts/render_detach_tab_demo.py "$out/detach-tab"
/usr/bin/python3 scripts/render_detach_split_demo.py "$out/detach-split"
/usr/bin/python3 scripts/render_fold_pane_demo.py "$out/fold-pane"
```

Use the system Python (`/usr/bin/python3` on Ubuntu) if a virtual environment
lacks the GObject/GStreamer bindings. Run sequentially for consistent timing.
All five exports use 1120 × 660. Capture the normal compact scenes at
2× screen scale and downscale the wider individual-detachment desktop. The release viewer uses the native `Gtk.AspectFrame` and a themed
2-pixel `Gtk.Frame` outline, preserving the 870 × 565 What's New window.

If recording load extends a clip past the desired duration, trim only surplus
tail frames once the final state is held for at least one second. Copy the
encoded VP9 packets without re-encoding (there is no audio):

```bash
/usr/bin/python3 scripts/trim_demo_tail.py "$out/minimize/minimize.webm" \
  "$out/minimize/minimize-trimmed.webm" --end 11
```

The duration is approximate to the original packet timestamps; shortening the
tail does not recover detail or affect the earlier gesture. Use the untrimmed
capture if the cut would remove any action.

### Review before packaging

- `minimize`: reveal only the lower split's status bar, minimize it using
  the native button, see the grid count, restore from the tab's native menu.
  Verify both pane objects and the original local process are retained.
- `move-split`: reveal the source bar, begin the drag in its empty center
  area (not the label or an action button), drag to Database and hover the target
  tab, see the native green drop zone, confirm the 2→1 and 1→2 pane counts and
  the same moved process.
- `detach-tab`: drag Development to the accepting desktop, confirm it opens
  as a native detached tab with both original processes and Database remains
  attached.
- `detach-split`: detach a live split, inspect its real detached controls and
  re-dock it using the native connection point. The detached pane must be
  visibly offset horizontally and vertically with no overlap, not positioned
  where the original split was. Verify the same VTE process and pane counts 2→1→2.
- `fold-pane`: start with a live detached pane, click the native fold button
  to animate its terminal content into the status bar, hold the compact state,
  and click again to unfold. Verify the same process and the restored height;
  distinguish folding an independent window from minimizing a pane in a tab.

Use `gst-discoverer-1.0` to confirm dimensions, duration, VP9 and absence of an
audio stream. Decode representative frames throughout each gesture at the
actual viewer size; check for cropped controls, incorrect language/theme,
unclear gestures or inadequate final hold. Verify playback in a fresh
synthetic Termia instance from the checkout:

```bash
scripts/run_test_instance.sh --demo
```

Only after reviewing the candidate, replace that clip's WebM/PNG under
`src/termia/assets/whats-new/`. Preserve previous source assets and do not bundle
intermediate materials. If the clip aspect changes, update the corresponding
feature's `clip_aspect` in `src/termia/whats_new.py`, not the overall dialog
geometry. Do not apply the historical palette remap to new native captures.
Automated application checks and release publication follow the repository's
normal approval and validation workflow.
