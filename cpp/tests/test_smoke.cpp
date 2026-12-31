#include <rockblocks/rockblocks.hpp>

#include <gtest/gtest.h>

TEST(RockblocksSmoke, StageOneHeadersCompile) {
  const rockblocks::LocalFrame frame =
      rockblocks::make_orthonormal_frame(
          rockblocks::Vec3::Zero(),
          rockblocks::Vec3::UnitZ());
  EXPECT_EQ(rockblocks::project_to_uv(frame, rockblocks::Vec3::UnitX()),
            rockblocks::Vec2::UnitX());
}
