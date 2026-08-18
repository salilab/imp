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
    
    : Restraint(m, name), iface_(iface), w_(weights),
    mu_q_(mu_q), kappa_(kappa), 
    mu_t_(mu_t), sigma_(sigma) {
    
    num_components_ = weights.size();

    double logabsdet = 0.0;
    for (const double s : sigma_) {
        logabsdet += safe_log(s);
    }
    
    // get the (log of) constant term in the mixture probability density
    logconst_ = safe_log(kappa_) - 3.5*std::log(2 * algebra::PI) 
               - safe_log_bessel_i(kappa_) - logabsdet;
}


double GaussianVMFMixturePairRestraint::unprotected_evaluate(
    IMP::DerivativeAccumulator *) const {
    
    // get interface pose transform
    algebra::Transformation3D tr = iface_.get_pose_transform();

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
    
    // report total score
    const double logprob = logconst_ + max_dval + safe_log(safe_sumexp);
    return -logprob;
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
    ParticleIndexes ps0 = iface_.get_particles(0);
    ParticleIndexes ps1 = iface_.get_particles(1);
    
    ModelObjectsTemp ret;
    for (ParticleIndex p : ps0) {
        ret.push_back(get_model()->get_particle(p));
    }

    for (ParticleIndex p : ps1) {
        ret.push_back(get_model()->get_particle(p));
    }
    
    // rigid-bodies are part of the input:
    for (ParticleIndex p : iface_.get_rigid_bodies()) {
        ret.push_back(get_model()->get_particle(p));
    }

    return ret;
}

IMPBBM_END_NAMESPACE
