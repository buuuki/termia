# Roadmap

This document describes the planned direction of Termia. It is not a release
log or a regression checklist; completed changes belong in `CHANGELOG.md`.
Features added during an active prerelease line may be scoped in their tracking
issues even when they were not listed here in advance. For example, the native
SFTP explorer was defined in [issue #269](https://github.com/buuuki/termia/issues/269)
and delivered in `0.6.0-beta.2`; its release details are in `CHANGELOG.md`.

## Previous release: 0.6.3-beta

Source version: `0.6.3-beta`; Debian package: `0.6.3~beta-1`. This delivery
collects the integrated changes since `0.6.2-beta`: terminal reopening and
split lifecycle fixes, editable multiline paste, Notes/sidebar interactions,
release asset validation and diagnostics. See [CHANGELOG.md](CHANGELOG.md).
The [prerelease](https://github.com/buuuki/termia/releases/tag/v0.6.3-beta) is
published. Its annotated tag, fresh public downloads and checksums are verified.
Preparation, prior Ubuntu 24/26 package acceptance and validation limitations are
recorded in [#508](https://github.com/buuuki/termia/issues/508). The GTK/Wayland
crash (#499) remains open. The Notes movement investigation (#489) was closed
after 20 days without a reported recurrence.

Termia remains in beta. Maintenance may increment PATCH while retaining beta
status; new feature deliveries normally increment MINOR. The integrated
`0.6.3-beta` scope is a release-specific exception. New beta deliveries use
`-beta` without a serial; new development branches use `X.Y.Z-dev` without
a `release/` prefix or a maturity suffix. Numbered RCs remain optional.
See `docs/VERSIONING.md` for the maintenance and transition gates.

## Development after publication

The active maintenance branch is `0.6.4-dev`, created from `main` after
`v0.6.3-beta` was published. The `0.6.4-beta` maintenance candidate is being
prepared in [#532](https://github.com/buuuki/termia/issues/532), with source
version `0.6.4-beta` and Debian version `0.6.4~beta-1`. It collects theme,
sidebar, terminal status-bar/split, Notes, paste-preview, snippet and launcher
corrections. Application tests and package installation, upgrade and Wayland
checks have passed in the existing Ubuntu 24/26 laboratories. Validation limits
and remaining release checks are recorded in #532. Publication and final release
asset verification must complete before the delivery is available. The README
download instructions target `0.6.4-beta` and become usable on publication.

After `v0.6.4-beta` is published, create `0.6.5-dev` from the updated `main`
for further maintenance. Future features and stable promotion require separate
scope and readiness approval.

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
