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

include_guard(GLOBAL)
include(CMakeParseArguments)

# Shared helpers
# Collect the -I flags that every SWIG invocation needs.
function(_bsk_collect_swig_flags out_var)
  set(_flags
    "-I${BSK_SDK_SWIG_DIR}"
    "-I${BSK_SDK_SWIG_DIR}/architecture"
    "-I${BSK_SDK_SWIG_DIR}/architecture/_GeneralModuleFiles"

    "-I${BSK_SDK_INCLUDE_DIR}"
    "-I${BSK_SDK_INCLUDE_DIR}/Basilisk"
    "-I${BSK_SDK_INCLUDE_DIR}/Basilisk/architecture"
    "-I${BSK_SDK_INCLUDE_DIR}/Basilisk/architecture/_GeneralModuleFiles"

    "-I${Python3_INCLUDE_DIRS}"
  )

  if(DEFINED BSK_SDK_COMPAT_INCLUDE_DIR AND EXISTS "${BSK_SDK_COMPAT_INCLUDE_DIR}")
    list(APPEND _flags "-I${BSK_SDK_COMPAT_INCLUDE_DIR}")
  endif()

  if(Python3_NumPy_INCLUDE_DIRS)
    list(APPEND _flags "-I${Python3_NumPy_INCLUDE_DIRS}")
  endif()

  foreach(_dir IN LISTS BSK_SWIG_INCLUDE_DIRS)
    list(APPEND _flags "-I${_dir}")
  endforeach()

  get_property(_message_dirs GLOBAL PROPERTY BSK_SDK_MESSAGE_INCLUDE_DIRS)
  foreach(_dir IN LISTS BSK_INCLUDE_DIRS _message_dirs)
    list(APPEND _flags "-I${_dir}")
  endforeach()

  set(${out_var} "${_flags}" PARENT_SCOPE)
endfunction()

# Locate the installed Basilisk package and return its runtime libraries.
function(_bsk_resolve_basilisk_libs out_var)
  find_package(Python3 REQUIRED COMPONENTS Interpreter)

  execute_process(
    COMMAND "${Python3_EXECUTABLE}" -c
      "import Basilisk, pathlib; print(pathlib.Path(Basilisk.__file__).resolve().parent, end='')"
    OUTPUT_VARIABLE _bsk_root
    RESULT_VARIABLE _bsk_res
  )
  if(NOT _bsk_res EQUAL 0 OR NOT EXISTS "${_bsk_root}")
    message(FATAL_ERROR "Failed to locate installed Basilisk package (needed to link runtime libs).")
  endif()

  set(_lib_dir "${_bsk_root}")
  set(_names architectureLib ArchitectureUtilities cMsgCInterface)
  set(_libs "")
  foreach(_name IN LISTS _names)
    find_library(_lib NAMES ${_name} PATHS "${_lib_dir}" NO_DEFAULT_PATH)
    if(NOT _lib)
      message(FATAL_ERROR "Basilisk library '${_name}' not found under ${_lib_dir}")
    endif()
    list(APPEND _libs "${_lib}")
  endforeach()

  set(${out_var} "${_libs}" PARENT_SCOPE)
endfunction()

# Run find_package for Python, SWIG, and Eigen3.
macro(_bsk_find_build_deps)
  find_package(Python3 QUIET COMPONENTS Interpreter)

  # _bsk_setup_pip_swig() is the only expensive step here: it spawns several
  # Python subprocesses (including importing Basilisk) to locate the pip SWIG
  # and validate its runtime epoch. Everything it sets is global and persistent
  # (the SWIG_EXECUTABLE / SWIG_DIR cache entries and $ENV{SWIG_LIB}), so guard
  # it with a global property to run only once per configure regardless of how
  # many modules call this macro.
  get_property(_bsk_pip_swig_done GLOBAL PROPERTY _BSK_PIP_SWIG_DONE)
  if(NOT _bsk_pip_swig_done)
    _bsk_setup_pip_swig("${Python3_EXECUTABLE}")
    set_property(GLOBAL PROPERTY _BSK_PIP_SWIG_DONE TRUE)
  endif()

  # These calls are cheap on repeat (results are cached) but MUST run in every
  # calling scope: swig_add_library() and the SWIG/Eigen imported targets rely
  # on this setup being present in the function scope that invokes them. Guarding
  # them out caused bsk_generate_messages() to emit message modules whose SWIG
  # wrapper was generated but never compiled in, producing .so files missing
  # their PyInit_ entry point.
  find_package(SWIG REQUIRED COMPONENTS python)
  include(${SWIG_USE_FILE})
  find_package(Python3 REQUIRED COMPONENTS Interpreter Development.Module NumPy)

  if(NOT TARGET Eigen3::Eigen)
    find_package(Eigen3 5.0.1 EXACT CONFIG QUIET)
  endif()
  if(NOT TARGET Eigen3::Eigen)
    if(DEFINED BSK_SDK_INCLUDE_DIR
        AND EXISTS "${BSK_SDK_INCLUDE_DIR}/eigen3/Eigen/Core")
      add_library(Eigen3::Eigen IMPORTED INTERFACE GLOBAL)
      set_target_properties(Eigen3::Eigen PROPERTIES
        INTERFACE_INCLUDE_DIRECTORIES "${BSK_SDK_INCLUDE_DIR}/eigen3"
      )
    else()
      find_package(Eigen3 5.0.1 EXACT CONFIG REQUIRED)
    endif()
  endif()
