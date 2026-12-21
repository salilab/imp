/**
 *  \file IMP/bbm/RigidInterface.cpp
 *  \brief Characterizes the (3D) interface between two rigid bodies
 *  \brief and aligns an interface with a given reference interface.
 *
 *  Copyright 2007-2026 IMP Inventors. All rights reserved.
 */

#include <IMP/bbm/RigidInterface.h>

IMPBBM_BEGIN_NAMESPACE

namespace {

// true if every particle is a rigid member of the same rigid body
bool get_single_rigid_body(Model *m, const ParticleIndexes &ps,
                           ParticleIndex &rb) {
    if (ps.empty()) return false;

    for (unsigned int i = 0; i < ps.size(); ++i) {
        if (!IMP::core::RigidMember::get_is_setup(m, ps[i])) return false;

        ParticleIndex this_rb = IMP::core::RigidMember(m, ps[i])
                                    .get_rigid_body().get_particle_index();
        if (i == 0) {
            rb = this_rb;
        } else if (this_rb != rb) {
            return false;
        }
    }
    return true;
}
}

/* Precompute everything in get_pose_transform() that does not depend on the
   current configuration.
*/

void RigidInterface::setup_cache() {
    // Cache the centroid of ref_coords_1_.
    //   c_cur         core::XYZ decorators reading the current
    //                 model state. Moves with the rigid body,
    //                 and is recomputed on every call.
    //   c_ref_        algebra::Vector3Ds of plain values
    //                 copied in by set_reference() from the
    //                 parameterization.

    c_ref_ = algebra::Vector3D(0, 0, 0);
    for (const algebra::Vector3D &x : ref_coords_1_) {
        c_ref_ += x;
    }
    if (!ref_coords_1_.empty()) {
        c_ref_ /= (double) ref_coords_1_.size();
    }

    use_rb_ = false;
    if (xyzs0_.empty() || xyzs1_.empty()) return;
    if (eff_xyzs0_.empty() || eff_xyzs1_.empty()) return;

    Model *m = xyzs0_[0].get_model();
    if (!get_single_rigid_body(m, ps0_, rb0_)) return;
    if (!get_single_rigid_body(m, ps1_, rb1_)) return;

    algebra::Vector3Ds loc0, loc1;
    for (const IMP::core::XYZ &p : eff_xyzs0_) {
        loc0.push_back(IMP::core::RigidMember(m, p.get_particle_index())
                           .get_internal_coordinates());
    }
    for (const IMP::core::XYZ &p : eff_xyzs1_) {
        loc1.push_back(IMP::core::RigidMember(m, p.get_particle_index())
                           .get_internal_coordinates());
    }

    A_ = algebra::get_transformation_aligning_first_to_second(
             loc0, eff_ref_coords_0_);
    B_ = algebra::get_transformation_aligning_first_to_second(
             loc1, eff_ref_coords_1_);

    cen_local_1_ = algebra::Vector3D(0, 0, 0);
    for (const IMP::core::XYZ &p : xyzs1_) {
        cen_local_1_ += IMP::core::RigidMember(m, p.get_particle_index())
                            .get_internal_coordinates();
    }
    cen_local_1_ /= (double) xyzs1_.size();

    use_rb_ = true;
}

RigidInterface::RigidInterface(Model *m,
    const ParticleIndexes &ps0, const ParticleIndexes &ps1) 
    : ps0_(ps0), ps1_(ps1), c_ref_(0, 0, 0), use_rb_(false) {
    
    for (ParticleIndex p : ps0_) {
        xyzs0_.push_back(IMP::core::XYZ(m, p)) ;
    }


    for (ParticleIndex p : ps1_) {
        xyzs1_.push_back(IMP::core::XYZ(m, p)) ;
    }
}


// one reference coordinate per particle of each body
void RigidInterface::check_reference(
    const algebra::Vector3Ds &coords_0,
    const algebra::Vector3Ds &coords_1) const {
    IMP_USAGE_CHECK(!coords_0.empty() && !coords_1.empty(),
                    "Reference coordinates must not be empty");
    IMP_USAGE_CHECK(coords_0.size() == xyzs0_.size(),
                    "Got " << coords_0.size() << " reference coordinates "
                    << "for " << xyzs0_.size() << " particles of body 0");
    IMP_USAGE_CHECK(coords_1.size() == xyzs1_.size(),
                    "Got " << coords_1.size() << " reference coordinates "
                    << "for " << xyzs1_.size() << " particles of body 1");
}


// set reference coordinates
void RigidInterface::set_reference(
    const algebra::Vector3Ds &coords_0,
    const algebra::Vector3Ds &coords_1) {

    check_reference(coords_0, coords_1);

    ref_coords_0_ = coords_0;
    ref_coords_1_ = coords_1;

    ref_indices_0_.clear();
    ref_indices_1_.clear();
    for (size_t i=0; i < ref_coords_0_.size(); ++i) {
        ref_indices_0_.push_back(i);
    }

    for (size_t i=0; i < ref_coords_1_.size(); ++i) {
        ref_indices_1_.push_back(i);
    }

    eff_ref_coords_0_ = coords_0;
    eff_xyzs0_ = xyzs0_;
    
    eff_ref_coords_1_ = coords_1;
    eff_xyzs1_ = xyzs1_;

    setup_cache();
}


