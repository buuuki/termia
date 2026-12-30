# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

from .constants import (
    DEFAULT_DARK_GLOW_BORDER_COLOR,
    DEFAULT_NOTES_EDITOR_BACKGROUND,
    DEFAULT_NOTES_EDITOR_FOREGROUND,
    DEFAULT_TERMINAL_FOREGROUND,
)
from .theme_styles import (
    DARK_GLOW_CLASS,
    DARK_GLOW_THEME,
    build_dark_glow_css,
    build_flat_chrome_css,
    build_interaction_css,
    build_main_header_spacing_css,
)

TERMINAL_NOTICE_PULSE_MS = 1000
TERMINAL_NOTICE_PULSE_COUNT = 3
TERMINAL_NOTICE_DURATION_MS = TERMINAL_NOTICE_PULSE_MS * TERMINAL_NOTICE_PULSE_COUNT


def build_paste_preview_css(
    css_class: str, family: str, size: float, foreground: str, background: str,
) -> str:
    """Scope the active pane's colors and font to this preview only."""
    selector = f".termia-terminal-paste-preview.{css_class}"
    family = " ".join(family.splitlines()).replace("\\", "\\\\").replace('"', '\\"')
    return (
        f"{selector}, {selector} textview, {selector} textview > text, "
        f"{selector} textview > border {{ background: {background}; color: {foreground}; }} "
        f"{selector} textview {{ font-family: \"{family}\", monospace; font-size: {size:g}pt; "
        f"caret-color: {foreground}; }}"
    )


def build_pane_status_css(
    css_class: str,
    foreground: str | None,
    background: str | None,
    default_foreground: str,
    default_background: str,
) -> bytes:
    if foreground is None and background is None:
        return b""

    pane = f".termia-terminal-pane.{css_class}"
    bar = f"{pane} > .termia-pane-status"
    reveal = f"{pane} > overlay > .termia-status-reveal-container > button.termia-status-reveal"
    standard = f"window:not(.{DARK_GLOW_CLASS})"
    active_background = background or default_background
    active_foreground = foreground or default_foreground
    rules = [
        (
            f"{standard} {bar}.active:not(.dragging) {{ "
            f"background-color: mix({active_background}, {active_foreground}, 0.04); }}"
        )
    ]
    if background is not None:
        rules.append(f"{bar}:not(.dragging) {{ background-color: {background}; }}")
    if foreground is not None:
        buttons = (
            f"{bar} > button",
            f"{bar} > menubutton.termia-status-options > button",
            reveal,
        )
        controls = (f"{bar} .termia-status-summary label", f"{bar} .termia-status-timer", *buttons)
        rules.append(f"{', '.join(controls)} {{ color: {foreground}; }}")
        hover = [f"{button}:hover:not(:disabled)" for button in buttons]
        hover.append(f"{reveal}:focus-visible:not(:disabled)")
        rules.append(f"{', '.join(hover)} {{ background-color: alpha({foreground}, 0.08); }}")
        pressed = ", ".join(f"{button}:active:not(:disabled)" for button in buttons)
        rules.append(f"{pressed} {{ background-color: alpha({foreground}, 0.14); }}")
        retron_pressed = ", ".join(
            f"window.{DARK_GLOW_CLASS} {button}:active:not(:disabled)" for button in buttons
        )
        rules.append(f"{retron_pressed} {{ background-color: alpha({foreground}, 0.13); }}")
    return "\n".join(rules).encode()


