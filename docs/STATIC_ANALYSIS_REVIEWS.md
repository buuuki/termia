# Reviewed static-analysis findings

The analyzers continue to report every finding. A reviewed finding may stop
blocking the comparison only when it matches an individually approved entry in
`.github/static-analysis-reviews.json`. This records a bounded review decision;
it is not a security certification or release approval.

## Scope

The initial registry covers the 17 low-severity Bandit findings reviewed for
#428 after executable paths, download redirects and trial-directory permissions
were hardened. Only B404, B603 and B606 are eligible. There are no rule-wide,
directory-wide, severity-wide or wildcard acceptances. Ruff findings, other
Bandit rules, and medium/high findings cannot use this registry.

Each entry identifies one occurrence through its repository path, rule,
severity/confidence and a digest of the analyzer message and source tokens.
The reason and issue reference document why the operation was reviewed.
Adding an occurrence, changing its metadata or moving it does not transfer an
existing acceptance. Duplicate identifiers or fingerprints are invalid.

## Reviewed context

The registry also binds the reviewed sources and related validation/build
inputs. Python context uses a location-independent AST digest: comments, blank
lines and equivalent formatting do not invalidate a review, while changed
guards, arguments, nesting or literal values do. Other context files use a byte
digest. The empty Python 3.12 `type_params` field is normalized for Python 3.10
compatibility. The pinned Bandit version must match.

A changed or missing context, malformed registry, stale entry, source symlink,
duplicate occurrence or missing evidence fails closed. Remove an obsolete entry
explicitly after fixing its finding. Keep an empty registry rather than deleting
a registry already present in the comparison base. Comparisons read the registry
from the requested revision; WORKTREE mode reads the current local file.
A review already present in the comparison base cannot be removed while its
finding remains: clearing entries must not turn reviewed cases into unchecked
baseline debt. Removing entries is allowed after the findings themselves disappear.

## Reports and approval

Rows remain visible with `status: reviewed` and their review ID. Summary `new`
still counts all findings introduced relative to the base; `reviewed` and
`blocking` explain which of them affect the exit code. Existing baseline debt
remains visible. Tool, report, syntax and history failures remain errors.

The registry records a human review decision; it does not authenticate a reviewer
or provide a digital signature. Changes to entries, context dependencies or the
checker require explicit review alongside the code. CI success alone never
authorizes merging, package installation or release publication. Do not accept
fresh scan results without explicit review, weaken analyzer rules, or rewrite safe operations
only to evade detection. Preserve the comparison base and legacy-history rules.

## Context review for #443

The requester approved renewing the `update_dependencies.py` context after
removing the unused `manual_commands` field, its display-text construction
and `shlex` import. Comparison against `66fcf93` confirms that package selection,
parsing, cancellation, runtime probes, helper execution and installation guards
are unchanged. Updater tests also retain authorization, expired-plan and failed
installation coverage. Update only this module's context digest; preserve all
17 finding entries, their fingerprints, reasons and references, the pinned
analyzer versions and checker rules. This renews the reviewed context without
accepting new findings or authorizing a release.

## Context review for #447

The requester approved removing unread dependency comparison state and renewing
only the `update_dependencies.py` and `update_installers.py` context digests.
Against `9b9377d`, the field, its calculation and planner parameter are removed;
both adapters still parse previous-release metadata, in the same order, and
reject invalid input before planning. Target parsing, checkout identity guards,
package selection, cancellation, runtime probes, helper arguments and privilege
boundaries remain unchanged. Adapter regression tests cover invalid previous
metadata. All 17 finding entries, reasons, fingerprints, other context digests,
analyzer versions and rules are retained. This does not authorize installation
or release publication.

## RDP configurator review for #454

The requester approved absolute executable paths in `configure-rdp.py` and four
individual low B404/B603 reviews. The three B607 findings are fixed, including
the nested `env`, `grdctl` and `openssl` executables. The remaining calls configure
only the synthetic lab account; credentials use stdin, validated record contents
and private files. Certificate generation runs as `lab` with localhost names.
This reviews subprocess execution, not the separate root ownership setup.
No shell is involved.

Bind these four occurrences to the script, desktop Dockerfile and its two
startup services. Preserve the original 17 reviews, rule eligibility, analyzer
pins and comparison base. The release comparison against `main` must show all
21 reviews and zero blocking findings; this does not authorize publication.

## Context review for #554

The updater's download client accepts an explicit URL validation callback for
the add-on installer. Its default remains the existing updater allowlist, and
the same callback governs initial URLs and redirects. The add-on allowlist
accepts HTTPS GitHub release assets for the pinned official release. The
installer also verifies the pinned SHA-256 digest before extracting a package.
The existing findings and their review records are unchanged.

## About dialog review for #565

The B404 import and B603 call in `about_version.py` read branch, commit and
tag metadata for the running source checkout. Each invocation uses the absolute
Git executable path, passes arguments directly and drops inherited `GIT_*`
variables. The only interpolated argument is the tag pattern derived from the
declared package version. Each query has a two-second timeout. Both records
are bound to the module's source digest so changes to the queries trigger review.

## Git release tag context for #605

The updater resolves the selected tag directly and checks that it still names
the reviewed commit before applying the update. A local Git fixture covers
annotated tag resolution and preservation of `FETCH_HEAD`. The reviewed
B603 subprocess call keeps the same absolute executables, argument vectors,
environment filtering and authorization boundaries. This refresh covers only
the `update_installers.py` context digest and preserves all existing findings
and review decisions.

## Validation

```bash
python3 scripts/run_sandbox_tests.py tests.test_static_analysis
python3 scripts/check_static_analysis.py --base origin/0.6.1-dev
```

Tests cover exact acceptance, visible reporting, extra occurrences, new files,
changed guards and severity, stale/invalid registries, revision selection and
real scanner/Git comparisons without executing the analyzed sources. For #428,
expect 17 introduced low findings, 17 reviewed findings and zero blocking
findings; the findings themselves must still be present in the report.
