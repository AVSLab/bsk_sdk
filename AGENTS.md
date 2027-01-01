# AGENTS.md

Guidance for coding agents working in this repository. This file applies to the
entire `bsk-sdk` repo.

## Repository Purpose

`bsk-sdk` is a Python wheel that lets external projects build
Basilisk-compatible SWIG extensions without vendoring the full Basilisk source
tree. The public contract is the installed wheel layout plus the CMake helpers
that downstream extension authors call:

- Python package: `src/bsk_sdk`
- CMake package: `cmake/bsk-sdkConfig.cmake.in`
- Extension helpers in `cmake/bsk_add_swig_module.cmake`,
  `cmake/bsk_add_python_module.cmake` and `cmake/bsk_add_rust_module.cmake`
- Message generation and imports in `cmake/bsk_generate_messages.cmake` and
  `cmake/bsk_message_packages.cmake`
- Runtime guard in `cmake/bsk_extension_compatibility.cmake` and its Python template
- Standalone example in `examples/custom-atm-extension`
- Provider and consumer wheels in `examples/shared-messages`
- Basilisk source input: `external/basilisk` submodule
- Sync tooling: `tools/sync_all.py` and sibling `tools/sync_*.py` scripts

Keep shared messages opt-in. Existing standalone projects should be able to
update their version pins and rebuild without adopting a message provider.

## Worktree And Branch Discipline

- Start by checking `git status --short --branch` and noting whether
  `external/basilisk` is modified. Do not reset, checkout, or otherwise clean
  user/submodule changes unless explicitly asked.
- Use the user's prepared branch when available. For a new branch in this
  workspace, prefer `codex/<short-topic>` unless the user specifies a name.
- Do not work directly on `master` or `develop` for feature/fix changes unless
  the user explicitly asks.
- Stage only intended paths. Check `git diff --cached --check` and review
  `git diff --cached --submodule=log` before committing. Leave unrelated
  changes, including a different local Basilisk checkout, unstaged.

## Commits And Pull Requests

- Start **every commit subject** with `[#XXXX]`, a space and a short imperative
  summary. Replace `XXXX` with the BSK-SDK issue number, or the BSK-SDK PR
  number if there is no issue. Use `[#0000]` only when neither exists.
  A valid subject is `[#36] Import shared messages from multiple wheels`.
- Keep commits focused and independently buildable. Before pushing, verify
  every subject with `git log --reverse --format="%h %s" origin/develop..HEAD`.
  Substitute the actual base branch when targeting another branch.
- If the user requests a rewrite of published commits, verify the remote tip
  first and use `--force-with-lease` with that expected tip.
- Target `develop` for feature PRs unless directed otherwise. Link the SDK
  issue in the PR body with `Closes #36` when the PR resolves it or `Refs #36`
  for related work, substituting the actual number. Keep PRs in draft until
  the relevant checks have run or skipped checks are documented.
- In the PR description, identify the affected SDK components, the Basilisk
  version and source revision tested, and any submodule change. List local
  verification commands and skipped checks. Distinguish required updates to
  version pins, build scripts or native wheels from optional features.

## Generated And Vendored Boundaries

The SDK vendors a curated subset of Basilisk, but the generated/synced artifact
directories are ignored by git and should normally be recreated locally:

- `src/bsk_sdk/include/Basilisk/`
- `src/bsk_sdk/include/cMsgCInterface/`
- `src/bsk_sdk/include_compat/`
- `src/bsk_sdk/arch_min/`
- `src/bsk_sdk/arch_utilities/`
- `src/bsk_sdk/runtime_min/`
- `src/bsk_sdk/swig/`
- `src/bsk_sdk/rust/`
- `src/bsk_sdk/message_templates/`
- `tools/msgAutoSource/`

Run the sync scripts before the first build and whenever the selected
Basilisk source changes. Do not edit the generated copies by hand.
With `BSK_BASILISK_ROOT` unset, use the default command for a clean,
recorded submodule checkout.

```bash
python tools/sync_all.py
```

The default command initializes `external/basilisk` when needed and restores
the exact commit recorded by the SDK repository. An explicitly selected
checkout outside that submodule is never moved. A standalone Git clone placed
at `external/basilisk` by CI is also preserved.

For a separate local checkout, select it explicitly. This also preserves
any pre-existing difference in `external/basilisk`.

```bash
python tools/sync_all.py --basilisk-root ~/Repos/basilisk
```

For an intentional submodule update, set `BSK_COMMIT` to the exact target
commit ID and stage the new pointer before syncing.