endmacro()

# Resolve the shared SDK runtime target used by every extension and generated
# message module.
# Falls back to the installed Basilisk runtime libs when sources are absent.
function(_bsk_resolve_sdk_sources out_link_libs)
  if(DEFINED BSK_SDK_ARCH_MIN_DIR       AND EXISTS "${BSK_SDK_ARCH_MIN_DIR}"
     AND DEFINED BSK_SDK_ARCH_UTILITIES_DIR AND EXISTS "${BSK_SDK_ARCH_UTILITIES_DIR}"
     AND DEFINED BSK_SDK_RUNTIME_MIN_DIR    AND EXISTS "${BSK_SDK_RUNTIME_MIN_DIR}")

    if(NOT TARGET bsk_sdk_runtime_static)
      # An in-place SDK upgrade can leave old generator sources behind. Never
      # allow the static linker to select a private counter from the archive.
      file(GLOB _srcs
        "${BSK_SDK_ARCH_UTILITIES_DIR}/*.c"  "${BSK_SDK_ARCH_UTILITIES_DIR}/*.cpp"
        "${BSK_SDK_RUNTIME_MIN_DIR}/*.c"     "${BSK_SDK_RUNTIME_MIN_DIR}/*.cpp"
      )
      list(APPEND _srcs "${BSK_SDK_ARCH_MIN_DIR}/sys_model.cpp")

      if(DEFINED BSK_SDK_C_MSG_INTERFACE_DIR AND EXISTS "${BSK_SDK_C_MSG_INTERFACE_DIR}")
        file(GLOB _c_msg_srcs "${BSK_SDK_C_MSG_INTERFACE_DIR}/*.cpp")
        list(APPEND _srcs ${_c_msg_srcs})
      endif()

      add_library(bsk_sdk_runtime_static STATIC ${_srcs})
      add_library(bsk::sdk_runtime ALIAS bsk_sdk_runtime_static)

      set_target_properties(bsk_sdk_runtime_static PROPERTIES POSITION_INDEPENDENT_CODE ON)
      # Synced C sources use C11 features such as _Static_assert. MSVC needs
      # an explicit language standard even when the C++ sources use C++17.
      target_compile_features(bsk_sdk_runtime_static PRIVATE c_std_11)
      target_link_libraries(bsk_sdk_runtime_static PUBLIC bsk::sdk_headers Eigen3::Eigen)
      target_include_directories(bsk_sdk_runtime_static PUBLIC
        "${BSK_SDK_INCLUDE_DIR}/Basilisk/architecture/utilities"
        "${BSK_SDK_INCLUDE_DIR}/Basilisk/architecture/utilities/moduleIdGenerator"
      )
      if(MSVC)
        target_compile_definitions(bsk_sdk_runtime_static PUBLIC _USE_MATH_DEFINES)
      endif()
    endif()

    set(${out_link_libs} "bsk::sdk_runtime"  PARENT_SCOPE)
  else()
    _bsk_resolve_basilisk_libs(_libs)
    set(${out_link_libs} "${_libs}" PARENT_SCOPE)
  endif()
endfunction()

# Keep mandatory bindings on the input, independent of consumer target options.
# The flags used by the message metadata parser must remain valid Clang flags.
function(_bsk_set_swig_flags interface link_libs)
  set(_flags ${ARGN})
  if("bsk::sdk_runtime" IN_LIST link_libs)
    set(_binding "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/bsk_module_id.i")
    list(APPEND _flags "-l${_binding}")
    set_property(SOURCE "${interface}" APPEND PROPERTY DEPENDS "${_binding}")
  endif()
  set_property(SOURCE "${interface}" PROPERTY SWIG_FLAGS ${_flags})
