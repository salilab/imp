/**
 *  \file AttributeOptimizer.cpp
 *  \brief Base class for optimizers that act on individual attributes.
 *
 *  Copyright 2007-2026 IMP Inventors. All rights reserved.
 *
 */

#include "IMP/AttributeOptimizer.h"
IMPKERNEL_BEGIN_NAMESPACE

AttributeOptimizer::AttributeOptimizer(Model *m, std::string name)
    : Optimizer(m, name) {}

IMPKERNEL_END_NAMESPACE
