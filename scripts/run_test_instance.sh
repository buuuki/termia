#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
COPY_CURRENT_CONFIG=0
FRESH_INSTANCE=0
DEMO_INSTANCE=0
PROFILE_NAME="test-instance"
TERMIA_ARGS=()

while [ "$#" -gt 0 ]; do
    case "$1" in
        --copy-current-config)
            COPY_CURRENT_CONFIG=1
            ;;
        --fresh)
            FRESH_INSTANCE=1
            ;;
        --demo)
            DEMO_INSTANCE=1
            ;;
        --help|-h)
            echo "Usage: $0 [--demo | [--copy-current-config] [--fresh]] [profile-name]"
            echo "  --copy-current-config  Copy selected XDG files into a new private profile (implies --fresh)."
            echo "  --fresh                Create a new temporary profile directory."
            echo "  --demo                 Launch a fresh synthetic profile under .local/tmp."
            exit 0
            ;;
        --*)
            echo "Unknown option: $1" >&2
            exit 2
            ;;
        *)
            PROFILE_NAME="$1"
            ;;
    esac
    shift
done

if [ "${DEMO_INSTANCE}" -eq 1 ]; then
    if [ "${COPY_CURRENT_CONFIG}" -eq 1 ] || [ "${FRESH_INSTANCE}" -eq 1 ]; then
        echo "--demo cannot be combined with --copy-current-config or --fresh." >&2
        exit 2
    fi
    if [[ ! "${PROFILE_NAME}" =~ ^[[:alnum:]_-]+$ ]]; then
        echo "Demo profile names may only contain letters, digits, hyphens and underscores." >&2
        exit 2
    fi
    DEMO_TEMPLATE="${REPO_ROOT}/.local/config-demo/config/termia"
    DEMO_PLUGINS="${REPO_ROOT}/../termia-plugins"
    DEMO_TMP="${REPO_ROOT}/.local/tmp"
    if [ ! -d "${DEMO_TEMPLATE}" ] || [ ! -d "${DEMO_PLUGINS}" ]; then
        if common_git_dir="$(git -C "${REPO_ROOT}" rev-parse --path-format=absolute --git-common-dir 2>/dev/null)" &&
            [ "${common_git_dir##*/}" = .git ]; then
            checkout_dir="${common_git_dir%/*}"
            if [ ! -d "${DEMO_TEMPLATE}" ]; then
                DEMO_TEMPLATE="${checkout_dir}/.local/config-demo/config/termia"
            fi
            if [ ! -d "${DEMO_PLUGINS}" ]; then
                DEMO_PLUGINS="${checkout_dir}/../termia-plugins"
            fi
        fi
    fi
    if [ ! -d "${DEMO_TEMPLATE}" ] || [ ! -d "${DEMO_PLUGINS}" ]; then
        echo "Demo requires .local/config-demo/config/termia and ../termia-plugins." >&2
        exit 1
    fi
    for demo_file in data.json notes.json settings.json; do
        if [ ! -f "${DEMO_TEMPLATE}/${demo_file}" ] || [ -L "${DEMO_TEMPLATE}/${demo_file}" ]; then
            echo "Missing or linked demo file: ${DEMO_TEMPLATE}/${demo_file}" >&2
            exit 1
        fi
    done
    umask 077
    mkdir -p -- "${DEMO_TMP}"
    DATA_ROOT="$(mktemp -d "${DEMO_TMP}/demo-${PROFILE_NAME}.XXXXXX")"
    mkdir -p -- "${DATA_ROOT}/config/termia" "${DATA_ROOT}/state" \
        "${DATA_ROOT}/data" "${DATA_ROOT}/cache"
    for demo_file in data.json notes.json settings.json; do
        install -m 600 -- "${DEMO_TEMPLATE}/${demo_file}" "${DATA_ROOT}/config/termia/${demo_file}"
    done
    export XDG_CONFIG_HOME="${DATA_ROOT}/config"
    export XDG_STATE_HOME="${DATA_ROOT}/state"
    export XDG_DATA_HOME="${DATA_ROOT}/data"
    export XDG_CACHE_HOME="${DATA_ROOT}/cache"
    export TERMIA_PLUGINS_DIR="${DEMO_PLUGINS}"
    unset TERMIA_DISABLE_PLUGINS
    TERMIA_ARGS+=(--whats-new-preview)
elif [ "${COPY_CURRENT_CONFIG}" -eq 1 ]; then
    # A previous test profile may contain credentials, links or recovery journals.
    # Never populate an existing destination, including TERMIA_TEST_DATA_DIR.
    FRESH_INSTANCE=1
    SOURCE_CONFIG_DIR="${XDG_CONFIG_HOME:-${HOME}/.config}/termia"
    SOURCE_STATE_DIR="${XDG_STATE_HOME:-${HOME}/.local/state}/termia"
    DATA_ROOT="$(
        umask 077
        python3 -I - "${SOURCE_CONFIG_DIR}" "${SOURCE_STATE_DIR}" \
            "${TMPDIR:-/tmp}" "termia-${USER:-user}-${PROFILE_NAME}." <<'PY'
