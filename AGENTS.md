# AGENTS.md

Guidance for coding agents and maintainers working on Termia.

## Scope

These instructions apply to the whole repository.

## Project Context

Termia is a Python GTK 4 SSH connection manager with embedded VTE terminals. It stores SSH connection configuration locally, supports English, Spanish, and Catalan UI text, and keeps user-facing documentation in the root README plus localized docs.

Keep changes small, explicit, and aligned with the existing GTK/VTE architecture. Avoid unrelated refactors while solving a feature or bug.

## Repository Map

- `run_termia.py`: source-checkout launcher.
- `src/termia/app.py`: main application composition.
- `src/termia/terminal_sessions.py`: terminal session lifecycle, keyboard handling, reconnect behavior, and SSH launch flow.
- `src/termia/tabs.py`: tab management behavior.
- `src/termia/preferences.py`: preferences UI and settings persistence hooks.
- `src/termia/i18n.py`: UI strings for English, Spanish, and Catalan.
- `src/termia/stores.py` and `src/termia/models.py`: configuration models and persistence.
- `docs/REGRESSION_CHECKS.md`: manual regression checklist and minimum validation commands.
- `scripts/`: dependency and desktop integration helpers.

## Development Workflow

- Base issue branches on `0.6.5-dev` until `v0.6.5-beta` is published, then
  on `0.6.6-dev`, created from the updated `main`. New target
  branches use `X.Y.Z-dev`, such as `0.6.1-dev`, without a `release/` prefix
  or a maturity suffix. Retain the previous branches unless cleanup is approved.
  Use `main` only for release preparation and
  maintenance that must apply to the published-release line.
- Follow `docs/VERSIONING.md` for explicitly approved PATCH maintenance,
  including beta deliveries. Use a release-development branch from the
  published baseline when isolation from pending features is required.
- Keep each change focused and avoid unrelated refactors or cleanup.
- Do not commit local user configuration, exported credentials, generated caches, or unrelated cleanup.
- Update the README and localized documentation when documented user-facing behavior changes.
- When UI text changes, update English, Spanish, and Catalan catalogs unless the string is intentionally language-specific.

## Architecture Boundaries

- Evolve Termia incrementally around a cohesive Core, trusted built-in add-ons
  and trusted external plugins under
  `docs/architecture/decisions/ADR-0002-trusted-external-plugins.md`.
  External API 2 is experimental, not a stable third-party compatibility promise.
- `src/termia/app.py` is the composition root and the only approved place for
  assembling built-in add-ons and the generic external plugin runtime.
  `PluginRuntime` loads external implementations through their manifests.
  Other Core modules must not import concrete add-on implementations;
  pass narrow, explicit contracts or callbacks instead.
- Add-ons should receive only the host capabilities and data they need. Prefer
  focused protocols and immutable data over passing `TermiaWindow`, complete
  terminal sessions, connection stores, or other broad internal objects.
- Apply these boundaries to every task, including unrelated bug fixes. If the
  affected code currently crosses a boundary, report the coupling and preserve
  behavior; do not expand the coupling or perform an unrequested refactor.
- Before modifying code, identify the affected responsibilities and whether the
  change touches Core, an add-on, or their integration boundary; consider likely
  regressions. If the requested change conflicts with an architectural boundary,
  explain the conflict and propose an approach before proceeding.
- Before changing code that touches a shared contract or optional behavior,
  review `docs/architecture/overview.md` and `docs/architecture/addons.md`;
  check `docs/WINDOW_MIXIN_CONTRACTS.md` before moving window/mixin behavior.
- Preserve behavior and stored data when an add-on is disabled. Removing an
  external plugin must retain its saved preference. External activation changes
  apply on Save, including SFTP.
- Keep external installation and updates manual. Plugin code runs in Termia's
  process with its permissions; injected capabilities are not a security boundary.
  Register newly installed official add-ons through Add-ons. Restart after
  manual installation or replacement of plugin code. Do not introduce hot
  reload, sandboxing, marketplaces, automatic installation or updates, or a
  general dependency manager without a separately reviewed decision.