// set reference coordinates and reference indices
void RigidInterface::set_reference(
    const algebra::Vector3Ds &coords_0,
    const algebra::Vector3Ds &coords_1,
    const Ints &indices_0,
    const Ints &indices_1) {

    check_reference(coords_0, coords_1);
    IMP_USAGE_CHECK(!indices_0.empty() && !indices_1.empty(),
                    "Reference indices must not be empty");
    for (const int i : indices_0) {
        IMP_USAGE_CHECK(i >= 0 && i < (int) coords_0.size(),
                        "Reference index " << i << " out of range for "
                        << coords_0.size() << " coordinates of body 0");
    }
    for (const int i : indices_1) {
        IMP_USAGE_CHECK(i >= 0 && i < (int) coords_1.size(),
                        "Reference index " << i << " out of range for "
                        << coords_1.size() << " coordinates of body 1");
    }

    ref_coords_0_ = coords_0;
    ref_coords_1_ = coords_1;
    ref_indices_0_ = indices_0;
    ref_indices_1_ = indices_1;

    eff_ref_coords_0_.clear();
    eff_xyzs0_.clear();
    eff_ref_coords_1_.clear();
    eff_xyzs1_.clear();

    Ints::const_iterator it;

    for (it=indices_0.begin(); it != indices_0.end(); ++it) {
        eff_ref_coords_0_.push_back(coords_0.at(*it));
        eff_xyzs0_.push_back(xyzs0_.at(*it));
    }

    for (it=indices_1.begin(); it != indices_1.end(); ++it) {
        eff_ref_coords_1_.push_back(coords_1.at(*it));
        eff_xyzs1_.push_back(xyzs1_.at(*it));
    }

    setup_cache();
}


// get pose transform: main workhorse function
algebra::Transformation3D RigidInterface::get_pose_transform() const {

    IMP_USAGE_CHECK(get_has_reference(),
                    "No reference set; call set_reference() first");

    // Since we have two rigid bodies the alignments below are cached
    // with the reference frames

    if (use_rb_) {
        Model *m = xyzs0_[0].get_model();

        algebra::Transformation3D rf0 = IMP::core::RigidBody(m, rb0_)
            .get_reference_frame().get_transformation_to();
        algebra::Transformation3D rf1 = IMP::core::RigidBody(m, rb1_)
            .get_reference_frame().get_transformation_to();

        algebra::Transformation3D tr_align = A_ * rf0.get_inverse();

        algebra::Rotation3D rot =
            (B_ * (tr_align * rf1).get_inverse()).get_rotation();

        // the centroid is affine in the coordinates, so it can be carried
        // through the transforms instead of accumulated per particle
        algebra::Vector3D c_cur = tr_align * (rf1 * cen_local_1_);
    
        return algebra::Transformation3D(rot, c_cur - c_ref_);
    }

    // Not sure when it might not be Rbs, leaving the code just in case
    // get effective coordinates of rigid body 0
    algebra::Vector3Ds eff_coords_0;
    for (IMP::core::XYZ p : eff_xyzs0_) {
        eff_coords_0.push_back(p.get_coordinates());
    }
    
    // calculate transform to align effective current coords
    // with effective reference coords, (both for rigid body 0)
    algebra::Transformation3D tr_align = algebra::get_transformation_aligning_first_to_second(
        eff_coords_0, eff_ref_coords_0_);

    // apply above transform to effective particles of rigid body 1
    algebra::Vector3Ds transformed_eff_coords_1;
    for (IMP::core::XYZ p : eff_xyzs1_) {
        transformed_eff_coords_1.push_back(tr_align * p.get_coordinates());
    }

    // rotation: relative orientation of rigid body 1 w.r.t. its reference,
    // from the effective (reference-point) alignment
    algebra::Rotation3D rot =
        algebra::get_transformation_aligning_first_to_second(
            transformed_eff_coords_1, eff_ref_coords_1_).get_rotation();

    // translation: displacement of the rigid body 1 centroid from its
    // reference centroid. Using the centroid (rather than the raw alignment
    // translation) makes the translation independent of the global coordinate
    // origin and prevents rotations from leaking into the translation term.
    algebra::Vector3D c_cur(0, 0, 0);
    for (IMP::core::XYZ p : xyzs1_) {
        c_cur += tr_align * p.get_coordinates();
    }
    c_cur /= (double) xyzs1_.size();

    // c_ref_ is the centroid of ref_coords_1_, cached
    return algebra::Transformation3D(rot, c_cur - c_ref_);
}


// get principal axes reference frame
const algebra::ReferenceFrame3D get_principal_axes_reference_frame(
const algebra::Vector3Ds &coords) {

    IMP_USAGE_CHECK(!coords.empty(), "No coordinates given");

    // get center
    algebra::Vector3D center (0,0,0);
    for (algebra::Vector3D c : coords) {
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