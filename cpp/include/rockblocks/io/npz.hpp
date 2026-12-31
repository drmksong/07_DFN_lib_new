#pragma once

#include <zlib.h>

#include <algorithm>
#include <array>
#include <cctype>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <map>
#include <span>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

#include <rockblocks/core/config.hpp>

namespace rockblocks::io {

enum class NpyDType {
  Float64,
  Int64,
  UInt64,
  Int32,
  Float32,
};

ROCKBLOCKS_INLINE std::string_view npy_dtype_descr(NpyDType dtype) {
  switch (dtype) {
    case NpyDType::Float64:
      return "<f8";
    case NpyDType::Int64:
      return "<i8";
    case NpyDType::UInt64:
      return "<u8";
    case NpyDType::Int32:
      return "<i4";
    case NpyDType::Float32:
      return "<f4";
  }
  throw std::invalid_argument("Unsupported NpyDType");
}

ROCKBLOCKS_INLINE std::size_t npy_dtype_itemsize(NpyDType dtype) {
  switch (dtype) {
    case NpyDType::Float64:
    case NpyDType::Int64:
    case NpyDType::UInt64:
      return 8;
    case NpyDType::Int32:
    case NpyDType::Float32:
      return 4;
  }
  throw std::invalid_argument("Unsupported NpyDType");
}

ROCKBLOCKS_INLINE NpyDType parse_npy_dtype_descr(std::string_view descr) {
  if (descr == "<f8" || descr == "=f8" || descr == "f8") return NpyDType::Float64;
  if (descr == "<i8" || descr == "=i8" || descr == "i8") return NpyDType::Int64;
  if (descr == "<u8" || descr == "=u8" || descr == "u8") return NpyDType::UInt64;
  if (descr == "<i4" || descr == "=i4" || descr == "i4") return NpyDType::Int32;
  if (descr == "<f4" || descr == "=f4" || descr == "f4") return NpyDType::Float32;
  throw std::runtime_error("Unsupported NPY dtype descr: " + std::string(descr));
}

struct NpyArray {
  NpyDType dtype = NpyDType::Float64;
  std::vector<std::size_t> shape;
  std::vector<std::uint8_t> bytes;

  ROCKBLOCKS_INLINE std::size_t element_count() const {
    std::size_t count = 1;
    for (std::size_t dim : shape) {
      count *= dim;
    }
    return count;
  }

  ROCKBLOCKS_INLINE static NpyArray from_float64(
      std::span<const double> values,
      std::vector<std::size_t> array_shape) {
    NpyArray arr;
    arr.dtype = NpyDType::Float64;
    arr.shape = std::move(array_shape);
    if (arr.element_count() != values.size()) {
      throw std::invalid_argument("NpyArray shape does not match float64 size");
    }
    arr.bytes.resize(values.size() * sizeof(double));
    if (!values.empty()) {
      std::memcpy(arr.bytes.data(), values.data(), arr.bytes.size());
    }
    return arr;
  }

  ROCKBLOCKS_INLINE static NpyArray from_int64(
      std::span<const std::int64_t> values,
      std::vector<std::size_t> array_shape) {
    NpyArray arr;
    arr.dtype = NpyDType::Int64;
    arr.shape = std::move(array_shape);
    if (arr.element_count() != values.size()) {
      throw std::invalid_argument("NpyArray shape does not match int64 size");
    }
    arr.bytes.resize(values.size() * sizeof(std::int64_t));
    if (!values.empty()) {
      std::memcpy(arr.bytes.data(), values.data(), arr.bytes.size());
    }
    return arr;
  }

  ROCKBLOCKS_INLINE std::vector<double> as_float64() const {
    if (dtype != NpyDType::Float64) {
      throw std::runtime_error("NpyArray is not float64");
    }
    const std::size_t count = element_count();
    if (bytes.size() != count * sizeof(double)) {
      throw std::runtime_error("NpyArray float64 byte length mismatch");
    }
    std::vector<double> out(count);
    if (!out.empty()) {
      std::memcpy(out.data(), bytes.data(), bytes.size());
    }
    return out;
  }