def build_application_css(
    terminal_background: str,
    split_separator_color: str,
    split_separator_thickness: int,
    theme: str = "system",
    terminal_foreground: str = DEFAULT_TERMINAL_FOREGROUND,
    dark_glow_border_color: str = DEFAULT_DARK_GLOW_BORDER_COLOR,
    include_retron: bool = True,
) -> bytes:
    thickness = max(1, split_separator_thickness)
    standard_windows = f"window:not(.{DARK_GLOW_CLASS})"
    standard_chrome = build_flat_chrome_css(standard_windows, standard=True)
    standard_header_spacing = build_main_header_spacing_css(standard_windows)
    notice_timing = (
        f"{TERMINAL_NOTICE_PULSE_MS}ms ease-in-out; "
        f"animation-iteration-count: {TERMINAL_NOTICE_PULSE_COUNT}; "
    )
    dark_dropdown_colors = ""
    if theme == "dark":
        tools = "menubutton.termia-tools-launcher > popover.termia-menu-popover"
        minimized = "menubutton.termia-tab-minimized > popover.termia-menu-popover"
        terminal_options = "menubutton.termia-status-options > popover"
        dark_dropdown_colors = (
            f"{tools} > contents, {tools} > arrow, {minimized} > contents, {minimized} > arrow "
            "{ background-color: #353535; background-image: none; } "
            "popover.termia-menu-popover button:hover:not(:active):not(:disabled), "
            "popover.termia-menu-popover modelbutton:hover:not(:active):not(:disabled), "
            "popover.termia-menu-popover modelbutton:selected:not(:active):not(:disabled), "
            f"{terminal_options} modelbutton:hover:not(:active):not(:disabled), "
            f"{terminal_options} modelbutton:selected:not(:active):not(:disabled), "
            "dropdown.termia-choice popover listview > row.activatable:selected:not(:active):not(:disabled) "
            "{ background-color: #424242; background-image: none; } "
        )
    return (
        ".termia-connections-tree { background: transparent; } "
        "window.termia-notes-window:not(.termia-dark-glow) "
        ".termia-notes-list { background: transparent; } "
        ".termia-connections-tree > row { padding: 2px 4px; } "
        ".termia-connections-tree > row:active, "
        ".termia-connections-tree > row:selected:active { box-shadow: none; } "
        ".termia-connections-tree > row:selected { background: transparent; color: @theme_fg_color; } "
        ".termia-sidebar-object, .termia-tree-drop-target { padding: 2px 6px; border-radius: 4px; } "
        ".termia-connections-tree > row:selected .termia-sidebar-object { "
        "background: @theme_selected_bg_color; color: @theme_selected_fg_color; } "
        ".termia-tree-drop-target.drop-target { background: alpha(@theme_selected_bg_color, 0.24); "
        "box-shadow: inset 0 0 0 1px @theme_selected_bg_color; border-radius: 4px; } "
        ".termia-tab-merge-preview, "
        ".termia-session-tabs .termia-tab-label.active.termia-tab-drag-destination "
        "{ background-color: alpha(#26965D, 0.18); "
        "box-shadow: inset 0 0 0 1px alpha(#26965D, 0.8); animation: none; } "
        ".termia-server-item.dragging { opacity: 0.65; } "
        ".prompt-preset-button { padding: 1px 6px; min-height: 24px; } "
        ".termia-add-icon-badge { background: @theme_bg_color; border-radius: 999px; } "
        "frame.termia-whats-new-video-frame { border: 2px solid alpha(@theme_fg_color, 0.48); "
        "border-radius: 5px; background-color: @theme_bg_color; } "
        "headerbar { background: @headerbar_backdrop_color; border-bottom-width: 0; box-shadow: none; } "
        "headerbar:backdrop { background: @headerbar_backdrop_color; } "
        f"{dark_dropdown_colors}"
        ".termia-session-tab-controls { background: @headerbar_backdrop_color; padding: 2px 2px 0 2px; } "
        ".termia-session-tab-scroller { background: transparent; border: 0; box-shadow: none; } "
        ".termia-session-tab-scroller scrollbar.horizontal { min-height: 5px; margin: 0 2px; padding: 0; } "
        ".termia-session-tab-scroller scrollbar.horizontal slider { min-height: 3px; min-width: 24px; } "
        ".termia-session-tabs { background: @headerbar_backdrop_color; padding: 2px 2px 1px 2px; "
        "border: 0; box-shadow: none; } "
        ".termia-terminal-stack { border: 0; box-shadow: none; } "
        ".termia-pane-status.active { background-color: alpha(@theme_selected_bg_color, 0.12); } "
        ".termia-status-summary label, .termia-status-metadata label { min-width: 0; } "
        ".termia-status-reveal-container { margin: 4px 8px 0; } "
        ".termia-status-reveal:focus-visible { outline: none; box-shadow: none; } "
        ".termia-terminal-pane.in-split > .termia-pane-status { padding: 6px; } "
        "window:not(.termia-dark-glow) .termia-terminal-pane > .termia-pane-status { "
        f"padding: 4px 8px; background-color: {terminal_background}; "
        f"color: {terminal_foreground}; border: 0; }} "
        "window:not(.termia-dark-glow) .termia-terminal-pane > .termia-pane-status.active { "
        f"background-color: mix({terminal_background}, {terminal_foreground}, 0.04); }} "
        "window:not(.termia-dark-glow) .termia-pane-status .termia-status-summary label, "
        "window:not(.termia-dark-glow) .termia-pane-status .termia-status-timer { "
        f"color: {terminal_foreground}; }} "
        "window:not(.termia-dark-glow) .termia-status-summary label.dim-label { opacity: 1; } "
        "window:not(.termia-dark-glow) .termia-pane-status .termia-status-timer { "
        "font-family: monospace; font-size: 0.9em; opacity: 0.85; margin: 0 8px; } "
        "window:not(.termia-dark-glow) .termia-pane-status > button, "
        "window:not(.termia-dark-glow) .termia-pane-status > menubutton.termia-status-options > button, "
        "window:not(.termia-dark-glow) .termia-status-reveal { "
        "min-height: 20px; padding: 2px 8px; border-radius: 6px; } "
        "window:not(.termia-dark-glow) .termia-pane-status > button, "
        "window:not(.termia-dark-glow) .termia-pane-status > menubutton.termia-status-options > button, "
        "window:not(.termia-dark-glow) .termia-status-reveal { "
        f"background: transparent; color: {terminal_foreground}; border-color: transparent; box-shadow: none; }} "
        "window:not(.termia-dark-glow) .termia-pane-status > button:hover, "
        "window:not(.termia-dark-glow) .termia-pane-status > menubutton.termia-status-options > button:hover, "
        "window:not(.termia-dark-glow) .termia-status-reveal:hover, "
        "window:not(.termia-dark-glow) .termia-status-reveal:focus-visible { "
        f"background-color: alpha({terminal_foreground}, 0.08); }} "
        "window:not(.termia-dark-glow) .termia-pane-status > button:active, "
        "window:not(.termia-dark-glow) .termia-pane-status > menubutton.termia-status-options > button:active, "
        "window:not(.termia-dark-glow) .termia-status-reveal:active { "
        f"background-color: alpha({terminal_foreground}, 0.14); }} "
        ".termia-pane-status > button.termia-input-lock image { color: #318254; } "
        ".termia-pane-status > button.termia-input-lock.termia-input-locked image { color: #a37a00; } "
        ".termia-split-pane > separator { margin: 0; padding: 0; } "
        "window:not(.termia-dark-glow) .termia-split-pane > separator { "
        "border: 0; background-color: transparent; "
        f"background-image: linear-gradient({split_separator_color}, {split_separator_color}); "
        "background-repeat: no-repeat; background-position: center; } "
        "window:not(.termia-dark-glow) .termia-split-pane.horizontal > separator { "
        f"min-width: {thickness}px; margin: 0 -4px; padding: 0 4px; "
        f"background-size: {thickness}px 100%; }} "
        "window:not(.termia-dark-glow) .termia-split-pane.vertical > separator { "
        f"min-height: {thickness}px; margin: -8px 0 0; padding: 8px 0 0; "
        f"background-size: 100% {thickness}px; background-position: bottom; }} "
        "window:not(.termia-dark-glow) .termia-split-pane > separator:hover { "
        f"background-image: linear-gradient(alpha({split_separator_color}, 0.82), "
        f"alpha({split_separator_color}, 0.82)); }} "
        ".termia-read-only-badge { font-weight: 600; } "
        "window:not(.termia-dark-glow) frame.termia-notification { "
        "background: alpha(@theme_bg_color, 0.75); } "
        ".termia-terminal-paste-preview { border: 1px solid #000000; border-radius: 8px; } "
        ".termia-terminal-paste-preview textview { padding: 0; } "
        ".termia-tab-label { padding: 7px 10px; margin: 0 2px; border-radius: 8px; "
        "background: transparent; border: 0; box-shadow: none; } "
        "window:not(.termia-dark-glow) .termia-tab-label:not(.active):not(:hover):not(.dragging) "
        "{ background: alpha(@theme_fg_color, 0.03); } "
        ".termia-tab-label:hover { background: alpha(@theme_fg_color, 0.06); } "
        ".termia-tab-label.active { background: alpha(@theme_fg_color, 0.13); } "
        ".termia-command-completion-badge { font-weight: 700; margin: 0 3px; } "
        ".termia-command-succeeded .termia-status-metadata > .termia-command-completion-badge { color: #26965D; } "
        ".termia-command-failed .termia-status-metadata > .termia-command-completion-badge { color: #D34343; } "
        ".termia-terminal-pane.termia-command-succeeded { "
        "outline: 1px solid alpha(#26965D, 0.35); outline-offset: -1px; "
        "animation: termia-pane-command-success 1.6s ease-in-out 6; } "
        ".termia-terminal-pane.termia-command-failed { "
        "outline: 1px solid alpha(#D34343, 0.35); outline-offset: -1px; "
        "animation: termia-pane-command-error 1.6s ease-in-out 6; } "
        "@keyframes termia-pane-command-success { "
        "50% { outline-color: alpha(#26965D, 0.95); } } "
        "@keyframes termia-pane-command-error { "
        "50% { outline-color: alpha(#D34343, 0.95); } } "
        "@keyframes termia-command-success { "
        "50% { background-color: alpha(#26965D, 0.48); "
        "box-shadow: inset 0 0 0 2px alpha(#26965D, 0.85); } } "
        "@keyframes termia-command-error { "
        "50% { background-color: alpha(#D34343, 0.48); "
        "box-shadow: inset 0 0 0 2px alpha(#D34343, 0.85); } } "
        ".termia-tab-label.termia-command-succeeded:not(.dragging) { "
        "animation: termia-command-success 1.6s ease-in-out 6; } "
        ".termia-tab-label.termia-command-failed:not(.dragging) { "
        "animation: termia-command-error 1.6s ease-in-out 6; } "
        "@keyframes termia-status-command-success { "
        "50% { box-shadow: inset 0 0 0 32px alpha(#26965D, 0.20); } } "
        "@keyframes termia-status-command-error { "
        "50% { box-shadow: inset 0 0 0 32px alpha(#D34343, 0.20); } } "
        ".termia-pane-status.termia-command-succeeded:not(.dragging) { "
        "animation: termia-status-command-success 1.6s ease-in-out 6; } "
        ".termia-pane-status.termia-command-failed:not(.dragging) { "
        "animation: termia-status-command-error 1.6s ease-in-out 6; } "
        ".termia-tab-label.dragging, "
        "window:not(.termia-dark-glow) .termia-terminal-pane > .termia-pane-status.dragging { "
        "background: alpha(@theme_selected_bg_color, 0.25); opacity: 0.72; } "
        ".termia-notes-notebook, .termia-notes-notebook > stack, .termia-notes-notebook > header, "
        ".termia-notes-notebook > header > tabs { background: transparent; border: 0; box-shadow: none; } "
        ".termia-notes-notebook > header > tabs > tab { border-radius: 8px 8px 0 0; } "
        ".termia-notes-notebook > header > tabs > tab:checked { background: alpha(@theme_fg_color, 0.13); } "
        "window.termia-notes-window:not(.termia-dark-glow) "
        ".termia-notes-notebook > header > tabs > tab:checked { border-color: transparent; box-shadow: none; } "
        "window.termia-notes-window:not(.termia-dark-glow) "
        "frame.termia-notes-toolbar-frame { margin-top: 8px; } "
        "window.termia-notes-window:not(.termia-dark-glow) "
        ".termia-notes-editor-content { border-top: 1px solid @borders; } "
        "window.termia-notes-window:not(.termia-dark-glow) "
        ".termia-notes-editor-content.termia-notes-toolbar-hidden { border-top-color: transparent; } "
        "window.termia-notes-window:not(.termia-dark-glow) .termia-notes-toolbar button, "
        "window.termia-notes-window:not(.termia-dark-glow) .termia-notes-toolbar spinbutton "
        "{ border-color: transparent; } "
        "frame.termia-notes-toolbar-frame { border-color: transparent; } "
        ".termia-notes-editor { border: 1px solid @borders; border-radius: 8px; "
        f"background-color: {DEFAULT_NOTES_EDITOR_BACKGROUND}; }} "
        f".termia-notes-editor textview {{ color: {DEFAULT_NOTES_EDITOR_FOREGROUND}; "
        f"background-color: {DEFAULT_NOTES_EDITOR_BACKGROUND}; }} "
        ".termia-notes-editor textview text { "
        f"background-color: {DEFAULT_NOTES_EDITOR_BACKGROUND}; }} "
        ".termia-tab-title { font-size: 1.05em; } "
        ".termia-tab-close { padding: 0; min-width: 24px; min-height: 24px; border-radius: 9999px; } "
        ".termia-tab-minimized > button { padding: 0 4px; min-width: 24px; min-height: 24px; } "
        "@keyframes termia-minimized-button-notice { "
        "35% { background-color: alpha(#26965D, 0.22); } } "
        "@keyframes termia-minimized-tab-notice { "
        "35% { background-color: alpha(#26965D, 0.10); "
        "box-shadow: inset 0 0 0 2px alpha(#26965D, 0.28); } } "
        "@keyframes termia-detached-pane-notice { "
        "35% { outline-color: alpha(#26965D, 0.60); } } "
        ".termia-tab-minimized.termia-minimized-notice > button "
        f"{{ animation: termia-minimized-button-notice {notice_timing}}} "
        ".termia-tab-label.termia-minimized-notice:not(.termia-tab-drag-destination) "
        f"{{ animation: termia-minimized-tab-notice {notice_timing}}} "
        "window.termia-detached-pane-notice > .termia-detached-surface "
        "{ outline: 2px solid transparent; outline-offset: -2px; "
        f"animation: termia-detached-pane-notice {notice_timing}}} "
        ".termia-tab-close:hover { background: rgba(0, 0, 0, 0.16); box-shadow: none; } "
        ".termia-tab-close:active { background: rgba(0, 0, 0, 0.24); } "
        ".termia-tab-overflow-button { padding: 0; min-width: 0; min-height: 24px; margin: 1px 0 6px 0; } "
        ".termia-tab-overflow-button > button { padding-left: 1px; padding-right: 1px; min-width: 16px; } "
        ".termia-status-hide, .termia-status-reveal, menubutton.termia-status-options > button { "
        "padding: 0 6px; min-height: 18px; font-size: 0.85em; } "
        ".termia-disconnect-button { padding: 0 6px; min-height: 18px; font-size: 0.85em; } "
        ".stat-card { padding: 10px 12px; border: 1px solid @borders; border-radius: 6px; "
        "background: alpha(@theme_bg_color, 0.58); } "
        ".stat-card-title { font-size: 0.82em; } "
        ".stat-card-value { font-size: 1.55em; font-weight: 700; } "
        ".stat-card-subtitle { font-size: 0.82em; } "
        ".stat-row { padding: 6px 8px; border-bottom: 1px solid alpha(@borders, 0.55); } "
        "flowboxchild.termia-snippet-category-tile { padding: 0; border-radius: 8px; } "
        "flowboxchild.termia-snippet-category-tile:selected { "
        "background: transparent; box-shadow: none; } "
        "flowboxchild.termia-snippet-category-tile > frame.termia-snippet-category-frame { "
        "border-radius: 8px; } "
        "flowboxchild.termia-snippet-category-tile:selected > frame.termia-snippet-category-frame { "
        "background: alpha(@theme_selected_bg_color, 0.2); "
        "border-color: @theme_selected_bg_color; color: @theme_fg_color; } "
        ".termia-required-marker { font-size: 1.2em; font-weight: 700; } "
        ".termia-required-hint { color: alpha(@theme_fg_color, 0.8); } "
        ".termia-connection-error { color: mix(currentColor, #e01b24, 0.30); font-weight: 600; } "
        f"{standard_chrome}"
        f"{standard_header_spacing}"
    ).encode() + (build_dark_glow_css(dark_glow_border_color).encode() if include_retron and theme == DARK_GLOW_THEME else b"") + (build_interaction_css(theme, terminal_background, terminal_foreground, dark_glow_border_color).encode() if include_retron else b"")
