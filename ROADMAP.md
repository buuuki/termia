# Roadmap

This document describes the planned direction of Termia. It is not a release
log or a regression checklist; completed changes belong in `CHANGELOG.md`.
Features added during an active prerelease line may be scoped in their tracking
issues even when they were not listed here in advance. For example, the native
SFTP explorer was defined in [issue #269](https://github.com/buuuki/termia/issues/269)
and delivered in `0.6.0-beta.2`; its release details are in `CHANGELOG.md`.

## Published baseline for 0.6.5-beta

`0.6.4-beta` is the upgrade baseline. It collects theme, sidebar, terminal
status-bar/split, Notes, paste-preview, snippet and launcher corrections.
The annotated tag and public package were verified during publication.
See the [release](https://github.com/buuuki/termia/releases/tag/v0.6.4-beta)
and [validation record](https://github.com/buuuki/termia/issues/532).
The GTK/Wayland crash (#499) remains under observation.

## 0.6.5-beta delivery

`0.6.5-dev` includes local SSH tunnels, live split-pane controls, About
improvements and external distribution of Diagnostics, Statistics, SCP and
SFTP. See [CHANGELOG.md](CHANGELOG.md) for all changes. The integrated
`0.6.5-beta` delivery is tracked in [#582](https://github.com/buuuki/termia/issues/582).
Complete source validation before packaging. The delivery retains beta maturity.

After `v0.6.5-beta` is published, create `0.6.6-dev` from the updated `main`.
Future feature scope and stable promotion require separate approval.

Retain previous development branches as historical branches unless
cleanup is approved. Creating a development branch does not change versions.
`main` contains the promoted release preparation; promotion alone does not
publish a tag or downloadable package.

The `0.6.1-beta` updater supports cross-PATCH beta maintenance and dependency
review/installation. Beta.3 and beta.4 require a manual first upgrade, documented
in the README. Fresh public asset/tag/digest verification is required at
publication; historical laboratory fixtures do not replace that check.

`0.6.0-beta.2` was published after completing the following checks:

- [x] Exercise large mixed workspaces containing local and SSH panes.
- [x] Verify previous-session restoration, including titles, split layouts,
      saved connection references, and local working directories.
- [x] Verify clean shutdown with tabs, nested splits, detached windows, failed
      connections, and pending reconnect states.
- [x] Confirm that no managed terminal processes remain after Termia closes.
- [x] Test encrypted, locked, read-only, import/export, history, and migration
      paths without losing user data.
- [x] Install and upgrade the Debian package on every documented Ubuntu
      version and verify desktop launchers, icons, and application data.
- [x] Complete the relevant checks in `docs/REGRESSION_CHECKS.md` and keep the
      full automated suite passing.
- [x] Confirm that debug logging captures actionable lifecycle failures without
      flooding the system journal.
- [x] Keep README files, translated documentation, in-app version text,
      changelog, Debian metadata, tag, release, and download links consistent.

Publish isolated corrections as PATCH maintenance and reserve MINOR changes
for new feature deliveries. Preserve the beta suffix when readiness has not
been established. Packaging-only rebuilds increment only the Debian revision,
as defined in `docs/VERSIONING.md`.

## Future features (unscheduled)

- Rearrange split panes using keyboard or drag-and-drop (#316). This is outside
  the 0.6.3-beta release scope.
