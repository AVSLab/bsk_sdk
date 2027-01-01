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

include_guard(GLOBAL)

# The SWIG type table and Basilisk's payload namespace span all loaded wheels.
function(_bsk_claim_payload payload owner)
  get_property(_previous GLOBAL PROPERTY "BSK_SDK_PAYLOAD_${payload}")
  if(EXISTS "${BSK_SDK_INCLUDE_DIR}/Basilisk/architecture/msgPayloadDefC/${payload}.h"
      OR EXISTS "${BSK_SDK_INCLUDE_DIR}/Basilisk/architecture/msgPayloadDefCpp/${payload}.h")
    message(FATAL_ERROR "${owner} conflicts with built-in Basilisk payload ${payload}")
  endif()
  if(_previous)
    message(FATAL_ERROR
      "Duplicate Basilisk payload ${payload}: ${_previous} and ${owner}. "
      "Generate bindings in one wheel and import them everywhere else.")
  endif()
  set_property(GLOBAL PROPERTY "BSK_SDK_PAYLOAD_${payload}" "${owner}")
endfunction()

# Only native C glue is local to each build. The header path in the generated
# *_C.h belongs to this build tree and must never be installed in another wheel.
function(_bsk_add_c_interface header auto_root)
  get_filename_component(_payload "${header}" NAME_WE)
  string(REGEX REPLACE "Payload$" "" MSG_AUTOSOURCE_TYPE "${_payload}")
  if(MSG_AUTOSOURCE_TYPE STREQUAL _payload OR MSG_AUTOSOURCE_TYPE STREQUAL "")
    message(FATAL_ERROR
      "GENERATE_C_INTERFACE requires a payload header named <MessageName>Payload.h; received ${header}")
  endif()
  if(NOT TARGET bsk_sdk_runtime_static)
    message(FATAL_ERROR "The SDK runtime target is required to compile extension C-message interfaces")
  endif()
  if(NOT EXISTS "${BSK_SDK_C_MSG_TEMPLATE_DIR}/msg_C.h.in"
     OR NOT EXISTS "${BSK_SDK_C_MSG_TEMPLATE_DIR}/msg_C.cpp.in")
    message(FATAL_ERROR "Missing C-message templates. Re-sync or reinstall the matching SDK.")
  endif()
  set(_dir "${auto_root}/cMsgCInterface")
  get_property(_dirs GLOBAL PROPERTY BSK_SDK_EXTENSION_C_MSG_DIRS)
  if(NOT _dir IN_LIST _dirs)
    set_property(GLOBAL APPEND PROPERTY BSK_SDK_EXTENSION_C_MSG_DIRS "${_dir}")
    target_include_directories(bsk_sdk_runtime_static PUBLIC "${auto_root}")
  endif()
  file(TO_CMAKE_PATH "${header}" MSG_AUTOSOURCE_HEADER)
  set(MSG_AUTOSOURCE_LICENSE
    "Generated using bsk-sdk from an extension-owned payload. See the extension and Basilisk licenses.")
  foreach(_ext h cpp)
    configure_file("${BSK_SDK_C_MSG_TEMPLATE_DIR}/msg_C.${_ext}.in"
                   "${_dir}/${MSG_AUTOSOURCE_TYPE}_C.${_ext}" @ONLY)
  endforeach()
  target_sources(bsk_sdk_runtime_static PRIVATE "${_dir}/${MSG_AUTOSOURCE_TYPE}_C.cpp")
endfunction()

function(_bsk_export_messages package output_dir generate_c)
  set(_distribution "${SKBUILD_PROJECT_NAME}")
  if(NOT _distribution)
    set(_distribution "${package}")
  endif()
  # SKBUILD_PROJECT_VERSION drops prerelease and local version components.
  set(_version "${SKBUILD_PROJECT_VERSION_FULL}")
  if(_version STREQUAL "")
    set(_version "${PROJECT_VERSION}")
  endif()
  if(_version STREQUAL "")
    message(FATAL_ERROR "EXPORT_PACKAGE requires the full wheel version or a project VERSION")
  endif()
  set(_payloads "")
  foreach(_header IN LISTS ARGN)
    get_filename_component(_name "${_header}" NAME_WE)
    if(NOT _name MATCHES "^[A-Za-z_][A-Za-z0-9_]*Payload$" OR NOT _header MATCHES "[.]h$")
      message(FATAL_ERROR "Cannot export ${_header}: expected <MessageName>Payload.h")
    endif()
    list(APPEND _payloads "\"${_name}\"")
  endforeach()
  list(JOIN _payloads ", " _names)
  if(generate_c)
    set(_c true)
  else()
    set(_c false)
  endif()
  # Keep the manifest beside the Python bindings. It contains no build paths.
  file(WRITE "${output_dir}/bsk-messages.json"
    "{\"distribution\": \"${_distribution}\", \"version\": \"${_version}\", "
    "\"basilisk\": \"${BSK_SDK_BSK_VERSION}\", "
    "\"c_interface\": ${_c}, \"payloads\": [${_names}]}\n")
  install(FILES ${ARGN} DESTINATION "${package}/include/${package}")
