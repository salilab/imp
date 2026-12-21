/**
 * \file DerivativeCalculator.cpp \brief A class for computing SAXS derivatives.
 *
 *  Copyright 2007-2026 IMP Inventors. All rights reserved.
 *
 */

#include <IMP/saxs/DerivativeCalculator.h>
#include <IMP/saxs/utility.h>

#include <boost/math/special_functions/sinc.hpp>

#define IMP_SAXS_DELTA_LIMIT 1.0e-15

IMPSAXS_BEGIN_NAMESPACE

DerivativeCalculator::DerivativeCalculator(const Profile* exp_profile)
    : Object("DerivativeCalculator%1%"), exp_profile_(exp_profile) {}

// tabulates (sin(qr)/qr - cos(qr))/r^2 over the range of qs of the profile
// and up to max_distance for r.
void DerivativeCalculator::compute_sinc_cos(double pr_resolution,
                                            double max_distance,
                                            const Profile* model_profile,
                                 Vector<Vector<double>>& output_values) const {
  // can be input
  unsigned int nr = algebra::get_rounded(max_distance / pr_resolution) + 1;
  output_values.clear();
  unsigned int profile_size =
      std::min(model_profile->size(), exp_profile_->size());
  Vector<double> r_size(nr, 0.0);
  output_values.insert(output_values.begin(), profile_size, r_size);
  for (unsigned int iq = 0; iq < profile_size; iq++) {
    double q = model_profile->get_q(iq);
    for (unsigned int ir = 0; ir < nr; ir++) {
      double r = pr_resolution * ir;
      double qr = q * r;
      if (fabs(qr) < 1.0e-16) {
        output_values[iq][ir] = 0;
      } else {
        output_values[iq][ir] =
            (boost::math::sinc_pi(qr) - cos(qr)) / square(r);
      }
    }
  }
}

void DerivativeCalculator::compute_gaussian_effect_size(
                                         const Profile* model_profile,
                                         const double c, const double offset,
                                         Vector<double>& profile_diff) const {
  // compute difference of intensities and squares of weight
  // profile_diff[q] = -2 * c * weight_tilda * (I_exp[q] - c*I_mod[q] + offset)
  unsigned int profile_size =
      std::min(model_profile->size(), exp_profile_->size());
  profile_diff.clear();
  profile_diff.resize(profile_size, 0.0);

  for (unsigned int iq = 0; iq < profile_size; iq++) {
    double delta = exp_profile_->get_intensity(iq) -
                  c * model_profile->get_intensity(iq) + offset;
    double square_error = square(exp_profile_->get_error(iq));
    double weight_tilda = model_profile->get_weight(iq) / square_error;

    // Exclude the uncertainty originated from limitation of floating number
    if (fabs(delta / exp_profile_->get_intensity(iq)) < IMP_SAXS_DELTA_LIMIT)
      delta = 0.0;
    profile_diff[iq] = -2. * c * weight_tilda * delta;
  }
}

/*
 * precompute sinc_cos function and derivative of distance distribution
 */
DeltaDistributionFunction DerivativeCalculator::precompute_derivative_helpers(
                               const Profile* resampled_model_profile,
                               const Particles& particles1,
                               const Particles& particles2,
                               Vector<Vector<double>>& sinc_cos_values) const {

  // estimate upper limit on max_distance
  double max_distance = compute_max_distance(particles1, particles2);
  DeltaDistributionFunction delta_dist =
      DeltaDistributionFunction(particles2, max_distance);
  // (sinc(qr) - cos(qr)) / (r*r)
  compute_sinc_cos(delta_dist.get_bin_size(), max_distance,
                   resampled_model_profile, sinc_cos_values);
  return delta_dist;
}

/* compute dI(q)/dx_k for given q and k dI(q)/dx_k = - 2 E^2(q) \sum_l
 * (x_k-x_l)/d_{kl}^2 f_l f_k (sinc(q*d_{kl}) - * cos(q*d_{kl}))
*/
void DerivativeCalculator::compute_intensity_derivatives(
    const DeltaDistributionFunction& delta_dist,
    const Vector<Vector<double>>& sinc_cos_values, unsigned int iq,
    algebra::Vector3D& dIdx) const {
  dIdx = algebra::Vector3D(0.0, 0.0, 0.0);
  for (unsigned int ir = 0; ir < delta_dist.size(); ir++) {
    // delta_dist.distribution = sum_i [f_k(0) * f_i(0) * (x_k - x_i)]
    // sinc_cos_values = (sinc(qr) - cos_(qr)) / (r*r)
    dIdx += delta_dist[ir] * sinc_cos_values[iq][ir];
  }
  // profile_diff = weight_tilda * (I_exp - c*I_model)
  // e_q = exp( -0.23 * q*q )
  double E_q = std::exp(-exp_profile_->modulation_function_parameter_ *
                        square(exp_profile_->get_q(iq)));
  dIdx = -2 * E_q * dIdx;
}

/*
compute derivative for each particle in particles1 with respect to particles2
SCORING function : chi
For calculation in real space the quantity Delta(r) is needed to get
derivatives of an atom
Delta(r) = f_iatom * sum_i f_i delta(r-r_{i,iatom}) (x_iatom-x_i)
  // e_q = exp( -0.23 * q*q )
*/
void DerivativeCalculator::compute_chisquare_derivative(
    const Profile* model_profile, const Particles& particles1,
    const Particles& particles2,
    Vector<algebra::Vector3D>& derivatives,
    const Vector<double>& effect_size) const {

  algebra::Vector3D dIdx, chisquare_derivative;

  Vector<Vector<double>> sinc_cos_values;
  DeltaDistributionFunction delta_dist = precompute_derivative_helpers(
      model_profile, particles1, particles2, sinc_cos_values);

  unsigned int profile_size =
      std::min(model_profile->size(), exp_profile_->size());
  derivatives.clear();
  derivatives.resize(particles1.size());
  for (unsigned int iatom = 0; iatom < particles1.size(); iatom++) {
    // Compute a delta distribution per atom
    delta_dist.calculate_derivative_distribution(particles1[iatom]);
    chisquare_derivative = algebra::Vector3D(0.0, 0.0, 0.0);

    for (unsigned int iq = 0; iq < profile_size; iq++) {
      compute_intensity_derivatives(delta_dist, sinc_cos_values, iq, dIdx);
      chisquare_derivative += dIdx * effect_size[iq];
    }
    derivatives[iatom] = chisquare_derivative;
  }
}

IMPSAXS_END_NAMESPACE
