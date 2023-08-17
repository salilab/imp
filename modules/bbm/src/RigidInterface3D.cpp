/**
 *  \file IMP/bbm/RigidInterface3d.h
 *  \brief Characterize a 3D interface between two rigid bodies as a 7D vector.
 *
 *  Copyright 2007-2021 IMP Inventors. All rights reserved.
 */

#include <IMP/bbm/RigidInterface3D.h>
#include <IMP/bbm/KabschRigidInterface3D.h>

IMPBBM_BEGIN_NAMESPACE

RigidInterface3D::RigidInterface3D(Model *m, 
    const ParticleIndexes &ps0, const ParticleIndexes &ps1) 
    : ps0_(ps0), ps1_(ps1) {
    
    for (ParticleIndex p : ps0_) {
        xyzs0_.push_back(IMP::core::XYZ(m, p)) ;
    }


    for (ParticleIndex p : ps1_) {
        xyzs1_.push_back(IMP::core::XYZ(m, p)) ;
    }
}

// set reference coordinates
void RigidInterface3D::set_reference(const algebra::Vector3Ds &coords) const {
    coords_ref_ = coords;
    hasReference_ = true;
}

// main workhorse method; get degrees of freedom
algebra::Transformation3D RigidInterface3D::get_pose_transform() const {
    
    // get coordinates rigid body 1
    algebra::Vector3Ds coords_0;
    for (IMP::core::XYZ xyz : xyzs0_) {
        coords_0.push_back(xyz.get_coordinates());
    }

    // get coordinates of rigid body 1
    algebra::Vector3Ds coords_1;
    for (IMP::core::XYZ xyz : xyzs1_) {
        coords_1.push_back(xyz.get_coordinates());
    }

    // transform coordinates to align with the reference
    if (hasReference_) {
        align_to_reference(coords_0, coords_1);
    }

    // get principal axes reference frame
    algebra::ReferenceFrame3D rf0 = \
    get_principal_axes_reference_frame(coords_0);
    
    algebra::ReferenceFrame3D rf1 = \
    get_principal_axes_reference_frame(coords_1);

    // calculate the transform to take rigid body 0 to rigid body 1
    algebra::ReferenceFrame3D rf_rel = rf0.get_local_reference_frame(rf1);
    return rf_rel.get_transformation_to();
}

// align coordinates with reference
void RigidInterface3D::align_to_reference(algebra::Vector3Ds &coords_0,
    algebra::Vector3Ds &coords_1) const {

    unsigned int i;
    tr_align_ = algebra::get_transformation_aligning_first_to_second(coords_0, coords_ref_);
    
    for (i = 0; i < coords_0.size(); ++i) {
        coords_0[i] = tr_align_ * coords_0[i];
    }

    for (i = 0; i < coords_1.size(); ++i) {
        coords_1[i] = tr_align_ * coords_1[i];
    }
} 

IMPBBM_END_NAMESPACE
