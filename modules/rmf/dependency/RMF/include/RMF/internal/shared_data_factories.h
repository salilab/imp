/**
 *  \file RMF/internal/shared_data_factories.h
 *  \brief Functions to create or read SharedData from files or buffers.
 *
 *  Copyright 2007-2022 IMP Inventors. All rights reserved.
 *
 */

#ifndef RMF_INTERNAL_SHARED_DATA_FACTORIES_H
#define RMF_INTERNAL_SHARED_DATA_FACTORIES_H

#include <memory>
#include <string>
#include <vector>

#include "RMF/BufferConstHandle.h"
#include "RMF/BufferHandle.h"
#include "RMF/config.h"
#include "RMF/internal/SharedData.h"
#include "SharedData.h"

namespace RMF {
class BufferConstHandle;
class BufferHandle;
namespace internal {
class SharedData;
}  // namespace internal
}  // namespace RMF

RMF_ENABLE_WARNINGS

namespace RMF {

namespace internal {

RMFEXPORT std::shared_ptr<SharedData> create_file(const std::string& name);
RMFEXPORT std::shared_ptr<SharedData> create_buffer(BufferHandle buffer);
RMFEXPORT std::shared_ptr<SharedData> read_file(const std::string& name);
RMFEXPORT std::shared_ptr<SharedData> read_buffer(BufferConstHandle buffer);

}  // namespace internal
} /* namespace RMF */

RMF_DISABLE_WARNINGS

#endif /* RMF_INTERNAL_SHARED_DATA_FACTORIES_H */
