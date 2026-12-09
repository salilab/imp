/**
 *  \file RMF/internal/use.h
 *  \brief Helper to mark a variable as used, to suppress compiler warnings.
 *
 *  Copyright 2007-2022 IMP Inventors. All rights reserved.
 *
 */

#ifndef RMF_INTERNAL_USE_H
#define RMF_INTERNAL_USE_H

#include "RMF/config.h"

RMF_ENABLE_WARNINGS
namespace RMF {
namespace internal {

template <class T>
void use(T) {}

}  // namespace internal
} /* namespace RMF */
RMF_DISABLE_WARNINGS

#endif /* RMF_INTERNAL_USE_H */
