/**
 *  \file backend/deprecated_hdf5/create.cpp
 *  \brief Factory to create and read files in the deprecated HDF5 format.
 *
 *  Copyright 2007-2022 IMP Inventors. All rights reserved.
 *
 */

#include "factory.h"

#include <memory>
#include <string>
#include <vector>

#include "../BackwardsIO.h"
#include "../IOFactory.h"
#include "HDF5SharedData.h"
#include "RMF/compiler_macros.h"

namespace RMF {
namespace backends {
struct IO;
}  // namespace backends
}  // namespace RMF

RMF_ENABLE_WARNINGS

namespace RMF {
namespace hdf5_backend {
namespace {

using MIO = backends::BackwardsIO<HDF5SharedData>;

struct HDF5Factory : public RMF::backends::IOFactory {
  virtual std::string get_file_extension() const override {
    return ".rmf-hdf5";
  }
  virtual std::shared_ptr<RMF::backends::IO> read_file(
      const std::string& name) const override {
    return std::make_shared<MIO>(name, false, true);
  }
  virtual std::shared_ptr<RMF::backends::IO> create_file(
      const std::string& name) const override {
    return std::make_shared<MIO>(name, true, false);
  }
  virtual ~HDF5Factory() = default;
};

}  // namespace
std::vector<std::shared_ptr<backends::IOFactory> > get_factories() {
  return std::vector<std::shared_ptr<backends::IOFactory> >(
      1, std::make_shared<HDF5Factory>());
}
}  // namespace avro_backend
}  // namespace RMF

RMF_DISABLE_WARNINGS
