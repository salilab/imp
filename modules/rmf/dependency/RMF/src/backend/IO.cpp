/**
 *  \file backend/IO.cpp
 *  \brief Choose the backend to use to create or read a file or buffer.
 *
 *  Copyright 2007-2022 IMP Inventors. All rights reserved.
 *
 */

#include <boost/algorithm/string/predicate.hpp>
#include <boost/filesystem/operations.hpp>
#include <algorithm>
#include <functional>
#include <vector>

#include "RMF/BufferConstHandle.h"
#include "RMF/BufferHandle.h"
#include "RMF/log.h"
#include "RMF/infrastructure_macros.h"
#include "avro/factory.h"
#include "backend/IO.h"
#include "backend/IOFactory.h"
#if RMF_HAS_DEPRECATED_BACKENDS
#include "deprecated_avro/factory.h"
#include "deprecated_hdf5/factory.h"
#endif

RMF_ENABLE_WARNINGS

namespace RMF {
namespace backends {
namespace {
RMF_LARGE_UNORDERED_MAP<std::string, BufferHandle> test_buffers;
struct GetFactories : public std::vector<std::shared_ptr<IOFactory> > {
  GetFactories() {
    std::vector<std::shared_ptr<IOFactory> > favro2 = avro2::get_factories();
    insert(end(), favro2.begin(), favro2.end());

#if RMF_HAS_DEPRECATED_BACKENDS
    std::vector<std::shared_ptr<IOFactory> > fhdf5 =
        hdf5_backend::get_factories();
    insert(end(), fhdf5.begin(), fhdf5.end());
    std::vector<std::shared_ptr<IOFactory> > favro =
        avro_backend::get_factories();
    insert(end(), favro.begin(), favro.end());
#endif
  }
} factories;
}

std::shared_ptr<IO> create_file(const std::string &name) {
  if (boost::filesystem::exists(name)) {
    unlink(name.c_str());
  }
  if (boost::algorithm::ends_with(name, "_rmf_test_buffer")) {
    test_buffers[name] = BufferHandle();
    return create_buffer(test_buffers.find(name)->second);
  } else {
    for(std::shared_ptr<IOFactory> f : factories) {
      if (!boost::algorithm::ends_with(name, f->get_file_extension())) continue;
      std::shared_ptr<IO> cur = f->create_file(name);
      if (cur) return cur;
    }
  }
  return std::shared_ptr<IO>();
}
std::shared_ptr<IO> create_buffer(BufferHandle buffer) {
  for(std::shared_ptr<IOFactory> f : factories) {
    std::shared_ptr<IO> cur = f->create_buffer(buffer);
    if (cur) return cur;
  }
  return std::shared_ptr<IO>();
}
std::shared_ptr<IO> read_file(const std::string &name) {
  if (boost::algorithm::ends_with(name, "_rmf_test_buffer")) {
    return read_buffer(test_buffers.find(name)->second);
  } else {
    for(std::shared_ptr<IOFactory> f : factories) {
      // if (!boost::algorithm::ends_with(name, f->get_file_extension()))
      // continue;
      try {
        std::shared_ptr<IO> cur = f->read_file(name);
        if (cur) return cur;
      }
      catch (const std::exception &e) {
        RMF_INFO("Exception: " << e.what());
      }
    }
  }
  return std::shared_ptr<IO>();
}
std::shared_ptr<IO> read_buffer(BufferConstHandle buffer) {
  for(std::shared_ptr<IOFactory> f : factories) {
    std::shared_ptr<IO> cur = f->read_buffer(buffer);
    if (cur) return cur;
  }
  return std::shared_ptr<IO>();
}
}
}

RMF_DISABLE_WARNINGS