```bash
git -C external/basilisk fetch origin
git -C external/basilisk checkout --detach "${BSK_COMMIT:?Set BSK_COMMIT first}"
git add external/basilisk
python tools/sync_all.py
```

Use `git -C <basilisk-checkout> rev-parse HEAD` to obtain the exact commit ID.
`HEAD` refers to the currently checked-out commit in the repository named by
`-C`; it does not include uncommitted edits. Use `--no-sync-submodules` only
when deliberately testing an unrecorded commit inside `external/basilisk`.

Check the tracked outputs of a sync before staging changes.

- The root `pyproject.toml` and `src/bsk_sdk/_bsk_version.txt` must match
  `docs/source/bskVersion.txt` in the selected Basilisk checkout.
- A normal sync also updates the Basilisk pins in the atmosphere example and
  all three shared-message projects. Review all four example `pyproject.toml`
  files on a version change. Keep the `common-messages` version
  independent of the Basilisk version.
- Use `--skip-example-updates` for SDK-only builds. This still stamps the two
  SDK version files. Automatic build-time sync uses this mode.
- Use `--refresh-example` for release preparation to regenerate the atmosphere
  `Cargo.lock` and `custom_atm/RUST-THIRD-PARTY.txt`. It requires Cargo and
  installs the pinned `cargo-about`. It cannot be combined with
  `--skip-example-updates`.

Leave ignored generated directories out of commits unless a maintainer
specifically requests a release artifact workflow that requires them.

`src/bsk_sdk/rust/support-manifest.txt` is generated by `sync_rust.py` and is
the authoritative list of Rust support files required by the build backend and
installed-wheel tests. Do not duplicate that file list in another checker.

`tools/sync_rust.py` also owns the Rust dependency source in the example
workspace. By default, it pins final and release-candidate versions to the
matching Basilisk Git tag and selects the exact local checkout with path
dependencies for development versions. Nightly CI passes
`--local-rust-dependencies` to use the selected checkout for every version.
Keep local checkout paths out of release commits. Do not hand-edit these
synchronized dependency entries.

## Build And Test Commands

Choose checks that cover the change. Run them from the SDK root in a clean
environment and report the commands, results and skips. Run the following
blocks in the same Bash session with error checking enabled (`set -e`).
Use a fresh output directory to avoid installing stale wheels.

### SDK wheel

Select the Basilisk source first, then sync as described above. For nightly
builds, verify the wheel's download origin and sync from the revision in
`Basilisk.getBuildInfo()["artifact"]["sourceRevision"]`. Different nightlies
can share a version string. Keep automatic sync disabled after this step.

```bash
CHECK_DIR="$(mktemp -d)"
python -m pip install build pytest "cmake>=3.26"
BSK_SDK_AUTO_SYNC=0 python -m build --wheel -o "$CHECK_DIR/sdk"
python -m pip install --force-reinstall "$CHECK_DIR"/sdk/bsk_sdk-*.whl
python -m pytest tests -v
```

For a quick packaging check, run `python -m pytest tests/test_smoke.py -v`.
For distribution changes, also build the sdist and verify that a wheel built
from it includes the required files. CMake may need network access for Eigen.

### Downstream extensions

Use the same Basilisk version and source as the SDK. Follow the
[CI setup](.github/actions/setup-bsk/action.yml) for the appropriate channel.

- Install final releases from PyPI and release candidates from TestPyPI.
  Pin `bsk[all]` to the exact version reported by `bsk_sdk.bsk_version()`.
- For alpha, beta and local work, use the matching local build or the
  verified nightly selected above.

For CMake, SWIG, messaging or compatibility changes, exercise both the
standalone atmosphere wheel and the shared-message wheels. The atmosphere
example requires Rust 1.89 or newer. The shared-message wheels work without
Rust. Install the provider before building its consumers.
Use `--no-isolation` to build against the
installed SDK and `--force-reinstall --no-deps` to replace same-version
examples while preserving the selected Basilisk installation.

```bash
python -m pip install scikit-build-core ninja numba
python -c "import Basilisk, bsk_sdk; assert Basilisk.__version__ == bsk_sdk.bsk_version()"
for project in custom-atm-extension shared-messages/common-messages \
               shared-messages/company-sensors shared-messages/company-gnc; do
  python -m build --wheel --no-isolation \
    -o "$CHECK_DIR/$project" "examples/$project"
  python -m pip install --force-reinstall --no-deps "$CHECK_DIR/$project"/*.whl
done
python -c "from custom_atm import customExponentialAtmosphere, numbaAtmosphere, rustAtmosphere"
python examples/shared-messages/scenarioSharedMessages.py
python -m pytest examples -v -rs
```

