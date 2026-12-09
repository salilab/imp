/**
 *  \file IMP/em2d/FFToperations.h
 *  \brief Operations involving FFT
 *  Copyright 2007-2026 IMP Inventors. All rights reserved.
*/

#ifndef IMPEM2D_FF_TOPERATIONS_H
#define IMPEM2D_FF_TOPERATIONS_H

#include <IMP/em2d/em2d_config.h>
#include "IMP/em2d/Matrix.h"
#include "IMP/em2d/internal/fftw_allocator.h"
#include <IMP/log_macros.h>
#include <IMP/check_macros.h>
#include <IMP/exception.h>
#include <IMP/showable_macros.h>
#include <IMP/value_macros.h>
#include <cereal/access.hpp>
#include <cereal/cereal.hpp>
#include <complex>
#include <cstdint>
#include <limits>
#include <vector>

IMPEM2D_BEGIN_NAMESPACE

//! The discrete Fourier transform (DFT) of a real 2D matrix.
/** The transform of a real matrix is conjugate-symmetric, so only its
    non-redundant half is stored. For a matrix of rows x cols values, this
    is the rows x (cols/2 + 1) complex values with column index
    l <= cols/2, in row-major order. This is the native format of FFTW,
    which is used to compute the transforms.

    Transforms are usually obtained with get_fourier_transform(), and can
    be used to compute correlations (see get_correlation2d()) and
    alignments (such as get_translational_alignment_no_preprocessing())
    without having to repeat the transform for each comparison.
 */
class IMPEM2DEXPORT FourierTransform2D {
#ifndef SWIG
 public:
  typedef std::complex<double> Complex;

 private:
  typedef std::vector<Complex, internal::FFTWAllocator<Complex> > Data;
  Data data_;
  int rows_, cols_;

  static std::size_t get_size(int rows, int cols) {
    IMP_USAGE_CHECK(rows >= 0 && cols >= 0,
                    "Negative size " << rows << "x" << cols);
    return static_cast<std::size_t>(rows) * (cols / 2 + 1);
  }

  friend class cereal::access;

  template <class Archive>
  void save(Archive &ar) const {
    std::int64_t rows = rows_, cols = cols_;
    ar(rows, cols);
    ar(cereal::binary_data(const_cast<Complex *>(data_.data()),
                           data_.size() * sizeof(Complex)));
  }

  template <class Archive>
  void load(Archive &ar) {
    std::int64_t rows, cols;
    ar(rows, cols);
    if (rows < 0 || cols < 0 || rows > std::numeric_limits<int>::max() ||
        cols > std::numeric_limits<int>::max() ||
        rows > static_cast<std::int64_t>(data_.max_size()) /
                   (cols / 2 + 1)) {
      IMP_THROW("Invalid Fourier transform size in serialized data: "
                    << rows << "x" << cols,
                ValueException);
    }
    resize(rows, cols);
    ar(cereal::binary_data(data_.data(), data_.size() * sizeof(Complex)));
  }
#endif

 public:
  //! Make an empty transform, of a 0 x 0 matrix
  FourierTransform2D() : rows_(0), cols_(0) {}

  //! Make the transform of a rows x cols matrix, with all values zero
  FourierTransform2D(int rows, int cols)
      : data_(get_size(rows, cols)), rows_(rows), cols_(cols) {}

  //! Get the number of rows of the transformed matrix
  int get_number_of_rows() const { return rows_; }

  //! Get the number of columns of the transformed matrix
  int get_number_of_columns() const { return cols_; }

  //! Get the number of columns that are stored, cols/2 + 1
  int get_number_of_stored_columns() const { return cols_ / 2 + 1; }

  //! Get the real part of the value at row k and column l
  /** Any column 0 <= l < cols can be given; values for the columns
      l > cols/2 that are not stored are obtained by conjugate symmetry.
   */
  double get_real(int k, int l) const { return get_value(k, l).real(); }

  //! Get the imaginary part of the value at row k and column l
  /** \see get_real()
   */
  double get_imaginary(int k, int l) const {
    return get_value(k, l).imag();
  }

#ifndef SWIG
  //! Get the value at row k and column l
  /** \see get_real()
   */
  Complex get_value(int k, int l) const {
    IMP_USAGE_CHECK(k >= 0 && k < rows_ && l >= 0 && l < cols_,
                    "Index (" << k << ", " << l << ") out of range for "
                              << rows_ << "x" << cols_ << " transform");
    if (l <= cols_ / 2) {
      return (*this)(k, l);
    } else {
      return std::conj((*this)((rows_ - k) % rows_, cols_ - l));
    }
  }

  //! Get the stored value at row k and column l, for l <= cols/2
  Complex &operator()(int k, int l) {
    IMP_INTERNAL_CHECK(k >= 0 && k < rows_ && l >= 0 &&
                           l < get_number_of_stored_columns(),
                       "Index out of range");
    return data_[k * get_number_of_stored_columns() + l];
  }

  //! Get the stored value at row k and column l, for l <= cols/2
  const Complex &operator()(int k, int l) const {
    IMP_INTERNAL_CHECK(k >= 0 && k < rows_ && l >= 0 &&
                           l < get_number_of_stored_columns(),
                       "Index out of range");
    return data_[k * get_number_of_stored_columns() + l];
  }

  //! Get all stored values, in row-major order
  Complex *get_data() { return data_.data(); }

  //! Get all stored values, in row-major order
  const Complex *get_data() const { return data_.data(); }

