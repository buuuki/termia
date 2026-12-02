# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
"""Identify a source checkout for the About dialog."""
import os
import re
import subprocess
from pathlib import Path

from . import __version__


def about_version() -> tuple[str, str, str]:
    release = (__version__, "", "")
    root = Path(__file__).resolve().parents[2]
    if not (root / ".git").exists() or root / "src/termia" != Path(__file__).resolve().parent:
        return release

    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}

    def git(*args: str) -> str:
        result = subprocess.run(
            ["/usr/bin/git", *args], cwd=root, env=env, capture_output=True,
            text=True, errors="replace", timeout=2, check=False,
        )
        return result.stdout.strip() if result.returncode == 0 else ""

    try:
        branch = git("rev-parse", "--abbrev-ref", "HEAD")
        revision = git("rev-parse", "--short", "HEAD")
        if not revision or not branch or branch == "main":
            return release
        if re.fullmatch(r"\d+\.\d+\.\d+-dev", branch):
            return branch, branch, revision
        if branch == "HEAD":
            branch = ""
            if git("tag", "--points-at", "HEAD", "--list", f"v{__version__}"):
                return release
        # Follow the branch's own published baseline, even after newer releases.
        tag = git("describe", "--first-parent", "--tags", "--abbrev=0", "--match", "v[0-9]*")
    except (OSError, subprocess.TimeoutExpired):
        return release

    baseline = re.fullmatch(r"(\d+\.\d+)\.(\d+)(?:-.*)?", tag.removeprefix("v") or __version__)
    version = f"{baseline[1]}.{int(baseline[2]) + 1}-dev" if baseline else "dev"
    return version, branch, revision