Run the import check and scenario before pytest. Missing wheels can silently
skip tests. The [shared scenario](examples/shared-messages/README.md) should
record 3, 5 and 7 m with a guidance sum of 15 m. For Rust changes follow the
[native test instructions](README.md#building-and-testing), including the
persistent build directory and platform-specific environment.
CI covers Linux, macOS and Windows on the minimum and maximum Python versions.

## Coding Conventions

- Keep new repository text and source edits ASCII unless the surrounding file
  already uses non-ASCII for a clear reason.
- Follow the existing ISC license header style for new source files and use
  the current year.
- Python code should use `pathlib`, typed signatures where practical, and
  `subprocess.run(..., check=True)` for required commands.
- CMake code must stay cross-platform. Quote paths, avoid Unix-only assumptions,
  handle multi-config generators, and prefer imported targets like
  `Python3::Module` and `Eigen3::Eigen`.
- Keep `pyproject.toml`, `CMakeLists.txt`, installed package paths, and smoke
  tests in sync. If a file must ship in the wheel or sdist, update the install
  rules and `tool.scikit-build.sdist.include`/`exclude` as needed.
- Avoid adding extension-author requirements that contradict the core promise:
  SDK sources, runtime-minimal sources, and built-in C message interface sources
  should be handled by `bsk_add_swig_module`, not manually wired by consumers.

## Lessons Learned For PR Review

When reviewing branches or PRs, look first for regressions in the installed
contract and the consumer build, not just whether the repository build passes.

- Version checks must compare Basilisk versions as strings. CMake
  `VERSION_EQUAL` can treat pre-release suffixes incorrectly; use `STREQUAL`
  when validating `bsk-sdk` versus installed `bsk`.
- SWIG runtime epochs matter. Keep the `swig==4.5.1` dependency, the
  pip-installed SWIG discovery, and the SWIG runtime mismatch diagnostics
  aligned with the Basilisk wheel.
- Do not globally guard all CMake dependency setup. `find_package(SWIG)`,
  `include(${SWIG_USE_FILE})`, and Python/Eigen target setup must run in the
  function scope that calls `swig_add_library`.
- Generated `.i` files for message bindings must exist at configure time so
  CMake's UseSWIG dependency scanning can see them. Preserve the configure-time
  bootstrap plus build-time `add_custom_command` pattern.
- Give each shared payload one owner. Generate its Python bindings once with
  `EXPORT_PACKAGE`. Keep private messages in a separate output directory.
- Pin provider wheels in both build and runtime dependencies. Call
  `bsk_import_messages` before generating the compatibility guard and adding
  modules that use those messages. Run the guard and load any private message
  bindings before importing native module wrappers.
- Preserve SWIG source properties and dependency tracking. Test a header
  edit in an existing build directory as well as a clean build.
- Windows and multi-config generators are easy to break. Check output
  directories, `.bat` wrapper behavior, path quoting, and cache variable usage.
- Reject every Basilisk/BSK-SDK version mismatch, including `alpha`, `beta`,
  and `rc` versions. Pre-release builds are more likely to contain incompatible
  native changes, so a warning is not sufficient protection. For local branch
  testing, synchronize BSK-SDK from the same Basilisk checkout used to build
  and install Basilisk rather than weakening the version guard.
- Adding or moving installed files requires three-way review: CMake install
  rules, Python path helper APIs, and `tests/test_smoke.py` assertions.

## Review Checklist

For every PR, answer these before approving:

- Does the wheel still expose the expected package root, include directories,
  CMake config files, SWIG directory, tools directory, and SDK source dirs?
- Do the commit subjects use the correct issue or PR number?
- If CMake helpers changed, do the standalone and shared examples build and run
  against the installed SDK?
- For shared messages, do subscriptions and recorders work in either import
  order? Can a consumer use multiple providers without their source trees?
- If sync tooling changed, does it stamp the SDK and example versions correctly
  and recreate all required build artifacts?
- If dependencies changed, are `pyproject.toml`, CI, example extension metadata,
  and CMake diagnostics consistent?
- If `external/basilisk` changed, is the submodule pointer intentional and is
  the corresponding version impact documented?
- Are skipped tests explained with the concrete blocker, such as missing BSK
  wheels, local platform limits, or network restrictions?
