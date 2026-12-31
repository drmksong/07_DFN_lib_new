#include <rockblocks/rockblocks.hpp>

#include <gtest/gtest.h>

#include <cmath>
#include <limits>
#include <stdexcept>
#include <type_traits>
#include <vector>

namespace {

using namespace rockblocks;

double triangle_signed_area(const Vec2& a, const Vec2& b, const Vec2& c) {
  return 0.5 * ((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]));
}

TEST(Enums, RoundTripAllValues) {
  for (auto v : {OperationStatus::Success, OperationStatus::Unsupported,
                 OperationStatus::Uncertain, OperationStatus::Failed,
                 OperationStatus::Cancelled, OperationStatus::ResourceLimit}) {
    EXPECT_EQ(from_string<OperationStatus>(to_string(v)), v);
  }
  for (auto v : {Severity::Info, Severity::Warning, Severity::Error}) {
    EXPECT_EQ(from_string<Severity>(to_string(v)), v);
  }
  for (auto v : {CheckStatus::Pass, CheckStatus::Fail,
                 CheckStatus::Indeterminate, CheckStatus::NotRun}) {
    EXPECT_EQ(from_string<CheckStatus>(to_string(v)), v);
  }
  for (auto v : {PlaneRelation::NonParallel, PlaneRelation::ParallelDisjoint,
                 PlaneRelation::Coplanar, PlaneRelation::Uncertain}) {
    EXPECT_EQ(from_string<PlaneRelation>(to_string(v)), v);
  }
  for (auto v : {BoundaryRole::JointInterface, BoundaryRole::OriginalExterior,
                 BoundaryRole::ExcavationFreeFace}) {
    EXPECT_EQ(from_string<BoundaryRole>(to_string(v)), v);
  }
  for (auto v : {FracturePatchRole::Internal, FracturePatchRole::SharedInterface,
                 FracturePatchRole::Exposed,
                 FracturePatchRole::LowerDimensionalContact,
                 FracturePatchRole::Uncertain}) {
    EXPECT_EQ(from_string<FracturePatchRole>(to_string(v)), v);
  }
  EXPECT_EQ(to_string(BoundaryRole::ExcavationFreeFace), "excavation_free_face");
  EXPECT_EQ(to_string(OperationStatus::ResourceLimit), "resource_limit");
  EXPECT_THROW(from_string<OperationStatus>("invalid_status"),
               std::invalid_argument);
}

TEST(Math, LocalFrameAndProjection) {
  const std::vector<Vec3> normals = {
      Vec3::UnitX(), -Vec3::UnitX(),
      Vec3::UnitY(), -Vec3::UnitY(),
      Vec3::UnitZ(), -Vec3::UnitZ(),
      Vec3(1.0, 2.0, -3.0).normalized(),
      Vec3(-0.3, 0.7, 0.648074069840786).normalized(),
  };
  const Vec3 origin(12.5, -4.25, 100.0);
  for (const Vec3& n : normals) {
    const LocalFrame frame = make_orthonormal_frame(origin, n);
    EXPECT_NEAR((frame.basis_xyz.transpose() * frame.basis_xyz - Mat3::Identity())
                    .norm(),
                0.0, 1e-12);
    EXPECT_NEAR(frame.basis_xyz.determinant(), 1.0, 1e-12);
    EXPECT_NEAR((frame.basis_xyz.col(2) - n).norm(), 0.0, 1e-12);

    const Vec2 uv(3.25, -7.5);
    const Vec3 p3 = unproject_from_uv(frame, uv);
    const Vec2 uv_back = project_to_uv(frame, p3);
    EXPECT_NEAR((uv_back - uv).norm(), 0.0, 1e-12);
  }

  // Invalid frames must throw
  Mat3 left_handed = Mat3::Identity();
  left_handed(2, 2) = -1.0;
  EXPECT_THROW(LocalFrame(origin, left_handed), std::invalid_argument);

  Mat3 scaled = 2.0 * Mat3::Identity();
  EXPECT_THROW(LocalFrame(origin, scaled), std::invalid_argument);

  EXPECT_THROW(make_orthonormal_frame(origin, Vec3::Zero()),
               std::invalid_argument);
  EXPECT_THROW(make_orthonormal_frame(origin, Vec3(2.0, 0.0, 0.0)),
               std::invalid_argument);
}

