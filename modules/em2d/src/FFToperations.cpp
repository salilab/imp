/**
 *  \file FFToperations.cpp
 *  \brief operations involving FFT
 Copyright 2007-2026 IMP Inventors. All rights reserved.
*/

#include "IMP/em2d/FFToperations.h"
#include "IMP/em2d/internal/image_processing_helper.h"
#include "IMP/log.h"
#include "IMP/Pointer.h"
#include <fftw3.h>
#include <algorithm>
#include <complex>
#include <map>
#include <mutex>
#include <new>
#include <utility>
#include <vector>

IMPEM2D_BEGIN_NAMESPACE

namespace {

typedef std::complex<double> Complex;

typedef std::vector<double, internal::FFTWAllocator<double> > RealArray;
typedef std::vector<Complex, internal::FFTWAllocator<Complex> > ComplexArray;

/* FFTW plans for 2D real transforms, created once for each size and then
   reused. Creating a plan is expensive and not thread-safe, so it is
   serialized here; executing a plan on new arrays is thread-safe. */
class PlanCache {
  typedef std::pair<int, int> Size;
  std::map<Size, fftw_plan> forward_, inverse_;
  std::mutex mutex_;

  static void destroy(std::map<Size, fftw_plan> &plans) {
    for (auto &p : plans) fftw_destroy_plan(p.second);
  }

 public:
  ~PlanCache() {
    destroy(forward_);
    destroy(inverse_);
  }

  /* Plans are made on scratch arrays allocated like the ones they will be
     executed on. FFTW_ESTIMATE is used as it is fast and deterministic. */
  fftw_plan get_forward(int rows, int cols) {
    std::lock_guard<std::mutex> lock(mutex_);
    fftw_plan &plan = forward_[Size(rows, cols)];
    if (!plan) {
      RealArray in(rows * cols);
      ComplexArray out(rows * (cols / 2 + 1));
      plan = fftw_plan_dft_r2c_2d(rows, cols, &in[0],
                                  reinterpret_cast<fftw_complex *>(&out[0]),
                                  FFTW_ESTIMATE);
      IMP_INTERNAL_CHECK(plan, "FFTW could not create a plan");
    }
    return plan;
  }

