# Signed add-on catalog

The proposed catalog for #585 describes official downloads published by
`buuuki/termia-plugins`. Termia verifies the catalog before accepting any of its
entries. The issuer and the host must agree on the publication endpoint and
the official Ed25519 public key before enabling discovery.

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
validation. The file's modification time records the last successful refresh
for the UI. A failed refresh returns the previous verified list as stale,
including entries that have never been installed. If no verified copy is
available, the cache returns no catalog.

## Add-ons integration

Add-ons loads the cache and refreshes it on a worker thread. The UI lists
entries compatible with the host API alongside locally installed add-ons.
A refresh preserves pending activation choices. Cached entries remain
visible while refreshing, and the UI shows the last verified date if the
refresh fails. Closing the window cancels its request.

The host binds a verified entry to the install operation only after an
explicit user action. The existing pinned catalog remains the source when
an official signed source and installer are not configured.
