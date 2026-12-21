/**
 *  \file CoordinateTransformer.cpp
 *  \brief Implementation of transforming coordinates into the global reference frame.
 *
 *  Copyright 2007-2022 IMP Inventors. All rights reserved.
 *
 */

#include "RMF/CoordinateTransformer.h"
#include "RMF/compiler_macros.h"
#include "RMF/decorator/physics.h"

RMF_ENABLE_WARNINGS

namespace RMF {
CoordinateTransformer::CoordinateTransformer(CoordinateTransformer base,
                                             decorator::ReferenceFrameConst rb)
    : transform_(base.transform_,
                 internal::Transform(internal::Rotation(rb.get_rotation()),
                                     rb.get_translation())) {}
}

RMF_DISABLE_WARNINGS
