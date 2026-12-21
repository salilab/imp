/**
 *  \file test_exp.cpp
 *  \brief Test the fast approximation of the exponential function.
 *
 *  Copyright 2007-2026 IMP Inventors. All rights reserved.
 *
 */
#include <IMP/em/exp.h>
#include <IMP/flags.h>
#include <IMP/exception.h>
#include <cmath>

int main(int argc, char *argv[]) {
  IMP::setup_from_argv(argc, argv, "Test fast exponential.");

  // Should be close to the real exponential within the valid range
  for (float y = -50.f; y <= 0.f; y += 0.5f) {
    double expected = std::exp(static_cast<double>(y));
    IMP_ALWAYS_CHECK(std::abs(IMP::em::EXP(y) - expected) < 0.05 * expected,
                     "Inaccurate exponential of " << y, IMP::ValueException);
  }

  // Should never be NaN, negative, or large for very negative inputs
  for (float y = -2000.f; y <= -600.f; y += 0.25f) {
    double e = IMP::em::EXP(y);
    IMP_ALWAYS_CHECK(e >= 0. && e < 1e-200,
                     "Bad exponential of " << y << ": " << e,
                     IMP::ValueException);
  }
  return 0;
}
