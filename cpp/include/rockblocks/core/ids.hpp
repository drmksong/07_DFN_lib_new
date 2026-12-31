#pragma once

#include <cstdint>
#include <string>

namespace rockblocks {

using SourceId = std::string;
using GeometryRef = std::string;

using SurfaceId = std::int64_t;
using TraceId = std::int64_t;
using VertexId = std::int64_t;
using EdgeId = std::int64_t;
using FaceId = std::int64_t;
using FaceUseId = std::int64_t;
using ShellId = std::int64_t;
using BlockId = std::int64_t;

}  // namespace rockblocks
