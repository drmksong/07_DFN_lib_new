#include <rockblocks/io/model_io.hpp>
#include <rockblocks/intersections/surface_pairs.hpp>
#include <rockblocks/intersections/trace_network.hpp>
#include <rockblocks/normalization/service.hpp>
#include <rockblocks/topology/edges.hpp>
#include <rockblocks/topology/vertices.hpp>

#include <gtest/gtest.h>

#include <filesystem>

TEST(RockblocksStage2Smoke, ExamplePipelineBuilds) {
  const std::filesystem::path model_path =
      std::filesystem::path(ROCKBLOCKS_SOURCE_DIR) /
      "examples/example_hdcloudjnt_tundemo_204.json";
  const rockblocks::io::JsonModelReader reader;
  const auto bundle = reader.read_bundle(model_path);
  ASSERT_TRUE(bundle.succeeded());

  const rockblocks::GeometryBackend backend;
  const rockblocks::NormalizationService normalization(backend);
  const auto working =
      normalization.prepare_working_model(
          bundle.value->source_model,
          rockblocks::NormalizationPolicy{});
  ASSERT_TRUE(working.succeeded());

  const auto intersections =
      rockblocks::SurfaceIntersectionService(backend).compute(*working.value);
  ASSERT_TRUE(intersections.succeeded());
  const auto network =
      rockblocks::TraceNetworkBuilder(backend).build(
          *working.value,
          *intersections.value);
  ASSERT_TRUE(network.succeeded());
  const auto vertices =
      rockblocks::VertexRegistry(backend).build(
          *working.value,
          *network.value);
  ASSERT_TRUE(vertices.succeeded());
  const auto edges =
      rockblocks::EdgeNetworkBuilder(backend).build(
          *network.value,
          *vertices.value);
  EXPECT_TRUE(edges.succeeded());
}
