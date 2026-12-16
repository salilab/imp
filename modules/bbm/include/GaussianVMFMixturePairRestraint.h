/**
 *  \file IMP/bbm/GaussianVMFMixturePairRestraint.h
 *  \brief Bayesian restraint on the 7D interface vector between a pair of
 *  \brief rigid bodies, using a mixture model where each component is a
 *  \brief product of Gaussian and Von Mises Fisher (VMF) distributions.
 *
 *  Copyright 2007-2026 IMP Inventors. All rights reserved.
 *
 */

#ifndef IMPBBM_GAUSSIAN_VMF_MIXTURE_PAIR_RESTRAINT_H
#define IMPBBM_GAUSSIAN_VMF_MIXTURE_PAIR_RESTRAINT_H

#include <IMP/bbm/bbm_config.h>
#include <IMP/algebra.h>
#include <IMP/bbm/RigidInterface.h>
#include <boost/math/special_functions/bessel.hpp>

IMPBBM_BEGIN_NAMESPACE

const double EPS = 1e-9;

const double BESSEL_I_XMIN = 0.1;
//! log I_1 switches from boost to the Hankel expansion here; boost's
//! cyl_bessel_i(1, x) overflows a double just below x = 714
const double BESSEL_I_XMAX = 700.0;

//! Standard-state volume (A^3) of one molecule at 1 M, 1 / (N_A * 1e-27)
const double BBM_STANDARD_VOLUME = 1660.5390666;

//! Default fraction of the well depth over which the well follows the
//! original score before it turns into the tail
const double BBM_DEFAULT_TAIL_FRACTION = 0.75;


//! BBM restraint: a Gaussian x antipodally symmetric VMF mixture over the
//! relative pose of two rigid bodies, marginalized over copy pairs.
/** One sigma (per axis) and one kappa are shared by all binding modes. This
    is deliberate: per-mode fits collapse on small clusters, a shared spread
    makes the minima of the modes differ only by -log(w_a / w_b), and the
    plateaued well anchors Z_site and Delta = u - u_min at the single best
    mode, which assumes equally wide modes.

    TODO: optional, regularized per-mode (sigma_k, kappa_k). That needs the
    u_min-anchored Z_site and Delta of the well revisited, so that a narrow
    minor mode cannot set u_min and flatten the broader ones.
 */
class IMPBBMEXPORT GaussianVMFMixturePairRestraint : public Restraint {    
    public:
        //! Pair restraint, no ambiguity. 
        GaussianVMFMixturePairRestraint(Model *m,
            const bbm::RigidInterface &iface,
            const Floats &weights,
            const algebra::Vector4Ds &mu_q,
            const double &kappa,
            const algebra::Vector3Ds &mu_t,
            const Floats &sigma,
            std::string name="GaussianVMFMixturePairRestraint_%1%");

        //! Pair restraint, with ambiguity. 
        GaussianVMFMixturePairRestraint(Model *m,
            const bbm::RigidInterfaces &ifaces,
            const Floats &pair_priors,
            const Floats &weights,
            const algebra::Vector4Ds &mu_q,
            const double &kappa,
            const algebra::Vector3Ds &mu_t,
            const Floats &sigma,
            double beta=1.0,
            std::string name="GaussianVMFMixturePairRestraint_%1%");

        virtual double unprotected_evaluate(IMP::DerivativeAccumulator *accum) const override;
    
        virtual IMP::ModelObjectsTemp do_get_inputs() const override;

        //! Number of candidate copy pairs 
        unsigned int get_number_of_copy_pairs() const {
          return ifaces_.size();
        }

        //! Posterior probability of each copy pair being a
        //! protein-protein interaction
        Floats get_copy_pair_probabilities() const;

        //! Copy-pair interfaces scored by this restraint
        bbm::RigidInterfaces get_interfaces() const { return ifaces_; }

        //! Log of the prior of each copy pair
        Floats get_log_priors() const { return log_pi_; }

