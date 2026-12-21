/**
 *  \file ScoreAccumulator.cpp
 *  \brief Class for adding scores from restraints to the model.
 *
 *  Copyright 2007-2026 IMP Inventors. All rights reserved.
 *
 */

#include "IMP/ScoreAccumulator.h"
#include "IMP/Restraint.h"
#include "IMP/ScoringFunction.h"  // I don't understand why this is needed
IMPKERNEL_BEGIN_NAMESPACE
ScoreAccumulator::ScoreAccumulator(ScoreAccumulator o, const Restraint *r) {
  score_ = o.score_;
  weight_ = DerivativeAccumulator(o.weight_, r->get_weight());
  deriv_ = o.deriv_;
  abort_on_bad_ = o.abort_on_bad_;
  global_max_ = o.global_max_;
  if (weight_.get_weight() == 0) {
    local_max_ = NO_MAX;
  } else {
    local_max_ =
        std::min(o.local_max_ / weight_.get_weight(), r->get_maximum_score());
  }
}

IMPKERNEL_END_NAMESPACE
