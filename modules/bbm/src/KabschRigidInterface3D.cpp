/**
 *  \file IMP/bbm/KabschRigidInterface3d.h
 *  \brief Characterize a 3D interface between two rigid bodies as a 7D vector, 
 *  \brief using Kabsch-Sander min RMSD alignment transforms.
 *
 *  Copyright 2007-2021 IMP Inventors. All rights reserved.
 */

#include <IMP/bbm/KabschRigidInterface3D.h>

IMPBBM_BEGIN_NAMESPACE

KabschRigidInterface3D::KabschRigidInterface3D(Model *m,
    const ParticleIndexes &ps0, const ParticleIndexes &ps1) 
    : ps0_(ps0), ps1_(ps1) {
    
    IMP_FOREACH(ParticleIndex p, ps0_) {
        xyzs0_.push_back(IMP::core::XYZ(m, p)) ;
    }


    IMP_FOREACH(ParticleIndex p, ps1_) {
        xyzs1_.push_back(IMP::core::XYZ(m, p)) ;
    }
}


// set reference coordinates
void KabschRigidInterface3D::set_reference(
    const algebra::Vector3Ds &coords_0,
    const algebra::Vector3Ds &coords_1) {
      
    ref_coords_0_ = coords_0;
    ref_coords_1_ = coords_1;
      
    for (int i=0; i < ref_coords_0_.size(); ++i) {
        ref_indices_0_.push_back(i);
    }

    for (int i=0; i < ref_coords_1_.size(); ++i) {
        ref_indices_1_.push_back(i);
    }

    eff_ref_coords_0_ = coords_0;
    eff_xyzs0_ = xyzs0_;
    
    eff_ref_coords_1_ = coords_1;
    eff_xyzs1_ = xyzs1_;

}


// set reference coordinates and reference indices
void KabschRigidInterface3D::set_reference(
    const algebra::Vector3Ds &coords_0,
    const algebra::Vector3Ds &coords_1,
    const Ints &indices_0,
    const Ints &indices_1) {
      
    ref_coords_0_ = coords_0;
    ref_coords_1_ = coords_1;
    ref_indices_0_ = indices_0;
    ref_indices_1_ = indices_1;

    Ints::const_iterator it;
      
    for (it=indices_0.begin(); it != indices_0.end(); ++it) {
        eff_ref_coords_0_.push_back(coords_0.at(*it));
        eff_xyzs0_.push_back(xyzs0_.at(*it));
    }

    for (it=indices_1.begin(); it != indices_1.end(); ++it) {
        eff_ref_coords_1_.push_back(coords_1.at(*it));
        eff_xyzs1_.push_back(xyzs1_.at(*it));
    }
}


// get pose transform: main workhorse function
algebra::Transformation3D KabschRigidInterface3D::get_pose_transform() const {
    
    // get effective coordinates of rigid body 0
    algebra::Vector3Ds eff_coords_0;
    IMP_FOREACH(IMP::core::XYZ p, eff_xyzs0_) {
        eff_coords_0.push_back(p.get_coordinates());
    }
    
    // calculate transform to align effective current coords
    // with effective reference coords, (both for rigid body 0)
    algebra::Transformation3D tr_align = algebra::get_transformation_aligning_first_to_second(
        eff_coords_0, eff_ref_coords_0_);

    // apply above transform to effective particles of rigid body 1
    algebra::Vector3Ds transformed_eff_coords_1;
    IMP_FOREACH(IMP::core::XYZ p, eff_xyzs1_) {
        transformed_eff_coords_1.push_back(tr_align * p.get_coordinates());
    }

    // calculate transform to align effective current coords
    // with effective reference coords (both for rigid body 1)
    return algebra::get_transformation_aligning_first_to_second(
        transformed_eff_coords_1, eff_ref_coords_1_);
}


// get principal axes reference frame
const algebra::ReferenceFrame3D get_principal_axes_reference_frame(
const algebra::Vector3Ds &coords) {

    // get center
    algebra::Vector3D center (0,0,0);
    IMP_FOREACH(algebra::Vector3D c, coords) {
        center += c;
    }
    center /= coords.size();

    //  get inertia tensor
    Eigen::Matrix3d I = Eigen::Matrix3d::Zero();
    for (unsigned int k = 0; k < coords.size(); ++k) {
        Eigen::Matrix3d this_I = Eigen::Matrix3d::Zero();
        algebra::Vector3D c = coords[k] - center;
        for (unsigned int i = 0; i < 3; ++i) {
            for (unsigned int j = 0; j < 3; ++j) {
                this_I(i,j) = -c[i] * c[j];

                if (i == j) {
                    this_I(i, j) += c.get_squared_magnitude();
                }
            }
        }
        I += this_I;
    }

    // get rotation matrix from inertia tensor
    Eigen::SelfAdjointEigenSolver<Eigen::Matrix3d> eig(I);
    Eigen::Matrix3d rm = eig.eigenvectors();
    if (rm.determinant() < 0) {
        rm *= -1.0;
    }

    algebra::Rotation3D rot = algebra::get_rotation_from_matrix(rm);
    return algebra::ReferenceFrame3D( algebra::Transformation3D(rot, center));
}

IMPBBM_END_NAMESPACE
