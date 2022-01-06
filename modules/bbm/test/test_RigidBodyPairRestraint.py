import copy
import numpy as np

import IMP
import IMP.algebra
import IMP.atom
import IMP.test

import IMP.bbm
import IMP.bbm.util as util


def _evaluate_score(tr, tr0):
    dt = (tr.get_translation() - tr0.get_translation()).get_magnitude()

    q = tr.get_rotation().get_quaternion()
    q0 = tr0.get_rotation().get_quaternion()
    dr = 1.0 - abs(q0 * q)
    
    return dr + dt


class Tests(IMP.test.TestCase):
    def _get_scores(self, pdb_file, tr0):
        ref_pdb_file = self.get_input_file_name("1gp2_alpha_beta_model_ref.pdb")
        m_ref, _, ps_ref = util.get_particles_from_pdb(ref_pdb_file, ["A", "B"])
        
        ref_coords_0 = [p.get_coordinates() for p in ps_ref[0]]
        ref_coords_1 = [p.get_coordinates() for p in ps_ref[1]]

        kp = util.KabschPoints()
        indices_0 = kp.get_indices(ps_ref[0])
        indices_1 = kp.get_indices(ps_ref[1])
        
        fn = self.get_input_file_name(pdb_file)
        m, _, ps = util.get_particles_from_pdb(fn)
        
        kiface = IMP.bbm.KabschRigidInterface3D(m, *ps)
        kiface.set_reference(ref_coords_0, ref_coords_1, indices_0, indices_1)
        tr = kiface.get_pose_transform()
        
        # cpp score
        r = IMP.bbm.RigidBodyPairRestraint(m, kiface, tr0, 1, 1)
        score_cpp = r.unprotected_evaluate(None)
        
        # python score
        score_py = _evaluate_score(tr, tr0)
        
        return score_cpp, score_py


    def test_comparison_and_invariance(self):
        
        # target transform
        tvec = -10.0 + 20.0 * np.random.random(3)
        t = IMP.algebra.Vector3D(*tvec)
        r = IMP.algebra.get_random_rotation_3d()
        tr0 = IMP.algebra.Transformation3D(r, t)
        
        scores_1 = self._get_scores("1gp2_alpha_beta_model_1.pdb", tr0)
        scores_2 = self._get_scores("1gp2_alpha_beta_model_2.pdb", tr0)
        
        # comparison
        assert np.isclose(scores_1[0], scores_1[1], atol=1e-3)
        assert np.isclose(scores_2[0], scores_2[1], atol=1e-3)
        
        # invariance
        assert np.isclose(scores_1[0], scores_2[0], atol=1e-3)
        

if __name__ == '__main__':
    IMP.test.main()
