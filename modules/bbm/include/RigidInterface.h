/**
 *  \file IMP/bbm/RigidInterface.h
 *  \brief Characterizes the (3D) interface between two rigid bodies
 *  \brief and aligns an interface with a given reference interface.
 *
 *  Copyright 2007-2026 IMP Inventors. All rights reserved.
 */

#ifndef IMPBBM_RIGID_INTERFACE_H
#define IMPBBM_RIGID_INTERFACE_H

#include <IMP/bbm/bbm_config.h>
#include <IMP/algebra.h>
#include <IMP/core/XYZ.h>
#include <Eigen/Dense>
#include <IMP/core/rigid_bodies.h>

IMPBBM_BEGIN_NAMESPACE

class IMPBBMEXPORT RigidInterface
{
  public:
    // constructors and destructors

    /** Empty interface. Required because IMP_VALUES puts RigidInterface in
        an IMP::Vector, which needs a default constructor. */
    RigidInterface() : c_ref_(0, 0, 0), use_rb_(false) {}

    RigidInterface(Model *m, 
        const ParticleIndexes &ps0, const ParticleIndexes &ps1);

    IMP_CXX11_DEFAULT_COPY_CONSTRUCTOR(RigidInterface);

    ~RigidInterface() {}

    // set reference coords
    void set_reference(
      const algebra::Vector3Ds &coords_0,
      const algebra::Vector3Ds &coords_1);

    // set reference coords and reference indices
    void set_reference(
      const algebra::Vector3Ds &coords_0,
      const algebra::Vector3Ds &coords_1,
      const Ints &indices_0,
      const Ints &indices_1);

    // get reference coords
    const algebra::Vector3Ds &get_reference_coordinates(const int i) const {
      if (i == 0) {return ref_coords_0_ ;} 
      else {return ref_coords_1_ ;}
    }

    // get reference indices
    const Ints &get_reference_indices(const int i) const {
      if (i == 0) {return ref_indices_0_;}
      else {return ref_indices_1_;}
    }

    // get particles
    const ParticleIndexes &get_particles(const int i) const {
      if (i == 0) {return ps0_;} 
      else {return ps1_; }
    }

    // true once set_reference() has been called
    bool get_has_reference() const {
      return !eff_xyzs0_.empty() && !eff_xyzs1_.empty();
    }

    // representation
    IMP_SHOWABLE_INLINE(RigidInterface,
                        {
                          if (get_has_reference()) {
                            get_pose_transform().show(out);
                          } else {
                            out << "unset RigidInterface";
                          }
                        });

    // workhorse function
    algebra::Transformation3D get_pose_transform() const; 

    // rigid bodies; get reference frame directly instead than
    // membrane coordinates
    ParticleIndexes get_rigid_bodies() const {
      ParticleIndexes ret;
      if (use_rb_) {
        ret.push_back(rb0_);
        ret.push_back(rb1_);
      }
      return ret;
    }
  
  private:
    // inputs
    ParticleIndexes ps0_; 
    ParticleIndexes ps1_;
    
    algebra::Vector3Ds ref_coords_0_;
    algebra::Vector3Ds ref_coords_1_;
    
    Ints ref_indices_0_;
    Ints ref_indices_1_;

    // other class variables
    IMP::core::XYZs xyzs0_;
    IMP::core::XYZs xyzs1_;

    IMP::core::XYZs eff_xyzs0_;
    IMP::core::XYZs eff_xyzs1_;

    algebra::Vector3Ds eff_ref_coords_0_;
    algebra::Vector3Ds eff_ref_coords_1_;

    // store reference
    algebra::Vector3D c_ref_;

    bool use_rb_;
    ParticleIndex rb0_, rb1_;
    algebra::Transformation3D A_;     // Kabsch(local_0 -> eff_ref_coords_0_)
    algebra::Transformation3D B_;     // Kabsch(local_1 -> eff_ref_coords_1_)
    algebra::Vector3D cen_local_1_;   // centroid of body 1 internal coords

    void setup_cache();
    void check_reference(const algebra::Vector3Ds &coords_0,
                         const algebra::Vector3Ds &coords_1) const;
} ;

IMP_VALUES(RigidInterface, RigidInterfaces);

IMPBBMEXPORT const algebra::ReferenceFrame3D 
get_principal_axes_reference_frame(const algebra::Vector3Ds &coords);


IMPBBM_END_NAMESPACE
#endif  /* IMPBBM_RIGID_INTERFACE_H */