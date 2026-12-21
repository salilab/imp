import numpy as np
try:
    import tensorflow as tf
except ImportError:
    tf = None
import os
import contextlib

import IMP
import IMP.algebra
import IMP.test
if tf:
    import IMP.bbm
    import IMP.bbm.restraints
    import IMP.bbm.interface_cluster as ifc


# log prob calculated from mixture model with TF Probability
# for the pose transforms of input files in the data dir
# the entire TF calculation was using np.float32 so that should be maintained
# when performing the test.
# These are absolute values that were last regenerated when the pose
# translation moved from the alignment transform to the difference of centroids.
TF_LOG_PROBS = [-19.2635498046875, -19.257598876953125]
IMPL_ATOL = 1e-4

# Models 1 and 2 are different structures of the same complex, so their
# scores agree only to the precision of the prediction (~6e-3 here). This
# tolerance is physical, not numerical: do not tighten it to round-off.
INVARIANCE_ATOL = 5e-2


class Tests(IMP.test.TestCase):
    def _get_reference(self):

        ref = self.get_input_file_name("1gp2_alpha_beta_model_ref.pdb")
        m_ref, _, ps_ref = ifc.get_particles_from_pdb(ref, "A", "B")
        self._ref_model = m_ref

        rp = ifc.ReferencePoints()
        return (
            [p.get_coordinates() for p in ps_ref[0]],
            [p.get_coordinates() for p in ps_ref[1]],
            rp(ps_ref[0]),
            rp(ps_ref[1]),
        )

    def _get_pose_and_params(self, pdb_file):
        rc0, rc1, ri0, ri1 = self._get_reference()

        m, _, ps = ifc.get_particles_from_pdb(
            self.get_input_file_name(pdb_file),
            selection1="A", selection2="B")

        iface = IMP.bbm.RigidInterface(m, *ps)
        iface.set_reference(rc0, rc1, ri0, ri1)

        params = IMP.bbm.restraints.GaussianVMFMixtureParameters.from_file(
            self.get_input_file_name("mm_params.pkl"))

        return m, iface, params

    def _cpp_log_prob(self, pdb_file):
        """Score from the C++ restraint"""
        m, iface, params = self._get_pose_and_params(pdb_file)

        r = IMP.bbm.GaussianVMFMixturePairRestraint(
            m, iface, params.weights,
            params.mu_q, params.kappa,
            params.mu_t, params.sigma
        )
        return -np.float32(r.unprotected_evaluate(None))

    def _tfp_log_prob(self, pdb_file):
        """Same quantity, built independently with TensorFlow Probability

           The pose transform is a shared input; everything downstream of
           it - the VMF and Gaussian densities, the mixture reduction and
           the normalization - is computed twice by unrelated code."""
        m, iface, params = self._get_pose_and_params(pdb_file)
        assert m  # keep the model alive while iface reads its particles

        tr = iface.get_pose_transform()
        pose = np.array([*tr.get_rotation().get_quaternion(),
                         *tr.get_translation()], dtype=np.float32)

        mm = ifc.GaussianVMFMixtureModel(n_components=len(params._weights))
        # init_dict is chatty and prints the whole parameter set
        with contextlib.redirect_stdout(open(os.devnull, "w")):
            mm.init_dict({
                "weights": np.array(params._weights),
                "mu_q": np.array(params._mu_q),
                "kappa": float(params._kappa),
                "mu_t": np.array(params._mu_t),
                "sigma": np.array(params._sigma),
            })
            mm.build()

        return float(mm.get_log_prob(tf.constant(pose.reshape(1, 7))).numpy())

    @IMP.test.skipIf(tf is None, "No tensorflow")
    def test_cpp_matches_tensorflow_probability(self):
        """The C++ density must agree with the tfp one on the same pose

           This is the check if the Bessel term, the log-sum-exp and the
           normalization constant in the C++ constructor are all
           correct. It is independent of the stored constants below."""
        for pdb in ("1gp2_alpha_beta_model_1.pdb",
                    "1gp2_alpha_beta_model_2.pdb"):
            cpp = self._cpp_log_prob(pdb)
            tfp_lp = self._tfp_log_prob(pdb)
            self.assertAlmostEqual(float(cpp), tfp_lp, delta=IMPL_ATOL,
                                   msg="%s: C++ %.6f vs tfp %.6f"
                                       % (pdb, cpp, tfp_lp))

    @IMP.test.skipIf(tf is None, "No tensorflow")
    def test_scores_match_stored_values(self):
        """This test would fail if get_pose_transform()
           starts returning a different pose"""

        for idx, pdb in enumerate(("1gp2_alpha_beta_model_1.pdb",
                                   "1gp2_alpha_beta_model_2.pdb")):
            cpp = self._cpp_log_prob(pdb)
            self.assertAlmostEqual(float(cpp), TF_LOG_PROBS[idx],
                                   delta=IMPL_ATOL,
                                   msg="%s: got %.6f, stored %.6f"
                                       % (pdb, cpp, TF_LOG_PROBS[idx]))

    @IMP.test.skipIf(tf is None, "No tensorflow")
    def test_invariance(self):
        """Two models of the same complex must score nearly the same"""
        s1 = self._cpp_log_prob("1gp2_alpha_beta_model_1.pdb")
        s2 = self._cpp_log_prob("1gp2_alpha_beta_model_2.pdb")
        self.assertAlmostEqual(float(s1), float(s2), delta=INVARIANCE_ATOL,
                               msg="%.6f vs %.6f" % (s1, s2))


if __name__ == '__main__':
    IMP.test.main()
