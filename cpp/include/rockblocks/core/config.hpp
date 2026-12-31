#pragma once

#include <string_view>

namespace rockblocks {

#ifndef ROCKBLOCKS_HEADER_ONLY
#define ROCKBLOCKS_HEADER_ONLY 1
#endif

#if ROCKBLOCKS_HEADER_ONLY
#define ROCKBLOCKS_INLINE inline
#else
#define ROCKBLOCKS_INLINE
#endif

constexpr int kVersionMajor = 0;
constexpr int kVersionMinor = 1;
constexpr int kVersionPatch = 0;
inline constexpr std::string_view kBundleSchemaVersion = "p4.v1";

}  // namespace rockblocks