endfunction()

# Apply the standard include directories, link libraries, PIC flag, and
# MSVC multi-config output directory overrides to a SWIG module target.
function(_bsk_configure_swig_target target_name output_dir link_libs extra_include_dirs)
  # Check the headers selected by this target, including any parent-provided Eigen.
  target_sources(${target_name} PRIVATE
    "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/bsk_eigen_version_check.cpp"
  )
  get_property(_message_dirs GLOBAL PROPERTY BSK_SDK_MESSAGE_INCLUDE_DIRS)
  target_include_directories(${target_name} PRIVATE
    ${extra_include_dirs}
    ${_message_dirs}
    "${BSK_SDK_INCLUDE_DIR}"
    $<$<BOOL:${BSK_SDK_C_MSG_INTERFACE_DIR}>:${BSK_SDK_C_MSG_INTERFACE_DIR}>
    "${BSK_SDK_INCLUDE_DIR}/Basilisk"
    "${BSK_SDK_INCLUDE_DIR}/Basilisk/architecture"
    "${BSK_SDK_INCLUDE_DIR}/Basilisk/architecture/_GeneralModuleFiles"
    $<$<BOOL:${BSK_SDK_COMPAT_INCLUDE_DIR}>:${BSK_SDK_COMPAT_INCLUDE_DIR}>
    ${Python3_INCLUDE_DIRS}
    ${Python3_NumPy_INCLUDE_DIRS}
  )

  target_link_libraries(${target_name} PRIVATE
    Python3::Module
    Eigen3::Eigen
    ${link_libs}
  )

  set_target_properties(${target_name} PROPERTIES
    POSITION_INDEPENDENT_CODE ON
    LIBRARY_OUTPUT_DIRECTORY "${output_dir}"
    RUNTIME_OUTPUT_DIRECTORY "${output_dir}"
  )
  foreach(_cfg RELEASE DEBUG RELWITHDEBINFO MINSIZEREL)
    set_target_properties(${target_name} PROPERTIES
      LIBRARY_OUTPUT_DIRECTORY_${_cfg} "${output_dir}"
      RUNTIME_OUTPUT_DIRECTORY_${_cfg} "${output_dir}"
    )
  endforeach()

  if("bsk::sdk_runtime" IN_LIST link_libs)
    # Python checks a package before a same-named extension. Keep the native
    # filename and PyInit symbol intact, including for SWIG -noproxy builds.
    set(_native_name "$<TARGET_FILE_PREFIX:${target_name}>$<TARGET_FILE_BASE_NAME:${target_name}>")
    file(GENERATE
      OUTPUT "$<TARGET_FILE_DIR:${target_name}>/${_native_name}/__init__.py"
      INPUT "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/bsk_native_import.py.in"
    )
  endif()
endfunction()

