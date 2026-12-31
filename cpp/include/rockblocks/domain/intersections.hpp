#pragma once

#include <optional>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include <rockblocks/core/ids.hpp>
#include <rockblocks/core/math.hpp>
#include <rockblocks/domain/geometry.hpp>

namespace rockblocks {

struct IntersectionTrace {
  TraceId trace_id;
  Vec3 start_xyz;
  Vec3 end_xyz;
  std::vector<SurfaceId> surface_ids;
  std::optional<GeometryRef> geometry_ref;

  IntersectionTrace(
      TraceId id,
      Vec3 start,
      Vec3 end,
      std::vector<SurfaceId> surfaces,
      std::optional<GeometryRef> geometry = std::nullopt)
      : trace_id(id),
        start_xyz(std::move(start)),
        end_xyz(std::move(end)),
        surface_ids(std::move(surfaces)),
        geometry_ref(std::move(geometry)) {
    if (!is_finite(start_xyz) || !is_finite(end_xyz)) {
      throw std::invalid_argument(
          "IntersectionTrace coordinates must be finite");
    }
  }
};

struct PointContact {
  Vec3 xyz;
  std::vector<SurfaceId> surface_ids;
  std::optional<GeometryRef> geometry_ref;

  PointContact(
      Vec3 point,
      std::vector<SurfaceId> surfaces,
      std::optional<GeometryRef> geometry = std::nullopt)
      : xyz(std::move(point)),
        surface_ids(std::move(surfaces)),
        geometry_ref(std::move(geometry)) {
    if (!is_finite(xyz)) {
      throw std::invalid_argument("PointContact coordinates must be finite");
    }
  }
};

struct CoplanarOverlap {
  std::vector<SurfaceId> surface_ids;
  SurfaceRegion region;

  CoplanarOverlap(std::vector<SurfaceId> surfaces, SurfaceRegion overlap_region)
      : surface_ids(std::move(surfaces)),
        region(std::move(overlap_region)) {}
};

struct SurfaceIntersectionSet {
  std::vector<IntersectionTrace> traces;
  std::vector<PointContact> point_contacts;
  std::vector<CoplanarOverlap> coplanar_overlaps;
  std::string model_revision;

  SurfaceIntersectionSet(
      std::vector<IntersectionTrace> intersection_traces,
      std::vector<PointContact> contacts,
      std::vector<CoplanarOverlap> overlaps,
      std::string revision)
      : traces(std::move(intersection_traces)),
        point_contacts(std::move(contacts)),
        coplanar_overlaps(std::move(overlaps)),
        model_revision(std::move(revision)) {}
};

struct IntersectionEvent {
  Vec3 xyz;
  std::vector<SurfaceId> incident_surface_ids;
  std::vector<TraceId> incident_trace_ids;
  std::optional<GeometryRef> geometry_ref;

  IntersectionEvent(
      Vec3 point,
      std::vector<SurfaceId> surfaces,
      std::vector<TraceId> traces,
      std::optional<GeometryRef> geometry = std::nullopt)
      : xyz(std::move(point)),
        incident_surface_ids(std::move(surfaces)),
        incident_trace_ids(std::move(traces)),
        geometry_ref(std::move(geometry)) {
    if (!is_finite(xyz)) {
      throw std::invalid_argument(
          "IntersectionEvent coordinates must be finite");
    }
  }
};

struct TraceNetwork {
  std::vector<IntersectionTrace> traces;
  std::vector<IntersectionEvent> events;
  std::string model_revision;

  TraceNetwork(
      std::vector<IntersectionTrace> network_traces,
      std::vector<IntersectionEvent> network_events,
      std::string revision)
      : traces(std::move(network_traces)),
        events(std::move(network_events)),
        model_revision(std::move(revision)) {}
};

struct SurfaceClipResult {
  std::vector<SurfaceRegion> area_regions;
  std::vector<std::vector<Vec3>> line_contacts_xyz;
  std::vector<Vec3> point_contacts_xyz;

  SurfaceClipResult(
      std::vector<SurfaceRegion> regions,
      std::vector<std::vector<Vec3>> lines,
      std::vector<Vec3> points)
      : area_regions(std::move(regions)),
        line_contacts_xyz(std::move(lines)),
        point_contacts_xyz(std::move(points)) {
    for (const std::vector<Vec3>& line : line_contacts_xyz) {
      if (line.size() < 2) {
        throw std::invalid_argument(
            "Line contact must contain at least two points");
      }
      for (const Vec3& point : line) {
        if (!is_finite(point)) {
          throw std::invalid_argument(
              "Line contact coordinates must be finite");
        }
      }
    }
    for (const Vec3& point : point_contacts_xyz) {
      if (!is_finite(point)) {
        throw std::invalid_argument(
            "Point contact coordinates must be finite");
      }
    }
  }
};

}  // namespace rockblocks
