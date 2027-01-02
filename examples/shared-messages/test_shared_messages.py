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

"""Exercise the installed sensor and guidance wheels in fresh interpreters."""

from importlib.util import find_spec
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("first", ["company_sensors", "company_gnc"])
def test_shared_messages(first: str, tmp_path: Path) -> None:
    """The ordinary subscription, recorder and payload types work in either order."""
    if find_spec("company_gnc") is None or find_spec("company_sensors") is None:
        pytest.skip("Install the shared-message example wheels first")

    check = """
import sys
from importlib import import_module

# An installed extension has no runtime dependency on the SDK.
sys.modules["bsk_sdk"] = None
import_module(sys.argv[1])
assert "common_messages.messaging" in sys.modules
sys.path.insert(0, sys.argv[2])
from scenarioSharedMessages import run
from company_gnc import Guidance
from company_sensors import Sensor
from common_messages import messaging
from Basilisk.architecture import messaging as bsk_messaging

result = run()
assert result["ranges"] == [3.0, 5.0, 7.0]  # [m]
assert result["times"] == [0, 1_000_000_000, 2_000_000_000]  # [ns]
assert result["rangeSum"] == 15.0  # [m]

sensor = Sensor()
guidance = Guidance()
guidance.sensorInMsg.subscribeTo(sensor.sensorOutMsg)
sensor.UpdateState(0)  # [ns]
assert guidance.sensorInMsg.isSubscribedTo(sensor.sensorOutMsg)
assert guidance.sensorInMsg.moduleID() == sensor.moduleID != guidance.moduleID
assert type(sensor.sensorOutMsg) is messaging.CompanySensorMsg
assert type(guidance.sensorInMsg) is messaging.CompanySensorMsgReader
assert type(sensor.sensorOutMsg.read()) is messaging.CompanySensorMsgPayload
assert type(guidance.sensorInMsg()) is bsk_messaging.CompanySensorMsgPayload
assert messaging.CompanySensorMsgPayload is bsk_messaging.CompanySensorMsgPayload
"""
    subprocess.run(
        [sys.executable, "-c", check, first, str(Path(__file__).resolve().parent)],
        cwd=tmp_path,
        check=True,
    )


def test_failed_import_preserves_registered_types(tmp_path: Path) -> None:
    """A conflicting wheel must fail before SWIG replaces working proxies."""
    if find_spec("company_gnc") is None or find_spec("company_sensors") is None:
        pytest.skip("Install the shared-message example wheels first")

    check = """
import importlib
import shutil
import sys
from pathlib import Path

from company_gnc import Guidance
from company_sensors import Sensor
from common_messages import messaging

importlib.reload(messaging)
shutil.copytree(Path(messaging.__file__).parent.parent, "duplicate")
try:
    import duplicate
except ImportError as error:
    assert "already exposes a different payload class" in str(error)
else:
    raise AssertionError("duplicate bindings loaded")
assert "duplicate.messaging.CompanySensorMsgPayload" not in sys.modules

sensor = Sensor()
guidance = Guidance()
assert type(sensor.sensorOutMsg) is messaging.CompanySensorMsg
assert type(guidance.sensorInMsg) is messaging.CompanySensorMsgReader
guidance.sensorInMsg.subscribeTo(sensor.sensorOutMsg)
sensor.UpdateState(0)  # [ns]
assert type(guidance.sensorInMsg()) is messaging.CompanySensorMsgPayload
"""
    subprocess.run([sys.executable, "-c", check], cwd=tmp_path, check=True)


def test_concurrent_payload_imports(tmp_path: Path) -> None:
    """Reserve names until an import succeeds or fails, then allow a retry."""
    provider = find_spec("common_messages")
    if provider is None:
        pytest.skip("Install the shared-message example wheels first")

    # Pause a competing package after its preflight and before loading native
    # code. A failed import must release the reservation for the real wheel.
    competing = tmp_path / "competing"
    competing.mkdir()
    initializer = Path(provider.origin).parent / "messaging" / "__init__.py"
    (competing / "__init__.py").write_bytes(initializer.read_bytes())
    (competing / "CompanySensorMsgPayload.py").write_text(
        "from __main__ import started, resume\n"
        "started.set()\n"
        "assert resume.wait(15)\n"
        "raise ImportError('simulated binding failure')\n",
        encoding="utf-8",
    )
    check = """
from concurrent.futures import ThreadPoolExecutor
from importlib import import_module
from threading import Event
import sys

import pytest
from Basilisk.architecture import messaging as bsk_messaging

started, resume = Event(), Event()
with ThreadPoolExecutor(max_workers=1) as pool:
    first = pool.submit(import_module, "competing")
    try:
        assert started.wait(15)
        with pytest.raises(ImportError, match="already importing payload"):
            import_module("common_messages")
        assert "common_messages.messaging.CompanySensorMsgPayload" not in sys.modules
    finally:
        resume.set()
    with pytest.raises(ImportError, match="simulated binding failure"):
        first.result()

from common_messages import messaging
assert messaging.CompanySensorMsgPayload is bsk_messaging.CompanySensorMsgPayload
"""
    subprocess.run([sys.executable, "-c", check], cwd=tmp_path, check=True, timeout=60)