  fftw_plan get_inverse(int rows, int cols) {
    std::lock_guard<std::mutex> lock(mutex_);
    fftw_plan &plan = inverse_[Size(rows, cols)];
    if (!plan) {
      ComplexArray in(rows * (cols / 2 + 1));
      RealArray out(rows * cols);
      plan = fftw_plan_dft_c2r_2d(rows, cols,
                                  reinterpret_cast<fftw_complex *>(&in[0]),
                                  &out[0], FFTW_ESTIMATE);
      IMP_INTERNAL_CHECK(plan, "FFTW could not create a plan");
    }
    return plan;
  }
};

PlanCache &get_plan_cache() {
  static PlanCache cache;
  return cache;
}

// Non-redundant half of the 2D DFT of a real matrix
typedef FourierTransform2D HalfSpectrum;

/* Scratch space, reused between calls to avoid repeated allocation. Each
   thread has its own copy, so the functions here remain thread-safe. */
struct Workspace {
  RealArray real;
  HalfSpectrum spectrum1, spectrum2;
};

Workspace &get_workspace() {
  static thread_local Workspace workspace;
  return workspace;
}

/* DFT of m, zero-padded to rows x cols, stored in H.
   real is used as scratch space. */
void get_forward_dft(const DoubleMatrix &m, int rows, int cols,
                     HalfSpectrum &H, RealArray &real) {
  real.resize(rows * cols);
  Eigen::Map<DoubleMatrix> in(real.data(), rows, cols);
  if (rows == m.rows() && cols == m.cols()) {
    in = m;
  } else {
    in.setZero();
    in.topLeftCorner(m.rows(), m.cols()) = m;
  }
  H.resize(rows, cols);
  fftw_execute_dft_r2c(get_plan_cache().get_forward(rows, cols), real.data(),
                       reinterpret_cast<fftw_complex *>(H.get_data()));
}

/* Inverse DFT of H, scaled by 1/(rows*cols). Stores the top-left
   result.rows() x result.cols() values in result, which must be allocated.
   If flip is true, do_matrix_to_image_flip() is then applied to result.
   H is used as scratch space, as is real. */
void get_inverse_dft(HalfSpectrum &H, DoubleMatrix &result, bool flip,
                     RealArray &real) {
  int rows = H.get_number_of_rows(), cols = H.get_number_of_columns();
  real.resize(static_cast<std::size_t>(rows) * cols);
  fftw_execute_dft_c2r(get_plan_cache().get_inverse(rows, cols),
                       reinterpret_cast<fftw_complex *>(H.get_data()),
                       real.data());
  double scale = 1. / (static_cast<double>(rows) * cols);
  Eigen::Map<DoubleMatrix> out(real.data(), rows, cols);
  if (flip && result.rows() == rows && result.cols() == cols &&
      rows % 2 == 0 && cols % 2 == 0) {
    // For even sizes, do_matrix_to_image_flip() swaps diagonally opposite
    // quadrants, so do this while copying the result
    int hr = rows / 2, hc = cols / 2;
    result.topLeftCorner(hr, hc) = out.bottomRightCorner(hr, hc) * scale;
    result.topRightCorner(hr, hc) = out.bottomLeftCorner(hr, hc) * scale;
    result.bottomLeftCorner(hr, hc) = out.topRightCorner(hr, hc) * scale;
    result.bottomRightCorner(hr, hc) = out.topLeftCorner(hr, hc) * scale;
  } else {
    result = out.topLeftCorner(result.rows(), result.cols()) * scale;
    if (flip) do_matrix_to_image_flip(result);
  }
}

// A := A * conj(B), the equivalent of OpenCV's mulSpectrums(A, B, A, 0, true)
void do_multiply_by_conjugate(HalfSpectrum &A, const HalfSpectrum &B) {
  Complex *a = A.get_data();
  const Complex *b = B.get_data();
  for (std::size_t i = 0; i < A.get_data_size(); ++i) {
    a[i] *= std::conj(b[i]);
  }
}

// C := A * conj(B)
void do_multiply_by_conjugate(const HalfSpectrum &A, const HalfSpectrum &B,
                              HalfSpectrum &C) {
  C.resize(A.get_number_of_rows(), A.get_number_of_columns());
  const Complex *a = A.get_data();
  const Complex *b = B.get_data();
  Complex *c = C.get_data();
  for (std::size_t i = 0; i < A.get_data_size(); ++i) {
    c[i] = a[i] * std::conj(b[i]);
  }
}

// A := A * conj(A)
void do_square_magnitude(HalfSpectrum &A) {
  Complex *a = A.get_data();
  for (std::size_t i = 0; i < A.get_data_size(); ++i) {
    a[i] = Complex(std::norm(a[i]), 0.);
  }
}

/* OpenCV's packed (CCS) format for the DFT of a real rows x cols matrix
   stores a rows x cols real matrix. Columns 0 and (if cols is even) cols-1
   hold the DFT columns l=0 and l=cols/2, which are conjugate-symmetric in
   k, so only half of each is stored: Re(0), Re(1), Im(1), Re(2), Im(2), ...
   and Re(rows/2) last if rows is even. The other columns hold Re, Im pairs
   of DFT columns l = 1 .. (cols-1)/2 for every row. */
void do_pack_column(const HalfSpectrum &H, int l, DoubleMatrix &ccs, int col) {
  int rows = H.get_number_of_rows();
  ccs(0, col) = H(0, l).real();
  for (int k = 1; k <= (rows - 1) / 2; ++k) {
    ccs(2 * k - 1, col) = H(k, l).real();
    ccs(2 * k, col) = H(k, l).imag();
  }
  if (rows % 2 == 0) {
    ccs(rows - 1, col) = H(rows / 2, l).real();
  }
}

void do_unpack_column(const DoubleMatrix &ccs, int col, HalfSpectrum &H,
                      int l) {
  int rows = H.get_number_of_rows();
  H(0, l) = Complex(ccs(0, col), 0.);
  for (int k = 1; k <= (rows - 1) / 2; ++k) {
    Complex c(ccs(2 * k - 1, col), ccs(2 * k, col));
    H(k, l) = c;
    H(rows - k, l) = std::conj(c);
  }
  if (rows % 2 == 0) {
    H(rows / 2, l) = Complex(ccs(rows - 1, col), 0.);
  }
}

// Stores H in CCS format in full, which must have the same size as H
void do_pack_full_ccs(const HalfSpectrum &H, DoubleMatrix &full) {
  int rows = H.get_number_of_rows(), cols = H.get_number_of_columns();
  do_pack_column(H, 0, full, 0);
  for (int k = 0; k < rows; ++k) {
    for (int l = 1; l <= (cols - 1) / 2; ++l) {
      full(k, 2 * l - 1) = H(k, l).real();
      full(k, 2 * l) = H(k, l).imag();
    }
  }
  if (cols % 2 == 0) {
    do_pack_column(H, cols / 2, full, cols - 1);
  }
}

// Stores the top-left ccs.rows() x ccs.cols() values of H in CCS format
void do_pack_ccs(const HalfSpectrum &H, DoubleMatrix &ccs) {
  int rows = H.get_number_of_rows(), cols = H.get_number_of_columns();
  if (ccs.rows() == rows && ccs.cols() == cols) {
    do_pack_full_ccs(H, ccs);
  } else {
    DoubleMatrix full(rows, cols);
    do_pack_full_ccs(H, full);
    ccs = full.topLeftCorner(ccs.rows(), ccs.cols());
  }
}

void do_unpack_ccs(const DoubleMatrix &ccs, HalfSpectrum &H) {
  int rows = ccs.rows(), cols = ccs.cols();
  H.resize(rows, cols);
  do_unpack_column(ccs, 0, H, 0);
  for (int k = 0; k < rows; ++k) {
    for (int l = 1; l <= (cols - 1) / 2; ++l) {
      H(k, l) = Complex(ccs(k, 2 * l - 1), ccs(k, 2 * l));
    }
  }
  if (cols % 2 == 0) {
    do_unpack_column(ccs, cols - 1, H, cols / 2);
  }
}

bool get_is_5_smooth(int n) {
  const int factors[] = {2, 3, 5};
  for (int f : factors) {
    while (n % f == 0) n /= f;
  }
  return n == 1;
}

}  // namespace

