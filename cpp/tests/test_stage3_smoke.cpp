#include <rockblocks/rockblocks.hpp>

#include <gtest/gtest.h>

#include <map>
#include <vector>

TEST(RockblocksStage3Smoke, StageThreeHeadersCompile) {
  rockblocks::EdgeCleanupService cleanup;
  rockblocks::FaceCleanupService face_cleanup;
  rockblocks::BlockTracer tracer;
  rockblocks::ShellGrouper grouper;
  rockblocks::RegionClassifier classifier;
  rockblocks::InterfaceBuilder interfaces;
  EXPECT_NE(&cleanup, nullptr);
  EXPECT_NE(&face_cleanup, nullptr);
  EXPECT_NE(&tracer, nullptr);
  EXPECT_NE(&grouper, nullptr);
  EXPECT_NE(&classifier, nullptr);
  EXPECT_NE(&interfaces, nullptr);
}