# Pip-installed SWIG detection and runtime-version validation
function(_bsk_setup_pip_swig python_exe)
  if(NOT python_exe)
    return()
  endif()

  # Single Python call to find both the swig binary and its lib directory.
  execute_process(
    COMMAND "${python_exe}" -c
      "import sys, pathlib, os\n\
exe_name = 'swig.exe' if os.name == 'nt' else 'swig'\n\
exe_path = lib_path = ''\n\
for p in sys.path:\n\
    base = pathlib.Path(p) / 'swig' / 'data'\n\
    candidate = base / 'bin' / exe_name\n\
    if candidate.exists():\n\
        exe_path = str(candidate)\n\
        share = base / 'share' / 'swig'\n\
        if share.exists():\n\
            dirs = sorted(d for d in share.iterdir() if d.is_dir())\n\
            if dirs:\n\
                lib_path = dirs[-1].as_posix()\n\
        break\n\
print(f'{exe_path};{lib_path}', end='')"
    OUTPUT_VARIABLE _pip_swig_result
    RESULT_VARIABLE _pip_swig_rc
    OUTPUT_STRIP_TRAILING_WHITESPACE
  )

  list(LENGTH _pip_swig_result _pip_swig_len)
  if(_pip_swig_rc EQUAL 0 AND _pip_swig_len EQUAL 2)
    list(GET _pip_swig_result 0 _pip_swig_exe)
    list(GET _pip_swig_result 1 _pip_swig_lib)
  else()
    return()
  endif()

  if(NOT EXISTS "${_pip_swig_exe}" OR NOT EXISTS "${_pip_swig_lib}")
    return()
  endif()

  execute_process(
    COMMAND "${_pip_swig_exe}" -version
    RESULT_VARIABLE _pip_swig_works
    OUTPUT_QUIET ERROR_QUIET
  )
  if(NOT _pip_swig_works EQUAL 0)
    return()
  endif()
  set(SWIG_DIR "${_pip_swig_lib}" CACHE PATH "SWIG lib from pip" FORCE)
  set(ENV{SWIG_LIB} "${_pip_swig_lib}")

  # Create a thin wrapper that exports SWIG_LIB for ninja subprocesses.
  if(WIN32)
    set(_wrapper "${CMAKE_BINARY_DIR}/bsk_swig_wrapper.bat")
    file(WRITE "${_wrapper}"
      "@echo off\r\n"
      "set \"SWIG_LIB=${_pip_swig_lib}\"\r\n"
      "\"${_pip_swig_exe}\" %*\r\n"
    )
  else()
    set(_wrapper "${CMAKE_BINARY_DIR}/bsk_swig_wrapper.sh")
    file(WRITE "${_wrapper}"
      "#!/bin/sh\n"
      "export SWIG_LIB=\"${_pip_swig_lib}\"\n"
      "exec \"${_pip_swig_exe}\" \"$@\"\n"
    )
    execute_process(COMMAND chmod +x "${_wrapper}")
  endif()

  set(SWIG_EXECUTABLE "${_wrapper}" CACHE FILEPATH "SWIG wrapper from pip" FORCE)
  message(STATUS "bsk-sdk: using pip SWIG ${_pip_swig_exe} (lib: ${_pip_swig_lib})")

  # Validate SWIG runtime version matches Basilisk's.
  file(STRINGS "${_pip_swig_lib}/swigrun.swg" _swigrun_lines
       REGEX "SWIG_RUNTIME_VERSION")
  set(_extension_rt "")
  foreach(_line IN LISTS _swigrun_lines)
    if(_line MATCHES "#define SWIG_RUNTIME_VERSION \"([0-9]+)\"")
      set(_extension_rt "${CMAKE_MATCH_1}")
    endif()
  endforeach()

  execute_process(
    COMMAND "${python_exe}" -c
      "import sys\n\
try:\n\
    import Basilisk.architecture.cSysModel\n\
    keys = [k for k in sys.modules if k.startswith('swig_runtime_data')]\n\
    print(keys[0].replace('swig_runtime_data', '') if keys else '', end='')\n\
except ImportError:\n\
    print('', end='')"
    OUTPUT_VARIABLE _bsk_rt
    RESULT_VARIABLE _bsk_rt_rc
    OUTPUT_STRIP_TRAILING_WHITESPACE
  )

  if(_extension_rt AND _bsk_rt AND NOT _extension_rt STREQUAL _bsk_rt)
    message(FATAL_ERROR
      "SWIG runtime version mismatch!\n"
      "  bsk was compiled with SWIG_RUNTIME_VERSION \"${_bsk_rt}\" "
      "(capsule: swig_runtime_data${_bsk_rt})\n"
      "  pip swig ${_pip_swig_exe} uses SWIG_RUNTIME_VERSION \"${_extension_rt}\" "
      "(capsule: swig_runtime_data${_extension_rt})\n\n"
      "Extensions compiled with this SWIG version cannot exchange objects with "
      "Basilisk across module boundaries.\n"
      "Install a SWIG version whose runtime epoch matches bsk (epoch ${_bsk_rt}):\n"
      "  SWIG runtime epoch 5 -> SWIG 4.5.1    (pip install \"swig==4.5.1\")\n"
      "  SWIG runtime epoch 4 -> SWIG 4.2.x or 4.3.x  (pip install \"swig>=4.2.1,<4.4.0\")"
    )
  endif()
endfunction()

