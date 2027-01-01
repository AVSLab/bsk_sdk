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
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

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


def _configure(tmp_path: Path, root: Path, commands: str) -> subprocess.CompletedProcess:
    """Exercise the public installed helpers with an isolated set of providers."""
    child = tmp_path / "child"
    child.mkdir()
    (child / "CMakeLists.txt").write_text("bsk_import_messages(PACKAGES alpha)\n")
    (tmp_path / "CMakeLists.txt").write_text(
        "cmake_minimum_required(VERSION 3.26)\n"
        "project(import_test NONE)\n"
        "find_package(bsk-sdk CONFIG REQUIRED)\n"
        f"{commands}\n"
    )
    return subprocess.run(
        [
            "cmake", "-S", str(tmp_path), "-B", str(tmp_path / "build"),
            f"-Dbsk-sdk_DIR={bsk_sdk.cmake_config_dir()}",
            f"-DPython3_EXECUTABLE={sys.executable}",
        ],
        env={**os.environ, "PYTHONPATH": os.pathsep.join([str(root), *sys.path])},
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize(
    "commands,diagnostic",
    [
        ("bsk_import_messages(PACKAGES alpha beta)", "Duplicate Basilisk payload"),
        ("bsk_import_messages(PACKAGES core_copy)", "built-in Basilisk payload"),
        ("bsk_import_messages(PACKAGES absent_provider)", "Cannot import Basilisk messages"),
        (
            'bsk_add_extension_compatibility_guard(EXTENSION_NAME app '
            'OUTPUT_DIR "${CMAKE_CURRENT_BINARY_DIR}/app")\n'
            'bsk_import_messages(PACKAGES alpha)',
            "Call bsk_import_messages before bsk_add_extension_compatibility_guard",
        ),
        (
            'bsk_add_extension_compatibility_guard(EXTENSION_NAME app '
            'OUTPUT_DIR "${CMAKE_CURRENT_BINARY_DIR}/app")\n'
            'add_subdirectory(child)',
            "Call bsk_import_messages before bsk_add_extension_compatibility_guard",
        ),
    ],
)
def test_reject_invalid_imports(tmp_path: Path, commands: str, diagnostic: str) -> None:
    """Configuration must report collisions and missing or late imports."""
    root = tmp_path / "installed wheels"
    _provider(root, "alpha")
    _provider(root, "beta")
    _provider(root, "core_copy", "SCStatesMsgPayload")
    result = _configure(tmp_path, root, commands)
    assert result.returncode != 0
    assert diagnostic in " ".join(result.stderr.split()), result.stderr


def test_nested_message_dependencies(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A parent guard checks all providers before the first native import."""
    root = tmp_path / "installed wheels"
    _provider(root, "alpha")
    manifest = _provider(root, "beta", "SecondMsgPayload")
    result = _configure(tmp_path, root, """
        add_subdirectory(child)
        function(add_more_messages)
          bsk_import_messages(PACKAGES alpha beta)
        endfunction()
        add_more_messages()
        bsk_add_extension_compatibility_guard(
          EXTENSION_NAME app OUTPUT_DIR "${CMAKE_CURRENT_BINARY_DIR}/app")
    """)
    assert result.returncode == 0, result.stderr
    guard = tmp_path / "build" / "app" / "_bsk_compatibility.py"
    namespace = {}
    exec(compile(guard.read_text(), str(guard), "exec"), namespace)
    monkeypatch.syspath_prepend(str(root))
    abi = namespace["EXPECTED_EXTENSION_ABI"]
    monkeypatch.setitem(sys.modules, "Basilisk", SimpleNamespace(
        __version__=bsk_sdk.bsk_version(),
        getBuildInfo=lambda: {"artifact": {"extensionAbiVersion": abi}},
    ))
    imports = []
    namespace["import_module"] = imports.append
    check = namespace["check_basilisk_compatibility"]
    check()
    assert imports == ["alpha.messaging", "beta.messaging"]
    imports.clear()

    # Keep alpha valid throughout. A failure in beta must preempt both imports.
    metadata = root / "test_beta-1.0.dist-info" / "METADATA"
    original = metadata.read_text()
    metadata.write_text(original.replace("1.0", "1.1"))
    with pytest.raises(ImportError, match="test_beta==1.0"):
        check()
    metadata.parent.rename(root / "missing")
    with pytest.raises(ImportError, match="requires test_beta==1.0"):
        check()
    (root / "missing").rename(metadata.parent)
    metadata.write_text(original)

    original = manifest.read_text()
    for field, value in (("version", "1.0b1"), ("payloads", ["WrongMsgPayload"])):
        manifest.write_text(json.dumps({**json.loads(original), field: value}))
        with pytest.raises(ImportError, match="does not match"):
            check()
    manifest.unlink()
    with pytest.raises(ImportError, match="Cannot read the message manifest"):
        check()
    manifest.write_text(original)

    shadow = tmp_path / "shadow"
    shutil.copytree(root / "beta", shadow / "beta")
    monkeypatch.syspath_prepend(str(shadow))
    with pytest.raises(ImportError, match="missing or shadowed"):
        check()
    assert not imports
