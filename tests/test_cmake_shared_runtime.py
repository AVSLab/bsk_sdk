#
#  ISC License
#
#  Copyright (c) 2026, Autonomous Vehicle Systems Lab, University of Colorado at Boulder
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

"""CMake integration coverage for the shared vendored SDK runtime."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import bsk_sdk
import pytest


@pytest.mark.parametrize("c_standard", [99, 17])
def test_sdk_runtime_is_built_once_and_reused(tmp_path: Path, c_standard: int) -> None:
    cmake = shutil.which("cmake")
    assert cmake is not None, (
        "cmake must be available to test the installed CMake helper"
    )

    fixture_dir = Path(__file__).parent / "cmake" / "shared_runtime"
    build_dir = tmp_path / "build"
    subprocess.run(
        [
            cmake,
            "-S",
            str(fixture_dir),
            "-B",
            str(build_dir),
            f"-DBSK_SDK_CMAKE_DIR={bsk_sdk.cmake_config_dir()}",
            f"-DBSK_SDK_EIGEN_INCLUDE_DIR={Path(bsk_sdk.include_dir()) / 'eigen3'}",
            f"-DCMAKE_C_STANDARD={c_standard}",
            "-DCMAKE_C_STANDARD_REQUIRED=ON",
            "-DCMAKE_C_EXTENSIONS=OFF",
        ],
        check=True,
    )
    subprocess.run(
        [cmake, "--build", str(build_dir)],
        check=True,
    )


def test_private_messages_cannot_replace_exports(tmp_path: Path) -> None:
    """Reject aliased output directories before overwriting the public initializer."""
    result = subprocess.run(
        [
            "cmake", "-S", str(Path(__file__).parent / "cmake" / "shared_runtime"),
            "-B", str(tmp_path),
            f"-DBSK_SDK_CMAKE_DIR={bsk_sdk.cmake_config_dir()}",
            f"-DBSK_SDK_EIGEN_INCLUDE_DIR={Path(bsk_sdk.include_dir()) / 'eigen3'}",
            "-DTEST_DUPLICATE_OUTPUT=ON",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "Multiple bsk_generate_messages calls" in result.stderr, result.stderr
    bindings = tmp_path / "fixture" / "output" / "fixture_messages" / "messaging"
    manifest = json.loads((bindings / "bsk-messages.json").read_text())
    assert manifest["version"] == "1.0b1"
    assert manifest["payloads"] == ["FixtureMsgPayload"]
    initializer = (bindings / "__init__.py").read_text()
    assert "from .FixtureMsgPayload import" in initializer
    assert "PrivateMsgPayload" not in initializer