int get_optimal_dft_size(int n) {
  IMP_USAGE_CHECK(n >= 0, "em2d:get_optimal_dft_size: Negative size");
  int size = std::max(n, 1);
  while (!get_is_5_smooth(size)) ++size;
  return size;
}

void get_autocorrelation2d_no_preprocessing(const DoubleMatrix &M,
                                            DoubleMatrix &corr) {
  IMPEM2D_DEPRECATED_FUNCTION_DEF(
      2.26, "This function is not used in IMP, and will be removed.");
  IMP_LOG_VERBOSE("Computing 2D autocorrelation no preprocessing" << std::endl);
  IMP_USAGE_CHECK(((M.rows() != 0) && (M.cols() != 0)),
                  "em2d:get_autocorrelation2d: Output matrix is empty");
  Workspace &ws = get_workspace();
  do_unpack_ccs(M, ws.spectrum1);
  do_square_magnitude(ws.spectrum1);
  get_inverse_dft(ws.spectrum1, corr, true, ws.real);
}

void get_autocorrelation2d(const DoubleMatrix &m, DoubleMatrix &corr) {
  IMP_LOG_VERBOSE("Computing 2D autocorrelation " << std::endl);
  Workspace &ws = get_workspace();
  // pad to the optimal size for a faster DFT
  get_forward_dft(m, get_optimal_dft_size(m.rows()),
                  get_optimal_dft_size(m.cols()), ws.spectrum1, ws.real);
  do_square_magnitude(ws.spectrum1);
  corr.resize(m.rows(), m.cols());
  get_inverse_dft(ws.spectrum1, corr, true, ws.real);
}

