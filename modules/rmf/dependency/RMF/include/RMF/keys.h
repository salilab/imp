/**
 *  \file RMF/keys.h
 *  \brief The various key types used to identify attributes.
 *
 *  Copyright 2007-2022 IMP Inventors. All rights reserved.
 *
 */

#ifndef RMF_KEYS_H
#define RMF_KEYS_H

#include "RMF/config.h"
#include "ID.h"
#include "traits.h"
#include "infrastructure_macros.h"

RMF_ENABLE_WARNINGS

namespace RMF {

#define RMF_DECLARE_KEY(TT, UCName)          \
  /** Identify a value stored for a node. */ \
  typedef ID<UCName##Tag> UCName##Key;       \
  /** A list of identifiers. */              \
  typedef std::vector<UCName##Key> UCName##Keys;

/** \name Key types
    RMF files support storing a variety of different types of data. These
    include
    - IntKey: store an arbitrary integer as a 64 bit integer
    - FloatKey: store an arbitrary floating point number as a `float`
    - StringKey: store an arbitrary length string
    - Vector3Key, Vector4Key: store a fixed-length vector of 3 or 4 `float`s
    - IntsKey, FloatsKey, StringsKey, Vector3sKey: store a list of
      any of the above
    @{
 */
RMF_FOREACH_TYPE(RMF_DECLARE_KEY);
/** @} */

} /* namespace RMF */

RMF_DISABLE_WARNINGS

#endif /* RMF_KEYS_H */
