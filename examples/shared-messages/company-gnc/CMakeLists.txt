cmake_minimum_required(VERSION 3.26)
project(company_gnc LANGUAGES C CXX)

find_package(bsk-sdk CONFIG REQUIRED)
set(EXTENSION_PKG_DIR "${SKBUILD_PLATLIB_DIR}/company_gnc")

# Resolve the shared headers and register their bindings in the package guard.
bsk_import_messages(PACKAGES common_messages)
bsk_add_extension_compatibility_guard(
  EXTENSION_NAME company_gnc
  OUTPUT_DIR "${EXTENSION_PKG_DIR}"
)

bsk_add_swig_module(
  TARGET guidance
  INTERFACE "${CMAKE_CURRENT_SOURCE_DIR}/guidance/guidance.i"
  INCLUDE_DIRS "${CMAKE_CURRENT_SOURCE_DIR}/guidance"
  OUTPUT_DIR "${EXTENSION_PKG_DIR}"
)
