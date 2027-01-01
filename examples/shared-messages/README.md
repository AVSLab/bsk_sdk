# Share a Basilisk message across wheels

The [scenario](scenarioSharedMessages.py) connects two C++ modules with the
usual Basilisk subscription.

```python
from company_gnc import Guidance
from company_sensors import Sensor

sensor = Sensor()
guidance = Guidance()
guidance.sensorInMsg.subscribeTo(sensor.sensorOutMsg)
```

Three independent projects supply these modules and their shared type.

| Project | Responsibility |
| --- | --- |
| [common-messages](common-messages/CMakeLists.txt) | Export `CompanySensorMsgPayload.h` and generate the message bindings once. |
| [company-sensors](company-sensors/sensor/sensor.h) | Publish the range to a target moving away at 2 m/s. |
| [company-gnc](company-gnc/guidance/guidance.h) | Read each measurement and accumulate the range samples. |

Both modules include `common_messages/CompanySensorMsgPayload.h`. Each consumer
pins `common-messages` as a build and runtime dependency and calls
`bsk_import_messages(PACKAGES common_messages)` before generating its
compatibility guard. The guard loads the shared bindings before the native
module. Neither module needs the other module's source or wheel.

## Build and run

Start in `examples/shared-messages` with C and C++ compilers and an environment
containing the matching `bsk-sdk` and `bsk` versions pinned in
[pyproject.toml](common-messages/pyproject.toml). Build and install the message
wheel first. Using `--no-isolation` makes the locally installed SDK and message
wheel available to the builds. Start with an empty `dist` directory. The
install commands replace previous builds of the same version while keeping
your existing Basilisk installation.

```shell
python -m pip install build scikit-build-core "cmake>=3.26" ninja
python -m build --wheel --no-isolation -o dist common-messages
python -m pip install --no-index --find-links dist --force-reinstall --no-deps common-messages
python -m build --wheel --no-isolation -o dist company-sensors
python -m build --wheel --no-isolation -o dist company-gnc
python -m pip install --no-index --find-links dist --force-reinstall --no-deps company-sensors company-gnc
python scenarioSharedMessages.py
```

The recorder should report 3, 5 and 7 m at simulation times 0, 1 and 2 s.
Guidance should report a sum of 15 m. To use the wheels in a fresh environment
with the same Python, platform and Basilisk version, let pip resolve
`common-messages` automatically from `dist`.

```shell
python -m pip install --no-index --find-links dist company-sensors company-gnc
python scenarioSharedMessages.py
```