import os
import shutil
import stat
import sys
import tempfile
from pathlib import Path

config, state, parent = map(Path, sys.argv[1:4])
prefix = sys.argv[4]
names = ("connections.json", "data.json")
files = (
    (config, "config", (*names, "notes.json", "settings.json")),
    (state, "state", ("connections-history.jsonl", "statistics.json", "debug.log")),
)
journals = [config / ".profile-restore"]
for name in names:
    for suffix in ("configuration-change", "password-change"):
        journals.append(config / f".{name}.{suffix}")


def revision(info):
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Linked or special profile file")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def inventory():
    for directory in (config, state, parent):
        if ".." in directory.parts or any(p.is_symlink() for p in (directory, *directory.parents)):
            raise ValueError("Unsafe directory")
    for marker in journals:
        try:
            marker.lstat()
        except FileNotFoundError:
            continue
        raise ValueError("Pending recovery")
    selected = {}
    for directory, section, entries in files:
        for name in entries:
            path = directory / name
            try:
                selected[section, path] = revision(path.lstat())
            except FileNotFoundError:
                continue
    if all(("config", config / name) in selected for name in names):
        raise ValueError("Ambiguous profile")
    return selected


def copy_profile():
    if "/" in prefix:
        raise ValueError("Invalid profile name")
    before = inventory()
    root = Path(tempfile.mkdtemp(prefix=prefix, dir=parent.absolute()))
    try:
        for section in ("config", "state"):
            (root / section).mkdir(mode=0o700)
            (root / section / "termia").mkdir(mode=0o700)
        for (section, path), expected in before.items():
            # Keep the legacy name so Termia migrates only the isolated copy.
            target = root / section / "termia" / path.name
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as source:
                if revision(os.fstat(fd)) != expected:
                    raise ValueError("Source changed")
                output = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                with os.fdopen(output, "wb") as destination:
                    shutil.copyfileobj(source, destination)
        if inventory() != before:
            raise ValueError("Source changed")
        return root
    except BaseException:
        shutil.rmtree(root)
        raise


try:
    print(copy_profile())
except (OSError, ValueError):
    sys.exit("Cannot copy profile. Check access, links, pending recovery and concurrent changes.")
PY
    )"
elif [ "${FRESH_INSTANCE}" -eq 1 ]; then
    DATA_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/termia-${USER:-user}-${PROFILE_NAME}.XXXXXX")"
else
    DATA_ROOT="${TERMIA_TEST_DATA_DIR:-${TMPDIR:-/tmp}/termia-${USER:-user}-${PROFILE_NAME}}"
fi

mkdir -p "${DATA_ROOT}/config" "${DATA_ROOT}/state"

echo "Starting Termia test instance"
echo "Profile: ${PROFILE_NAME}"
if [ "${DEMO_INSTANCE}" -eq 1 ]; then
    echo "Demo:    ${DATA_ROOT}"
    echo "Add-ons: ${TERMIA_PLUGINS_DIR}"
fi
echo "Config:  ${DATA_ROOT}/config/termia"
echo "State:   ${DATA_ROOT}/state/termia"
echo "Fresh:   $([ "${FRESH_INSTANCE}" -eq 1 ] && echo enabled || echo disabled)"
echo "Copy:    current Termia data $([ "${COPY_CURRENT_CONFIG}" -eq 1 ] && echo enabled || echo disabled)"
echo "Debug:   PYTHONFAULTHANDLER=1 PYTHONUNBUFFERED=1 G_ENABLE_DIAGNOSTIC=1 G_MESSAGES_DEBUG=all"
echo "Console: repeated GTK symbolic-mask DEBUG messages are filtered"
echo "PID:     $$"

cd "${REPO_ROOT}"
exec env \
    TERMIA_CONFIG_DIR="${DATA_ROOT}/config/termia" \
    TERMIA_STATE_DIR="${DATA_ROOT}/state" \
    PYTHONFAULTHANDLER="${PYTHONFAULTHANDLER:-1}" \
    PYTHONUNBUFFERED="${PYTHONUNBUFFERED:-1}" \
    G_ENABLE_DIAGNOSTIC="${G_ENABLE_DIAGNOSTIC:-1}" \
    G_MESSAGES_DEBUG="${G_MESSAGES_DEBUG:-all}" \
    python3 run_termia.py "${TERMIA_ARGS[@]}" > >(grep --line-buffered -v -E \
        '^(\([^)]*\):[[:space:]]*)?Gtk-DEBUG:[[:space:]]+([0-9:.]+:[[:space:]]+)?snapshot symbolic icon using mask$')
