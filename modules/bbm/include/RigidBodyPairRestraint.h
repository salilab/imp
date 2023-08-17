/**
 *  \file IMP/bbm/RigidBodyPairRestraint.h
 *  \brief Restraint on the 7D interface vector between two rigid bodies.
 *
 *  Copyright 2007-2021 IMP Inventors. All rights reserved.
 *
 */

#ifndef IMPBBN_RIGID_BODY_PAIR_RESTRAINT_H
#define IMPBBM_RIGID_BODY_PAIR_RESTRAINT_H

#include <IMP/bbm/bbm_config.h>
#include <IMP/algebra.h>
#include <IMP/bbm/RigidInterface3D.h>
#include <IMP/bbm/KabschRigidInterface3D.h>

IMPBBM_BEGIN_NAMESPACE

class IMPBBMEXPORT RigidBodyPairRestraint : public Restraint {
    public:
        RigidBodyPairRestraint(Model *m,
                const bbm::KabschRigidInterface3D &iface,
                const algebra::Transformation3D &tr0,
                const double &kappa_r, 
                const double &kappa_t, 
                std::string name="RigidBodyPairRestraint_%1%");

        virtual double unprotected_evaluate(IMP::DerivativeAccumulator *accum) const override;
    
        virtual IMP::ModelObjectsTemp do_get_inputs() const override;

        IMP_OBJECT_METHODS(RigidBodyPairRestraint);
    
    private:
        bbm::KabschRigidInterface3D iface_;
        algebra::Transformation3D tr0_;
        Float kappa_r_, kappa_t_;
};

IMPBBM_END_NAMESPACE

#endif /* IMPBBM_RIGID_BODY_PAIR_RESTRAINT_H */