  ROCKBLOCKS_INLINE std::vector<std::int64_t> as_int64() const {
    if (dtype != NpyDType::Int64) {
      throw std::runtime_error("NpyArray is not int64");
    }
    const std::size_t count = element_count();
    if (bytes.size() != count * sizeof(std::int64_t)) {
      throw std::runtime_error("NpyArray int64 byte length mismatch");
    }
    std::vector<std::int64_t> out(count);
    if (!out.empty()) {
      std::memcpy(out.data(), bytes.data(), bytes.size());
    }
    return out;
  }
};

namespace npz_detail {

ROCKBLOCKS_INLINE void append_u16(
    std::vector<std::uint8_t>& buf,
    std::uint16_t v) {
  buf.push_back(static_cast<std::uint8_t>(v & 0xffu));
  buf.push_back(static_cast<std::uint8_t>((v >> 8) & 0xffu));
}

ROCKBLOCKS_INLINE void append_u32(
    std::vector<std::uint8_t>& buf,
    std::uint32_t v) {
  buf.push_back(static_cast<std::uint8_t>(v & 0xffu));
  buf.push_back(static_cast<std::uint8_t>((v >> 8) & 0xffu));
  buf.push_back(static_cast<std::uint8_t>((v >> 16) & 0xffu));
  buf.push_back(static_cast<std::uint8_t>((v >> 24) & 0xffu));
}

ROCKBLOCKS_INLINE std::uint16_t read_u16(
    std::span<const std::uint8_t> buf,
    std::size_t offset) {
  if (offset + 2 > buf.size()) {
    throw std::runtime_error("Unexpected EOF reading uint16");
  }
  return static_cast<std::uint16_t>(
      static_cast<std::uint16_t>(buf[offset]) |
      (static_cast<std::uint16_t>(buf[offset + 1]) << 8));
}

ROCKBLOCKS_INLINE std::uint32_t read_u32(
    std::span<const std::uint8_t> buf,
    std::size_t offset) {
  if (offset + 4 > buf.size()) {
    throw std::runtime_error("Unexpected EOF reading uint32");
  }
  return static_cast<std::uint32_t>(buf[offset]) |
         (static_cast<std::uint32_t>(buf[offset + 1]) << 8) |
         (static_cast<std::uint32_t>(buf[offset + 2]) << 16) |
         (static_cast<std::uint32_t>(buf[offset + 3]) << 24);
}

ROCKBLOCKS_INLINE std::uint32_t compute_crc32(
    std::span<const std::uint8_t> data) {
  uLong crc = ::crc32(0L, Z_NULL, 0);
  if (!data.empty()) {
    crc = ::crc32(crc, data.data(), static_cast<uInt>(data.size()));
  }
  return static_cast<std::uint32_t>(crc);
}

ROCKBLOCKS_INLINE std::vector<std::uint8_t> deflate_raw(
    std::span<const std::uint8_t> input) {
  z_stream zs{};
  if (::deflateInit2(
          &zs,
          Z_DEFAULT_COMPRESSION,
          Z_DEFLATED,
          -MAX_WBITS,
          8,
          Z_DEFAULT_STRATEGY) != Z_OK) {
    throw std::runtime_error("zlib deflateInit2 failed");
  }
  std::vector<std::uint8_t> output;
  std::array<std::uint8_t, 16384> chunk{};
  zs.next_in = const_cast<Bytef*>(input.data());
  zs.avail_in = static_cast<uInt>(input.size());
  int ret = Z_OK;
  while (ret == Z_OK) {
    zs.next_out = chunk.data();
    zs.avail_out = static_cast<uInt>(chunk.size());
    ret = ::deflate(&zs, Z_FINISH);
    const std::size_t produced = chunk.size() - zs.avail_out;
    output.insert(output.end(), chunk.begin(), chunk.begin() + static_cast<std::ptrdiff_t>(produced));
  }
  ::deflateEnd(&zs);
  if (ret != Z_STREAM_END) {
    throw std::runtime_error("zlib deflate failed");
  }
  return output;
}

ROCKBLOCKS_INLINE std::vector<std::uint8_t> inflate_raw(
    std::span<const std::uint8_t> input,
    std::size_t expected_size) {
  if (expected_size == 0) {
    return {};
  }
  z_stream zs{};
  if (::inflateInit2(&zs, -MAX_WBITS) != Z_OK) {
    throw std::runtime_error("zlib inflateInit2 failed");
  }
  std::vector<std::uint8_t> output;
  output.reserve(expected_size);
  std::array<std::uint8_t, 16384> chunk{};
  zs.next_in = const_cast<Bytef*>(input.data());
  zs.avail_in = static_cast<uInt>(input.size());
  int ret = Z_OK;
  while (ret == Z_OK) {
    zs.next_out = chunk.data();
    zs.avail_out = static_cast<uInt>(chunk.size());
    ret = ::inflate(&zs, Z_NO_FLUSH);
    const std::size_t produced = chunk.size() - zs.avail_out;
    output.insert(output.end(), chunk.begin(), chunk.begin() + static_cast<std::ptrdiff_t>(produced));
  }
  ::inflateEnd(&zs);
  if (ret != Z_STREAM_END) {
    throw std::runtime_error("zlib inflate failed");
  }
  return output;
}

}  // namespace npz_detail

ROCKBLOCKS_INLINE std::vector<std::uint8_t> encode_npy(const NpyArray& array) {
  const std::size_t expected_bytes =
      array.element_count() * npy_dtype_itemsize(array.dtype);
  if (array.bytes.size() != expected_bytes) {
    throw std::invalid_argument("NpyArray byte buffer size does not match shape/dtype");
  }

  std::ostringstream shape_stream;
  shape_stream << "(";
  for (std::size_t i = 0; i < array.shape.size(); ++i) {
    if (i > 0) {
      shape_stream << ", ";
    }
    shape_stream << array.shape[i];
  }
  if (array.shape.size() == 1) {
    shape_stream << ",";
  }
  shape_stream << ")";

  std::string header = "{'descr': '" + std::string(npy_dtype_descr(array.dtype)) +
                       "', 'fortran_order': False, 'shape': " +
                       shape_stream.str() + ", }";
  // Pad with spaces and trailing newline so (10 + header_len) % 64 == 0.
  const std::size_t unpadded = 10 + header.size() + 1;
  const std::size_t padding = (64 - (unpadded % 64)) % 64;
  header.append(padding, ' ');
  header.push_back('\n');

  std::vector<std::uint8_t> out;
  out.reserve(10 + header.size() + array.bytes.size());
  out.push_back(0x93u);
  out.push_back('N');
  out.push_back('U');
  out.push_back('M');
  out.push_back('P');
  out.push_back('Y');
  out.push_back(1);
  out.push_back(0);
  npz_detail::append_u16(out, static_cast<std::uint16_t>(header.size()));
  out.insert(out.end(), header.begin(), header.end());
  out.insert(out.end(), array.bytes.begin(), array.bytes.end());
  return out;
}

ROCKBLOCKS_INLINE NpyArray decode_npy(std::span<const std::uint8_t> data) {
  if (data.size() < 10 ||
      data[0] != 0x93u || data[1] != 'N' || data[2] != 'U' ||
      data[3] != 'M' || data[4] != 'P' || data[5] != 'Y') {
    throw std::runtime_error("Invalid NPY magic header");
  }
  const std::uint8_t major = data[6];
  std::size_t header_len = 0;
  std::size_t header_offset = 0;
  if (major == 1) {
    header_len = npz_detail::read_u16(data, 8);
    header_offset = 10;
  } else if (major == 2 || major == 3) {
    header_len = npz_detail::read_u32(data, 8);
    header_offset = 12;
  } else {
    throw std::runtime_error("Unsupported NPY version");
  }
  if (header_offset + header_len > data.size()) {
    throw std::runtime_error("Truncated NPY header");
  }
  const std::string header(
      reinterpret_cast<const char*>(data.data() + header_offset),
      header_len);

  // Extract 'descr'
  const auto descr_key = header.find("'descr'");
  if (descr_key == std::string::npos) {
    throw std::runtime_error("NPY header missing descr");
  }
  const auto colon_d = header.find(':', descr_key);
  const auto q1 = header.find_first_of("'\"", colon_d);
  if (q1 == std::string::npos) {
    throw std::runtime_error("Malformed NPY descr");
  }
  const auto q2 = header.find(header[q1], q1 + 1);
  if (q2 == std::string::npos) {
    throw std::runtime_error("Malformed NPY descr closing quote");
  }
  const std::string descr = header.substr(q1 + 1, q2 - q1 - 1);
  const NpyDType dtype = parse_npy_dtype_descr(descr);

  // Check fortran_order
  const auto fortran_key = header.find("'fortran_order'");
  if (fortran_key != std::string::npos) {
    const auto true_pos = header.find("True", fortran_key);
    const auto false_pos = header.find("False", fortran_key);
    if (true_pos != std::string::npos &&
        (false_pos == std::string::npos || true_pos < false_pos)) {
      throw std::runtime_error("Fortran-order NPY arrays are unsupported");
    }
  }

  // Extract 'shape'
  const auto shape_key = header.find("'shape'");
  if (shape_key == std::string::npos) {
    throw std::runtime_error("NPY header missing shape");
  }
  const auto lparen = header.find('(', shape_key);
  const auto rparen = header.find(')', lparen);
  if (lparen == std::string::npos || rparen == std::string::npos) {
    throw std::runtime_error("Malformed NPY shape");
  }
  const std::string shape_str = header.substr(lparen + 1, rparen - lparen - 1);
  std::vector<std::size_t> shape;
  std::size_t pos = 0;
  while (pos < shape_str.size()) {
    while (pos < shape_str.size() &&
           (std::isspace(static_cast<unsigned char>(shape_str[pos])) ||
            shape_str[pos] == ',')) {
      ++pos;
    }
    if (pos >= shape_str.size()) {
      break;
    }
    std::size_t end = pos;
    while (end < shape_str.size() &&
           std::isdigit(static_cast<unsigned char>(shape_str[end]))) {
      ++end;
    }
    if (end == pos) {
      throw std::runtime_error("Invalid integer in NPY shape");
    }
    shape.push_back(static_cast<std::size_t>(std::stoull(shape_str.substr(pos, end - pos))));
    pos = end;
  }

  const std::size_t payload_offset = header_offset + header_len;
  const std::size_t payload_size = data.size() - payload_offset;
  NpyArray result;
  result.dtype = dtype;
  result.shape = std::move(shape);
  const std::size_t expected =
      result.element_count() * npy_dtype_itemsize(result.dtype);
  if (payload_size != expected) {
    throw std::runtime_error("NPY payload byte count does not match shape");
  }
  result.bytes.assign(
      data.begin() + static_cast<std::ptrdiff_t>(payload_offset),
      data.end());
  return result;
}

ROCKBLOCKS_INLINE void write_npz(
    const std::filesystem::path& path,
    const std::map<std::string, NpyArray>& arrays,
    bool compress = false) {
  struct CentralEntry {
    std::string filename;
    std::uint16_t method;
    std::uint32_t crc;
    std::uint32_t comp_size;
    std::uint32_t uncomp_size;
    std::uint32_t local_offset;
  };

  std::vector<std::uint8_t> archive;
  std::vector<CentralEntry> central;
  central.reserve(arrays.size());

  for (const auto& [name, arr] : arrays) {
    std::string filename = name;
    if (filename.size() < 4 ||
        filename.substr(filename.size() - 4) != ".npy") {
      filename += ".npy";
    }
    const std::vector<std::uint8_t> raw = encode_npy(arr);
    const std::uint32_t crc = npz_detail::compute_crc32(raw);
    std::uint16_t method = 0;
    std::vector<std::uint8_t> payload;
    if (compress && !raw.empty()) {
      method = 8;
      payload = npz_detail::deflate_raw(raw);
    } else {
      payload = raw;
    }

    const auto local_offset = static_cast<std::uint32_t>(archive.size());
    const auto comp_size = static_cast<std::uint32_t>(payload.size());
    const auto uncomp_size = static_cast<std::uint32_t>(raw.size());

    // Local file header
    npz_detail::append_u32(archive, 0x04034b50u);
    npz_detail::append_u16(archive, 20);  // version needed
    npz_detail::append_u16(archive, 0);   // flags
    npz_detail::append_u16(archive, method);
    npz_detail::append_u16(archive, 0);   // mod time
    npz_detail::append_u16(archive, 0);   // mod date
    npz_detail::append_u32(archive, crc);
    npz_detail::append_u32(archive, comp_size);
    npz_detail::append_u32(archive, uncomp_size);
    npz_detail::append_u16(archive, static_cast<std::uint16_t>(filename.size()));
    npz_detail::append_u16(archive, 0);   // extra field length
    archive.insert(archive.end(), filename.begin(), filename.end());
    archive.insert(archive.end(), payload.begin(), payload.end());

    central.push_back(
        {std::move(filename), method, crc, comp_size, uncomp_size, local_offset});
  }

  const auto cd_offset = static_cast<std::uint32_t>(archive.size());
  for (const CentralEntry& entry : central) {
    npz_detail::append_u32(archive, 0x02014b50u);
    npz_detail::append_u16(archive, 20);  // version made by
    npz_detail::append_u16(archive, 20);  // version needed
    npz_detail::append_u16(archive, 0);   // flags
    npz_detail::append_u16(archive, entry.method);
    npz_detail::append_u16(archive, 0);   // mod time
    npz_detail::append_u16(archive, 0);   // mod date
    npz_detail::append_u32(archive, entry.crc);
    npz_detail::append_u32(archive, entry.comp_size);
    npz_detail::append_u32(archive, entry.uncomp_size);
    npz_detail::append_u16(archive, static_cast<std::uint16_t>(entry.filename.size()));
    npz_detail::append_u16(archive, 0);   // extra
    npz_detail::append_u16(archive, 0);   // comment
    npz_detail::append_u16(archive, 0);   // disk number
    npz_detail::append_u16(archive, 0);   // internal attrs
    npz_detail::append_u32(archive, 0);   // external attrs
    npz_detail::append_u32(archive, entry.local_offset);
    archive.insert(archive.end(), entry.filename.begin(), entry.filename.end());
  }
  const auto cd_size = static_cast<std::uint32_t>(archive.size() - cd_offset);

  // End of Central Directory (EOCD)
  npz_detail::append_u32(archive, 0x06054b50u);
  npz_detail::append_u16(archive, 0);
  npz_detail::append_u16(archive, 0);
  npz_detail::append_u16(archive, static_cast<std::uint16_t>(central.size()));
  npz_detail::append_u16(archive, static_cast<std::uint16_t>(central.size()));
  npz_detail::append_u32(archive, cd_size);
  npz_detail::append_u32(archive, cd_offset);
  npz_detail::append_u16(archive, 0);

  std::ofstream out(path, std::ios::binary | std::ios::trunc);
  if (!out) {
    throw std::runtime_error("Cannot open NPZ for writing: " + path.string());
  }
  out.write(
      reinterpret_cast<const char*>(archive.data()),
      static_cast<std::streamsize>(archive.size()));
  if (!out) {
    throw std::runtime_error("Failed writing NPZ: " + path.string());
  }
}

ROCKBLOCKS_INLINE std::map<std::string, NpyArray> read_npz(
    const std::filesystem::path& path) {
  std::ifstream in(path, std::ios::binary | std::ios::ate);
  if (!in) {
    throw std::runtime_error("Cannot open NPZ for reading: " + path.string());
  }
  const auto size = static_cast<std::size_t>(in.tellg());
  in.seekg(0, std::ios::beg);
  std::vector<std::uint8_t> buf(size);
  if (size > 0 &&
      !in.read(reinterpret_cast<char*>(buf.data()), static_cast<std::streamsize>(size))) {
    throw std::runtime_error("Failed reading NPZ file: " + path.string());
  }
  const std::span<const std::uint8_t> span(buf);

  if (size < 22) {
    throw std::runtime_error("NPZ file too small to be a valid ZIP archive");
  }
  // Locate EOCD signature scanning backward.
  std::size_t eocd_pos = size;
  const std::size_t min_pos = size > 65557 ? size - 65557 : 0;
  for (std::size_t pos = size - 22;; --pos) {
    if (npz_detail::read_u32(span, pos) == 0x06054b50u) {
      eocd_pos = pos;
      break;
    }
    if (pos == min_pos) {
      break;
    }
  }
  if (eocd_pos == size) {
    throw std::runtime_error("NPZ ZIP EOCD signature not found");
  }

  const std::uint16_t entry_count = npz_detail::read_u16(span, eocd_pos + 10);
  const std::uint32_t cd_offset = npz_detail::read_u32(span, eocd_pos + 16);

  std::map<std::string, NpyArray> result;
  std::size_t pos = cd_offset;
  for (std::uint16_t i = 0; i < entry_count; ++i) {
    if (npz_detail::read_u32(span, pos) != 0x02014b50u) {
      throw std::runtime_error("Invalid ZIP central directory entry signature");
    }
    const std::uint16_t method = npz_detail::read_u16(span, pos + 10);
    const std::uint32_t crc = npz_detail::read_u32(span, pos + 16);
    const std::uint32_t comp_size = npz_detail::read_u32(span, pos + 20);
    const std::uint32_t uncomp_size = npz_detail::read_u32(span, pos + 24);
    const std::uint16_t name_len = npz_detail::read_u16(span, pos + 28);
    const std::uint16_t extra_len = npz_detail::read_u16(span, pos + 30);
    const std::uint16_t comment_len = npz_detail::read_u16(span, pos + 32);
    const std::uint32_t local_offset = npz_detail::read_u32(span, pos + 42);

    if (pos + 46 + name_len + extra_len + comment_len > size) {
      throw std::runtime_error("Truncated ZIP central directory entry");
    }
    std::string filename(
        reinterpret_cast<const char*>(buf.data() + pos + 46),
        name_len);
    pos += 46 + name_len + extra_len + comment_len;

    if (npz_detail::read_u32(span, local_offset) != 0x04034b50u) {
      throw std::runtime_error("Invalid ZIP local file header signature");
    }
    const std::uint16_t local_name_len = npz_detail::read_u16(span, local_offset + 26);
    const std::uint16_t local_extra_len = npz_detail::read_u16(span, local_offset + 28);
    const std::size_t data_offset =
        static_cast<std::size_t>(local_offset) + 30 + local_name_len + local_extra_len;
    if (data_offset + comp_size > size) {
      throw std::runtime_error("Truncated ZIP entry payload");
    }
    const std::span<const std::uint8_t> comp_span(buf.data() + data_offset, comp_size);

    std::vector<std::uint8_t> uncompressed;
    if (method == 0) {
      uncompressed.assign(comp_span.begin(), comp_span.end());
    } else if (method == 8) {
      uncompressed = npz_detail::inflate_raw(comp_span, uncomp_size);
    } else {
      throw std::runtime_error(
          "Unsupported ZIP compression method: " + std::to_string(method));
    }
    if (uncompressed.size() != uncomp_size) {
      throw std::runtime_error("ZIP uncompressed size mismatch");
    }
    if (npz_detail::compute_crc32(uncompressed) != crc) {
      throw std::runtime_error("ZIP CRC-32 mismatch for entry " + filename);
    }

    if (filename.size() >= 4 &&
        filename.substr(filename.size() - 4) == ".npy") {
      std::string key = filename.substr(0, filename.size() - 4);
      result.emplace(std::move(key), decode_npy(uncompressed));
    }
  }
  return result;
}

}  // namespace rockblocks::io