  //! Get the number of stored values, rows * (cols/2 + 1)
  std::size_t get_data_size() const { return data_.size(); }

  //! Change the size to that of the transform of a rows x cols matrix.
  /** Existing storage is reused if possible; the values are not set.
   */
  void resize(int rows, int cols) {
    rows_ = rows;
    cols_ = cols;
    data_.resize(get_size(rows, cols));
  }
#endif

  IMP_SHOWABLE_INLINE(FourierTransform2D, out << "FourierTransform2D("
                                              << rows_ << "x" << cols_
                                              << ")";);
};

IMP_VALUES(FourierTransform2D, FourierTransform2Ds);

//! Get the smallest size >= n that can be transformed efficiently by FFT.
/** This is the smallest number >= n whose only prime factors are 2, 3 and 5
    (the same as cv::getOptimalDFTSize).
 */
IMPEM2DEXPORT int get_optimal_dft_size(int n);

/**
 * Transforms a matrix as is given by FFT functions, into a image
 * interpretation. Works the opposite way too.
 * @param m The matrix to flip. The it is changed in situ.
 */
IMPEM2DEXPORT void do_matrix_to_image_flip(DoubleMatrix &m);

//! Autocorrelation without preprocessing.
/**
  \param[in]  M matrix containing the dft
   \param[out] corr the matrix to store the autocorrelation. Must have the
    proper dimensions when passed.
  \deprecated_at{2.26} This function is not used in IMP, and will be removed.
*/
IMPEM2D_DEPRECATED_FUNCTION_DECL(2.26)
IMPEM2DEXPORT void get_autocorrelation2d_no_preprocessing(const DoubleMatrix &M,
                                                          DoubleMatrix &corr);

//! Computes the autocorrelation matrix.
/** @param m The input matrix
    @param corr The result matrix containing the autocorrelation
 */
IMPEM2DEXPORT void get_autocorrelation2d(const DoubleMatrix &m,
                                         DoubleMatrix &corr);

//! Correlation matrix between two 2D matrices using FFT.
/**
  \param[in] A first matrix
  \param[in] B second matrix
  \param[out] corr matrix of results
*/
IMPEM2DEXPORT void get_correlation2d(const DoubleMatrix &A,
                                     const DoubleMatrix &B,
                                     DoubleMatrix &corr);

//! Correlation matrix between two 2D matrices, given their Fourier transforms.
/** This is the circular cross-correlation of the two (zero-padded)
    matrices, computed with FFT.

  \param[in] A Fourier transform of the first matrix
  \param[in] B Fourier transform of the second matrix
  \param[out] corr matrix of results. It is resized to the size of the
               transformed matrices, and arranged so that the value for zero
               shift is at row rows/2 and column cols/2
               (see do_matrix_to_image_flip()).
  \see get_fourier_transform()
*/
IMPEM2DEXPORT void get_correlation2d(const FourierTransform2D &A,
                                     const FourierTransform2D &B,
                                     DoubleMatrix &corr);

//! Correlation without preprocessing.
/** Returns the correlation matrix between two 2D matrices using FFT
    \param[in]  M1 matrix containing the dft of the first matrix,
                in OpenCV's packed format (see get_fft_using_optimal_size())
    \param[in]  M2 matrix containing the dft of the second matrix
    \param[out] corr matrix of results (It MUST have the right size in advance)
    \deprecated_at{2.26} Use get_correlation2d() with FourierTransform2D
                         objects instead.
*/
IMPEM2D_DEPRECATED_FUNCTION_DECL(2.26)
IMPEM2DEXPORT void get_correlation2d_no_preprocessing(const DoubleMatrix &M1,
                                                      const DoubleMatrix &M2,
                                                      DoubleMatrix &corr);

/**
 * Get the FFT of a matrix using padding with other matrix that can be
 * computed with FFT in an optimal way. i.e. with a size that makes the
 * FFT algorithm work faster
 * @param m The input matrix
 * @param M The output matrix with the FFT, in OpenCV's packed (CCS)
 *          format. It has the same dimensions as the input matrix; if the
 *          matrix was padded, only part of the FFT is kept.
 * \deprecated_at{2.26} Use get_fourier_transform() instead, which returns
 *                     the complete transform in FFTW's native format.
 */
IMPEM2D_DEPRECATED_FUNCTION_DECL(2.26)
IMPEM2DEXPORT void get_fft_using_optimal_size(const DoubleMatrix &m,
                                              DoubleMatrix &M);

//! Get the Fourier transform of a matrix, padded to an efficient size.
/** The matrix is padded with zeros to get_optimal_dft_size() rows and
    columns, for a faster transform, so the transform may be larger than
    the matrix.
    @param m The input matrix
    @return The Fourier transform
 */
IMPEM2DEXPORT FourierTransform2D get_fourier_transform(const DoubleMatrix &m);

//! Computes the fft of a matrix and returns the real and imaginary matrices.
/** @param m The input matrix
    @param real The matrix with the real part of the FFT matrix
    @param imag The imaginary part of the FFT matrix
  \deprecated_at{2.26} This function is not used in IMP, and will be removed.
 */
IMPEM2D_DEPRECATED_FUNCTION_DECL(2.26)
IMPEM2DEXPORT void get_spectrum(const DoubleMatrix &m, DoubleMatrix &real,
                                DoubleMatrix &imag);

IMPEM2D_END_NAMESPACE

#endif /* IMPEM2D_FF_TOPERATIONS_H */