void get_correlation2d(const DoubleMatrix &A, const DoubleMatrix &B,
                       DoubleMatrix &corr) {

  IMP_LOG_VERBOSE("Computing 2D correlation " << std::endl);

  IMP_USAGE_CHECK(((A.rows() == B.rows()) && (A.cols() == B.cols())),
                  "em2d:get_correlation2d: Matrices have different size.");
  Workspace &ws = get_workspace();
  // pad to the optimal size for a faster DFT
  int rows = get_optimal_dft_size(A.rows());
  int cols = get_optimal_dft_size(A.cols());
  get_forward_dft(A, rows, cols, ws.spectrum1, ws.real);
  get_forward_dft(B, rows, cols, ws.spectrum2, ws.real);
  do_multiply_by_conjugate(ws.spectrum1, ws.spectrum2);
  corr.resize(A.rows(), A.cols());
  get_inverse_dft(ws.spectrum1, corr, true, ws.real);
}

void get_correlation2d_no_preprocessing(const DoubleMatrix &M1,
                                        const DoubleMatrix &M2,
                                        DoubleMatrix &corr) {

  IMPEM2D_DEPRECATED_FUNCTION_DEF(
      2.26, "Use get_correlation2d() with FourierTransform2D objects "
            "instead.");
  IMP_LOG_VERBOSE("Computing 2D correlation no preprocessing " << std::endl);

  IMP_USAGE_CHECK(((M1.rows() == M2.rows()) && (M1.cols() == M2.cols())),
                  "em2d:get_correlation2d: Matrices have different size.");
  Workspace &ws = get_workspace();
  do_unpack_ccs(M1, ws.spectrum1);
  do_unpack_ccs(M2, ws.spectrum2);
  do_multiply_by_conjugate(ws.spectrum1, ws.spectrum2);
  get_inverse_dft(ws.spectrum1, corr, true, ws.real);
}

void get_fft_using_optimal_size(const DoubleMatrix &m, DoubleMatrix &M) {
  IMPEM2D_DEPRECATED_FUNCTION_DEF(2.26, "Use get_fourier_transform() instead.");
  Workspace &ws = get_workspace();
  get_forward_dft(m, get_optimal_dft_size(m.rows()),
                  get_optimal_dft_size(m.cols()), ws.spectrum1, ws.real);
  // Keep only the top-left region of the packed spectrum, with the size of m
  M.resize(m.rows(), m.cols());
  do_pack_ccs(ws.spectrum1, M);
}

FourierTransform2D get_fourier_transform(const DoubleMatrix &m) {
  FourierTransform2D H;
  get_forward_dft(m, get_optimal_dft_size(m.rows()),
                  get_optimal_dft_size(m.cols()), H, get_workspace().real);
  return H;
}

void get_correlation2d(const FourierTransform2D &A,
                       const FourierTransform2D &B, DoubleMatrix &corr) {
  IMP_LOG_VERBOSE("Computing 2D correlation of Fourier transforms "
                  << std::endl);
  IMP_USAGE_CHECK(A.get_number_of_rows() == B.get_number_of_rows() &&
                      A.get_number_of_columns() == B.get_number_of_columns(),
                  "em2d:get_correlation2d: Transforms have different size.");
  Workspace &ws = get_workspace();
  do_multiply_by_conjugate(A, B, ws.spectrum1);
  corr.resize(A.get_number_of_rows(), A.get_number_of_columns());
  get_inverse_dft(ws.spectrum1, corr, true, ws.real);
}