TEST(Math, AABB3Operations) {
  const std::vector<Vec3> pts = {
      Vec3(-1.0, 2.0, 0.5),
      Vec3(3.0, -4.0, 5.5),
      Vec3(0.0, 0.0, 1.0),
  };
  const AABB3 box = AABB3::from_points(pts);
  EXPECT_TRUE(box.is_valid());
  EXPECT_EQ(box.min_xyz, Vec3(-1.0, -4.0, 0.5));
  EXPECT_EQ(box.max_xyz, Vec3(3.0, 2.0, 5.5));
  EXPECT_EQ(box.diagonal(), Vec3(4.0, 6.0, 5.0));
  EXPECT_TRUE(box.contains(Vec3(0.0, 0.0, 1.0)));
  EXPECT_FALSE(box.contains(Vec3(3.1, 0.0, 1.0)));
  EXPECT_TRUE(box.contains(Vec3(3.1, 0.0, 1.0), 0.15));

  const AABB3 other(Vec3(3.05, 0.0, 0.0), Vec3(5.0, 1.0, 2.0));
  EXPECT_FALSE(box.intersects(other, 0.0));
  EXPECT_TRUE(box.intersects(other, 0.1));

  const AABB3 empty_box(Vec3(1.0, 0.0, 0.0), Vec3(0.0, 0.0, 0.0));
  EXPECT_FALSE(empty_box.is_valid());
  EXPECT_THROW(AABB3::from_points(std::span<const Vec3>{}),
               std::invalid_argument);
  EXPECT_THROW(box.expanded(-1.0), std::invalid_argument);
}

TEST(DomainInvariants, ValidationThrowsOnInvalidInputs) {
  const LocalFrame frame = make_orthonormal_frame(Vec3::Zero(), Vec3::UnitZ());

  // Plane
  EXPECT_NO_THROW(Plane(Vec3::Zero(), Vec3::UnitZ()));
  EXPECT_THROW(Plane(Vec3::Zero(), Vec3::Zero()), std::invalid_argument);
  EXPECT_THROW(Plane(Vec3::Zero(), Vec3(1.0, 1.0, 0.0)), std::invalid_argument);

  // PolygonRegion
  const std::vector<Vec2> tri = {{0, 0}, {1, 0}, {0, 1}};
  EXPECT_NO_THROW(PolygonRegion(frame, tri));
  EXPECT_THROW(PolygonRegion(frame, {{0, 0}, {1, 0}}), std::invalid_argument);
  EXPECT_THROW(PolygonRegion(frame, tri, {{{0, 0}, {1, 0}}}),
               std::invalid_argument);

  // EllipseRegion
  EXPECT_NO_THROW(EllipseRegion(frame, 2.0, 1.0));
  EXPECT_THROW(EllipseRegion(frame, 1.0, 2.0), std::invalid_argument);
  EXPECT_THROW(EllipseRegion(frame, 1.0, 0.0), std::invalid_argument);

  // GeometryMeasure
  EXPECT_NO_THROW(GeometryMeasure(1.0, "m3", "exact", 0.0));
  EXPECT_THROW(
      GeometryMeasure(std::numeric_limits<double>::quiet_NaN(), "m3", "exact"),
      std::invalid_argument);
  EXPECT_THROW(GeometryMeasure(1.0, "m3", "exact", -1e-9),
               std::invalid_argument);

  // ChangeRecord
  EXPECT_THROW(ChangeRecord("c1", "p1", "op", {}, {}, std::nullopt,
                            std::nullopt, -0.1, "bad"),
               std::invalid_argument);

  // SourceModel length_unit
  EXPECT_NO_THROW(SourceModel(SourceSolid{}, {}, "m", {}));
  EXPECT_NO_THROW(SourceModel(SourceSolid{}, {}, "mm", {}));
  EXPECT_NO_THROW(SourceModel(SourceSolid{}, {}, "cm", {}));
  EXPECT_THROW(SourceModel(SourceSolid{}, {}, "ft", {}), std::invalid_argument);

  // WorkingModel origin_shift_xyz
  EXPECT_THROW(
      WorkingModel("r1", {}, "src", {},
                   std::array<double, 3>{
                       0.0, std::numeric_limits<double>::infinity(), 0.0}),
      std::invalid_argument);

  // Topology: DirectedEdge & FaceUse
  EXPECT_THROW(DirectedEdge(1, 5, 5, 2, {}), std::invalid_argument);
  EXPECT_THROW(DirectedEdge(1, 5, 6, 1, {}), std::invalid_argument);
  EXPECT_NO_THROW(FaceUse(1, 10, 1));
  EXPECT_NO_THROW(FaceUse(2, 10, -1));
  EXPECT_THROW(FaceUse(3, 10, 0), std::invalid_argument);
  static_assert(!std::is_constructible_v<FaceUse, FaceUseId, FaceId, bool>,
                "FaceUse(id, face, bool) must be deleted");

  // RegionSide
  EXPECT_NO_THROW(RegionSide(BlockId{1}, std::nullopt));
  EXPECT_NO_THROW(RegionSide(std::nullopt, std::string("ext")));
  EXPECT_THROW(RegionSide(std::nullopt, std::nullopt), std::invalid_argument);
  EXPECT_THROW(RegionSide(BlockId{1}, std::string("ext")),
               std::invalid_argument);

  // VerificationProfile
  EXPECT_NO_THROW(VerificationProfile("paper-p4", {"c1", "c2"}, 100));
  EXPECT_THROW(VerificationProfile("", {"c1"}, 100), std::invalid_argument);
  EXPECT_THROW(VerificationProfile("p", {"c1", "c1"}, 100),
               std::invalid_argument);
  EXPECT_THROW(VerificationProfile("p", {"c1"}, -1), std::invalid_argument);
}

