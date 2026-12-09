/**
 *  \file internal/shared_data_factories.cpp
 *  \brief Functions to create or read SharedData from files or buffers.
 *
 *  Copyright 2007-2022 IMP Inventors. All rights reserved.
 *
 */

#include <memory>
#include <string>

#include "RMF/BufferConstHandle.h"
#include "RMF/BufferHandle.h"
#include "RMF/compiler_macros.h"
#include "RMF/exceptions.h"
#include "RMF/internal/SharedData.h"
#include "RMF/internal/shared_data_factories.h"
#include "backend/IO.h"

RMF_ENABLE_WARNINGS

namespace RMF {
namespace internal {

std::shared_ptr<SharedData> create_file(const std::string& name) {
  std::shared_ptr<backends::IO> io = backends::create_file(name);
  if (!io) {
    RMF_THROW(Message("Can't create file") << File(name), IOException);
  }
  return std::make_shared<SharedData>(io, name, true, true);
}
std::shared_ptr<SharedData> create_buffer(BufferHandle buffer) {
  std::shared_ptr<backends::IO> io = backends::create_buffer(buffer);
  if (!io) {
    RMF_THROW(Message("Can't create buffer"), IOException);
  }
  return std::make_shared<SharedData>(io, "buffer", true, true);
}
std::shared_ptr<SharedData> read_file(const std::string& name) {
  std::shared_ptr<backends::IO> io = backends::read_file(name);
  if (!io) {
    RMF_THROW(Message("Can't read file") << File(name), IOException);
  }
  std::shared_ptr<SharedData> ret =
      std::make_shared<SharedData>(io, name, false, false);
  return ret;
}
std::shared_ptr<SharedData> read_buffer(BufferConstHandle buffer) {
  std::shared_ptr<backends::IO> io = backends::read_buffer(buffer);
  if (!io) {
    RMF_THROW(Message("Can't read buffer"), IOException);
  }
  std::shared_ptr<SharedData> ret =
      std::make_shared<SharedData>(io, "buffer", false, false);
  return ret;
}

}  // namespace internal
} /* namespace RMF */

RMF_DISABLE_WARNINGS
