/**
 *  \file IMP/bbm/GaussianVMFMixtureGrooveRestraint.h
 *  \brief One motif per groove: BBM wells competing for shared binding
 *  \brief sites.
 *
 *  Copyright 2007-2026 IMP Inventors. All rights reserved.
 *
 */

#ifndef IMPBBM_GAUSSIAN_VMF_MIXTURE_GROOVE_RESTRAINT_H
#define IMPBBM_GAUSSIAN_VMF_MIXTURE_GROOVE_RESTRAINT_H

#include <IMP/bbm/bbm_config.h>
#include <IMP/Restraint.h>
#include <IMP/bbm/GaussianVMFMixturePairRestraint.h>
#include <cmath>

IMPBBM_BEGIN_NAMESPACE

//! Groove free energies switch to a shifted sum above this well depth (kT)
const double BBM_GROOVE_DEEP = 30.0;

//! BBM wells of several motif-groove pairs, with one motif per groove.
/** Each copy pair of each given GaussianVMFMixturePairRestraint (which must
    have a well, see GaussianVMFMixturePairRestraint::set_well_depth()) is
    one candidate motif in one groove. A groove holds at most one motif, so
    its candidates compete rather than add up:
    \f[
    S = \sum_g -\log\Big(1 + \sum_{c \in g} \big(e^{-E_c} - 1\big)\Big)
    \f]
    the free energy of a site that is either empty (weight 1) or holds one
    of its candidates (weight \f$e^{-E_c}\f$). With one candidate per groove
    \f$S = \sum_c E_c\f$; two motifs docked in the same groove score about
    \f$-\epsilon - \log 2\f$ rather than \f$-2\epsilon\f$. Candidates far
    from the groove (\f$E_c \to 0\f$) do not count. The copy-pair priors and
    beta of the given restraints are not used.

    The given restraints only supply the energies and should not be added
    to the scoring function themselves.

    Only grooves are limited to one motif: two grooves on the same motif
    are kept apart by excluded volume between the groove domains, which
    this restraint does not provide.
 */
class IMPBBMEXPORT GaussianVMFMixtureGrooveRestraint : public Restraint {
    public:
        //! grooves[k][c]: groove of copy pair c of restraint k (any
        //! non-negative labels; equal labels are the same groove)
        GaussianVMFMixtureGrooveRestraint(Model *m,
            const GaussianVMFMixturePairRestraints &pair_restraints,
            const IntsList &grooves,
            std::string name="GaussianVMFMixtureGrooveRestraint_%1%");

        virtual double unprotected_evaluate(
            IMP::DerivativeAccumulator *accum) const override;

        virtual IMP::ModelObjectsTemp do_get_inputs() const override;

        unsigned int get_number_of_grooves() const { return n_grooves_; }

        //! The pair restraints supplying the candidate energies
        GaussianVMFMixturePairRestraints get_pair_restraints() const {
          return GaussianVMFMixturePairRestraints(rs_.begin(), rs_.end());
        }

        //! Compact groove index (0..n-1) of each candidate, flattened over
        //! restraints and copy pairs in the order given
        Ints get_groove_indices() const { return groove_; }

        //! Probability that each groove holds a motif, W_g / (1 + W_g)
        Floats get_groove_occupancies() const;

        //! Probability that each candidate holds its groove,
        //! (e^-E_c - 1) / (1 + W_g), flattened over restraints and copy
        //! pairs in the order given
        Floats get_candidate_occupancies() const;

        IMP_OBJECT_METHODS(GaussianVMFMixtureGrooveRestraint);

    private:
        Vector<PointerMember<GaussianVMFMixturePairRestraint> > rs_;
        Ints groove_;              // compact groove index per candidate
        unsigned int n_grooves_;

        Floats get_energies() const;
        //! log(1 + W_g) per groove, W_g = sum over the candidates of
        //! groove g of e^-E_c - 1
        Floats get_log_partitions(const Floats &energies) const;
};

IMP_OBJECTS(GaussianVMFMixtureGrooveRestraint,
            GaussianVMFMixtureGrooveRestraints);

IMPBBM_END_NAMESPACE

#endif /* IMPBBM_GAUSSIAN_VMF_MIXTURE_GROOVE_RESTRAINT_H */