        //! Inverse temperature of the reduction over copy pairs
        double get_beta() const { return beta_; }

        //! Mixture component weights
        Floats get_component_weights() const { return w_; }

        //! Mean quaternion of each component
        algebra::Vector4Ds get_mu_q() const { return mu_q_; }

        //! Concentration shared by all components
        double get_kappa() const { return kappa_; }

        //! Mean translation of each component
        algebra::Vector3Ds get_mu_t() const { return mu_t_; }

        //! Standard deviations of the translation (one per axis)
        Floats get_sigma() const { return sigma_; }

        //! Log of the normalization constant of the density
        double get_log_constant() const { return logconst_; }

        /** \name Plateaued well (optional; off by default)
            By default the restraint scores -log p(pose), which keeps
            rising with the distance from the binding modes. With a well
            depth set, each copy pair c scores instead
            \f[
            E_c = -\epsilon + \Delta_c \quad (\Delta_c \le \Delta_t),
            \qquad
            E_c = -(\epsilon - \Delta_t)
                  e^{-(\Delta_c - \Delta_t)/(\epsilon - \Delta_t)}
                  \quad (\Delta_c > \Delta_t)
            \f]
            with \f$\Delta_c = u_c - u_{min} \ge 0\f$ the original score
            above its best pose and \f$\Delta_t = f \epsilon\f$. Inside
            the well the score is the original one shifted by a constant;
            beyond, it decays smoothly (value and slope continuous) to 0,
            so a pair far from its binding modes is not restrained. The
            copy pairs combine as
            \f$-\frac{1}{\beta}\log\sum_c \pi_c e^{-\beta E_c}\f$.
            @{
        */
        //! Turn the well on, with depth epsilon (kT) and tail fraction f
        //! (0 < f < 1)
        void set_well_depth(double depth,
                            double tail_fraction=BBM_DEFAULT_TAIL_FRACTION);
        //! Back to the original score
        void clear_well() { has_well_ = false; }
        bool get_has_well() const { return has_well_; }
        double get_well_depth() const { return well_depth_; }
        double get_tail_fraction() const { return tail_fraction_; }
        //! The mixture log-likelihood (without the normalization
        //! constant) at the best binding-mode centre; Delta_c is measured
        //! from it
        double get_log_peak() const { return log_peak_; }

        //! log of the bound-state volume of the binding modes, Z_site (A^3
        //! times the fraction of rotation space): exp(u_min) / (2 pi^2)
        double get_log_site_volume() const;
        //! Depth from the geometry of the binding modes alone,
        //! ln(V0 / Z_site), V0 the volume per molecule at 1 M. It is the
        //! depth for a dissociation constant of 1 M
        double get_geometric_depth() const;
        //! Depth for a dissociation constant kd (M):
        //! ln(V0 / Z_site) - ln(kd / 1 M)
        double get_depth_from_kd(double kd) const;

        //! Delta_c, the original score of each copy pair above its minimum
        Floats get_pose_excesses() const;
        //! E_c, the well energy of each copy pair (requires a well)
        Floats get_well_energies() const;
        /** @} */

        IMP_OBJECT_METHODS(GaussianVMFMixturePairRestraint);
    
    private:
        bbm::RigidInterfaces ifaces_;
        Floats log_pi_;
        double beta_;
        Floats w_; 
        algebra::Vector4Ds mu_q_;
        double kappa_;
        algebra::Vector3Ds mu_t_;
        Floats sigma_;
        
        unsigned int num_components_; 
        double logconst_;

        // the plateaued well; log_peak_ is the mixture log-likelihood
        // (without logconst_) at the best binding-mode centre
        bool has_well_;
        double well_depth_;
        double tail_fraction_;
        double log_peak_;

        void init(const Floats &pair_priors);

        double get_distance_measure(
            const algebra::Transformation3D tr,
            const unsigned int i) const;

        double get_distance_measure(
            const algebra::Vector4D &q, const algebra::Vector3D &t,
            const unsigned int i) const;

