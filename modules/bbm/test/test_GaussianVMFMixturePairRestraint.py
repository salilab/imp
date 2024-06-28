import copy
import numpy as np

import IMP
import IMP.algebra
import IMP.test

try:
    import tensorflow
except ImportError:
    tensorflow = None

import IMP.bbm
import IMP.bbm.restraints

if tensorflow is not None:
    import IMP.bbm.interface_cluster as ifc


# log prob calculated from mixture model with TF Probability
# for the pose transforms of input files in the data dir
# the entire TF calculation was using np.float32 so that should be maintained
# when performing the test.
TF_LOG_PROBS = [-100.31781, -100.31604]


class Tests(IMP.test.TestCase):
    def _get_scores(self, pdb_file, idx):
        
        # reference structure
        ref_pdb_file = self.get_input_file_name("1gp2_alpha_beta_model_ref.pdb")
        m_ref, _, ps_ref = ifc.get_particles_from_pdb(ref_pdb_file, ("A", "B"))
        
        ref_coords_0 = [p.get_coordinates() for p in ps_ref[0]]
        ref_coords_1 = [p.get_coordinates() for p in ps_ref[1]]

        rp = ifc.ReferencePoints()
        ref_indices_0 = rp(ps_ref[0])
        ref_indices_1 = rp(ps_ref[1])
        
        # given structure
        m, _, ps = ifc.get_particles_from_pdb(
            self.get_input_file_name(pdb_file)
        )
        
        iface = IMP.bbm.RigidInterface(m, *ps)
        iface.set_reference(
            ref_coords_0, ref_coords_1, 
            ref_indices_0, ref_indices_1
        )
        
        # get params
        gvmf = IMP.bbm.restraints.GaussianVMFMixtureParameters()
        params = gvmf.from_file(self.get_input_file_name("mm_params.pkl"))
        
        # set up the C++ restraint and evaluate the score
        r = IMP.bbm.GaussianVMFMixturePairRestraint(
            m, iface, params.weights, 
            params.mu_q, params.kappa,
            params.mu_t, params.sigma
        )
        
        logprob_cpp = -np.float32(r.unprotected_evaluate(None))
        
        # TF mixture model logprob
        logprob_mm = TF_LOG_PROBS[idx]
        
        return logprob_cpp, logprob_mm

    @IMP.test.skipIf(tensorflow is None, "Requires tensorflow")
    def test_comparison_and_invariance(self):
        pdb_files = [
            "1gp2_alpha_beta_model_1.pdb",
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