void get_spectrum(const DoubleMatrix &m, DoubleMatrix &real,
                  DoubleMatrix &imag) {
  IMPEM2D_DEPRECATED_FUNCTION_DEF(
      2.26, "This function is not used in IMP, and will be removed.");
  // Shift to get a centered spectrum
  DoubleMatrix shifted(m.rows(), m.cols());
  for (int i = 0; i < m.rows(); ++i) {
    for (int j = 0; j < m.cols(); ++j) {
      if ((i + j) % 2 == 1) {  // the sum is an odd number
        shifted(i, j) = (-1) * m(i, j);
      } else {
        shifted(i, j) = m(i, j);
      }
    }
  }
  int rows = get_optimal_dft_size(m.rows());
  int cols = get_optimal_dft_size(m.cols());
  Workspace &ws = get_workspace();
  HalfSpectrum &H = ws.spectrum1;
  get_forward_dft(shifted, rows, cols, H, ws.real);
  // Recover the full spectrum using that it is conjugate-symmetric
  real.resize(m.rows(), m.cols());
  imag.resize(m.rows(), m.cols());
  for (int k = 0; k < m.rows(); ++k) {
    for (int l = 0; l < m.cols(); ++l) {
      Complex c = l < H.get_number_of_stored_columns()
                      ? H(k, l)
                      : std::conj(H((rows - k) % rows, cols - l));
      real(k, l) = c.real();
      imag(k, l) = c.imag();
    }
  }
}

void do_matrix_to_image_flip(DoubleMatrix &m) {
  int half_rows = m.rows() / 2;
  int half_columns = m.cols() / 2;
  int new_i, new_j;
  for (int i = 0; i < m.rows(); ++i) {
    for (int j = 0; j < half_columns; ++j) {
      if (i >= half_rows) {
        new_i = i - half_rows;
      } else {
        new_i = i + half_rows;
      }
      new_j = j + half_columns;
      std::swap(m(i, j), m(new_i, new_j));
    }
  }
}

namespace internal {

void *fftw_aligned_malloc(std::size_t size) {
  // fftw_malloc(0) may return null
  void *p = fftw_malloc(size > 0 ? size : 1);
  if (!p) throw std::bad_alloc();
  return p;
}

void fftw_aligned_free(void *p) { fftw_free(p); }

void do_fourier_transform(const DoubleMatrix &m, int rows, int cols,
                          FourierTransform2D &F) {
  IMP_USAGE_CHECK(rows >= m.rows() && cols >= m.cols(),
                  "Cannot pad a " << m.rows() << "x" << m.cols()
                                  << " matrix to " << rows << "x" << cols);
  get_forward_dft(m, rows, cols, F, get_workspace().real);
}

FourierTransform2D get_fourier_transform_from_packed(const DoubleMatrix &ccs) {
  FourierTransform2D F;
  do_unpack_ccs(ccs, F);
  return F;
}

void get_template_correlation(const DoubleMatrix &m, const DoubleMatrix &templ,
                              DoubleMatrix &corr) {
  IMP_USAGE_CHECK(templ.rows() <= m.rows() && templ.cols() <= m.cols(),
                  "em2d:get_template_correlation: Template is larger than "
                  "the matrix");
  // m is padded to at least its own size and the template with zeros, so
  // the positions where the template is inside m do not wrap around
  int rows = get_optimal_dft_size(m.rows());
  int cols = get_optimal_dft_size(m.cols());
  Workspace &ws = get_workspace();
  get_forward_dft(m, rows, cols, ws.spectrum1, ws.real);
  get_forward_dft(templ, rows, cols, ws.spectrum2, ws.real);
  do_multiply_by_conjugate(ws.spectrum1, ws.spectrum2);
  corr.resize(m.rows() - templ.rows() + 1, m.cols() - templ.cols() + 1);
  get_inverse_dft(ws.spectrum1, corr, false, ws.real);
}

}  // namespace internal

IMPEM2D_END_NAMESPACE
