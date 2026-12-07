# Signed add-on catalog

The [signed catalog](https://github.com/buuuki/termia-plugins/releases/tag/addon-catalog)
describes official downloads. Termia fetches its stable `catalog.json` asset and
verifies the document with the pinned Ed25519 public key in `app.py` before
accepting any of its entries.

## Document format

The transport document is UTF-8 JSON with two fields: `payload` and
`signature`, both in standard Base64. Sign the byte sequence
`b"termia-addon-catalog-v1\x00" + payload` with Ed25519. The payload is
the exact UTF-8 byte sequence of the inner JSON, before Base64 encoding.

The inner object has `schema: 1`, a monotonically increasing positive integer
`revision`, and an `addons` array. Each entry supplies:

- `id`, `version`, and required `api_version`.
- `url`, the canonical HTTPS GitHub release URL within the official plugin
  repository. Its archive name is `termia-plugin-<id>-<version>.tar.gz`.
- `sha256`, the lowercase hexadecimal digest of those exact archive bytes.
- `name`, a language-to-name map containing `en`, and optional
  `description` translations.

Issue a new revision whenever the catalog's entries change. Termia rejects
older revisions and conflicting contents at the last accepted revision.
After verifying the signature, the client can select entries supported by
its current add-on API. Installation still requires verification of the
archive hash and manifest.

## Local recovery

Cache the entire signed document and verify it again when reading it from
disk. Replace it atomically only after signature, schema and revision
validation. The file's modification time records the last saved refresh for
the UI. If saving fails, Termia keeps the accepted catalog in memory for the
current process and leaves the saved copy intact. Subsequent refreshes check
revisions against both copies. A failed download or verification returns the
latest available verified list as stale, including entries that have never
been installed. If no verified copy is available, the cache returns no catalog.

## Add-ons integration

Add-ons loads the cache and refreshes it on a worker thread. The UI lists
entries compatible with the host API alongside locally installed add-ons.
A refresh preserves pending activation choices and restores keyboard focus
to the equivalent control when it remains available. Cached entries remain
visible while refreshing, and the UI shows the last verified date if the
refresh fails. Closing the window cancels its request.

The host binds a verified entry to the install operation only after an
explicit user action. A staged replacement retains the signed document and
the archive. On restart Termia verifies the signature and checksum again before
applying the replacement, even when the offline catalog has changed.