endfunction()

function(bsk_import_messages)
  cmake_parse_arguments(PARSE_ARGV 0 BSK "" "" "PACKAGES")
  if(NOT BSK_PACKAGES OR BSK_UNPARSED_ARGUMENTS)
    message(FATAL_ERROR "Expected bsk_import_messages(PACKAGES <python_package> ...)")
  endif()
  find_package(Python3 REQUIRED COMPONENTS Interpreter)
  foreach(_package IN LISTS BSK_PACKAGES)
    # A wheel shares its runtime and compatibility guard across all directories.
    get_property(_known GLOBAL PROPERTY "BSK_SDK_PROVIDER_${_package}")
    if(_known)
      continue()
    endif()
    get_property(_guard GLOBAL PROPERTY BSK_SDK_EXTENSION_GUARD)
    if(_guard)
      message(FATAL_ERROR "Call bsk_import_messages before bsk_add_extension_compatibility_guard "
                          "so the guard can check ${_package} before loading native modules.")
    endif()
    execute_process(
      COMMAND "${Python3_EXECUTABLE}" -c
        "import bsk_sdk,json,sys; print(json.dumps(bsk_sdk.message_package(sys.argv[1])))"
        "${_package}"
      OUTPUT_VARIABLE _info ERROR_VARIABLE _error RESULT_VARIABLE _rc
    )
    if(NOT _rc EQUAL 0)
      message(FATAL_ERROR "Cannot import Basilisk messages from ${_package}. "
        "Install the message wheel in the build environment.\n${_error}")
    endif()
    foreach(_key distribution version root c_interface)
      string(JSON _${_key} GET "${_info}" ${_key})
    endforeach()
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS
                 "${_root}/messaging/bsk-messages.json")
    set_property(GLOBAL APPEND PROPERTY BSK_SDK_MESSAGE_INCLUDE_DIRS "${_root}/include")
    set(_has_c False)
    if(_c_interface)
      set(_has_c True)
      _bsk_find_build_deps()
      _bsk_resolve_sdk_sources(_runtime)
      # Rust scans each directory for every *_C.h. Keep headers from a prior
      # provider release out of that scan when reusing a CMake build tree.
      set(_auto_root "${CMAKE_CURRENT_BINARY_DIR}/autoSource/${_package}-${_version}")
      target_include_directories(bsk_sdk_runtime_static PUBLIC "${_root}/include")
    endif()
    string(JSON _payloads GET "${_info}" payloads)
    set_property(GLOBAL APPEND_STRING PROPERTY BSK_SDK_MESSAGE_DEPENDENCIES
      "    '${_package}': ('${_distribution}', '${_version}', ${_payloads}, ${_has_c}),\n")
    string(JSON _count LENGTH "${_info}" payloads)
    math(EXPR _last "${_count} - 1")
    foreach(_index RANGE ${_last})
      string(JSON _name GET "${_info}" payloads ${_index})
      _bsk_claim_payload("${_name}" "${_package}")
      set(_header "${_root}/include/${_package}/${_name}.h")
      set_property(GLOBAL APPEND PROPERTY BSK_SDK_MESSAGE_HEADERS "${_header}")
      set_property(GLOBAL APPEND_STRING PROPERTY BSK_SDK_MESSAGE_IMPORTS
        "%import(module=\"${_package}.messaging\") \"${_package}/${_name}.h\"\n")
      if(_c_interface)
        _bsk_add_c_interface("${_header}" "${_auto_root}")
      endif()
    endforeach()
    set_property(GLOBAL PROPERTY "BSK_SDK_PROVIDER_${_package}" TRUE)
  endforeach()
endfunction()
