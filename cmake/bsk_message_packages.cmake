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
