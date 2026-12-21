"""GaussianVMFMixtureParameters accepts array-likes and validate() rejects
bad parameters with ValueError; the parameterize functions normalize sigma
and never write a parameter file that does not validate.
"""

import contextlib
import glob
import json
import os
import tempfile

import numpy as np

try:
    import tensorflow as tf
except ImportError:
    tf = None
import IMP.test
if tf:
    import IMP.bbm.parameterize as parameterize
    from IMP.bbm.restraints import GaussianVMFMixtureParameters as Params

_AF = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "examples", "data", "1gp2-alpha-beta_alphafold_structures")


@contextlib.contextmanager
def _quiet():
    with open(os.devnull, "w") as null:
        with contextlib.redirect_stdout(null):
            yield


def _good(**kw):
    """A complete two-component parameter set, as plain Python lists"""
    p = dict(weights=[0.6, 0.4],
             mu_q=[[1, 0, 0, 0], [0, 1, 0, 0]], kappa=10.0,
             mu_t=[[0, 0, 0], [1, 2, 3]], sigma=[1.0, 2.0, 3.0],
             ref_coords_0=[[0, 0, 0], [1, 0, 0], [0, 1, 0]],
             ref_coords_1=[[5, 0, 0], [6, 0, 0]],
             ref_indices_0=[0, 2], ref_indices_1=[1],
             seq_0="AAAA", seq_1="GG",
             bead_layout_0=[1, 1, 2], bead_layout_1=[1, 1],
             mle_pose=[1, 0, 0, 0, 0, 0, 0])
    p.update(kw)
    return Params(**p)


@IMP.test.skipIf(tf is None, "No tensorflow")
class ParameterTests(IMP.test.TestCase):

    def test_python_lists(self):
        p = _good()
        p.validate()
        self.assertEqual(len(p.mu_q), 2)
        self.assertAlmostEqual(p.mu_t[1][2], 3.0)
        self.assertEqual(p.mu_q[1][1], 1.0)
        self.assertEqual(p.weights.dtype, np.float32)

    def test_optional_fields(self):
        # the mixture alone, as in minimal parameter files
        Params(weights=[1.0], mu_q=[[1, 0, 0, 0]], kappa=1.0,
               mu_t=[[0, 0, 0]], sigma=[1, 1, 1]).validate()
        _good(mle_pose=None).validate()
        Params.from_file(self.get_input_file_name("mm_params.pkl")) \
            .validate()

    def test_bad_parameters(self):
        bad = [dict(weights=[1.5, -0.5]),
               dict(weights=[0.5, 0.6]),
               dict(weights=[]),
               dict(kappa=0.0),
               dict(kappa=-1.0),
               dict(sigma=[1.0, 2.0]),
               dict(sigma=[1.0, 0.0, 1.0]),
               dict(mu_q=[[1, 0, 0, 0], [0, 2, 0, 0]]),
               dict(mu_q=[[1, 0, 0, 0]]),
               dict(mu_t=[[0, 0, 0]]),
               dict(ref_indices_0=[0, 3]),
               dict(ref_indices_1=[-1]),
               dict(ref_indices_0=[]),
               dict(bead_layout_0=[1, 1]),
               dict(bead_layout_0=[1, 0, 3]),
               dict(seq_0="AAA"),
               dict(mle_pose=[1, 0, 0, 0, 0, 0]),
               dict(mle_pose=[2, 0, 0, 0, 0, 0, 0])]
        for kw in bad:
            with self.subTest(**{k: str(v) for k, v in kw.items()}):
                self.assertRaises(ValueError, _good(**kw).validate)
        # a malformed vector field fails at construction
        self.assertRaises(ValueError, _good, mu_q=[1, 0, 0, 0])
        self.assertRaises(ValueError, _good, mu_t=[[0, 0]])

    def test_missing_mixture(self):
        self.assertRaises(ValueError, Params(weights=[1.0]).validate)

    def test_round_trip(self):
        p = _good()
        with tempfile.TemporaryDirectory() as tmp:
            p.write(os.path.join(tmp, "p.pkl"))
            Params.from_file(os.path.join(tmp, "p.pkl")).validate()
            p.to_json(os.path.join(tmp, "p.json"))
            Params.from_json(os.path.join(tmp, "p.json")).validate()


@IMP.test.skipIf(tf is None, "No tensorflow")
class ParameterizeTests(IMP.test.TestCase):

    def setUp(self):
        IMP.test.TestCase.setUp(self)
        self.tmp = tempfile.TemporaryDirectory()
        self.pdbs = [self.get_input_file_name(f"1gp2_alpha_beta_model_{i}"
                                              ".pdb") for i in (1, 2)]

    def tearDown(self):
        self.tmp.cleanup()
        IMP.test.TestCase.tearDown(self)

    def _given(self, **kw):
        prefix = os.path.join(self.tmp.name, "given")
        with _quiet():
            parameterize.params_from_given_binding_modes(
                self.pdbs, prefix, write_json=True, **kw)
        return Params.from_file(prefix + "_params.pkl"), prefix

    def test_sigma_forms(self):
        for sigma, expected in ((2.5, [2.5] * 3),
                                (np.float32(2.5), [2.5] * 3),
                                ((2.0, 3.0, 4.0), [2.0, 3.0, 4.0]),
                                ([2.0, 3.0, 4.0], [2.0, 3.0, 4.0]),
                                (np.array([2.0, 3.0, 4.0]),
                                 [2.0, 3.0, 4.0])):
            with self.subTest(sigma=repr(sigma)):
                p, prefix = self._given(sigma=sigma)
                np.testing.assert_allclose(p.sigma, expected)
                with open(prefix + "_params.json") as fh:
                    np.testing.assert_allclose(json.load(fh)["sigma"],
                                               expected)

    def test_bad_inputs_write_nothing(self):
        prefix = os.path.join(self.tmp.name, "given")
        bad = [dict(sigma=(1.0, 2.0)), dict(sigma=[[1, 2, 3]]),
               dict(sigma=True), dict(sigma=-1.0), dict(kappa=0.0),
               dict(weights=[0.7, 0.7]), dict(weights=[1.5, -0.5])]
        for kw in bad:
            with self.subTest(**{k: str(v) for k, v in kw.items()}):
                with _quiet():
                    self.assertRaises(
                        ValueError,
                        parameterize.params_from_given_binding_modes,
                        self.pdbs, prefix, **kw)
                self.assertFalse(os.path.exists(prefix + "_params.pkl"))
        self.assertRaises(ValueError,
                          parameterize.params_from_given_binding_modes,
                          [], prefix)

    def test_inferred_json_records_weight_policy(self):
        pdbs = sorted(glob.glob(os.path.join(_AF, "*.pdb")))[:20]
        prefix = os.path.join(self.tmp.name, "inferred")
        with _quiet():
            parameterize.params_from_inferred_binding_modes(
                pdbs, prefix, dbscan_eps=0.5, dbscan_min_samples=3,
                n_m_steps=1, n_steps=3, write_json=True,
                weight_policy="fixed")
        with open(prefix + "_params.json") as fh:
            self.assertEqual(json.load(fh)["weight_policy"], "fixed")
        Params.from_file(prefix + "_params.pkl").validate()


if __name__ == "__main__":
    IMP.test.main()
