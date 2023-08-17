import numpy as np

import IMP
import IMP.algebra
import IMP.atom
import IMP.core
import IMP.test

import IMP.bbm
import IMP.bbm.util as util

# verbatim Python copy of the C++ dof calculator
def _get_pose_transform(ps0, ps1, 
                        refcoords_0, refcoords_1,
                        indices_0, indices_1):
    
    coords_0 = [p.get_coordinates() for p in ps0]
    coords_1 = [p.get_coordinates() for p in ps1]
    
    # get reference alignment
    tr_align = IMP.algebra.get_transformation_aligning_first_to_second(
        [coords_0[i] for i in indices_0],
        [refcoords_0[i] for i in indices_0])
    
    # align effective particles
    transformed_coords_1 = []
    for i in indices_1:
        #IMP.core.transform(ps1[i], tr_align)
        transformed_coords_1.append(tr_align * ps1[i].get_coordinates())
    
    # get the pose transform
    return IMP.algebra.get_transformation_aligning_first_to_second(
        transformed_coords_1,
        [refcoords_1[i] for i in indices_1])


class Tests(IMP.test.TestCase):
    def _compare(self, pdb_file, use_pivots=True):
        # reference model
        fn_ref = self.get_input_file_name("1gp2_alpha_beta_model_ref.pdb")
        m_ref, _, ps_ref = util.get_particles_from_pdb(fn_ref, ["A", "B"])
        
        ref_coords_0 = [p.get_coordinates() for p in ps_ref[0]]
        ref_coords_1 = [p.get_coordinates() for p in ps_ref[1]]
        
        indices_0 = list(range(len(ps_ref[0])))
        indices_1 = list(range(len(ps_ref[1])))
        
        if use_pivots:
            kp = util.KabschPoints()
            indices_0 = kp.get_indices(ps_ref[0])
            indices_1 = kp.get_indices(ps_ref[1])
            
        fn = self.get_input_file_name(pdb_file)
        m, _, ps = util.get_particles_from_pdb(fn, ["A", "B"])
        
        kiface = IMP.bbm.KabschRigidInterface3D(m, *ps)
        if use_pivots:
            kiface.set_reference(ref_coords_0, ref_coords_1,
                                 indices_0, indices_1)
        else:
            kiface.set_reference(ref_coords_0, ref_coords_1)
        
        tr_cpp = kiface.get_pose_transform()
        tr_py = _get_pose_transform(ps[0], ps[1], ref_coords_0, ref_coords_1,
                                    indices_0, indices_1)
        
        assert util.is_equal_pose_transform(tr_cpp, tr_py, atol=1e-3)
    
    def _test_invariance(self, use_pivots=True):
        # reference model
        fn_ref = self.get_input_file_name("1gp2_alpha_beta_model_ref.pdb")
        m_ref, _, ps_ref = util.get_particles_from_pdb(fn_ref, ["A", "B"])
        
        # model 1
        fn1 = self.get_input_file_name("1gp2_alpha_beta_model_1.pdb")
        m1, _, ps1 = util.get_particles_from_pdb(fn1, ["A", "B"])
        
        # model 2
        fn2 = self.get_input_file_name("1gp2_alpha_beta_model_2.pdb")
        m2, _, ps2 = util.get_particles_from_pdb(fn2, ["A", "B"])
        
        kp = util.KabschPoints()
        indices_0 = kp.get_indices(ps_ref[0])
        indices_1 = kp.get_indices(ps_ref[1])
        ref_coords_0 = [p.get_coordinates() for p in ps_ref[0]]
        ref_coords_1 = [p.get_coordinates() for p in ps_ref[1]]
        
        kiface1 = IMP.bbm.KabschRigidInterface3D(m1, *ps1)
        kiface2 = IMP.bbm.KabschRigidInterface3D(m2, *ps2)
        if use_pivots:    
            kiface1.set_reference(ref_coords_0, ref_coords_1,
                                  indices_0, indices_1)
            
            kiface2.set_reference(ref_coords_0, ref_coords_1,
                                  indices_0, indices_1)
            
        else:
            kiface1.set_reference(ref_coords_0, ref_coords_1)
            kiface2.set_reference(ref_coords_0, ref_coords_1)
        
        tr1 = kiface1.get_pose_transform()
        tr2 = kiface2.get_pose_transform()
        assert util.is_equal_pose_transform(tr1, tr2, atol=1e-3)
    
    
    def test_comparison(self):
        self._compare("1gp2_alpha_beta_model_1.pdb", use_pivots=False)
        self._compare("1gp2_alpha_beta_model_1.pdb", use_pivots=True)
        
        self._compare("1gp2_alpha_beta_model_2.pdb", use_pivots=False)
        self._compare("1gp2_alpha_beta_model_2.pdb", use_pivots=True)
    
    
    def test_invariance(self):
        self._test_invariance(use_pivots=False)
        self._test_invariance(use_pivots=True)
        
        
if __name__ == '__main__':
    IMP.test.main()