TEST(SpatialIndex, CandidatePairsAndQuery) {
  const std::vector<AABB3> boxes = {
      AABB3(Vec3(0, 0, 0), Vec3(1, 1, 1)),
      AABB3(Vec3(0.5, 0.5, 0.5), Vec3(2, 2, 2)),
      AABB3(Vec3(5, 5, 5), Vec3(6, 6, 6)),
  };
  const auto pairs = candidate_pairs(boxes, 0.0);
  ASSERT_EQ(pairs.size(), 1u);
  EXPECT_EQ(pairs[0], (std::pair<std::size_t, std::size_t>{0, 1}));

  BoundingBoxIndex idx;
  idx.add(10, boxes[0]);
  idx.add(20, boxes[1]);
  idx.add(30, boxes[2]);
  const auto hits = idx.query(AABB3(Vec3(1.5, 1.5, 1.5), Vec3(5.5, 5.5, 5.5)));
  EXPECT_EQ(hits, (std::vector<std::int64_t>{20, 30}));
}

TEST(Triangulation, ConcavePolygonAndMultipleHoles) {
  // L-shaped concave polygon (area = 3.0)
  const std::vector<Vec2> l_shape = {
      {0, 0}, {2, 0}, {2, 1}, {1, 1}, {1, 2}, {0, 2},
  };
  EXPECT_NEAR(polygon_signed_area_2d(l_shape), 3.0, 1e-12);
  const auto tris = triangulate_polygon_2d(l_shape);
  ASSERT_TRUE(tris.has_value());
  EXPECT_EQ(tris->size(), l_shape.size() - 2);
  double area_sum = 0.0;
  for (const auto& t : *tris) {
    const double a = triangle_signed_area(l_shape[t[0]], l_shape[t[1]], l_shape[t[2]]);
    EXPECT_GT(a, 0.0);
    area_sum += a;
  }
  EXPECT_NEAR(area_sum, 3.0, 1e-12);

  // Outer 10x10 square (area = 100) with two holes: 2x2 (area 4) + 2x3 (area 6) -> net 90
  const std::vector<Vec2> outer = {{0, 0}, {10, 0}, {10, 10}, {0, 10}};
  const std::vector<std::vector<Vec2>> holes = {
      {{1, 1}, {3, 1}, {3, 3}, {1, 3}},
      {{5, 2}, {7, 2}, {7, 5}, {5, 5}},
  };
  const auto hole_tris = triangulate_polygon_with_holes_2d(
      outer, std::span<const std::vector<Vec2>>(holes));
  ASSERT_TRUE(hole_tris.has_value());

  std::vector<Vec2> all_pts = outer;
  for (const auto& h : holes) {
    all_pts.insert(all_pts.end(), h.begin(), h.end());
  }
  double net_area = 0.0;
  for (const auto& t : *hole_tris) {
    ASSERT_LT(t[0], all_pts.size());
    ASSERT_LT(t[1], all_pts.size());
    ASSERT_LT(t[2], all_pts.size());
    const double a = triangle_signed_area(all_pts[t[0]], all_pts[t[1]], all_pts[t[2]]);
    EXPECT_GT(a, 0.0);
    net_area += a;
  }
  EXPECT_NEAR(net_area, 90.0, 1e-11);
}

TEST(ExactPredicates, EdgeCasesAndNonFiniteGuards) {
  // Catastrophic cancellation at 1e7 scale
  const Vec2 a(1e7, 1e7);
  const Vec2 b(1e7 + 1.0, 1e7 + 1.0);
  const Vec2 c_left(1e7 + 2.0, 1e7 + 2.0 + 1e-8);
  const Vec2 c_col(1e7 + 2.0, 1e7 + 2.0);
  const Vec2 c_right(1e7 + 2.0, 1e7 + 2.0 - 1e-8);
  EXPECT_EQ(predicates::ccw_exact(a, b, c_left), 1);
  EXPECT_EQ(predicates::ccw_exact(a, b, c_col), 0);
  EXPECT_EQ(predicates::ccw_exact(a, b, c_right), -1);

  // Non-finite inputs: ccw_hybrid returns 0, ccw_exact and plane_sign_exact throw
  const double nan = std::numeric_limits<double>::quiet_NaN();
  EXPECT_EQ(predicates::ccw_hybrid(Vec2(nan, 0.0), b, c_col, 1e-12), 0);
  EXPECT_THROW(predicates::ccw_exact(Vec2(nan, 0.0), b, c_col),
               std::domain_error);
  EXPECT_THROW(predicates::plane_sign_exact(Vec3::Zero(), Vec3::Zero(),
                                            Vec3(0.0, nan, 1.0)),
               std::domain_error);
}

}  // namespace
