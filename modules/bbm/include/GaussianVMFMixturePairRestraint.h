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

#define EPS 1e-9

#define BESSEL_I_XMIN 0.1
#define BESSEL_I_XMAX 750.0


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

        void init(const Floats &pair_priors);

        double get_distance_measure(
            const algebra::Transformation3D tr,
            const unsigned int i) const;

        //! Log-likelihood of one copy pair, marginalized over the binding
        //! modes
        double get_log_likelihood(const bbm::RigidInterface &iface) const;

        Floats get_weighted_log_terms() const;
};
        

// calculate log safely by accounting for 0 or small -ve input
inline double safe_log(double x) {
    return std::log(std::max(EPS, x));
}

/** calculate the log of modified bessel function of first kind
*  with order = 1, taking care of very small or very large argument
*  i.e. I(1,x) with safeguards for x->0 or x->inf 
*/

inline double safe_log_bessel_i(const double x) {
    if (x <= BESSEL_I_XMIN) {
        return safe_log(x) - std::log(2.0);
    
    } else if (BESSEL_I_XMIN < x && x < BESSEL_I_XMAX) {
        return safe_log(boost::math::cyl_bessel_i(1, x));
    
    } else {

        // n = 0,1,2 terms Hankel expansion:
        // taken from https://dlmf.nist.gov/10.41
        double hankel_sum = 1.0 
                            + 0.375/x
                            - 0.1171875/(x*x);
                            // + 0.1025390625/(x*x*x)
                            // - 0.144195556640625/(x*x*x*x)
        
        double result = -0.5 * std::log(2*algebra::PI) 
                        + x - 0.5 * safe_log(x)
                        + safe_log(hankel_sum);

        return result;
    }
}

IMPBBM_END_NAMESPACE

#endif /* IMPBBM_GAUSSIAN_VMF_MIXTURE_PAIR_RESTRAINT_H */
