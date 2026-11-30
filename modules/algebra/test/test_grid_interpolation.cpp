/**
 *  \file test_grid_interpolation.cpp
 *  \brief Test interpolation of values on grids.
 *
 *  Copyright 2007-2026 IMP Inventors. All rights reserved.
 *
 */
#include <IMP/algebra/grid_utility.h>
#include <IMP/algebra/standard_grids.h>
#include <IMP/test/test_macros.h>
#include <IMP/flags.h>
#include <cmath>

using namespace IMP::algebra;

namespace {
void test_trilinear() {
  // 4x4x4 grid of unit voxels; each voxel holds its x index, so the
  // interpolated value at x (in the interior) should be x - 0.5
  BoundingBox3D bb(Vector3D(0, 0, 0), Vector3D(4, 4, 4));
  DenseGrid3D<double> g(1.0, bb, 0.0);
  for (DenseGrid3D<double>::Index i : g.get_all_indexes()) {
    g[i] = i[0];
  }
  const double outside = -100.;
  double xs[] = {0.5, 1.0, 1.5, 2.25, 3.0, 3.49};
  for (double x : xs) {
    double v = get_trilinearly_interpolated(g, Vector3D(x, 1.7, 2.2), outside);
    IMP_TEST_LESS_THAN(std::abs(v - (x - 0.5)), 1e-6);
  }
  // Points closer to the edge than a voxel center are outside
  IMP_TEST_EQUAL(get_trilinearly_interpolated(g, Vector3D(0.4, 1.5, 1.5),
                                              outside), outside);
  IMP_TEST_EQUAL(get_trilinearly_interpolated(g, Vector3D(3.5, 1.5, 1.5),
                                              outside), outside);
}
}

int main(int argc, char *argv[]) {
  IMP::setup_from_argv(argc, argv, "Test grid interpolation");
  test_trilinear();
  return EXIT_SUCCESS;
}
