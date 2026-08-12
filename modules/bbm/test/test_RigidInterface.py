import numpy as np

import IMP
import IMP.algebra
import IMP.atom
import IMP.core
import IMP.test

import IMP.bbm
import IMP.bbm.interface_cluster as ifc


# check if two poses are nearly equal
def _is_equal_pose_transform(tr1, tr2, atol=1e-5):
    q1 = tr1.get_rotation().get_quaternion()
    t1 = tr1.get_translation()
    pose1 = [*q1, *t1]

    q2 = tr2.get_rotation().get_quaternion()
    t2 = tr2.get_translation()
    pose2 = [*q2, *t2]

    return all([np.isclose(a, b, atol=atol)
                for (a, b) in zip(pose1, pose2)])


# verbatim Python copy of the C++ dof calculator
# i.e. RigidInterface::get_pose_transform() in src/RigidInterface.cpp
# Keep the two in step: the translation is taken from the centroids, not
# from the alignment transform, so that it is independent of the global
# coordinate origin
def _get_pose_transform(
    ps_0, ps_1, 
    ref_coords_0, ref_coords_1,
    ref_indices_0, ref_indices_1
):

    coords_0 = [p.get_coordinates() for p in ps_0]
    coords_1 = [p.get_coordinates() for p in ps_1]
    
    # calculate transform to align effective current coords
    tr_align = IMP.algebra.get_transformation_aligning_first_to_second(
        [coords_0[i] for i in ref_indices_0],
        [ref_coords_0[i] for i in ref_indices_0])
    
    # align effective particles
    transformed_coords_1 = []
    for i in ref_indices_1:
        transformed_coords_1.append(tr_align * coords_1[i])

    # rotation: relative orientation of rigid body 1 w.r.t. its reference,
    # from the effective (reference-point) alignment
    rot = IMP.algebra.get_transformation_aligning_first_to_second(
        transformed_coords_1,
        [ref_coords_1[i] for i in ref_indices_1]).get_rotation()

    # translation: displacement of the rigid body 1 centroid from its
    # reference centroid. Note this runs over *all* particles of rigid
    # body 1, not just the effective (reference-point) ones.
    c_cur = IMP.algebra.Vector3D(0, 0, 0)
    for c in coords_1:
        c_cur = c_cur + tr_align * c
    c_cur = c_cur / len(coords_1)

    c_ref = IMP.algebra.Vector3D(0, 0, 0)
    for c in ref_coords_1:
        c_ref = c_ref + c
    c_ref = c_ref / len(ref_coords_1)

    return IMP.algebra.Transformation3D(rot, c_cur - c_ref)


class Tests(IMP.test.TestCase):
    def _compare(self, pdb_file, use_7p=True):
        # reference structure
        m_ref, _, ps_ref = ifc.get_particles_from_pdb(
            self.get_input_file_name("1gp2_alpha_beta_model_ref.pdb"),
            selection1 = "A",
            selection2 = "B")
        
        ref_coords_0 = [p.get_coordinates() for p in ps_ref[0]]
        ref_coords_1 = [p.get_coordinates() for p in ps_ref[1]]
        
        if not use_7p:
            ref_indices_0 = [i for i in range(len(ref_coords_0))]
            ref_indices_1 = [i for i in range(len(ref_coords_1))]
        else:
            rp = ifc.ReferencePoints()
            ref_indices_0 = rp(ps_ref[0])
            ref_indices_1 = rp(ps_ref[1])
        
        # given structure
        m, _, ps = ifc.get_particles_from_pdb(
            self.get_input_file_name(pdb_file),
            selection1 = "A",
            selection2 = "B")
        
        iface = IMP.bbm.RigidInterface(m, *ps)
        if not use_7p:
            iface.set_reference(ref_coords_0, ref_coords_1)
        else:
            iface.set_reference(
                ref_coords_0, ref_coords_1, ref_indices_0, ref_indices_1
            )
        
        # calculate transformations from C++ and python and compare
        tr_cpp = iface.get_pose_transform()
        tr_py = _get_pose_transform(
            *ps, 
            ref_coords_0, ref_coords_1,
            ref_indices_0, ref_indices_1
        )
        
        assert _is_equal_pose_transform(tr_cpp, tr_py, atol=1e-3)
    
    
    def _test_invariance(self, use_7p=True):
        # reference structure
        m_ref, _, ps_ref = ifc.get_particles_from_pdb(
            self.get_input_file_name("1gp2_alpha_beta_model_ref.pdb"),
            selection1 = "A",
            selection2 = "B")
        
        # given model 1
        m1, _, ps1 = ifc.get_particles_from_pdb(
            self.get_input_file_name("1gp2_alpha_beta_model_1.pdb"),
            selection1 = "A",
            selection2 = "B")
        
        # given model 2
        m2, _, ps2 = ifc.get_particles_from_pdb(
            self.get_input_file_name("1gp2_alpha_beta_model_2.pdb"),
            selection1 = "A",
            selection2 = "B")
        
        rp = ifc.ReferencePoints()
        ref_indices_0 = rp(ps_ref[0])
        ref_indices_1 = rp(ps_ref[1])
        ref_coords_0 = [p.get_coordinates() for p in ps_ref[0]]
        ref_coords_1 = [p.get_coordinates() for p in ps_ref[1]]
        
        iface1 = IMP.bbm.RigidInterface(m1, *ps1)
        iface2 = IMP.bbm.RigidInterface(m2, *ps2)
        if not use_7p:
            iface1.set_reference(ref_coords_0, ref_coords_1)
            iface2.set_reference(ref_coords_0, ref_coords_1)
        else:
            iface1.set_reference(
                ref_coords_0, ref_coords_1,
                ref_indices_0, ref_indices_1
            )
            
            iface2.set_reference(
                ref_coords_0, ref_coords_1,
                ref_indices_0, ref_indices_1
                )
            
        tr1 = iface1.get_pose_transform()
        tr2 = iface2.get_pose_transform()
        assert _is_equal_pose_transform(tr1, tr2, atol=1e-3)
    
    
    def test_comparison(self):
        self._compare("1gp2_alpha_beta_model_1.pdb", use_7p=False)
        self._compare("1gp2_alpha_beta_model_1.pdb", use_7p=True)
        
        self._compare("1gp2_alpha_beta_model_2.pdb", use_7p=False)
        self._compare("1gp2_alpha_beta_model_2.pdb", use_7p=True)
    
    
    def test_invariance(self):
        self._test_invariance(use_7p=False)
        self._test_invariance(use_7p=True)
        
        
if __name__ == '__main__':
    IMP.test.main()



