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
  as toggling input locking may be documented with translated text alone.

## Framing and sequence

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
  a consistent aspect ratio and zoom; the initial What's New demonstration
  set uses 1120 × 566 video frames. Optimize size without losing readable text.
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
  in the bottom-right action row and a resizable initial 710 × 744 logical-pixel
  window. Each feature has a title and description. Movement demonstrations
  expand inline at the reading width when the reader selects Watch demo.
