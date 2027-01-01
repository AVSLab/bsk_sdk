#
#  ISC License
#
#  Copyright (c) 2027, Autonomous Vehicle Systems Lab, University of Colorado at Boulder
#
#  Permission to use, copy, modify, and/or distribute this software for any
#  purpose with or without fee is hereby granted, provided that the above
#  copyright notice and this permission notice appear in all copies.
#
#  THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
#  WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
#  MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
#  ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
#  WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
#  ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
#  OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.
#

"""Check message discovery and configure-time validation without native imports."""

from __future__ import annotations

import json
from pathlib import Path
import shutil

import bsk_sdk
import pytest


def _provider(root: Path, package: str, payload: str = "FixtureMsgPayload") -> Path:
    """Create just the installed files needed to build against a message wheel."""
    path = root / package
    (path / "messaging").mkdir(parents=True)
    (path / "__init__.py").write_text("raise AssertionError('native import')\n")
    header = path / "include" / package / f"{payload}.h"
    header.parent.mkdir(parents=True)
    header.touch()
    distribution = f"test_{package}"
    metadata = root / f"{distribution}-1.0.dist-info" / "METADATA"
    metadata.parent.mkdir()
    metadata.write_text(f"Name: {distribution}\nVersion: 1.0\n")
    manifest = path / "messaging" / "bsk-messages.json"
    manifest.write_text(json.dumps({
        "distribution": distribution,
        "version": "1.0",
        "basilisk": bsk_sdk.bsk_version(),
        "payloads": [payload],
        "c_interface": False,
    }))
    return manifest


def test_discover_provider(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Builds inspect the installed wheel without executing its package initializer."""
    monkeypatch.syspath_prepend(str(tmp_path))
    manifest = _provider(tmp_path, "sample_provider")
    info = bsk_sdk.message_package("sample_provider")
    assert info["root"] == (tmp_path / "sample_provider").as_posix()
    assert info["version"] == "1.0"
    assert info["payloads"] == ["FixtureMsgPayload"]

    data = json.loads(manifest.read_text())
    data["basilisk"] = "0.0.0"
    manifest.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="was built for Basilisk 0.0.0"):
        bsk_sdk.message_package("sample_provider")
    manifest.unlink()
    with pytest.raises(ValueError, match="does not export messages"):
        bsk_sdk.message_package("sample_provider")


def test_reject_mismatched_provider(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A manifest and distribution from different installations cannot be paired."""
    root = tmp_path / "installed"
    manifest = _provider(root, "sample_provider")
    monkeypatch.syspath_prepend(str(root))
    shadow = tmp_path / "shadow"
    shutil.copytree(root / "sample_provider", shadow / "sample_provider")
    monkeypatch.syspath_prepend(str(shadow))
    with pytest.raises(ValueError, match="shadows the message package"):
        bsk_sdk.message_package("sample_provider")

    stale = shadow / manifest.relative_to(root)
    data = json.loads(stale.read_text())
    data["version"] = "1.0b1"
    stale.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="exports test_sample_provider==1.0b1"):
        bsk_sdk.message_package("sample_provider")
