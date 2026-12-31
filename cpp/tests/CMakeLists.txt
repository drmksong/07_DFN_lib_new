add_executable(rockblocks_smoke test_smoke.cpp)
target_link_libraries(rockblocks_smoke PRIVATE rockblocks::core GTest::gtest_main)
add_test(NAME rockblocks.smoke COMMAND rockblocks_smoke)

add_executable(rockblocks_stage1_core test_stage1_core.cpp)
target_link_libraries(rockblocks_stage1_core PRIVATE rockblocks::core GTest::gtest_main)
add_test(NAME rockblocks.stage1_core COMMAND rockblocks_stage1_core)

add_executable(rockblocks_exact_predicates_diff test_exact_predicates_differential.cpp)
target_link_libraries(
  rockblocks_exact_predicates_diff
  PRIVATE
    rockblocks::core
    nlohmann_json::nlohmann_json
    GTest::gtest_main
)
target_compile_definitions(
  rockblocks_exact_predicates_diff
  PRIVATE
    ROCKBLOCKS_TEST_FIXTURE_DIR="${CMAKE_CURRENT_SOURCE_DIR}/fixtures"
)
add_test(NAME rockblocks.exact_predicates_diff COMMAND rockblocks_exact_predicates_diff)

add_executable(rockblocks_stage2_smoke test_stage2_smoke.cpp)
target_link_libraries(
  rockblocks_stage2_smoke
  PRIVATE
    rockblocks::io
    GTest::gtest_main
)
target_compile_definitions(
  rockblocks_stage2_smoke
  PRIVATE
    ROCKBLOCKS_SOURCE_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../.."
)
add_test(NAME rockblocks.stage2_smoke COMMAND rockblocks_stage2_smoke)

add_executable(rockblocks_stage3_smoke test_stage3_smoke.cpp)
target_link_libraries(
  rockblocks_stage3_smoke
  PRIVATE
    rockblocks::core
    GTest::gtest_main
)
add_test(NAME rockblocks.stage3_smoke COMMAND rockblocks_stage3_smoke)

add_executable(rockblocks_stage2_diff test_stage2_differential.cpp)
target_link_libraries(
  rockblocks_stage2_diff
  PRIVATE
    rockblocks::io
    GTest::gtest_main
)
target_compile_definitions(
  rockblocks_stage2_diff
  PRIVATE
    ROCKBLOCKS_SOURCE_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../.."
    ROCKBLOCKS_TEST_FIXTURE_DIR="${CMAKE_CURRENT_SOURCE_DIR}/fixtures"
)
add_test(NAME rockblocks.stage2_diff COMMAND rockblocks_stage2_diff)

add_executable(rockblocks_stage3_diff test_stage3_differential.cpp)
target_link_libraries(
  rockblocks_stage3_diff
  PRIVATE
    rockblocks::io
    GTest::gtest_main
)
target_compile_definitions(
  rockblocks_stage3_diff
  PRIVATE
    ROCKBLOCKS_SOURCE_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../.."
    ROCKBLOCKS_TEST_FIXTURE_DIR="${CMAKE_CURRENT_SOURCE_DIR}/fixtures"
)
add_test(NAME rockblocks.stage3_diff COMMAND rockblocks_stage3_diff)

add_executable(rockblocks_stage4_smoke test_stage4_smoke.cpp)
target_link_libraries(
  rockblocks_stage4_smoke
  PRIVATE
    rockblocks::io
    GTest::gtest_main
)
add_test(NAME rockblocks.stage4_smoke COMMAND rockblocks_stage4_smoke)

add_executable(rockblocks_stage4_comprehensive test_stage4_comprehensive.cpp)
target_link_libraries(
  rockblocks_stage4_comprehensive
  PRIVATE
    rockblocks::io
    GTest::gtest_main
)
target_compile_definitions(
  rockblocks_stage4_comprehensive
  PRIVATE
    ROCKBLOCKS_SOURCE_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../.."
)
add_test(NAME rockblocks.stage4_comprehensive COMMAND rockblocks_stage4_comprehensive)

add_executable(rockblocks_stage5_smoke test_stage5_smoke.cpp)
target_link_libraries(
  rockblocks_stage5_smoke
  PRIVATE
    rockblocks::io
    GTest::gtest_main
)
target_compile_definitions(
  rockblocks_stage5_smoke
  PRIVATE
    ROCKBLOCKS_SOURCE_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../.."
)
if(ROCKBLOCKS_WITH_OCCT)
  target_link_libraries(rockblocks_stage5_smoke PRIVATE rockblocks::occt)
endif()
add_test(NAME rockblocks.stage5_smoke COMMAND rockblocks_stage5_smoke)

add_executable(rockblocks_stage5_comprehensive test_stage5_comprehensive.cpp)
target_link_libraries(
  rockblocks_stage5_comprehensive
  PRIVATE
    rockblocks::io
    GTest::gtest_main
)
if(ROCKBLOCKS_WITH_OCCT)
  target_link_libraries(rockblocks_stage5_comprehensive PRIVATE rockblocks::occt)
endif()
target_compile_definitions(
  rockblocks_stage5_comprehensive
  PRIVATE
    ROCKBLOCKS_SOURCE_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../.."
)
add_test(NAME rockblocks.stage5_comprehensive COMMAND rockblocks_stage5_comprehensive)
