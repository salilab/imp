/**
 *  \file IMP/bbm/GaussianVMFMixturePairRestraint.cpp
 *  \brief Bayesian restraint on the 7D interface vector between a pair of
 *  \brief rigid bodies, using a mixture model where each component is a
 *  \brief product of Gaussian and Von Mises Fisher (VMF) distributions.
 *
 *  Copyright 2007-2026 IMP Inventors. All rights reserved.
 *
 */

#include <IMP/bbm/GaussianVMFMixturePairRestraint.h>
#include <set>

IMPBBM_BEGIN_NAMESPACE

GaussianVMFMixturePairRestraint::GaussianVMFMixturePairRestraint(
    Model *m,
    const bbm::RigidInterface &iface,
    const Floats &weights,
    const algebra::Vector4Ds &mu_q,
    const double &kappa,
    const algebra::Vector3Ds &mu_t,            
    const Floats &sigma,
    std::string name)
    
    : Restraint(m, name), beta_(1.0), w_(weights),
    mu_q_(mu_q), kappa_(kappa),
    mu_t_(mu_t), sigma_(sigma) {

    //! Single copy with prior of 1
    ifaces_.push_back(iface);
    init(Floats(1, 1.0));
}

GaussianVMFMixturePairRestraint::GaussianVMFMixturePairRestraint(
    Model *m,
    const bbm::RigidInterfaces &ifaces,
    const Floats &pair_priors,
    const Floats &weights,
    const algebra::Vector4Ds &mu_q,
    const double &kappa,
    const algebra::Vector3Ds &mu_t,
    const Floats &sigma,
    double beta,
    std::string name)

    : Restraint(m, name), ifaces_(ifaces), beta_(beta), w_(weights),
    mu_q_(mu_q), kappa_(kappa),
    mu_t_(mu_t), sigma_(sigma) {

    init(pair_priors);
}


void GaussianVMFMixturePairRestraint::init(const Floats &pair_priors) {

    IMP_USAGE_CHECK(!ifaces_.empty(),
                    "At least one copy pair is required");
    IMP_USAGE_CHECK(ifaces_.size() == pair_priors.size(),
                    "Got " << ifaces_.size() << " copy pairs but "
                    << pair_priors.size() << " prior weights");
    IMP_USAGE_CHECK(beta_ > 0.0,
                    "beta must be positive, got " << beta_);

    double prior_sum = 0.0;
    for (const double p : pair_priors) {
        IMP_USAGE_CHECK(p > 0.0,
                        "Copy-pair priors must be positive, got " << p);
        prior_sum += p;
    }
    IMP_USAGE_CHECK(std::abs(prior_sum - 1.0) < 1e-6,
                    "Copy-pair priors must sum to 1, got " << prior_sum);

    log_pi_.clear();
    for (const double p : pair_priors) {
        log_pi_.push_back(std::log(p));
    }

    num_components_ = w_.size();

    double logabsdet = 0.0;
    for (const double s : sigma_) {
        logabsdet += safe_log(s);
    }

    // get the (log of) constant term in the mixture probability density
    logconst_ = safe_log(kappa_) - 3.5*std::log(2 * algebra::PI)
               - safe_log_bessel_i(kappa_) - logabsdet;
}


double GaussianVMFMixturePairRestraint::get_log_likelihood(
    const bbm::RigidInterface &iface) const {

    // get interface pose transform
    algebra::Transformation3D tr = iface.get_pose_transform();

    // get distance measures
    Floats dvals;
    for (unsigned int i=0; i < num_components_; ++i) {
        dvals.push_back(get_distance_measure(tr, i));
    }

    // get max distance
    const double max_dval = *std::max_element(dvals.begin(), dvals.end());

    // calculate the reduced log sum exp (numerically stable)
    double safe_sumexp = 0.0;
    for (unsigned int i=0; i < num_components_; ++i) {
        safe_sumexp += w_[i] * std::exp(dvals[i] - max_dval);
    }

    return max_dval + safe_log(safe_sumexp);
}


Floats GaussianVMFMixturePairRestraint::get_weighted_log_terms() const {

    Floats terms;
    for (unsigned int c=0; c < ifaces_.size(); ++c) {
        const double log_pc = get_log_likelihood(ifaces_[c]);

        // beta == 1 is the default, and skipping the multiply keeps the
        // single-pair path identical to the original restraint
        if (beta_ == 1.0) {
            terms.push_back(log_pi_[c] + log_pc);
        } else {
            terms.push_back(log_pi_[c] + beta_ * log_pc);
        }
    }
    return terms;
}
 
double GaussianVMFMixturePairRestraint::unprotected_evaluate(
    IMP::DerivativeAccumulator *) const {
    
    const Floats terms = get_weighted_log_terms();

    // outer reduction over copy pairs
    const double max_term = *std::max_element(terms.begin(), terms.end());

    double safe_sumexp = 0.0;
    for (const double t : terms) {
        safe_sumexp += std::exp(t - max_term);
    }

    double logprob = max_term + safe_log(safe_sumexp);
    if (beta_ != 1.0) {
        logprob /= beta_;
    }

    // report total score
    return -(logconst_ + logprob);
}


Floats GaussianVMFMixturePairRestraint::get_copy_pair_probabilities()
    const {

    const Floats terms = get_weighted_log_terms();
    const double max_term = *std::max_element(terms.begin(), terms.end());

    Floats gamma;
    double total = 0.0;
    for (const double t : terms) {
        const double g = std::exp(t - max_term);
        gamma.push_back(g);
        total += g;
    }

    for (double &g : gamma) {
        g /= total;
    }
    return gamma;
}


Float GaussianVMFMixturePairRestraint::get_distance_measure(
    const algebra::Transformation3D tr, const unsigned int i) const {

    // rotation
    algebra::Vector4D q = tr.get_rotation().get_quaternion();
    const double d_rot = q * mu_q_[i];
    
    // translation
    algebra::Vector3D y = tr.get_translation() - mu_t_[i];
    double d_trans = 0.0;
    for (unsigned int j=0; j<3; ++j) {
        //d_trans += std::pow(y[j] / (sigma_[j] + EPS), 2);
        d_trans += (y[j] * y[j]) / (sigma_[j]*sigma_[j] + EPS);
    }

    return kappa_ * d_rot - 0.5 * d_trans;
}


ModelObjectsTemp GaussianVMFMixturePairRestraint::do_get_inputs() const {
    // All copy pairs
    std::set<ParticleIndex> seen;
    ModelObjectsTemp ret;

    for (const bbm::RigidInterface &iface : ifaces_) {
        ParticleIndexes ps = iface.get_particles(0);
        const ParticleIndexes ps1 = iface.get_particles(1);
        ps.insert(ps.end(), ps1.begin(), ps1.end());

        // Include rigid bodies as inputs too; required for incremental
        // evaluation (score_moved=True in IMP.pmi.macros.ReplicaExchange)
        const ParticleIndexes rbs = iface.get_rigid_bodies();
        ps.insert(ps.end(), rbs.begin(), rbs.end());

        // copies are shared between pairs, so de-duplicate
        for (ParticleIndex p : ps) {
            if (seen.insert(p).second) {
                ret.push_back(get_model()->get_particle(p));
            }
        }
    }

    return ret;
}

IMPBBM_END_NAMESPACE
