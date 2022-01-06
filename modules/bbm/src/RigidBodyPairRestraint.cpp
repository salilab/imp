/**
 *  \file IMP/bbm/RigidBodyPairRestraint.h
 *  \brief Restraint on the 7D interface vector between two rigid bodies.
 *
 *  Copyright 2007-2021 IMP Inventors. All rights reserved.
 *
 */

#include <IMP/bbm/RigidBodyPairRestraint.h>
#include <cmath>

IMPBBM_BEGIN_NAMESPACE

RigidBodyPairRestraint::RigidBodyPairRestraint(
    Model *m,
    const bbm::KabschRigidInterface3D &iface,
    const algebra::Transformation3D &tr0,
    const double &kappa_r,
    const double &kappa_t,
    std::string name)
    
    : Restraint(m, name), iface_(iface), tr0_(tr0),
    kappa_r_(kappa_r), kappa_t_(kappa_t) {}


double RigidBodyPairRestraint::unprotected_evaluate(
    IMP::DerivativeAccumulator *accum) const {
    
    algebra::Transformation3D tr = iface_.get_pose_transform();

    // translation difference
    double dt = (tr.get_translation() - tr0_.get_translation()).get_magnitude();

    // rotation difference
    algebra::Vector4D q = tr.get_rotation().get_quaternion();
    algebra::Vector4D q0 = tr0_.get_rotation().get_quaternion();
    double dr = 1.0 - std::abs(q * q0);

    // calculate the log-posterior contribution to the score
    // inspired by: https://www.ri.cmu.edu/pub_files/pub4/kuffner_james_2004_1/kuffner_james_2004_1.pdf
    // the * operator is overloaded to return a dot product for algebra::Vector3D objects
    const double score = kappa_r_ * dr + kappa_t_ * dt;
    return score;
}

ModelObjectsTemp RigidBodyPairRestraint::do_get_inputs() const {
    ParticleIndexes ps0 = iface_.get_particles(0);
    ParticleIndexes ps1 = iface_.get_particles(1);
    
    ModelObjectsTemp ret;
    IMP_FOREACH(ParticleIndex p, ps0) {
        ret.push_back(get_model()->get_particle(p));
    }

    IMP_FOREACH(ParticleIndex p, ps1) {
        ret.push_back(get_model()->get_particle(p));
    }
    
    return ret;
}

IMPBBM_END_NAMESPACE
