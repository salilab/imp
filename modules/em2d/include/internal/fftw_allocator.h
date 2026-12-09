/**
 *  \file IMP/em2d/internal/fftw_allocator.h
 *  \brief Allocator for arrays passed to FFTW
 *  Copyright 2007-2026 IMP Inventors. All rights reserved.
*/

#ifndef IMPEM2D_INTERNAL_FFTW_ALLOCATOR_H
#define IMPEM2D_INTERNAL_FFTW_ALLOCATOR_H

#include <IMP/em2d/em2d_config.h>
#include <cstddef>
#include <new>

IMPEM2D_BEGIN_INTERNAL_NAMESPACE

//! Allocate memory with fftw_malloc(); throws std::bad_alloc on failure
IMPEM2DEXPORT void *fftw_aligned_malloc(std::size_t size);

//! Free memory allocated with fftw_aligned_malloc()
IMPEM2DEXPORT void fftw_aligned_free(void *p);

//! Allocator that uses fftw_malloc().
/** Arrays allocated this way have the same (SIMD) alignment as those that
    FFTW plans are created with, as fftw_execute_dft_r2c() and
    fftw_execute_dft_c2r() require. FFTW's header is not needed to use it.
 */
template <class T>
struct FFTWAllocator {
  typedef T value_type;
  FFTWAllocator() {}
  template <class U>
  FFTWAllocator(const FFTWAllocator<U> &) {}
  T *allocate(std::size_t n) {
    return static_cast<T *>(fftw_aligned_malloc(n * sizeof(T)));
  }
  void deallocate(T *p, std::size_t) { fftw_aligned_free(p); }
};

template <class T, class U>
bool operator==(const FFTWAllocator<T> &, const FFTWAllocator<U> &) {
  return true;
}

template <class T, class U>
bool operator!=(const FFTWAllocator<T> &, const FFTWAllocator<U> &) {
  return false;
}

IMPEM2D_END_INTERNAL_NAMESPACE

#endif /* IMPEM2D_INTERNAL_FFTW_ALLOCATOR_H */
