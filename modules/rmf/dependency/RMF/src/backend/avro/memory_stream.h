/**
 *  \file backend/avro/memory_stream.h
 *  \brief A seekable Avro input stream that reads from an RMF buffer.
 *
 *  Copyright 2007-2026 IMP Inventors. All rights reserved.
 *
 */

#ifndef RMF_AVRO2_MEMORY_STREAM_H
#define RMF_AVRO2_MEMORY_STREAM_H

#include "RMF/BufferConstHandle.h"
#include "RMF/config.h"
#include "avrocpp/api/Exception.hh"
#include "avrocpp/api/Stream.hh"
#include <algorithm>
#include <memory>

RMF_ENABLE_WARNINGS

namespace RMF {
namespace avro2 {

//! Read Avro data from an in-memory RMF buffer.
/** Unlike the stream returned by internal_avro::memoryInputStream(), this
    supports seeking, so that frames can be read from a buffer in any order.
    The stream holds a reference to the buffer, so that it remains valid for
    the lifetime of the stream. */
class BufferSeekableInputStream : public internal_avro::SeekableInputStream {
  BufferConstHandle buffer_;
  const uint8_t *data_;
  size_t size_;
  size_t pos_;

 public:
  explicit BufferSeekableInputStream(BufferConstHandle buffer)
      : buffer_(buffer),
        data_(buffer.get_uint8_t().first),
        size_(buffer.get_uint8_t().second),
        pos_(0) {}

  bool next(const uint8_t **data, size_t *len) override {
    if (pos_ == size_) {
      return false;
    }
    *data = data_ + pos_;
    *len = size_ - pos_;
    pos_ = size_;
    return true;
  }

  void backup(size_t len) override { pos_ -= len; }

  void skip(size_t len) override { pos_ += std::min(len, size_ - pos_); }

  size_t byteCount() const override { return pos_; }

  void seek(int64_t position) override {
    if (position < 0 || static_cast<uint64_t>(position) > size_) {
      throw internal_avro::Exception("Cannot seek outside of RMF buffer");
    }
    pos_ = static_cast<size_t>(position);
  }
};

inline std::unique_ptr<internal_avro::SeekableInputStream>
    get_buffer_input_stream(BufferConstHandle buffer) {
  return std::unique_ptr<internal_avro::SeekableInputStream>(
      new BufferSeekableInputStream(buffer));
}

}  // namespace avro2
}  // namespace RMF

RMF_DISABLE_WARNINGS

#endif /* RMF_AVRO2_MEMORY_STREAM_H */
