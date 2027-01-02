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

"""Check native module IDs across installed wheels in fresh interpreters."""

from importlib.util import find_spec
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("first", ["core", "extensions"])
def test_native_module_ids(first: str, tmp_path: Path) -> None:
    """Core models, native extensions and recorders use one ID sequence at construction."""
    for package in ("company_gnc", "company_sensors", "custom_atm"):
        if find_spec(package) is None:
            pytest.skip("Install the atmosphere and shared-message example wheels first")

    check = """
import sys

sys.modules["bsk_sdk"] = None
if sys.argv[1] == "core":
    from Basilisk.architecture import cSysModel
    first = cSysModel.SysModel()
    from company_gnc import Guidance
    from company_sensors import Sensor
else:
    from company_sensors import Sensor
    first = Sensor()
    from company_gnc import Guidance
    from Basilisk.architecture import cSysModel

from Basilisk.architecture import moduleIdGenerator
from custom_atm import customExponentialAtmosphere, rustAtmosphere

# No simulation or task registration. Allow gaps for native child models.
generator = moduleIdGenerator.ModuleIdGenerator.GetInstance()
before = generator.checkoutModuleID()
sensor = Sensor()
models = [
    sensor,
    cSysModel.SysModel(),
    customExponentialAtmosphere.CustomExponentialAtmosphere(),
    Guidance(),
    sensor.sensorOutMsg.recorder(),
    rustAtmosphere.rustAtmosphere(),
    cSysModel.SysModel(),
    Sensor(),
]
after = generator.checkoutModuleID()
ids = [first.moduleID, before, *(model.moduleID for model in models), after]
assert ids[0] > 0 and all(a < b for a, b in zip(ids, ids[1:])), ids
"""
    subprocess.run([sys.executable, "-c", check, first], cwd=tmp_path, check=True)


@pytest.mark.parametrize("fault", ["missing", "wrong_type", "wrong_name"])
def test_incompatible_capsule_stops_import(fault: str, tmp_path: Path) -> None:
    """A message provider must reject a missing or incompatible allocator."""
    if find_spec("common_messages") is None:
        pytest.skip("Install the shared-message example wheels first")

    check = """
import datetime
import sys
import pytest
from Basilisk.architecture import moduleIdGenerator

if sys.argv[1] == "missing":
    del moduleIdGenerator._C_API_v1
elif sys.argv[1] == "wrong_type":
    moduleIdGenerator._C_API_v1 = object()
else:
    moduleIdGenerator._C_API_v1 = datetime.datetime_CAPI
with pytest.raises(ImportError, match="module ID capsule"):
    import common_messages
"""
    subprocess.run([sys.executable, "-c", check, fault], cwd=tmp_path, check=True)


