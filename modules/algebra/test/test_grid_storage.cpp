/**
 *  \file test_grid_storage.cpp
 *  \brief Test grid ranges and dense and sparse grid storage.
 *
 *  Copyright 2007-2026 IMP Inventors. All rights reserved.
 *
 */
#include <IMP/algebra/standard_grids.h>
#include <IMP/algebra/vector_generators.h>
#include <IMP/flags.h>
#include <IMP/test/test_macros.h>
#include <algorithm>

using namespace IMP::algebra;

int main(int argc, char *argv[]) {
  IMP::setup_from_argv(argc, argv, "Test grid storage.");
  {
    typedef UnboundedGridRangeD<4> UBGS;
    UBGS ubgs;
    int lb[] = {1, 2, 3, 4};
    int ub[] = {2, 4, 6, 8};
    ExtendedGridIndexD<4> elb(lb, lb + 4);
    ExtendedGridIndexD<4> eub(ub, ub + 4);
    std::cout << "eus " << elb << " " << eub << std::endl;
    IMP::Vector<ExtendedGridIndexD<4>> ids =
        ubgs.get_extended_indexes(elb, eub);
    for (unsigned int i = 0; i < ids.size(); ++i) {
      std::cout << ids[i] << "\n";
    }
    std::cout << ids.size() << std::endl;
    IMP_INTERNAL_CHECK(ids.size() == 2 * 3 * 4 * 5, "Sizes don't match");
  }
  {
    // Ranges that miss a non-3D bounded grid should be empty (and not
    // build a 3D index for the empty result)
    BoundedGridRangeD<2> r2(IMP::Ints(2, 4));
    IMP_TEST_EQUAL(r2.get_indexes(ExtendedGridIndexD<2>(10, 10),
                                  ExtendedGridIndexD<2>(12, 12)).size(), 0U);
    IMP_TEST_EQUAL(r2.get_indexes(ExtendedGridIndexD<2>(-5, -5),
                                  ExtendedGridIndexD<2>(-2, -2)).size(), 0U);
    IMP_TEST_EQUAL(r2.get_indexes(ExtendedGridIndexD<2>(1, 1),
                                  ExtendedGridIndexD<2>(2, 3)).size(), 6U);
    BoundedGridRangeD<4> r4(IMP::Ints(4, 4));
    IMP_TEST_EQUAL(r4.get_indexes(ExtendedGridIndexD<4>(10, 10, 10, 10),
                                  ExtendedGridIndexD<4>(12, 12, 12, 12))
                       .size(), 0U);
  }
  {
    // Index ranges on a 2D sparse grid; the upper bound is inclusive
    typedef SparseGridStorageD<2, int, UnboundedGridRangeD<2>> Sparse2D;
    typedef ExtendedGridIndexD<2> EI;
    Sparse2D s(0);
    s.add_voxel(EI(1, 1), 5);
    IMP_TEST_EQUAL(s.get_indexes(EI(1, 1), EI(1, 1)).size(), 1U);
    IMP_TEST_EQUAL(s.get_indexes(EI(0, 0), EI(2, 2)).size(), 1U);
    IMP_TEST_EQUAL(s.get_indexes(EI(2, 2), EI(3, 3)).size(), 0U);
    IMP_TEST_EQUAL(s.get_indexes(EI(2, 2), EI(1, 1)).size(), 0U);
  }
  {
    // Each voxel of a dense runtime-dimension grid has its own storage
    typedef DenseGridStorageD<-1, int> DenseKD;
    int counts[] = {3, 4, 2};
    DenseKD d(IMP::Ints(counts, counts + 3), 0);
    IMP::Vector<GridIndexD<-1>> all = d.get_all_indexes();
    IMP_TEST_EQUAL(all.size(), 24U);
    for (const GridIndexD<-1> &gi : all) {
      d[gi] = gi[0] + 10 * gi[1] + 100 * gi[2];
    }
    for (const GridIndexD<-1> &gi : all) {
      IMP_TEST_EQUAL(d[gi], gi[0] + 10 * gi[1] + 100 * gi[2]);
    }
    // Layout should match that of fixed-dimension grids (x fastest)
    int ijk[] = {2, 1, 1};
    GridIndexD<-1> gi(ijk, ijk + 3);
    IMP_TEST_EQUAL(d.get_raw_data()[2 + 3 * 1 + 3 * 4 * 1], 112);
    IMP_TEST_EQUAL(d[gi], 112);
  }
  return EXIT_SUCCESS;
}
