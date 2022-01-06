/**
 *  \file IMP/bbm/RigidInterface3d.h
 *  \brief Characterize a 3D interface between two rigid bodies as a 7D vector.
 *
 *  Copyright 2007-2021 IMP Inventors. All rights reserved.
 */

#ifndef IMPBBM_RIGID_INTERFACE_3D_H
#define IMPBBM_RIGID_INTERFACE_3D_H

#include <IMP/bbm/bbm_config.h>
#include <IMP/algebra.h>
#include <IMP/core/XYZ.h>
#include <Eigen/Dense>

IMPBBM_BEGIN_NAMESPACE

class IMPBBMEXPORT RigidInterface3D
{
  public:
    // constructors and destructors
    RigidInterface3D(Model *m, 
        const ParticleIndexes &ps0, const ParticleIndexes &ps1);

    IMP_CXX11_DEFAULT_COPY_CONSTRUCTOR(RigidInterface3D);

    ~RigidInterface3D() {}

    // setters and getters
    void set_reference(const algebra::Vector3Ds &coords) const;

    const algebra::Vector3Ds &get_reference_coordinates() const {
      return coords_ref_;
    }

    const ParticleIndexes &get_particles(unsigned int i) const {
      if (i == 0) {return ps0_;} 
      else {return ps1_; }
    }

    // representation
    IMP_SHOWABLE_INLINE(RigidInterface3D, { get_pose_transform().show(out); });

    // workhorse functions
    algebra::Transformation3D get_reference_alignment_transform() const {
      return tr_align_;
    }
    
    algebra::Transformation3D get_pose_transform() const; 

  
  private:
    ParticleIndexes ps0_;
    ParticleIndexes ps1_;
    mutable algebra::Vector3Ds coords_ref_;
    mutable bool hasReference_ = false;

    IMP::core::XYZs xyzs0_;
    IMP::core::XYZs xyzs1_;
    mutable algebra::Transformation3D tr_align_ = algebra::get_identity_transformation_3d();

    void align_to_reference(algebra::Vector3Ds &coords_0,
    algebra::Vector3Ds &coords_1) const ;

} ;

IMP_VALUES(RigidInterface3D, RigidInterface3Ds);


IMPBBM_END_NAMESPACE
#endif  /* IMPBBM_RIGID_INTERFACE_3D_H */
