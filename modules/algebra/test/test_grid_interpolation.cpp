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

// get_linearly_interpolated() should work, and agree, for grids of
// fixed and of runtime dimension
void test_linear_kd() {
  typedef GridD<2, DenseGridStorageD<2, double>, double> Grid2D;
  typedef GridD<-1, DenseGridStorageD<-1, double>, double> GridKD;
  Grid2D g2(1.0, BoundingBox2D(Vector2D(0., 0.), Vector2D(4., 4.)), 0.);
  GridKD gk(1.0, BoundingBoxKD(VectorKD(IMP::Floats(2, 0.)),
                               VectorKD(IMP::Floats(2, 4.))), 0.);
  for (Grid2D::Index i : g2.get_all_indexes()) {
    g2[i] = i[0] + 2. * i[1];
  }
  for (GridKD::Index i : gk.get_all_indexes()) {
    gk[i] = i[0] + 2. * i[1];
  }
  double pts[][2] = {{0.5, 0.5}, {1.2, 2.7}, {3.5, 1.0}, {2.0, 3.25}};
  for (const auto &p : pts) {
    double v2 = get_linearly_interpolated(g2, Vector2D(p[0], p[1]));
    IMP::Floats fk(p, p + 2);
    double vk = get_linearly_interpolated(gk, VectorKD(fk));
    double expected = (p[0] - .5) + 2. * (p[1] - .5);
    IMP_TEST_LESS_THAN(std::abs(v2 - expected), 1e-6);
    IMP_TEST_LESS_THAN(std::abs(vk - expected), 1e-6);
  }
}

// get_vertices() should give the same vertices, in the same order, for
// bounding boxes of fixed and of runtime dimension
void test_vertices_kd() {
  BoundingBox3D bb3(Vector3D(1, 2, 3), Vector3D(4, 5, 6));
  double c0[] = {1, 2, 3}, c1[] = {4, 5, 6};
  BoundingBoxKD bbk(VectorKD(IMP::Floats(c0, c0 + 3)),
                    VectorKD(IMP::Floats(c1, c1 + 3)));
  Vector3Ds v3 = get_vertices(bb3);
  IMP::Vector<VectorKD> vk = get_vertices(bbk);
  IMP_TEST_EQUAL(v3.size(), 8U);
  IMP_TEST_EQUAL(vk.size(), 8U);
  for (unsigned int i = 0; i < v3.size(); ++i) {
    for (unsigned int j = 0; j < 3; ++j) {
      IMP_TEST_EQUAL(v3[i][j], vk[i][j]);
    }
  }
}
}

int main(int argc, char *argv[]) {
  IMP::setup_from_argv(argc, argv, "Test grid interpolation");
  test_trilinear();
  test_linear_kd();
  test_vertices_kd();
  return EXIT_SUCCESS;
}
