/**
 *  \file backend/avro/traits.h
 *  \brief Traits for reading and writing Avro2 files and buffers.
 *
 *  Copyright 2007-2026 IMP Inventors. All rights reserved.
 *
 */

#ifndef RMF_AVRO2_TRAITS_H
#define RMF_AVRO2_TRAITS_H

#include "RMF/BufferConstHandle.h"
#include "RMF/BufferHandle.h"
#include "RMF/compiler_macros.h"
#include "RMF/log.h"
#include "avrocpp/api/Compiler.hh"
#include "data_file.h"
#include "generated/embed_jsons.h"
#include "memory_stream.h"
#include <memory>

RMF_ENABLE_WARNINGS

namespace RMF {
namespace avro2 {

//! Check that data written with one schema can be read with another.
/** Throw an IOException if any record in the reader's schema has a field
    that is missing from the corresponding writer's record.

    RMF uses this to detect data written in an older format (which is
    then converted, or read by a different backend). Avro 1.7 always threw
    an exception in this case. Newer Avro instead tries to fill in such
    fields from default values (which RMF's schemas do not provide), and
    can crash.
 */
RMFEXPORT void check_schema_compatible(
    const internal_avro::ValidSchema &writer,
    const internal_avro::ValidSchema &reader);

//! Make a reader for an Avro data file, checking its schema first.
template <class T>
std::shared_ptr<internal_avro::DataFileReader<T> > make_checked_reader(
    std::unique_ptr<internal_avro::DataFileReaderBase> base,
    const internal_avro::ValidSchema &schema) {
  check_schema_compatible(base->dataSchema(), schema);
  return std::make_shared<internal_avro::DataFileReader<T> >(std::move(base),
                                                             schema);
}

namespace {
internal_avro::ValidSchema get_schema() {
  static internal_avro::ValidSchema s =
      internal_avro::compileJsonSchemaFromString(data_avro::frame_json);
  return s;
}
}

struct FileWriterTraitsBase {
  std::shared_ptr<internal_avro::DataFileWriterBase> writer_;
  std::string path_;
  FileWriterTraitsBase(std::string path) : path_(path) {}
  template <class T>
  void write(const T &t) {
    RMF_INFO("Writing to file");
    avro2::write(writer_.get(), t);
  }
  void flush() {
    if (writer_) {
      RMF_INFO("Flushing file");
      writer_->flush();
    }
  }
  void load_frame(const FileData &, FrameID, FrameID, Frame &frame) {
    frame = Frame();
  }
  void load_file_data(FileData &fd) { clear(fd); }
  ~FileWriterTraitsBase() { flush(); }
};

template <class Base>
struct ReaderTraits {
  Base base_file_data_, base_frame_;
  std::shared_ptr<internal_avro::DataFileReader<Frame> > reader_;

  template <class T>
  ReaderTraits(T path)
      : base_file_data_(path), base_frame_(path) {}
  template <class T>
  void write(const T &) {}
  void load_frame(const FileData &file_data, FrameID old_frame, FrameID id,
                  Frame &frame) {
    RMF_INFO("Loading frame " << id);

    RMF_INTERNAL_CHECK(file_data.frame_block_offsets.find(id) !=
                           file_data.frame_block_offsets.end(),
                       "No such frame found");

    // Position of the start of the data block containing the frame
    int64_t offset = file_data.frame_block_offsets.find(id)->second;

    // If the reader has just read old_frame, and the new frame follows it
    // in the same block, we can simply continue reading from the current
    // position. Otherwise, seek (backwards or forwards) to the block.
    bool seek_needed = !reader_ || old_frame == FrameID() || id <= old_frame ||
                       reader_->previousSync() != offset;
    if (!reader_) {
      RMF_INFO("Creating new reader");
      reader_ = base_frame_.template get_reader<Frame>();
    }
    if (seek_needed) {
      RMF_INFO("Seeking to " << offset << " from "
                             << reader_->previousSync());
      try {
        reader_->seek(offset);
      }
      catch (const std::exception &e) {
        // Should not happen, since both our file and buffer streams are
        // seekable; fall back to reading from the start
        RMF_INFO("Seeking failed: " << e.what());
        reader_ = base_frame_.template get_reader<Frame>();
      }
    }
    avro2::load_frame(id, *reader_, frame);
  }
  void load_file_data(FileData &fd) {
    RMF_INFO("Loading file data");
    std::shared_ptr<internal_avro::DataFileReader<FileData> > reader =
        base_file_data_.template get_reader<FileData>();
    avro2::load_file_data(*reader, fd);
  }
  void flush() {}
};

template <bool ZIP>
struct FileWriterTraits : public FileWriterTraitsBase {
  FileWriterTraits(std::string path) : FileWriterTraitsBase(path) {
    writer_.reset(new internal_avro::DataFileWriterBase(
        path_.c_str(),
        internal_avro::compileJsonSchemaFromString(RMF::data_avro::frame_json),
        16 * 1024,
        ZIP ? internal_avro::DEFLATE_CODEC : internal_avro::NULL_CODEC));
  }
};

struct FileReaderBase {
  std::string path_;

  FileReaderBase(std::string path) : path_(path) { get_reader<Frame>(); }
  template <class T>
  std::shared_ptr<internal_avro::DataFileReader<T> > get_reader() {
    return make_checked_reader<T>(
        std::unique_ptr<internal_avro::DataFileReaderBase>(
            new internal_avro::DataFileReaderBase(path_.c_str())),
        get_schema());
  }
};

RMFEXPORT void flush_buffer(internal_avro::DataFileWriterBase &writer,
                            const internal_avro::OutputStream &stream,
                            BufferHandle buffer);

struct BufferWriterTraits {
  std::shared_ptr<internal_avro::DataFileWriterBase> writer_;
  BufferHandle buffer_;
  // The memory stream the writer writes to; owned by writer_
  const internal_avro::OutputStream *stream_;
  BufferWriterTraits(BufferHandle buffer) : buffer_(buffer) {
    std::unique_ptr<internal_avro::OutputStream> stream =
        internal_avro::memoryOutputStream();
    stream_ = stream.get();
    writer_ = std::make_shared<internal_avro::DataFileWriterBase>(
        std::move(stream),
        internal_avro::compileJsonSchemaFromString(RMF::data_avro::frame_json),
        16 * 1024, internal_avro::DEFLATE_CODEC);
  }
  template <class T>
  void write(const T &t) {
    RMF_INFO("Writing to buffer");
    avro2::write(writer_.get(), t);
  }
  void flush() { flush_buffer(*writer_, *stream_, buffer_); }
  void load_frame(const FileData &, FrameID, FrameID, Frame &fr) {
    fr = Frame();
  }
  void load_file_data(FileData &fd) { clear(fd); }
  ~BufferWriterTraits() { flush(); }
};

RMFEXPORT BufferConstHandle
    try_convert(BufferConstHandle in, std::string message);

struct BufferReaderBase {
  BufferConstHandle buffer_;
  BufferReaderBase(BufferConstHandle buffer) : buffer_(buffer) {
    try {
      get_reader<Frame>();
    }
    catch (const std::exception &e) {
      buffer_ = try_convert(buffer_, e.what());
    }
  }
  template <class T>
  std::shared_ptr<internal_avro::DataFileReader<T> > get_reader() {
    return make_checked_reader<T>(
        std::unique_ptr<internal_avro::DataFileReaderBase>(
            new internal_avro::DataFileReaderBase(
                get_buffer_input_stream(buffer_))),
        get_schema());
  }
};
}
}

RMF_DISABLE_WARNINGS
#endif /* RMF_AVRO2_TRAITS_H */