- Keep architecture documentation aligned with the implementation. Distinguish
  approved rules from observed implementation and unresolved questions; a
  documented current dependency is not automatically an approved exception.
- Changes to Core/add-on boundaries must include regression coverage for the
  affected Core behavior and the add-on enabled and disabled. Consult the
  architecture and regression documents before changing a shared contract.

## Changelog

- Every code change must update `CHANGELOG.md` under `Unreleased`, including internal refactors, tests, build changes, and maintenance work.
- Use a concise entry under `Added`, `Changed`, `Fixed`, `Removed`, or `Refactored`.
- Do not skip the changelog entry because the change is not user-visible.

## Versioning

- Follow `docs/VERSIONING.md` when preparing application releases or Debian
  packages.
- New beta versions use `X.Y.Z-beta` without a serial; validated does not
  mean stable. Publish `X.Y.Z` only after explicit stable readiness approval.
  Preserve historical numbered betas and validate tooling before transition.
- Treat PATCH/MINOR scope and beta/RC/stable maturity independently. Preserve
  published versions and the canonical Git, Debian and public asset formats.
  Do not claim cross-patch updater support until implemented and validated.
- Increment the Termia prerelease or application version when publishing source
  changes; reserve Debian revision increments for packaging-only changes.
- Keep the source version, changelog, Debian version, annotated Git tag, GitHub
  release, and published download links consistent.