function(bsk_add_swig_module)
  set(oneValueArgs TARGET INTERFACE OUTPUT_DIR)
  set(multiValueArgs SOURCES INCLUDE_DIRS SWIG_INCLUDE_DIRS LINK_LIBS DEPENDS)
  cmake_parse_arguments(BSK "" "${oneValueArgs}" "${multiValueArgs}" ${ARGN})

  if(NOT BSK_TARGET OR NOT BSK_INTERFACE)
    message(FATAL_ERROR "bsk_add_swig_module requires TARGET and INTERFACE (.i file)")
  endif()

  if(NOT BSK_OUTPUT_DIR)
    set(BSK_OUTPUT_DIR "${CMAKE_CURRENT_BINARY_DIR}")
  endif()

  _bsk_find_build_deps()

  _bsk_resolve_sdk_sources(_bsk_sdk_link_libs)
  set(BSK_LINK_LIBS ${BSK_LINK_LIBS} ${_bsk_sdk_link_libs})

  _bsk_collect_swig_flags(_swig_flags)

  set(_wrap_dir "${CMAKE_CURRENT_BINARY_DIR}/swig/${BSK_TARGET}")
  file(MAKE_DIRECTORY "${_wrap_dir}")

  # SWIG uses the first declaration it sees. Read imported payloads before
  # the extension interface so a later %include cannot create a second proxy.
  get_property(_source_flags SOURCE "${BSK_INTERFACE}" PROPERTY SWIG_FLAGS)
  get_property(_BSK_MESSAGE_IMPORTS GLOBAL PROPERTY BSK_SDK_MESSAGE_IMPORTS)
  if(_BSK_MESSAGE_IMPORTS)
    # Track headers read via %include in the consumer's interface. Explicit
    # project or source settings still take precedence.
    if(NOT DEFINED SWIG_USE_SWIG_DEPENDENCIES)
      set(SWIG_USE_SWIG_DEPENDENCIES ON)
    endif()
    get_property(_BSK_MESSAGE_HEADERS GLOBAL PROPERTY BSK_SDK_MESSAGE_HEADERS)
    get_filename_component(_source "${BSK_INTERFACE}" ABSOLUTE)
    get_filename_component(_source_dir "${_source}" DIRECTORY)
    set(BSK_INTERFACE "${_wrap_dir}/${BSK_TARGET}.i")

    # UseSWIG scans its input for %module to determine the Python filename.
    # Defer reading build-generated interfaces until SWIG runs.
    get_property(_generated SOURCE "${_source}" PROPERTY GENERATED)
    if(_generated OR NOT EXISTS "${_source}")
      set(_body "%include \"${_source}\"\n")
    else()
      set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${_source}")
      file(READ "${_source}" _body)
    endif()
    file(CONFIGURE OUTPUT "${BSK_INTERFACE}" CONTENT "@_BSK_MESSAGE_IMPORTS@@_body@" @ONLY)

    # Keep the caller's UseSWIG source properties, including explicit OFF values.
    foreach(_property SWIG_MODULE_NAME USE_SWIG_DEPENDENCIES DEPENDS OUTPUT_DIR OUTFILE_DIR
                      INCLUDE_DIRECTORIES COMPILE_DEFINITIONS COMPILE_OPTIONS
                      GENERATED_INCLUDE_DIRECTORIES GENERATED_COMPILE_DEFINITIONS
                      GENERATED_COMPILE_OPTIONS)
      get_property(_value SOURCE "${_source}" PROPERTY ${_property})
      if(DEFINED _value)
        set_property(SOURCE "${BSK_INTERFACE}" PROPERTY ${_property} "${_value}")
      endif()
    endforeach()
    list(APPEND _swig_flags "-I${_source_dir}")
    set_property(SOURCE "${BSK_INTERFACE}" APPEND PROPERTY DEPENDS
                 "${_source}" ${_BSK_MESSAGE_HEADERS})
  endif()

  set_property(SOURCE "${BSK_INTERFACE}" PROPERTY CPLUSPLUS ON)
  set_property(SOURCE "${BSK_INTERFACE}" PROPERTY USE_TARGET_INCLUDE_DIRECTORIES TRUE)
  _bsk_set_swig_flags("${BSK_INTERFACE}" "${BSK_LINK_LIBS}" ${_swig_flags} ${_source_flags})

  swig_add_library(
    ${BSK_TARGET}
    LANGUAGE python
    TYPE MODULE
    SOURCES "${BSK_INTERFACE}" ${BSK_SOURCES}
    OUTPUT_DIR "${BSK_OUTPUT_DIR}"
    OUTFILE_DIR "${_wrap_dir}"
  )

  _bsk_configure_swig_target(
    ${BSK_TARGET} "${BSK_OUTPUT_DIR}" "${BSK_LINK_LIBS}" "${BSK_INCLUDE_DIRS}"
  )

  if(BSK_DEPENDS)
    add_dependencies(${BSK_TARGET} ${BSK_DEPENDS})
  endif()
endfunction()
