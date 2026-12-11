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
    mu_t_(mu_t), sigma_(sigma), has_well_(false), well_depth_(0.0),
    tail_fraction_(BBM_DEFAULT_TAIL_FRACTION) {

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
    mu_t_(mu_t), sigma_(sigma), has_well_(false), well_depth_(0.0),
    tail_fraction_(BBM_DEFAULT_TAIL_FRACTION) {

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

    for (const RigidInterface &iface : ifaces_) {
        IMP_USAGE_CHECK(!iface.get_reference_coordinates(0).empty()
                        && !iface.get_reference_coordinates(1).empty(),
                        "Every interface needs set_reference() first");
    }

    IMP_USAGE_CHECK(!w_.empty(), "At least one mixture component is needed");
    IMP_USAGE_CHECK(mu_q_.size() == w_.size() && mu_t_.size() == w_.size(),
                    "Got " << w_.size() << " weights, " << mu_q_.size()
                    << " mu_q and " << mu_t_.size() << " mu_t");
    // 1e-5 allows for weights stored in float32
    double w_sum = 0.0;
    for (const double w : w_) {
        IMP_USAGE_CHECK(w >= 0.0,
                        "Mixture weights must be non-negative, got " << w);
        w_sum += w;
    }
    IMP_USAGE_CHECK(std::abs(w_sum - 1.0) < 1e-5,
                    "Mixture weights must sum to 1, got " << w_sum);
    IMP_USAGE_CHECK(sigma_.size() == 3,
                    "sigma needs 3 values, got " << sigma_.size());
    for (const double s : sigma_) {
        IMP_USAGE_CHECK(s > 0.0, "sigma must be positive, got " << s);
    }
    IMP_USAGE_CHECK(kappa_ > 0.0, "kappa must be positive, got " << kappa_);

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

    // the best pose: the density is highest at one of the binding-mode
    // centres (overlapping modes can lift it a little between them, which
    // only makes Delta slightly negative there; it is clamped at 0)
    log_peak_ = get_log_mixture(mu_q_[0], mu_t_[0]);
    for (unsigned int i=1; i < num_components_; ++i) {
        log_peak_ = std::max(log_peak_, get_log_mixture(mu_q_[i], mu_t_[i]));
    }
}


void GaussianVMFMixturePairRestraint::set_well_depth(double depth,
                                                     double tail_fraction) {
    IMP_USAGE_CHECK(depth > 0.0,
                    "The well depth must be positive, got " << depth
                    << ". A non-positive geometric depth means the binding"
                    " modes are too broad to define a well; give a"
                    " dissociation constant or a depth instead");
    IMP_USAGE_CHECK(tail_fraction > 0.0 && tail_fraction < 1.0,
                    "The tail fraction must be in (0, 1), got "
                    << tail_fraction);
    has_well_ = true;
    well_depth_ = depth;
    tail_fraction_ = tail_fraction;
}


double GaussianVMFMixturePairRestraint::get_log_site_volume() const {
    // Z_site = int exp(-(u - u_min)) d(pose) / |S^3| = exp(u_min) / (2 pi^2),
    // since the density integrates to 1 over R^3 x S^3. The symmetric VMF
    // (log_cosh) gives q and -q the same density, so the fraction of
    // rotations in the well is its fraction of S^3
    const double u_min = -(logconst_ + log_peak_);
    return u_min - std::log(2.0) - 2.0 * std::log(algebra::PI);
}


double GaussianVMFMixturePairRestraint::get_geometric_depth() const {
    return std::log(BBM_STANDARD_VOLUME) - get_log_site_volume();
}


double GaussianVMFMixturePairRestraint::get_depth_from_kd(double kd) const {
    IMP_USAGE_CHECK(kd > 0.0, "kd must be positive, got " << kd);
    return get_geometric_depth() - std::log(kd);
}


Floats GaussianVMFMixturePairRestraint::get_pose_excesses() const {
    Floats deltas;
    for (const bbm::RigidInterface &iface : ifaces_) {
        deltas.push_back(log_peak_ - get_log_likelihood(iface));
    }
    return deltas;
}


Floats GaussianVMFMixturePairRestraint::get_well_energies() const {
    IMP_USAGE_CHECK(has_well_, "No well set; call set_well_depth() first");
    Floats energies;
    for (const double d : get_pose_excesses()) {
        energies.push_back(
            get_plateaued_well_energy(d, well_depth_, tail_fraction_));
    }
    return energies;
}


double GaussianVMFMixturePairRestraint::get_log_likelihood(
    const bbm::RigidInterface &iface) const {

    // get interface pose transform
    algebra::Transformation3D tr = iface.get_pose_transform();

    return get_log_mixture(tr.get_rotation().get_quaternion(),
                           tr.get_translation());
}


double GaussianVMFMixturePairRestraint::get_log_mixture(
    const algebra::Vector4D &q, const algebra::Vector3D &t) const {

    // get distance measures
    Floats dvals;
    for (unsigned int i=0; i < num_components_; ++i) {
        dvals.push_back(get_distance_measure(q, t, i));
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
    if (has_well_) {
        // the well replaces log p_c by -E_c
        const Floats energies = get_well_energies();
        for (unsigned int c=0; c < ifaces_.size(); ++c) {
            if (beta_ == 1.0) {
                terms.push_back(log_pi_[c] - energies[c]);
            } else {
                terms.push_back(log_pi_[c] - beta_ * energies[c]);
            }
        }
        return terms;
    }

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

    // the well energies are already relative to the unbound state
    if (has_well_) {
        return -logprob;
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
    return get_distance_measure(tr.get_rotation().get_quaternion(),
                                tr.get_translation(), i);
}


Float GaussianVMFMixturePairRestraint::get_distance_measure(
    const algebra::Vector4D &q, const algebra::Vector3D &t,
    const unsigned int i) const {

    // rotation. The component is the antipodally symmetric VMF,
    // 0.5*VMF(mu) + 0.5*VMF(-mu) = cosh(kappa*q.mu) up to the shared
    // normalizer, so that q and -q -- the same rotation -- always score
    // the same. See log_cosh() in the header for why this is needed and
    // why logconst_ does not change.
    const double d_rot = q * mu_q_[i];
    
    // translation
    algebra::Vector3D y = t - mu_t_[i];
    double d_trans = 0.0;
    for (unsigned int j=0; j<3; ++j) {
        //d_trans += std::pow(y[j] / (sigma_[j] + EPS), 2);
        d_trans += (y[j] * y[j]) / (sigma_[j]*sigma_[j] + EPS);
    }

    return log_cosh(kappa_ * d_rot) - 0.5 * d_trans;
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
