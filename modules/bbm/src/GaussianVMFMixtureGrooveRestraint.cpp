/**
 *  \file IMP/bbm/GaussianVMFMixtureGrooveRestraint.cpp
 *  \brief One motif per groove: BBM wells competing for shared binding
 *  \brief sites.
 *
 *  Copyright 2007-2026 IMP Inventors. All rights reserved.
 *
 */

#include <IMP/bbm/GaussianVMFMixtureGrooveRestraint.h>
#include <map>
#include <set>

IMPBBM_BEGIN_NAMESPACE

GaussianVMFMixtureGrooveRestraint::GaussianVMFMixtureGrooveRestraint(
    Model *m,
    const GaussianVMFMixturePairRestraints &pair_restraints,
    const IntsList &grooves,
    std::string name)

    : Restraint(m, name) {

    IMP_USAGE_CHECK(!pair_restraints.empty(),
                    "At least one pair restraint is required");
    IMP_USAGE_CHECK(pair_restraints.size() == grooves.size(),
                    "Got " << pair_restraints.size() << " restraints but "
                    << grooves.size() << " groove lists");

    // relabel the grooves 0..n-1 in order of first appearance
    std::map<int, int> index;
    for (unsigned int k=0; k < pair_restraints.size(); ++k) {
        GaussianVMFMixturePairRestraint *r = pair_restraints[k];
        IMP_USAGE_CHECK(r->get_has_well(),
                        "Restraint " << r->get_name() << " has no well;"
                        " call set_well_depth() on it first");
        IMP_USAGE_CHECK(grooves[k].size() == r->get_number_of_copy_pairs(),
                        "Restraint " << r->get_name() << " has "
                        << r->get_number_of_copy_pairs() << " copy pairs but "
                        << grooves[k].size() << " grooves");
        rs_.push_back(r);
        for (const int g : grooves[k]) {
            IMP_USAGE_CHECK(g >= 0, "Groove labels must be non-negative");
            auto it = index.find(g);
            if (it == index.end()) {
                it = index.insert(std::make_pair(g, (int)index.size())).first;
            }
            groove_.push_back(it->second);
        }
    }
    n_grooves_ = index.size();
}


Floats GaussianVMFMixtureGrooveRestraint::get_energies() const {
    Floats energies;
    for (const auto &r : rs_) {
        const Floats e = r->get_well_energies();
        energies.insert(energies.end(), e.begin(), e.end());
    }
    return energies;
}


Floats GaussianVMFMixtureGrooveRestraint::get_log_partitions(
    const Floats &energies) const {
    // log(1 + W_g), W_g = sum_c (e^u_c - 1), u_c = -E_c >= 0. Shallow
    // grooves sum expm1 directly (exact, no cancellation for far
    // candidates); deep ones factor out e^M, M = max u_c, as e^u_c
    // overflows long before the score does
    std::vector<double> top(n_grooves_, 0.0);
    std::vector<unsigned int> m(n_grooves_, 0);
    for (unsigned int c=0; c < energies.size(); ++c) {
        top[groove_[c]] = std::max(top[groove_[c]], -energies[c]);
        ++m[groove_[c]];
    }
    Floats w(n_grooves_, 0.0);
    for (unsigned int c=0; c < energies.size(); ++c) {
        const unsigned int g = groove_[c];
        const double u = std::max(-energies[c], 0.0);
        if (top[g] < BBM_GROOVE_DEEP) {
            w[g] += std::expm1(u);
        } else {
            w[g] += std::exp(u - top[g]);
        }
    }
    Floats log_z(n_grooves_);
    for (unsigned int g=0; g < n_grooves_; ++g) {
        if (top[g] < BBM_GROOVE_DEEP) {
            log_z[g] = std::log1p(w[g]);
        } else {
            log_z[g] = top[g] + std::log(w[g] + (1.0 - m[g])
                                                * std::exp(-top[g]));
        }
    }
    return log_z;
}


double GaussianVMFMixtureGrooveRestraint::unprotected_evaluate(
    IMP::DerivativeAccumulator *) const {
    double score = 0.0;
    for (const double lz : get_log_partitions(get_energies())) {
        score -= lz;
    }
    return score;
}


Floats GaussianVMFMixtureGrooveRestraint::get_groove_occupancies() const {
    // W_g / (1 + W_g) = 1 - e^-log(1 + W_g)
    Floats occ = get_log_partitions(get_energies());
    for (double &x : occ) {
        x = -std::expm1(-x);
    }
    return occ;
}


Floats GaussianVMFMixtureGrooveRestraint::get_candidate_occupancies() const {
    // (e^u_c - 1) / (1 + W_g) = e^(u_c - log(1 + W_g)) (1 - e^-u_c), with
    // u_c <= log(1 + W_g)
    const Floats energies = get_energies();
    const Floats log_z = get_log_partitions(energies);
    Floats occ;
    for (unsigned int c=0; c < energies.size(); ++c) {
        const double u = std::max(-energies[c], 0.0);
        occ.push_back(std::exp(u - log_z[groove_[c]]) * -std::expm1(-u));
    }
    return occ;
}


ModelObjectsTemp GaussianVMFMixtureGrooveRestraint::do_get_inputs() const {
    std::set<ModelObject *> seen;
    ModelObjectsTemp ret;
    for (const auto &r : rs_) {
        for (ModelObject *o : r->get_inputs()) {
            if (seen.insert(o).second) {
                ret.push_back(o);
            }
        }
    }
    return ret;
}

IMPBBM_END_NAMESPACE
