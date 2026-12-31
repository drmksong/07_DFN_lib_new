cmake_minimum_required(VERSION 3.24)

project(rockblocks VERSION 0.1.0 LANGUAGES CXX)

include(GNUInstallDirs)
include(CMakePackageConfigHelpers)

option(ROCKBLOCKS_HEADER_ONLY "Build rockblocks as header-only INTERFACE library" ON)
option(ROCKBLOCKS_BUILD_TESTS "Build GoogleTest suite" ON)
option(ROCKBLOCKS_BUILD_CLI "Build standalone rockblocks_cli executable" ON)
option(ROCKBLOCKS_WITH_OCCT "Enable optional OpenCASCADE carving module" OFF)

if(APPLE AND NOT CMAKE_PREFIX_PATH MATCHES "(^|;)/opt/homebrew(;|$)")
  list(PREPEND CMAKE_PREFIX_PATH "/opt/homebrew")
endif()

find_package(Eigen3 REQUIRED NO_MODULE)
find_package(nlohmann_json REQUIRED)
find_package(ZLIB REQUIRED)

if(ROCKBLOCKS_HEADER_ONLY)
  add_library(rockblocks_core INTERFACE)
  add_library(rockblocks::core ALIAS rockblocks_core)

  target_compile_features(rockblocks_core INTERFACE cxx_std_20)
  target_compile_definitions(
    rockblocks_core
    INTERFACE
      ROCKBLOCKS_HEADER_ONLY=1
  )
  target_include_directories(
    rockblocks_core
    INTERFACE
      $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
      $<INSTALL_INTERFACE:${CMAKE_INSTALL_INCLUDEDIR}>
  )
  target_link_libraries(rockblocks_core INTERFACE Eigen3::Eigen)
  if(CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang|AppleClang")
    # Exact predicates require IEEE rounding semantics; do not add -ffast-math.
    target_compile_options(rockblocks_core INTERFACE -Wall -Wextra -Wpedantic)
  endif()
else()
  add_library(rockblocks_core STATIC src/rockblocks_core.cpp)
  add_library(rockblocks::core ALIAS rockblocks_core)

  target_compile_features(rockblocks_core PUBLIC cxx_std_20)
  target_compile_definitions(
    rockblocks_core
    PRIVATE
      ROCKBLOCKS_HEADER_ONLY=0
    INTERFACE
      ROCKBLOCKS_HEADER_ONLY=1
  )
  target_include_directories(
    rockblocks_core
    PUBLIC
      $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
      $<INSTALL_INTERFACE:${CMAKE_INSTALL_INCLUDEDIR}>
  )
  target_link_libraries(rockblocks_core PUBLIC Eigen3::Eigen)
  if(CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang|AppleClang")
    # Exact predicates require IEEE rounding semantics; do not add -ffast-math.
    target_compile_options(rockblocks_core PUBLIC -Wall -Wextra -Wpedantic)
  endif()
endif()

add_library(rockblocks_io INTERFACE)
add_library(rockblocks::io ALIAS rockblocks_io)
target_link_libraries(
  rockblocks_io
  INTERFACE
    rockblocks::core
    nlohmann_json::nlohmann_json
    ZLIB::ZLIB
)

set(_rockblocks_export_targets rockblocks_core rockblocks_io)

if(ROCKBLOCKS_WITH_OCCT)
  find_package(OpenCASCADE REQUIRED)

  add_library(rockblocks_occt INTERFACE)
  add_library(rockblocks::occt ALIAS rockblocks_occt)
  target_compile_definitions(rockblocks_occt INTERFACE ROCKBLOCKS_WITH_OCCT=1)
  if(OpenCASCADE_INCLUDE_DIR)
    target_include_directories(
      rockblocks_occt
      SYSTEM INTERFACE
        "${OpenCASCADE_INCLUDE_DIR}"
    )
  endif()
  target_link_libraries(
    rockblocks_occt
    INTERFACE
      rockblocks::core
      TKernel
      TKMath
      TKG2d
      TKG3d
      TKGeomBase
      TKBRep
      TKGeomAlgo
      TKTopAlgo
      TKPrim
      TKBO
      TKShHealing
      TKBool
  )
  list(APPEND _rockblocks_export_targets rockblocks_occt)
endif()

if(ROCKBLOCKS_BUILD_CLI)
  add_executable(rockblocks_cli cli/rockblocks_cli.cpp)
  target_link_libraries(rockblocks_cli PRIVATE rockblocks::io)
  if(ROCKBLOCKS_WITH_OCCT)
    target_link_libraries(rockblocks_cli PRIVATE rockblocks::occt)
  endif()
endif()

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

# Install and CMake package export rules for find_package(rockblocks).
install(
  TARGETS ${_rockblocks_export_targets}
  EXPORT rockblocksTargets
  ARCHIVE DESTINATION "${CMAKE_INSTALL_LIBDIR}"
  LIBRARY DESTINATION "${CMAKE_INSTALL_LIBDIR}"
  RUNTIME DESTINATION "${CMAKE_INSTALL_BINDIR}"
)

if(ROCKBLOCKS_BUILD_CLI)
  install(
    TARGETS rockblocks_cli
    RUNTIME DESTINATION "${CMAKE_INSTALL_BINDIR}"
  )
endif()

install(
  DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/include/rockblocks"
  DESTINATION "${CMAKE_INSTALL_INCLUDEDIR}"
)

configure_package_config_file(
  "${CMAKE_CURRENT_SOURCE_DIR}/cmake/rockblocksConfig.cmake.in"
  "${CMAKE_CURRENT_BINARY_DIR}/rockblocksConfig.cmake"
  INSTALL_DESTINATION "${CMAKE_INSTALL_LIBDIR}/cmake/rockblocks"
)

write_basic_package_version_file(
  "${CMAKE_CURRENT_BINARY_DIR}/rockblocksConfigVersion.cmake"
  VERSION "${PROJECT_VERSION}"
  COMPATIBILITY SameMajorVersion
)

install(
  EXPORT rockblocksTargets
  FILE rockblocksTargets.cmake
  NAMESPACE rockblocks::
  DESTINATION "${CMAKE_INSTALL_LIBDIR}/cmake/rockblocks"
)

install(
  FILES
    "${CMAKE_CURRENT_BINARY_DIR}/rockblocksConfig.cmake"
    "${CMAKE_CURRENT_BINARY_DIR}/rockblocksConfigVersion.cmake"
  DESTINATION "${CMAKE_INSTALL_LIBDIR}/cmake/rockblocks"
)

if(ROCKBLOCKS_BUILD_TESTS)
  enable_testing()
  find_package(GTest REQUIRED)
  add_subdirectory(tests)
endif()
