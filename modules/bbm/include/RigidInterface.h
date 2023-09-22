/**
 *  \file IMP/bbm/RigidInterface.h
 *  \brief Characterizes the (3D) interface between two rigid bodies
 *  \brief and aligns an interface with a given reference interface.
 *
 *  Copyright 2007-2021 IMP Inventors. All rights reserved.
 */

#ifndef IMPBBM_RIGID_INTERFACE_H
#define IMPBBM_RIGID_INTERFACE_H

#include <IMP/bbm/bbm_config.h>
#include <IMP/algebra.h>
#include <IMP/core/XYZ.h>
#include <Eigen/Dense>

IMPBBM_BEGIN_NAMESPACE

class IMPBBMEXPORT RigidInterface
{
  public:
    // constructors and destructors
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

    // representation
    IMP_SHOWABLE_INLINE(RigidInterface, 
                        { get_pose_transform().show(out); }
                        );

    // workhorse function
    algebra::Transformation3D get_pose_transform() const; 

  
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

} ;

IMP_VALUES(RigidInterface, RigidInterfaces);

IMPBBMEXPORT const algebra::ReferenceFrame3D 
get_principal_axes_reference_frame(const algebra::Vector3Ds &coords);


IMPBBM_END_NAMESPACE
#endif  /* IMPBBM_RIGID_INTERFACE_H */