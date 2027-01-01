cmake_minimum_required(VERSION 3.26)
project(common_messages LANGUAGES C CXX)

find_package(bsk-sdk CONFIG REQUIRED)
set(EXTENSION_PKG_DIR "${SKBUILD_PLATLIB_DIR}/common_messages")

bsk_add_extension_compatibility_guard(
  EXTENSION_NAME common_messages
  OUTPUT_DIR "${EXTENSION_PKG_DIR}"
)

# Only this wheel generates the Python bindings for CompanySensorMsg.
bsk_generate_messages(
  EXPORT_PACKAGE common_messages
  GENERATE_C_INTERFACE
  MSG_HEADERS "${CMAKE_CURRENT_SOURCE_DIR}/messages/CompanySensorMsgPayload.h"
)
