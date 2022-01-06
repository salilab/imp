import copy
import numpy as np

import IMP
import IMP.algebra
import IMP.test

import IMP.bbm
import IMP.bbm.util as util
#import IMP.bbm.kabsch_interface_clustering as kifc

# log prob calculated from mixture model with TF Probability
# for the pose transforms of input files in the data dir
# the entire TF calculation was using np.float32 so that should be maintained
# when performing the test.
TF_LOG_PROBS = [-100.31781, -100.31604]


class Tests(IMP.test.TestCase):
    def _get_scores(self, pdb_file, idx):
        # reference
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
        
        # get params
        pdict_ = np.load(self.get_input_file_name("mm_params.npz"))
        pdict = {k: v for k, v in pdict_.items()}
        
        # evaluate using C++ restraint
        w = [np.float32(w) for w in pdict["weights"]]
        
        mu_q = [IMP.algebra.Vector4D(*x.astype(np.float32)) 
                for x in pdict["mu_q"]]
        kappa = np.float32(pdict["kappa"])
        
        mu_t = [IMP.algebra.Vector3D(*x.astype(np.float32))
                for x in pdict["mu_t"]]
        sigma = [np.float32(s) for s in pdict["sigma"]]

        r = IMP.bbm.BayesianRigidBodyPairRestraint(m, kiface, w, 
                                                    mu_q, kappa,
                                                    mu_t, sigma)
        
        logprob_cpp = -np.float32(r.unprotected_evaluate(None))
        
        
        # evaluate log prob from using the mixture model
        # tr = kiface.get_pose_transform()
        # t = tr.get_translation()
        # q = tr.get_rotation().get_quaternion()
        # pose = np.array([*q, *t]).astype(np.float32)
        # mm = kifc.GaussianVonMisesFisherMixture()
        # mm.init_dict(pdict)
        # mm.build()
        # logprob_mm = mm.get_log_prob(pose).numpy()
        
        # TF mixture model logprob
        logprob_mm = TF_LOG_PROBS[idx]
        
        return logprob_cpp, logprob_mm

    def test_comparison_and_invariance(self):
        pdb_files = ["1gp2_alpha_beta_model_1.pdb",
                     "1gp2_alpha_beta_model_2.pdb"]
        
        scores_1 = self._get_scores("1gp2_alpha_beta_model_1.pdb", 0)
        scores_2 = self._get_scores("1gp2_alpha_beta_model_2.pdb", 1)
        
        # comparison
        assert np.isclose(scores_1[0], scores_1[1], atol=1e-3)
        assert np.isclose(scores_2[0], scores_2[1], atol=1e-3)
        
        # invariance
        assert np.isclose(scores_1[0], scores_2[0], atol=1e-3)


if __name__ == '__main__':
    IMP.test.main()
