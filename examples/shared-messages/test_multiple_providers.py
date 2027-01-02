# ISC License
#
# Copyright (c) 2027, Autonomous Vehicle Systems Lab, University of Colorado at Boulder
#
# Permission to use, copy, modify, and/or distribute this software for any
# purpose with or without fee is hereby granted, provided that the above
# copyright notice and this permission notice appear in all copies.
#
# THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
# WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
# MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
# ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
# WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
# ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
# OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.

"""Build native consumers against installed message providers."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from importlib.util import find_spec
from pathlib import Path
from zipfile import ZipFile

import pytest


def _variant(
    root: Path, example: str, changes: dict[str, str], *files: str
) -> Path:
    """Reuse the example project metadata and only the required sources."""
    source = Path(__file__).resolve().parent / example
    project = root / example

    def adapt(text: str) -> str:
        for old, new in changes.items():
            text = text.replace(old, new)
        return text

    for name in ("pyproject.toml", "LICENSE", "CMakeLists.txt", *files):
        target = project / adapt(name)
        target.parent.mkdir(parents=True, exist_ok=True)
        text = (source / name).read_text(encoding="utf-8")
        target.write_text(adapt(text), encoding="utf-8")
    return project


def _install(project: Path, target: Path) -> None:
    """Build against the installed SDK and unpack the resulting wheel."""
    subprocess.run(
        [sys.executable, "-m", "build", "--wheel", "--no-isolation", str(project)],
        cwd=project.parent,
        check=True,
    )
    (wheel,) = (project / "dist").glob("*.whl")
    with ZipFile(wheel) as archive:
        archive.extractall(target)


def test_incremental_consumer_build(tmp_path: Path) -> None:
    """Rebuild a nested consumer and check IDs captured during native construction."""
    if find_spec("common_messages") is None:
        pytest.skip("Install the shared-message example wheels first")
    import bsk_sdk

    project = _variant(
        tmp_path,
        "company-gnc",
        {"bsk_import_messages(PACKAGES common_messages)": "add_subdirectory(guidance)"},
        "company_gnc/__init__.py",
        "guidance/guidance.h",
        "guidance/guidance.i",
    )
    (project / "guidance/CMakeLists.txt").write_text(
        "bsk_import_messages(PACKAGES common_messages)\n", encoding="utf-8"
    )
    build = tmp_path / "build"
    output = tmp_path / "output"
    subprocess.run(
        [
            "cmake", "-S", str(project), "-B", str(build),
            f"-DPython3_EXECUTABLE={sys.executable}",
            f"-Dbsk-sdk_DIR={bsk_sdk.cmake_config_dir()}",
            f"-DSKBUILD_PLATLIB_DIR={output.as_posix()}",
            "-DCMAKE_BUILD_TYPE=Release",
        ],
        check=True,
    )
    command = ["cmake", "--build", str(build), "--config", "Release"]
    subprocess.run(command, check=True)
    shutil.copy(project / "company_gnc/__init__.py", output / "company_gnc")
    wrapper = output / "company_gnc/guidance.py"
    assert "constructorID" not in wrapper.read_text(encoding="utf-8")

    # Some versions of Make compare timestamps at whole-second resolution.
    if int(wrapper.stat().st_mtime) == int(time.time()):
        time.sleep(1)  # [s]
    header = project / "guidance/guidance.h"
    # A Python-side reassignment would miss both of these IDs.
    fields = """private:
    SysModel child;
public:
    const int64_t constructorID = this->moduleID;
    const int64_t childID = this->child.moduleID;
"""
    header.write_text(
        header.read_text(encoding="utf-8").replace("public:", fields),
        encoding="utf-8",
    )
    subprocess.run(command, check=True)
    check = """
from Basilisk.architecture import cSysModel
from company_gnc import Guidance

before = cSysModel.SysModel()
model = Guidance()
after = cSysModel.SysModel()
assert model.constructorID == model.moduleID
assert before.moduleID < model.moduleID < model.childID < after.moduleID
"""
    subprocess.run(
        [sys.executable, "-c", check],
        cwd=output,
        check=True,
    )


# Read through both native functors and exercise the imported C interface.
_GUIDANCE = """
#include "architecture/messaging/messaging.h"
#include "common_messages/CompanySensorMsgPayload.h"
#include "cMsgCInterface/CompanyCalibrationMsg_C.h"

struct Guidance {
    ReadFunctor<CompanySensorMsgPayload> sensorInMsg;
    ReadFunctor<CompanyCalibrationMsgPayload> calibrationInMsg;

    double correctedRange() {
        CompanyCalibrationMsg_C bias{};
        CompanyCalibrationMsg_C_init(&bias);
        auto payload = calibrationInMsg();
        CompanyCalibrationMsg_C_write(&payload, &bias, 0, 0);  // [ns]
        return sensorInMsg().range - CompanyCalibrationMsg_C_read(&bias).range;
    }
};
"""


_CHECK = """
import sys
from importlib import import_module

for name in sys.argv[1:]:
    import_module(name)
from dual_gnc import Guidance
assert "common_messages.messaging" in sys.modules
assert "calibration_messages.messaging" in sys.modules

from common_messages import messaging as sensor
from calibration_messages import messaging as calibration
from company_sensors import Sensor

model = Guidance()
source = Sensor()
source.UpdateState(0)  # [ns]
offset = calibration.CompanyCalibrationMsgPayload()
offset.range = 1.0  # [m]
bias = calibration.CompanyCalibrationMsg().write(offset)
model.sensorInMsg.subscribeTo(source.sensorOutMsg)
model.calibrationInMsg.subscribeTo(bias)
assert type(model.sensorInMsg()) is sensor.CompanySensorMsgPayload
assert type(model.calibrationInMsg()) is calibration.CompanyCalibrationMsgPayload
assert model.correctedRange() == 2.0  # [m]
"""


def test_multiple_message_providers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Both providers retain their own proxies regardless of import order."""
    if find_spec("company_sensors") is None or find_spec("common_messages") is None:
        pytest.skip("Install the shared-message example wheels first")

    installed = tmp_path / "installed"
    monkeypatch.setenv("PYTHONPATH", str(installed), prepend=os.pathsep)
    provider = _variant(
        tmp_path,
        "common-messages",
        {
            "common_messages": "calibration_messages",
            "common-messages": "calibration-messages",
            "CompanySensor": "CompanyCalibration",
        },
        "common_messages/__init__.py",
        "messages/CompanySensorMsgPayload.h",
    )
    _install(provider, installed)
    # A generated C header with an absolute source path must fail this build.
    provider.rename(tmp_path / "moved-provider")

    consumer = _variant(
        tmp_path,
        "company-gnc",
        {
            "company_gnc": "dual_gnc",
            "company-gnc": "dual-gnc",
            '"common-messages==0.1.0"': (
                '"common-messages==0.1.0", "calibration-messages==0.1.0"'
            ),
            "bsk_import_messages(": (
                "bsk_import_messages(PACKAGES common_messages calibration_messages)\n"
                "bsk_import_messages("
            ),
        },
        "company_gnc/__init__.py",
        "guidance/guidance.i",
    )
    (consumer / "guidance/guidance.h").write_text(_GUIDANCE, encoding="utf-8")
    _install(consumer, installed)

    # Automatic registration and each preloaded order need fresh interpreters.
    providers = ["common_messages", "calibration_messages"]
    for imports in ([], providers, providers[::-1]):
        subprocess.run(
            [sys.executable, "-c", _CHECK, *imports], cwd=tmp_path, check=True
        )