        //! Mixture log-likelihood of a pose (rotation q, translation t),
        //! without logconst_
        double get_log_mixture(const algebra::Vector4D &q,
                               const algebra::Vector3D &t) const;

        //! Log-likelihood of one copy pair, marginalized over the binding
        //! modes
        double get_log_likelihood(const bbm::RigidInterface &iface) const;

        Floats get_weighted_log_terms() const;
};

IMP_OBJECTS(GaussianVMFMixturePairRestraint, GaussianVMFMixturePairRestraints);

//! Plateaued well energy for an excess delta over the best pose (see
//! GaussianVMFMixturePairRestraint::set_well_depth())
inline double get_plateaued_well_energy(
        double delta, double depth,
        double tail_fraction=BBM_DEFAULT_TAIL_FRACTION) {
    const double d = std::max(delta, 0.0);
    const double dt = tail_fraction * depth;
    if (d <= dt) {
        return -depth + d;
    }
    const double a = depth - dt;
    return -a * std::exp(-(d - dt) / a);
}


// calculate log safely by accounting for 0 or small -ve input
inline double safe_log(double x) {
    return std::log(std::max(EPS, x));
}

/** log(cosh(x)), computed without overflowing.

    This is the rotational term of the antipodally symmetric VMF. A unit
    quaternion and its negative are the same rotation, but the VMF density
    is not antipodally symmetric, so p(q) and p(-q) differ: with the plain
    exponent kappa*(q.mu) the same physical pose scores +kappa or -kappa
    depending only on which of the two equivalent quaternions the pose
    extraction happened to produce. Canonicalizing to q0 >= 0 does not fix
    it, because the q0 == 0 equator stays double covered, which is exactly
    where a binding mode near a 180 degree relative rotation sits.

    Replacing the component density by the equal-weight mixture
    0.5*VMF(mu) + 0.5*VMF(-mu) removes the asymmetry:

        0.5*exp(kappa*q.mu) + 0.5*exp(-kappa*q.mu) = cosh(kappa*q.mu)

    so the exponent becomes log(cosh(kappa*q.mu)). Both halves are proper
    VMF densities, so the mixture still integrates to 1 and the
    normalizing constant logconst_ is unchanged.

    Direct std::log(std::cosh(x)) overflows for |x| beyond about 710, and
    kappa*(q.mu) reaches that for a sharply peaked mode. Factoring out
    exp(|x|) gives log(cosh(x)) = |x| + log1p(exp(-2|x|)) - log(2), which
    is exact at x = 0 and degrades gracefully to |x| for large |x|.
*/
inline double log_cosh(const double x) {
    const double ax = std::abs(x);
    return ax + std::log1p(std::exp(-2.0 * ax)) - std::log(2.0);
}

/** calculate the log of modified bessel function of first kind
*  with order = 1, taking care of very small or very large argument
*  i.e. I(1,x) with safeguards for x->0 or x->inf 
*/

inline double safe_log_bessel_i(const double x) {
    if (x <= BESSEL_I_XMIN) {
        // I_1(x) = (x/2) (1 + x^2/8 + ...)
        return safe_log(x) - std::log(2.0) + 0.125 * x * x;
    
    } else if (BESSEL_I_XMIN < x && x < BESSEL_I_XMAX) {
        return safe_log(boost::math::cyl_bessel_i(1, x));
    
    } else {

        // n = 0,1,2 terms Hankel expansion for nu = 1 (mu = 4):
        // taken from https://dlmf.nist.gov/10.40.1
        double hankel_sum = 1.0 
                            - 0.375/x
                            - 0.1171875/(x*x);
                            // - 0.1025390625/(x*x*x)
        
        double result = -0.5 * std::log(2*algebra::PI) 
                        + x - 0.5 * safe_log(x)
                        + safe_log(hankel_sum);

        return result;
    }
}

IMPBBM_END_NAMESPACE

#endif /* IMPBBM_GAUSSIAN_VMF_MIXTURE_PAIR_RESTRAINT_H */
