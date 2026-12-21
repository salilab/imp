/*!
 *  \file Image.cpp
 *  \brief Management of IMP images for Electron Microscopy
 *  Copyright 2007-2026 IMP Inventors. All rights reserved.
*/

#include "IMP/em2d/Image.h"
#include "IMP/em2d/scores2D.h"
#include "IMP/Pointer.h"
#include "IMP/em2d/Matrix.h"
#include "IMP/em2d/internal/image_processing_helper.h"
#include "IMP/exception.h"
#include <algorithm>
#include <cmath>
#include <limits>

IMPEM2D_BEGIN_NAMESPACE

Image::Image() : Object("Image%1%") {
  name_ = "";
  header_.set_image_type(em::ImageHeader::IMG_IMPEM);
  set_defaults();
}

//! Constructor with size.
Image::Image(int rows, int cols) : Object("Image%1%") {
  set_size_data(rows, cols);
  header_.set_header();
  header_.set_image_type(em::ImageHeader::IMG_IMPEM);
  set_defaults();
}

void Image::set_defaults() {
  // Stats not computed
  header_.set_fSig(-1);
  header_.set_fImami(0);
  header_.set_object_pixel_size(1.0);
}

void Image::set_size(int rows, int cols) {
  set_size_data(rows, cols);
  header_.set_number_of_slices(1.0);
  header_.set_number_of_rows(rows);
  header_.set_number_of_columns(cols);
}

void Image::set_size_data(int rows, int cols) {
  data_.resize(rows, cols);
}

void Image::set_size(Image *img) {
  set_size(img->get_data().rows(), img->get_data().cols());
}

void Image::set_data(const DoubleMatrix &mat) {
  data_ = mat;
  update_header();
}

void Image::update_header() {
  header_.set_image_type(em::ImageHeader::IMG_IMPEM);
  header_.set_number_of_slices(1.0);
  header_.set_number_of_rows(data_.rows());
  header_.set_number_of_columns(data_.cols());
  header_.set_header();  // Initialize header
}

FloatRange Image::get_min_and_max_values() const {
  double min, max;
  internal::get_min_and_max(data_, &min, &max);
  return FloatRange(min, max);
}

Images read_images(const Strings &names, const ImageReaderWriter *rw) {
  unsigned long size = names.size();
  Images v(size);
  for (unsigned long i = 0; i < size; ++i) {
    v[i] = new Image(names[i], rw);
    v[i]->set_was_used(true);
  }
  return v;
}

void save_images(Images images, const Strings &names,
                 const ImageReaderWriter *rw) {
  for (unsigned long i = 0; i < images.size(); ++i) {
    images[i]->write(names[i], rw);
  }
}

double get_cross_correlation_coefficient(Image *im1, Image *im2) {
  return get_cross_correlation_coefficient(im1->get_data(), im2->get_data());
}

void do_normalize(Image *im, bool force) {
  if (!im->get_header().is_normalized() || force == true) {
    do_normalize(im->get_data());
    im->get_header().set_fImami(1);
    im->get_header().set_fAv(0.0);
    im->get_header().set_fSig(1.0);
    double minVal, maxVal;
    internal::get_min_and_max(im->get_data(), &minVal, &maxVal);
    im->get_header().set_fFmin(minVal);
    im->get_header().set_fFmax(maxVal);
  }
}

void do_resample_polar(Image *im1, Image *im2,
                       const PolarResamplingParameters &polar_params) {
  do_resample_polar(im1->get_data(), im2->get_data(), polar_params);
}

void add_noise(Image *im1, double op1, double op2, const String &mode,
               double df) {
  add_noise(im1->get_data(), op1, op2, mode, df);
}

void do_subtract_images(Image *first, Image *second, Image *result) {
  const DoubleMatrix &a = first->get_data(), &b = second->get_data();
  IMP_USAGE_CHECK(a.rows() == b.rows() && a.cols() == b.cols(),
                  "do_subtract_images: Images have different size.");
  result->set_data(a - b);
}

void do_remove_small_objects(Image *input, double percentage, int background,
                             int foreground) {
  // Convert to ints, rounding to the nearest integer. NaN is background.
  const double lo = std::numeric_limits<int>::min();
  const double hi = std::numeric_limits<int>::max();
  IntMatrix Aux = input->get_data().unaryExpr([=](double v) {
    if (std::isnan(v)) return background;
    return static_cast<int>(std::nearbyint(std::min(std::max(v, lo), hi)));
  });
  do_remove_small_objects(Aux, percentage, background, foreground);
  input->get_data() = Aux.cast<double>();  // back to doubles
}

void crop(Image *img, const IntPair &center, int size) {
  DoubleMatrix cropped = crop(img->get_data(), center, size);
  img->set_data(cropped);
};

void apply_mean_outside_mask(Image *img, double radius) {
  if (radius < 0) IMP_THROW("Negative radius", ValueException);
  IntMatrix mask =
      create_circular_mask(img->get_header().get_number_of_rows(),
                           img->get_header().get_number_of_columns(), radius);
  double dmean = get_mean(img->get_data(), mask);
  apply_mask(img->get_data(), img->get_data(), mask, dmean);
}

IMPEM2D_END_NAMESPACE