def test_early_and_concurrent_construction(tmp_path: Path) -> None:
    """Exercise static and SWIG initialization, then construct models without the GIL."""
    import bsk_sdk

    # Replacing the target options must leave the SDK's mandatory binding intact.
    project = """
cmake_minimum_required(VERSION 3.26)
project(native_ids LANGUAGES C CXX)
find_package(bsk-sdk CONFIG REQUIRED)
foreach(name IN ITEMS static_model init_model native_only)
  if(name STREQUAL "native_only")
    list(APPEND CMAKE_SWIG_FLAGS -noproxy)
  endif()
  set_property(SOURCE "${name}.i" PROPERTY SWIG_FLAGS "-DTEST_IDS")
  bsk_add_swig_module(TARGET ${name}
    INTERFACE "${CMAKE_CURRENT_SOURCE_DIR}/${name}.i"
    OUTPUT_DIR "${CMAKE_BINARY_DIR}/python")
  set_property(TARGET ${name} PROPERTY SWIG_COMPILE_OPTIONS -threads)
endforeach()
"""
    (tmp_path / "CMakeLists.txt").write_text(project, encoding="utf-8")
    interface = """
#ifndef TEST_IDS
#error Lost user SWIG_FLAGS
#endif
%include "stdint.i"
%{
#include "architecture/_GeneralModuleFiles/sys_model.h"
#include <vector>
static std::vector<int64_t> ids;
%}
%inline %{
void construct(int count) {
    ids.resize(count);
    for (auto& id : ids) {
        id = SysModel().moduleID;
    }
}
int64_t recorded(int i) { return ids.at(i); }
%}
"""
    static_model = """
%{
static SysModel model;
%}
%inline %{
int64_t earlyID() { return model.moduleID; }
%}
"""
    init_model = """
%{
static int64_t initialID;
%}
%init %{
    initialID = SysModel().moduleID;
%}
%inline %{
int64_t earlyID() { return initialID; }
%}
"""
    modules = {"static_model": static_model, "init_model": init_model, "native_only": static_model}
    for name, body in modules.items():
        (tmp_path / f"{name}.i").write_text(
            f"%module {name}\n{interface}{body}", encoding="utf-8"
        )
    build = tmp_path / "build"
    subprocess.run(
        [
            "cmake", "-S", str(tmp_path), "-B", str(build),
            f"-DPython3_EXECUTABLE={sys.executable}",
            f"-Dbsk-sdk_DIR={bsk_sdk.cmake_config_dir()}",
            "-DCMAKE_BUILD_TYPE=Release",
        ],
        check=True,
    )
    subprocess.run(["cmake", "--build", str(build), "--config", "Release"], check=True)

    # Import each native module in a fresh process, before its Python proxy loads core.
    direct = """
import importlib
import sys
from importlib.machinery import ExtensionFileLoader

assert "Basilisk.architecture._moduleIdGenerator" not in sys.modules
native = importlib.import_module(sys.argv[1])
assert isinstance(native.__loader__, ExtensionFileLoader)
assert native is sys.modules[sys.argv[1]]
early = native.earlyID()
from Basilisk.architecture import moduleIdGenerator

generator = moduleIdGenerator.ModuleIdGenerator.GetInstance()
before = generator.checkoutModuleID()
native.construct(1)
after = generator.checkoutModuleID()
assert 0 < early < before < native.recorded(0) < after
assert importlib.reload(native) is native
assert native.earlyID() == early
assert isinstance(native.__loader__, ExtensionFileLoader)
assert native.__file__ == native.__spec__.origin
assert not hasattr(native, "__path__")
if len(sys.argv) > 2:
    proxy = importlib.import_module(sys.argv[2])
    assert getattr(proxy, sys.argv[1]) is native
    assert proxy.earlyID() == early
"""
    for name in modules:
        args = [name] if name == "native_only" else ["_" + name, name]
        subprocess.run([sys.executable, "-c", direct, *args], cwd=build / "python", check=True)

    # A crash during dlopen or an earlier %init must fail the test in isolation.
    invalid = """
import importlib
import sys
import pytest
from Basilisk.architecture import moduleIdGenerator

original = moduleIdGenerator._C_API_v1
moduleIdGenerator._C_API_v1 = object()
with pytest.raises(ImportError, match="module ID capsule"):
    importlib.import_module(sys.argv[1])
moduleIdGenerator._C_API_v1 = original
module = importlib.import_module(sys.argv[1])
assert 0 < module.earlyID() < moduleIdGenerator.ModuleIdGenerator.GetInstance().checkoutModuleID()
"""
    for name in modules:
        subprocess.run(
            [sys.executable, "-c", invalid, name], cwd=build / "python", check=True
        )

    valid = """
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import static_model
from Basilisk.architecture import cSysModel
between = cSysModel.SysModel()
import init_model

before = cSysModel.SysModel().moduleID
assert 0 < static_model.earlyID() < between.moduleID < init_model.earlyID() < before
count = 50000
start = Barrier(2)
modules = (static_model, init_model)

def construct(module):
    start.wait()
    module.construct(count)

with ThreadPoolExecutor(max_workers=2) as pool:
    list(pool.map(construct, modules))
after = cSysModel.SysModel().moduleID
ids = {module.recorded(i) for module in modules for i in range(count)}
assert len(ids) == 2 * count
assert before < min(ids) <= max(ids) < after
"""
    subprocess.run([sys.executable, "-c", valid], cwd=build / "python", check=True)


def test_gateway_reset_preserves_other_authors(tmp_path: Path) -> None:
    """A Vizard reset only clears a gateway sample written by that interface."""
    if find_spec("custom_atm") is None:
        pytest.skip("Install the atmosphere example wheel first")
    from Basilisk import hasBuildFeature

    if not hasBuildFeature("vizInterface"):
        pytest.skip("Requires a Basilisk wheel built with Vizard support")

    check = """
from Basilisk.architecture import messaging
from Basilisk.simulation import vizInterface
from custom_atm import customExponentialAtmosphere, rustAtmosphere

viz = vizInterface.VizInterface()
cpp = customExponentialAtmosphere.CustomExponentialAtmosphere()
rust = rustAtmosphere.rustAtmosphere()
gateway = messaging.VizUserInputMsg()
viz.userInputMsg = gateway
reader = gateway.addSubscriber()
sample = messaging.VizUserInputMsgPayload()
sample.frameNumber = 37
timestamp = 123  # [ns]

# Simulate each author writing into the same storage.
for author in (cpp, viz, rust):
    gateway.write(sample, time=timestamp, moduleID=author.moduleID)
    viz.Reset(0)  # [ns]
    if author is viz:
        assert not reader.isWritten()
        assert reader().frameNumber == 0
    else:
        assert reader.isWritten()
        assert reader.moduleID() == author.moduleID
        assert reader.timeWritten() == timestamp
        assert reader().frameNumber == sample.frameNumber
"""
    subprocess.run([sys.executable, "-c", check], cwd=tmp_path, check=True)
