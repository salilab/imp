import numpy as np

import IMP
import IMP.algebra
import IMP.atom
import IMP.core
import IMP.test

import IMP.bbm
import IMP.bbm.util as util


# verbatim Python copy of the C++ dof calculator
def _get_pose_transform(ps0, ps1, coords_ref=None):
    coords_0 = [p.get_coordinates() for p in ps0]
    coords_1 = [p.get_coordinates() for p in ps1]
    if coords_ref is not None:
        tr = IMP.algebra.get_transformation_aligning_first_to_second(
            coords_0, coords_ref)
        for i, c in enumerate(coords_0):
            coords_0[i] = tr * c
        
        for i,c in enumerate(coords_1):
            coords_1[i] = tr * c
    
    rf0 = IMP.bbm.get_principal_axes_reference_frame(coords_0)
    rf1 = IMP.bbm.get_principal_axes_reference_frame(coords_1)
    tr = rf0.get_local_reference_frame(rf1).get_transformation_to()
    return tr


class Tests(IMP.test.TestCase):
    def test_comparison(self):
        pdb_file = self.get_input_file_name("1gp2_alpha_beta_model_1.pdb")
        m0, _, ps0 = util.get_particles_from_pdb(pdb_file, ["A", "B"])
        iface0 = IMP.bbm.RigidInterface3D(m0, *ps0)

        pdb_file = self.get_input_file_name("1gp2_alpha_beta_model_1.pdb")
        m1, _, ps1 = util.get_particles_from_pdb(pdb_file, ["A", "B"])
        iface1 = IMP.bbm.RigidInterface3D(m1, *ps1)

        tr0_cpp = iface0.get_pose_transform()
        tr0 = _get_pose_transform(*ps0)
        assert util.is_equal_pose_transform(tr0, tr0_cpp, atol=1e-3)

        tr1_cpp = iface1.get_pose_transform()
        tr1 = _get_pose_transform(*ps1)
        assert util.is_equal_pose_transform(tr0, tr0_cpp, atol=1e-3)

    
    def test_invariance(self):
        # reference rigid body taken from model 1
        ref_pdb_file = self.get_input_file_name("1gp2_alpha_beta_model_ref.pdb")
        m_ref, _, ps_ref = util.get_particles_from_pdb(ref_pdb_file, ["A", "B"])
        ref_coords = [IMP.core.XYZR(p).get_coordinates() for p in ps_ref[0]]
        
        # interface for model 1
        pdb_file = self.get_input_file_name("1gp2_alpha_beta_model_1.pdb")
        m0, _, ps0 = util.get_particles_from_pdb(pdb_file, ["A", "B"])
        iface0 = IMP.bbm.RigidInterface3D(m0, *ps0)
        iface0.set_reference(ref_coords)
        
        # interface for model 2 (affine transform of model 1)
        pdb_file = self.get_input_file_name("1gp2_alpha_beta_model_2.pdb")
        m1, _, ps1 = util.get_particles_from_pdb(pdb_file, ["A", "B"])
        iface1 = IMP.bbm.RigidInterface3D(m1, *ps1)
        iface1.set_reference(ref_coords)
        
        tr0 = iface0.get_pose_transform()
        tr1 = iface1.get_pose_transform()
        
        assert util.is_equal_pose_transform(tr0, tr1, atol=1e-3)


if __name__ == '__main__':
    IMP.test.main()



