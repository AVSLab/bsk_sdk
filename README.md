# Basilisk SDK (`bsk-sdk`)

A self-contained Python wheel that gives external projects everything they need
to build [Basilisk](https://github.com/AVSLab/basilisk) compatible SWIG extensions
without vendoring the full simulation codebase.

The SDK bundles Eigen 5.0.1 to match Basilisk's Eigen dependency. SDK builds
use a local Eigen installation only when its version is exactly 5.0.1;
otherwise, CMake downloads the pinned release. Rebuild extension wheels when
updating Eigen in Basilisk and the SDK. Extension compilation checks the selected
Eigen headers and rejects other versions, including those supplied by a parent
CMake project.

## Quick start

Install the SDK and Basilisk at the same version. Basilisk 2.13.0 supports
CPython 3.9 through 3.15.

```bash
python -m pip install "bsk-sdk==2.13.0" "bsk==2.13.0"
```

Configure the module in your extension's `CMakeLists.txt`. Rebuild native
extension wheels when you change Basilisk versions.

```cmake
find_package(bsk-sdk CONFIG REQUIRED)

bsk_add_swig_module(
  TARGET myExtension
  INTERFACE swig/myExtension.i
  SOURCES myExtension.cpp
)
```

`bsk_add_swig_module` automatically compiles the vendored Basilisk SDK sources
(arch_min, arch_utilities, runtime_min, and built-in C message interfaces)
directly into your extension, so no separate link targets are needed. Basilisk
utility headers are available at their standard paths, for example:

```cpp
#include "architecture/utilities/orbitalMotion.h"
```

Native models and message recorders receive a unique positive `moduleID` at
construction, including across threads and independently built wheels. The
SDK automatically binds to Basilisk's thread-safe allocator through a versioned
Python capsule at import. Model construction then runs entirely in native code.

Direct imports of native modules also load the allocator before C++ static
constructors and SWIG initialization run. The SDK generates a small Python
package beside each native binary for this purpose. If you package build
outputs manually, include the matching directory (for example,
`_myExtension/__init__.py` alongside `_myExtension.so` or `_myExtension.pyd`).
This also applies to SWIG `-noproxy` builds. If you load a binary directly
by file path, run `from Basilisk.architecture import moduleIdGenerator` first.

For extension ABI 4, upgrade Basilisk and rebuild each native extension and
message wheel with the matching SDK. An incompatible allocator raises
`ImportError` when the extension loads. Simulation scripts and extension
build files need no changes.

C modules can include built-in message C interfaces at the same paths used by
Basilisk modules:

```c
#include "cMsgCInterface/SpicePlanetStateMsg_C.h"
```

If a C or C++ extension built with `bsk_add_swig_module()` needs additional
link targets, pass them through its `LINK_LIBS` argument. They are appended
after the SDK's default libraries.

## Runtime compatibility guard

Extension wheels contain native code compiled for one exact Basilisk release.
Record that release in the wheel metadata and generate a package-level guard:

```toml
[build-system]
requires = ["bsk-sdk==2.13.0", "bsk==2.13.0"]

[project]
dependencies = ["bsk==2.13.0"]
```

```cmake
bsk_add_extension_compatibility_guard(
  EXTENSION_NAME "my_extension"
  OUTPUT_DIR "${SKBUILD_PLATLIB_DIR}/my_extension"
)
```

Import the generated guard before any compiled module in the package's
`__init__.py`:

```python
from ._bsk_compatibility import check_basilisk_compatibility as _check_basilisk

_check_basilisk()
del _check_basilisk
```

The dependency metadata helps pip preserve a compatible environment. The guard
also catches a later forced upgrade or other environment change before native
code is loaded, and reports how to install the expected BSK version.

## Sharing messages across extension wheels

Give each shared message one owner. In the
[three-wheel example](examples/shared-messages/README.md), `common_messages`
exports a range measurement. The sensor and guidance wheels both use it.
Installing the two module wheels pulls in the compatible message wheel through
their Python dependencies. Simulation scripts use the usual subscription.

```python
from company_sensors import Sensor
from company_gnc import Guidance

sensor = Sensor()
guidance = Guidance()
guidance.sensorInMsg.subscribeTo(sensor.sensorOutMsg)
```

### Publish the message once

Use the top-level Python package name for `EXPORT_PACKAGE`. With
scikit-build-core the SDK writes the bindings to `common_messages/messaging`
and installs the listed headers under `common_messages/include/common_messages`.
The provider should run its compatibility guard and import `.messaging` in
[its package initializer](examples/shared-messages/common-messages/common_messages/__init__.py).

```cmake
bsk_generate_messages(
  EXPORT_PACKAGE common_messages
  GENERATE_C_INTERFACE
  MSG_HEADERS "${CMAKE_CURRENT_SOURCE_DIR}/messages/CompanySensorMsgPayload.h"
)
```

Call `bsk_generate_messages` once per output directory. List all exported
payloads in the same call. If the wheel also defines private messages, give
them a separate `OUTPUT_DIR` such as
`"${SKBUILD_PLATLIB_DIR}/common_messages/private_messaging"` and omit
`EXPORT_PACKAGE` for that call. Import both packages before the module wrappers.

Use self-contained headers or install any supporting headers at the relative
paths they include. Enable `GENERATE_C_INTERFACE` for C or Rust consumers.
The SDK generates the C interface in each native build from the installed
payload so the original source tree is unnecessary. Only the provider builds
Python message bindings.

### Use one or more message wheels

Pin each message distribution in **both** `build-system.requires` and
`project.dependencies` in the [consumer's pyproject.toml](examples/shared-messages/company-gnc/pyproject.toml).
For example, include `"common-messages==0.1.0"` in both lists. Make these
wheels available to the build environment and use the same exact Basilisk
release throughout. When a payload changes, publish a new version and rebuild
the consumers that depend on it.

Call `bsk_import_messages(PACKAGES common_messages)` after `find_package`
and before the compatibility guard and any module helpers using those
messages. Imports apply to the whole CMake build, including subdirectories.
The simplest place to declare them is the top-level `CMakeLists.txt` before
`add_subdirectory`. For separate
sensor and navigation message wheels, list their Python package names together.

```cmake
find_package(bsk-sdk CONFIG REQUIRED)
bsk_import_messages(PACKAGES company_sensor_messages company_navigation_messages)
bsk_add_extension_compatibility_guard(
  EXTENSION_NAME company_gnc
  OUTPUT_DIR "${SKBUILD_PLATLIB_DIR}/company_gnc"
)
```

Repeated import calls add packages and ignore repeated names. Each provider
can have its own version. The generated guard checks all selected packages
against the installed wheel versions and exported manifests before loading
any shared bindings. A local source directory shadowing an installed provider
will fail this check. Invoke the guard in each consumer's `__init__.py` as
shown above.

For the single-provider example, include
`"common_messages/CompanySensorMsgPayload.h"` in C++ or
`"cMsgCInterface/CompanySensorMsg_C.h"` in C. The SDK supplies the SWIG
imports and Rust message directories. If a build-generated SWIG interface
declares a different module name from the target, set its `SWIG_MODULE_NAME`
source property so CMake knows the output filename at configure time.
When moving a local payload to a shared
wheel, remove its local `bsk_generate_messages` entry and SWIG `%include`.
Use `from common_messages import messaging` in Python or Numba code that
constructs the messages directly.

An extension can still generate its own private messages. Payload names
must be unique across Basilisk and all extensions in the process because SWIG
and Numba use the native names. If multiple wheels use the same message,
have them import its owner.

After a message has been written, the reader's `moduleID()` identifies its
last writer. Use a distinct `ModelTag` for each module to make logs easier to read.

## Rust modules

An extension can package native Rust Basilisk modules alongside its C, C++,
Numba, and Python modules. Rust is needed only when the extension calls the
Rust CMake helper; C/C++-only extension projects and users installing a
prebuilt extension wheel see no new tool requirement.

Put the extension's Rust packages in one Cargo workspace and mark each module
with `[package.metadata.basilisk] module = true`. After generating any custom
messages, add one call to the extension's `CMakeLists.txt`:

```cmake
bsk_add_rust_workspace(
  MANIFEST "${CMAKE_CURRENT_SOURCE_DIR}/Cargo.toml"
  OUTPUT_DIR "${EXTENSION_PKG_DIR}"
)
```

Rust modules can use the built-in C messages shipped by `bsk-sdk`. To use an
extension-owned payload, pass `GENERATE_C_INTERFACE` to
`bsk_generate_messages()` before calling `bsk_add_rust_workspace()`. Cargo and
the Rust compiler are discovered only when the workspace helper is invoked;
the SDK supplies the pinned Corrosion integration and message-generation
paths automatically.

The installed Basilisk wheel does not need in-tree Rust modules enabled. Query
the compatible compiler and support-crate versions directly from the SDK:

```bash
python -c "import bsk_sdk; print('Rust:', bsk_sdk.rust_minimum_version()); print('bsk-* crates:', bsk_sdk.rust_support_crate_version())"
```

Released extensions obtain the support crates from the matching Basilisk Git
tag. Cargo caches that checkout outside the extension source tree. During SDK
development, `tools/sync_all.py` instead writes local path dependencies that
use the exact Basilisk checkout selected with `--basilisk-root`. The default
`external/basilisk` checkout is recorded with portable relative paths.
Nightly CI passes `--local-rust-dependencies` to keep using that checkout even
when its version is RC or final. The same option is available for local testing.

The [`rustAtmosphere`](examples/custom-atm-extension/rustAtmosphere/) example
reads and writes both a built-in Basilisk message and an extension-owned
message. The [Basilisk Rust module guide](https://avslab.github.io/basilisk/Learn/makingModules/rustModules.html)
covers the module API, lifecycle, ports, configuration, and testing patterns.

See [`examples/custom-atm-extension/`](examples/custom-atm-extension/) for a
complete working example.

## Pure-Python and Numba modules

Basilisk 2.11 introduced `NumbaModel` for Python modules whose update method is
JIT-compiled and called directly by the C++ scheduler. Extension projects can
keep these modules in the same conventional source layout as compiled modules
and copy them into the wheel package with `bsk_add_python_module`:

```cmake
bsk_add_python_module(
  SOURCE "${CMAKE_CURRENT_SOURCE_DIR}/numbaAtmosphere/numbaAtmosphere.py"
  OUTPUT_DIR "${SKBUILD_PLATLIB_DIR}/my_extension"
)
```

The module subclasses `Basilisk.architecture.numbaModel.NumbaModel`; it does
not need a SWIG interface or native build target. Add both `bsk` and `numba` to
the extension's runtime dependencies rather than adding Numba to `bsk-sdk`,
since extensions that only build C or C++ modules do not need it.

When `bsk_generate_messages()` creates extension-owned message bindings, their
payload dtypes are registered for `NumbaModel` automatically. Import the
generated messaging package before the Numba module; a duplicate payload name
raises an import error instead of replacing an existing Basilisk dtype.

See the [Basilisk Numba module guide](https://avslab.github.io/basilisk/Learn/makingModules/numbaModules.html)
for the `UpdateStateImpl` naming rules and nopython-mode constraints. The
[`scenarioNumbaAtmosphereExtension.py`](examples/scenarioNumbaAtmosphereExtension.py)
is an executable example using the installed extension wheel.

### Message lifetime support

Starting with Basilisk 2.12, messages generated through
`bsk_generate_messages()` participate in Basilisk's source-retention behavior.
An object-based reader subscription or message recorder keeps its stand-alone
source alive until the subscription or recorder is released. This includes
extension-defined C++ readers, `Message.recorder()`, and direct
`Recorder(Message)` construction.

The SDK also synchronizes Basilisk's owner-aware C-message wrapper support, so
wrapped C modules retain the config or module object that owns an embedded
`Msg_C` source rather than a transient SWIG proxy. Raw-address subscriptions
remain caller-owned and do not create a keep-alive reference.

## Building and testing

In a fresh clone, generate the ignored SDK artifacts before disabling automatic
sync. Then build and install the SDK wheel and run every SDK test under `tests`:

```bash
python -m pip install build pytest
python3 tools/sync_all.py
BSK_SDK_AUTO_SYNC=0 python -m build --wheel -o dist
python -m pip install --force-reinstall dist/*.whl
python -m pytest tests -v
```

For a release build, install Basilisk from PyPI at the exact version reported
by the locally built SDK.

```bash
python -m pip install "bsk[all]==$(python -c 'import bsk_sdk; print(bsk_sdk.bsk_version())')"
```

For an alpha or beta build from the matching nightly source, use the nightly
index instead.

```bash
python -m pip install --pre --index-url https://avslab.github.io/basilisk/nightly/ --extra-index-url https://pypi.org/simple/ "bsk[all]"
```

After choosing one of these installs, [build and run the three shared-message
wheels](examples/shared-messages/README.md#build-and-run) in the same
environment. The shared-message tests skip when those wheels are missing.
Return to the repository root to build the atmosphere extension and test
both examples. The atmosphere module requires Rust 1.89 or newer, available
from [rustup](https://rustup.rs/).

```bash
python -m pip install build scikit-build-core pytest numba
python -c "import Basilisk, bsk_sdk; print('Basilisk:', Basilisk.__version__); print('SDK synced from:', bsk_sdk.bsk_version())"
python -m build --wheel --no-isolation -o extension-dist \
  -Cbuild-dir=extension-build examples/custom-atm-extension
python -m pip install --force-reinstall --no-deps extension-dist/*.whl
python -c "import Basilisk, numba, custom_atm; from custom_atm import numbaAtmosphere, rustAtmosphere"
python -m pytest examples -v
BSK_CMSG_DIRS="$(python -c 'import bsk_sdk; print(bsk_sdk.c_msg_interface_dir())'):$(pwd)/examples/custom-atm-extension/extension-build/autoSource/cMsgCInterface" \
BSK_SRC_ROOT="$(python -c 'import bsk_sdk; print(bsk_sdk.include_dir())')/Basilisk" \
  cargo test --manifest-path examples/custom-atm-extension/Cargo.toml --workspace --locked
```

The Python tests validate the installed wheels, cross-wheel subscriptions
and Basilisk scheduler integration. `cargo test` runs the module's Rust-native
tests. On Linux, set `LIBCLANG_PATH` before running Cargo.

```bash
export LIBCLANG_PATH="$(python -c 'import bsk_sdk; print(bsk_sdk.rust_libclang_dir())')"
```

On Windows, set all three environment variables in PowerShell and use `;`
rather than `:` between the two paths in `BSK_CMSG_DIRS`. On macOS, leave
`LIBCLANG_PATH` unset so the binding generator uses the libclang supplied with
Xcode and compatible with the active SDK headers.

Rust extension wheels statically incorporate Rust dependencies. Generate and
commit their license report with the pinned generator and `cargo-about` policy
reported by `bsk_sdk.rust_license_generator()` and
`bsk_sdk.rust_license_config()`. The custom-atmosphere example demonstrates the
command and packages the resulting report with its Python module. The report
defaults to an ISC project-license statement; pass `--project-license` when
your extension uses a different license. Because the installed SDK does not
own an extension workspace or output package, its generator requires explicit
`--manifest-path` and `--output` arguments.

The explicit `tests` and `examples` paths avoid collecting tests from the
`external/basilisk` submodule while automatically including new SDK and
example tests added under those directories.

## Syncing from Basilisk

The SDK vendors a curated subset of Basilisk headers and sources, including
the CMake files that define its Rust minimum version, support-crate version,
and pinned Corrosion revision. By default, these are synced from the
`external/basilisk` Git submodule. The normal sync command initializes that
submodule when necessary and checks out the exact Basilisk commit recorded by
the SDK repository:

```bash
python3 tools/sync_all.py
pip install -e .
```

The command reports the selected Basilisk directory and its full Git commit ID
before copying files. This makes the source used for a sync visible in build
logs. If an automation job places a standalone Git clone at
`external/basilisk`, synchronization preserves that clone's selected branch or
tag instead of treating it as the SDK submodule.

If you already have a local Basilisk checkout, point the sync script at it
directly instead of moving the submodule checkout:

```bash
git -C ~/Repos/basilisk fetch --tags
git -C ~/Repos/basilisk checkout <tag-or-branch>
python3 tools/sync_all.py --basilisk-root ~/Repos/basilisk
pip install -e .
```

Or opt into auto-sync during build:

```bash
BSK_SDK_AUTO_SYNC=1 pip install -e .
```

### Updating to a newer Basilisk version

The SDK records one exact Basilisk commit for `external/basilisk`. Updating
that record is a maintainer operation. First choose the desired commit in a
Basilisk checkout. A *commit ID* (also called a commit hash or SHA) is the
40-character identifier printed by this command:

```bash
BSK_ROOT=~/Repos/basilisk
git -C "$BSK_ROOT" rev-parse HEAD
```

Here, `HEAD` means "the latest committed state currently checked out in this
particular repository." It does not include uncommitted file edits. A commit
message is descriptive text and should not be used in place of the commit ID.

To make `external/basilisk` use that same commit, fetch the Basilisk remote,
then copy the printed commit ID into the checkout command:

```bash
git -C external/basilisk fetch origin
git -C external/basilisk checkout <desired-exact-commit>
git add external/basilisk
python3 tools/sync_all.py
```

The `git add` command records the new submodule pointer in the SDK's next
commit; it does not copy the Basilisk repository into the SDK.

`HEAD` can also be resolved automatically from the checkout named by
`BSK_ROOT`, avoiding manual copying:

```bash
git -C external/basilisk fetch origin
git -C external/basilisk checkout "$(git -C "$BSK_ROOT" rev-parse HEAD)"
git add external/basilisk
python3 tools/sync_all.py
```

Once the pointer is committed, other developers need only run
`python3 tools/sync_all.py`; they do not choose the commit again. To test a
temporary, unrecorded checkout under `external/basilisk`, pass
`--no-sync-submodules` so synchronization does not restore the recorded
commit.

Or sync from an existing Basilisk checkout without moving the submodule:

```bash
git -C ~/Repos/basilisk fetch --tags
git -C ~/Repos/basilisk checkout <tag-or-commit>
python3 tools/sync_all.py --basilisk-root ~/Repos/basilisk
```

### Example version pins

`tools/sync_all.py` reads the selected checkout's `docs/source/bskVersion.txt`
and pins the build-time `bsk-sdk` and `bsk` requirements and runtime `bsk`
requirement in all four example wheels. The `common-messages` version stays
independent. When updating the SDK version, review and stage the synchronized
example manifests with the other release files.

```bash
git add examples/custom-atm-extension/pyproject.toml \
  examples/shared-messages/*/pyproject.toml
```

### Rust dependency selection

The sync script also selects the Rust support source for the atmosphere wheel.

- Final and release-candidate versions use the matching immutable Basilisk
  Git tag, such as `v2.13.0`.
- Development versions use direct paths to the checkout passed through
  `--basilisk-root`.

To prepare the example for a new version, synchronize and refresh it in one
command. No manual version or dependency edits are required:

```bash
python3 tools/sync_all.py --basilisk-root <path-to-basilisk> --refresh-example
```

For beta, nightly, or feature-branch testing, use the selected checkout for all
Rust dependencies, even if its version is currently an RC or final version:

```bash
python3 tools/sync_all.py --basilisk-root <path-to-basilisk> \
  --local-rust-dependencies --refresh-example
```

`--refresh-example` regenerates `Cargo.lock`, fetches the locked dependencies,
installs the `cargo-about` version specified by the synced Basilisk support, and
regenerates `custom_atm/RUST-THIRD-PARTY.txt`. It requires a compatible Rust
toolchain on `PATH` and network access for uncached dependencies. Review and
commit the updated example files along with the SDK version changes.

The license tool is installed into `CARGO_INSTALL_ROOT` when set, otherwise
`CARGO_HOME` or `~/.cargo`. The command passes that location explicitly to Cargo
and adds its `bin` directory to the license generator's `PATH` for you.

Ordinary synchronization still works without Rust: omit `--refresh-example`
when only SDK artifacts and version metadata are needed. The refresh flag cannot
be combined with `--skip-example-updates`.

The release workflow rejects a stale manifest, lockfile, or license report,
then builds and tests the example extension against the tagged dependency
graph before publishing. Extension users pay this Git download only while
building their wheel; Cargo stores it in its global cache, and the installed
extension wheel does not require Rust or the Basilisk source.

## Versioning

The `bsk-sdk` package version tracks the Basilisk version it was synced from.
For example, `bsk-sdk==2.13.0` contains headers from Basilisk `v2.13.0`.

At CMake configure time, the SDK checks that the installed Basilisk version
matches and errors out on a mismatch. This prevents silent ABI
incompatibilities where extensions are compiled against headers from one Basilisk
version but linked against a different runtime. Extension wheels that use
`bsk_add_extension_compatibility_guard()` repeat the exact-version and extension
ABI check on every package import, before loading compiled modules.
