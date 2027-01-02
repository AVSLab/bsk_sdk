/*
 ISC License

 Copyright (c) 2027, Autonomous Vehicle Systems Lab, University of Colorado at Boulder

 Permission to use, copy, modify, and/or distribute this software for any
 purpose with or without fee is hereby granted, provided that the above
 copyright notice and this permission notice appear in all copies.

 THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
 WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
 MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
 ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
 WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
 ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
 OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.

 */

%pythonbegin %{
# Load core before the extension's C++ static constructors run.
from Basilisk.architecture import moduleIdGenerator as _bsk_module_ids
%}

%{
#include "architecture/utilities/moduleIdGenerator/moduleIdApi.h"
#include "architecture/utilities/moduleIdGenerator/moduleIdGenerator.h"
#ifdef _WIN32
#include <windows.h>
#endif

namespace {
const BskModuleIdApiV1* capsuleAllocator(PyObject* module)
{
    PyObject* api = module && PyModule_Check(module)
        ? PyDict_GetItemString(PyModule_GetDict(module), "_C_API_v1") : nullptr;
    constexpr auto name = BskModuleIdApiV1::capsuleName;
    if (!api || !PyCapsule_IsValid(api, name)) {
        return nullptr;
    }
    return static_cast<const BskModuleIdApiV1*>(PyCapsule_GetPointer(api, name));
}

const BskModuleIdApiV1* resolveAllocator()
{
    // Never import a module or acquire the GIL under the loader lock.
    if (Py_IsInitialized() && PyGILState_Check()) {
        // Static constructors must use the original native capsule. Validate
        // the Python proxy against it in %init, including on an import retry.
        return capsuleAllocator(PyDict_GetItemString(
            PyImport_GetModuleDict(), "Basilisk.architecture._moduleIdGenerator"));
    }
#ifdef _WIN32
    // CPython releases the GIL while loading a .pyd. Use the already loaded
    // core wrapper for static constructors, then verify its identity in %init.
    HMODULE core = GetModuleHandleW(L"_moduleIdGenerator.pyd");
    using GetApi = const BskModuleIdApiV1* (*)() noexcept;
    auto getApi = core ? reinterpret_cast<GetApi>(GetProcAddress(core, "BskGetModuleIdApiV1")) : nullptr;
    return getApi ? getApi() : nullptr;
#else
    return nullptr;
#endif
}

const BskModuleIdApiV1* coreAllocator()
{
    // Initialize once, during import at the latest. Worker threads only use
    // the native callback. A failed early lookup must also fail module init.
    static const auto* allocator = resolveAllocator();
    return allocator;
}
}

ModuleIdGenerator* ModuleIdGenerator::GetInstance() noexcept
{
    static ModuleIdGenerator instance;
    return &instance;
}

int64_t ModuleIdGenerator::checkoutModuleID() noexcept
{
    const auto* allocator = coreAllocator();
    // An invalid capsule can occur before SWIG can report the import error.
    // Do not throw through a static initializer or start a private sequence.
    return allocator && allocator->checkout ? allocator->checkout() : 0;
}
%}

%init %{
{
    // Check the allocator used during library loading against the Python API.
    // A late retry cannot repair IDs already captured by static constructors.
    PyObject* ids = PyImport_ImportModule("Basilisk.architecture.moduleIdGenerator");
    if (!ids) {
        return -1;
    }
    const auto* allocator = capsuleAllocator(ids);
    Py_DECREF(ids);
    if (!allocator || allocator != coreAllocator() || !allocator->checkout) {
        PyErr_SetString(PyExc_ImportError,
            "Missing or incompatible Basilisk module ID capsule (_C_API_v1). "
            "Install matching Basilisk and extension wheels.");
        return -1;
    }
}
%}