- Before every release, including alpha, beta and release candidates, complete
  the [mandatory documentation review](docs/VERSIONING.md#mandatory-documentation-review).
  Review the README in all three languages and the rest of the current project
  documentation to confirm that they correctly explain how the version being
  released works. Correct outdated content where needed and record the result
  in the release issue. Do not publish while important documentation errors
  remain unresolved; changing version numbers and links alone is insufficient.

## Validation

For code changes, syntax-check touched Python files and run the affected test
module. For example, for a tabs-only change:

```bash
python3 -m py_compile src/termia/tabs.py
PYTHONPATH=src python3 -m unittest tests.test_tabs
```

After a code implementation is stable and before opening the PR, run the
complete checks from `docs/REGRESSION_CHECKS.md`.
Inside a restricted Codex sandbox, run unittest through
`python3 scripts/run_sandbox_tests.py` so GTK and SFTP tests use a private
display and session bus with local TCP sockets. Pass module names after the
script for focused runs. Do not use the developer's desktop session or elevate
tests to bypass the sandbox. GitHub Actions uses the same runner with coverage.

To measure the existing unittest suite, use the available Coverage.py command:

```bash
coverage erase
coverage run scripts/run_sandbox_tests.py
coverage combine
coverage report
coverage html
coverage json -o htmlcov/coverage.json
```

For a focused measurement, pass unittest module names after the runner path.
Measure all host production Python under `src/termia`, including unimported
modules. For external-plugin or shared-contract work, also run the plugin suite
and combined coverage procedure in the sibling `termia-plugins/README.md`.
Measure all Diagnostics, Statistics, SCP and SFTP production modules there and report host/plugin subtotals
for each component alongside the combined result. Missing external sources block combined validation;
never treat host-only coverage as a completed plugin measurement.
Do not add pytest, production exclusions or minimum percentages to improve
results. Report global and per-module line/branch coverage, skipped tests,
important missing paths and subprocess/native-library limitations. HTML reports
and machine-readable results belong in ignored `htmlcov/`, not Git history.

When UI behavior changes, run an isolated test instance and review the relevant
manual regression sections:

```bash
scripts/run_test_instance.sh --fresh
```

## GTK/VTE Notes

- Use standard GTK controls for Termia UI interactions when GTK provides an
  appropriate control. Do not replace an existing standard GTK control with a
  custom implementation, or introduce a custom implementation for an interaction
  covered by a standard control, without first explaining the reason, affected
  behavior, alternatives, and regression risks to the requester and obtaining
  explicit confirmation. A layout made from GTK boxes, buttons, and CSS is still
  a custom control when Termia implements the control's interaction itself.
- Consult [the GTK control inventory](docs/GTK_CONTROLS.md) before changing a
  listed surface. Keep its standard/custom classification and source references
  current. Existing custom compositions are recorded as current implementation,
  not as blanket approval to add more or to replace them without review.
- Apply this GTK control policy within the Core/add-on boundaries above. A
  standard widget choice does not authorize new concrete add-on dependencies in
  Core or broader contracts between components.
- Keep terminal keyboard shortcuts centralized in terminal session handling unless a feature clearly belongs elsewhere.
- Be careful with GTK popovers and dialogs; opening dialogs from popovers can require closing or deferring the popover first.
- Treat every VTE child as a managed terminal process. Launch it through `terminal_processes.spawn_terminal_process()` and retain its captured identity instead of storing or signalling an unvalidated PID.
- When a feature closes, replaces, duplicates, detaches, or splits a terminal session, preserve the existing process-cleanup path: terminate the isolated VTE session through the terminal-session helpers so background jobs and split panes are also stopped.
- Never send signals to a process group or session unless it was captured for that VTE child and is known not to be Termia's own group. Keep the PID-reuse safeguard and the bounded `SIGTERM`/`SIGKILL` cleanup behavior intact.
- Scope CSS changes to Termia classes where practical and avoid overriding GTK or VTE internals unintentionally.
- Preserve readability on both light and dark terminal backgrounds.

## Design and Graphical Interface

- Maintain a native GTK4 interface that is modern, minimalist, and consistent.
- Apply the visual style defined in `docs/UI_STYLING.md`.
- Reuse existing components, colors, and CSS classes.
- Maintain a clear visual hierarchy between active, inactive, selected, and focused elements.
- Preserve the behavior of VTE, tabs, splits, and menus.
- Avoid unnecessary visual changes or unsolicited redesigns.
- Before modifying visual components, consult `docs/UI_STYLING.md`.
- Before implementing a UI or demonstration, identify the closest existing
  Termia component and its native GTK control, source location, layout metrics,
  icons and styles. Reuse the implementation and visual conventions instead of
  approximating them. If no equivalent exists, explain the proposed alternative
  and obtain explicit confirmation before inventing a new design.
- Before handing off visual changes for manual review, compare them with the
  real reference and briefly identify what was reused and any approved
  deviations. Do not rely on a claim of consistency without showing the
  relevant reference. For demonstration media, follow
  [the demo video guide](docs/DEMO_VIDEOS.md).

### Protected appearance selection

- Light and Dark must use the respective variants of GTK's built-in theme,
  independently of the desktop theme name. System must follow the desktop
  appearance. Retron must retain its own styles, including borders, shadows
  and glow. Theme selection must not change global desktop settings.
- Before changing this behavior, identify the protected behavior affected,
  explain the consequences and alternatives, and obtain explicit confirmation
  specifically for that change before editing. This also applies when a task
  appears to request the change; generic implementation approval is insufficient.
- Keep the corresponding behavior and checks in
  `docs/REGRESSION_CHECKS.md` aligned with any explicitly approved change.

## Security Notes

- Saved SSH passwords and exported configuration files can contain plain-text credentials. Treat examples and test data accordingly.
- Do not print, log, commit, or expose real passwords, private keys, or exported user configs.
- Prefer SSH keys in documentation and examples when possible.

## Pull Request Checklist

Before opening or merging a PR, confirm:

- The branch is based on the active release-development branch, or on `main`
  when the task explicitly targets the published-release line.
- The diff contains only files related to the task.
- User-facing docs and translations are updated when needed.
- For release PRs, the release issue records the mandatory documentation review
  and any outstanding corrections; publication requires those corrections to be
  resolved as defined in `docs/VERSIONING.md`.
- Validation commands were run, or any skipped checks are explicitly noted.
- `CHANGELOG.md` was updated under `Unreleased`.
- The PR description includes a concise summary, test notes, and `Closes #<issue>` when applicable.
- For changes to Core/add-on boundaries, the PR describes the architectural
  impact, affected components or contracts, regression coverage, and known
  risks.
