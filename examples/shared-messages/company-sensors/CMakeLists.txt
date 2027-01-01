cmake_minimum_required(VERSION 3.26)
project(company_sensors LANGUAGES C CXX)

find_package(bsk-sdk CONFIG REQUIRED)
set(EXTENSION_PKG_DIR "${SKBUILD_PLATLIB_DIR}/company_sensors")

# Resolve the shared headers and register their bindings in the package guard.
bsk_import_messages(PACKAGES common_messages)
bsk_add_extension_compatibility_guard(
  EXTENSION_NAME company_sensors
  OUTPUT_DIR "${EXTENSION_PKG_DIR}"
)

bsk_add_swig_module(
  TARGET sensor
  INTERFACE "${CMAKE_CURRENT_SOURCE_DIR}/sensor/sensor.i"
  INCLUDE_DIRS "${CMAKE_CURRENT_SOURCE_DIR}/sensor"
  OUTPUT_DIR "${EXTENSION_PKG_DIR}"
)
