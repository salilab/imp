/**
 *  \file test_avro2_seek.cpp
 *  \brief Test seeking backwards and forwards in Avro data files and buffers.
 *
 *  Copyright 2007-2026 IMP Inventors. All rights reserved.
 *
 */

#include <cstdlib>
#include <functional>
#include <iostream>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

#include "RMF/BufferConstHandle.h"
#include "RMF/internal/paths.h"
#include "avrocpp/api/Compiler.hh"
#include "avrocpp/api/DataFile.hh"
#include "avrocpp/api/Specific.hh"
#include "avrocpp/api/Stream.hh"
#include "avrocpp/api/ValidSchema.hh"
#include "backend/avro/memory_stream.h"

namespace {

const unsigned int NUM_RECORDS = 2000;

void check(bool cond, const std::string &msg) {
  if (!cond) {
    throw std::runtime_error(msg);
  }
}

std::string get_record(unsigned int i) {
  std::ostringstream oss;
  oss << "record " << i << " " << std::string(100, 'x');
  return oss.str();
}

internal_avro::ValidSchema get_string_schema() {
  return internal_avro::compileJsonSchemaFromString("\"string\"");
}

void write_records(internal_avro::DataFileWriter<std::string> &writer) {
  for (unsigned int i = 0; i < NUM_RECORDS; ++i) {
    writer.write(get_record(i));
  }
  writer.close();
}

typedef std::function<
    std::shared_ptr<internal_avro::DataFileReader<std::string> >()>
    ReaderFactory;

// Read every record in order, noting the start of the block containing each
std::vector<int64_t> get_block_starts(ReaderFactory factory) {
  std::shared_ptr<internal_avro::DataFileReader<std::string> > reader =
      factory();
  std::vector<int64_t> starts;
  std::string s;
  while (reader->read(s)) {
    check(s == get_record(starts.size()), "Wrong record read: " + s);
    starts.push_back(reader->previousSync());
  }
  check(starts.size() == NUM_RECORDS, "Wrong number of records");
  // Make sure the data span several blocks, so that we test seeking
  unsigned int nblocks = 1;
  for (unsigned int i = 1; i < starts.size(); ++i) {
    if (starts[i] != starts[i - 1]) ++nblocks;
  }
  check(nblocks >= 4, "Too few blocks to test seeking");
  return starts;
}

// Seek to the block containing the given record, and read up to it
void read_record(internal_avro::DataFileReader<std::string> &reader,
                 const std::vector<int64_t> &starts, unsigned int i) {
  reader.seek(starts[i]);
  check(reader.previousSync() == starts[i], "Seek to wrong place");
  unsigned int first = i;
  while (first > 0 && starts[first - 1] == starts[i]) --first;
  std::string s;
  for (unsigned int j = first; j <= i; ++j) {
    check(reader.read(s), "Unexpected end of data");
  }
  check(s == get_record(i), "Wrong record after seek: " + s);
}

void test_seek(ReaderFactory factory) {
  std::vector<int64_t> starts = get_block_starts(factory);
  std::shared_ptr<internal_avro::DataFileReader<std::string> > reader =
      factory();

  // Read to the end of the data, then seek backwards to every record
  std::string s;
  while (reader->read(s)) {
  }
  for (int i = NUM_RECORDS - 1; i >= 0; i -= 97) {
    read_record(*reader, starts, i);
  }
  // Seek to the very start after reading everything
  read_record(*reader, starts, 0);
  // Alternate between the end and the start of the data
  for (unsigned int i = 0; i < 10; ++i) {
    read_record(*reader, starts, NUM_RECORDS - 1 - i);
    read_record(*reader, starts, i);
  }
  // Read forward from a seek through to the end
  reader->seek(starts[0]);
  unsigned int n = 0;
  while (reader->read(s)) {
    check(s == get_record(n), "Wrong record reading after seek");
    ++n;
  }
  check(n == NUM_RECORDS, "Wrong number of records after seek");
}

void test_file(internal_avro::Codec codec) {
  std::string name =
      RMF::internal::get_unique_path() + "_avro2_seek.avro";
  {
    internal_avro::DataFileWriter<std::string> writer(
        name.c_str(), get_string_schema(), 16 * 1024, codec);
    write_records(writer);
  }
  test_seek([name]() {
    return std::make_shared<internal_avro::DataFileReader<std::string> >(
        name.c_str(), get_string_schema());
  });
}

void test_buffer(internal_avro::Codec codec) {
  std::unique_ptr<internal_avro::OutputStream> stream =
      internal_avro::memoryOutputStream();
  const internal_avro::OutputStream *stream_ptr = stream.get();
  internal_avro::DataFileWriter<std::string> writer(
      std::move(stream), get_string_schema(), 16 * 1024, codec);
  for (unsigned int i = 0; i < NUM_RECORDS; ++i) {
    writer.write(get_record(i));
  }
  writer.flush();
  // Get the stream's contents before close() destroys it
  std::shared_ptr<std::vector<uint8_t> > data =
      internal_avro::snapshot(*stream_ptr);
  writer.close();

  RMF::BufferConstHandle buffer(*data);
  test_seek([buffer]() {
    return std::make_shared<internal_avro::DataFileReader<std::string> >(
        RMF::avro2::get_buffer_input_stream(buffer), get_string_schema());
  });

  // Seeking outside the buffer should fail cleanly
  RMF::avro2::BufferSeekableInputStream bs(buffer);
  bool thrown = false;
  try {
    bs.seek(data->size() + 1);
  }
  catch (const internal_avro::Exception &) {
    thrown = true;
  }
  check(thrown, "Seeking past the end of a buffer should fail");
  bs.seek(data->size());
  const uint8_t *p;
  size_t len;
  check(!bs.next(&p, &len), "Expected end of buffer");
}
}  // namespace

int main(int, char **) {
  try {
    test_file(internal_avro::NULL_CODEC);
    test_file(internal_avro::DEFLATE_CODEC);
    test_buffer(internal_avro::NULL_CODEC);
    test_buffer(internal_avro::DEFLATE_CODEC);
  }
  catch (const std::exception &e) {
    std::cerr << "Test failed: " << e.what() << std::endl;
    return 1;
  }
  return 0;
}
