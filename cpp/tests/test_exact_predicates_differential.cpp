#include <rockblocks/rockblocks.hpp>

#include <gtest/gtest.h>
#include <nlohmann/json.hpp>

#include <fstream>
#include <string>
#include <vector>

namespace {

using namespace rockblocks;

nlohmann::json load_golden_fixture() {
  const std::string path =
      std::string(ROCKBLOCKS_TEST_FIXTURE_DIR) + "/exact_predicates_golden.json";
  std::ifstream in(path);
  if (!in.is_open()) {
    throw std::runtime_error("Failed to open golden fixture: " + path);
  }
  nlohmann::json data;
  in >> data;
  return data;
}

Vec2 to_vec2(const nlohmann::json& j) {
  return Vec2(j.at(0).get<double>(), j.at(1).get<double>());
}

Vec3 to_vec3(const nlohmann::json& j) {
  return Vec3(j.at(0).get<double>(), j.at(1).get<double>(),
              j.at(2).get<double>());
}

TEST(ExactPredicatesDifferential, MatchesPythonFractionOracleOnAllCases) {
  const nlohmann::json data = load_golden_fixture();

  // 1. 5,000 CCW exact + hybrid cases (random + near-collinear + UTM 1e7)
  const auto& ccw_cases = data.at("ccw_cases");
  ASSERT_GE(ccw_cases.size(), 5000u);
  for (std::size_t i = 0; i < ccw_cases.size(); ++i) {
    const auto& row = ccw_cases[i];
    const Vec2 a = to_vec2(row.at("a"));
    const Vec2 b = to_vec2(row.at("b"));
    const Vec2 c = to_vec2(row.at("c"));
    ASSERT_EQ(predicates::ccw_exact(a, b, c), row.at("exact").get<int>())
        << "ccw_exact mismatch at index " << i;
    ASSERT_EQ(predicates::ccw_hybrid(a, b, c, 1e-12),
              row.at("hybrid").get<int>())
        << "ccw_hybrid mismatch at index " << i;
  }

  // 2. 2,500 segment intersection cases (general + collinear)
  const auto& seg_cases = data.at("seg_cases");
  ASSERT_GE(seg_cases.size(), 2500u);
  for (std::size_t i = 0; i < seg_cases.size(); ++i) {
    const auto& row = seg_cases[i];
    ASSERT_EQ(predicates::segment_intersect_exact(
                  to_vec2(row.at("a")), to_vec2(row.at("b")),
                  to_vec2(row.at("c")), to_vec2(row.at("d"))),
              row.at("hit").get<bool>())
        << "segment_intersect_exact mismatch at index " << i;
  }

  // 3. 1,022 point-in-polygon cases (concave, horizontal edges, vertices, near-boundary)
  std::vector<Vec2> poly;
  for (const auto& pt : data.at("pip_poly")) {
    poly.push_back(to_vec2(pt));
  }
  const auto& pip_cases = data.at("pip_cases");
  ASSERT_GE(pip_cases.size(), 1000u);
  for (std::size_t i = 0; i < pip_cases.size(); ++i) {
    const auto& row = pip_cases[i];
    ASSERT_EQ(predicates::point_in_polygon_exact(to_vec2(row.at("p")), poly),
              row.at("res").get<int>())
        << "point_in_polygon_exact mismatch at index " << i;
  }

  // 4. 2,000 3D plane-sign cases (general + near-coplanar + 1e6 scale)
  const auto& plane_cases = data.at("plane_cases");
  ASSERT_GE(plane_cases.size(), 2000u);
  for (std::size_t i = 0; i < plane_cases.size(); ++i) {
    const auto& row = plane_cases[i];
    ASSERT_EQ(predicates::plane_sign_exact(to_vec3(row.at("p")),
                                           to_vec3(row.at("o")),
                                           to_vec3(row.at("n"))),
              row.at("sign").get<int>())
        << "plane_sign_exact mismatch at index " << i;
  }
}

}  // namespace
