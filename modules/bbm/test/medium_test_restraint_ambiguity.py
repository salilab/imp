"""Characterization of the restraint's reduction over copy pairs (C++ only,
no PMI): the ambiguous constructor, priors, beta, copy-pair probabilities,
and edge cases of the density (far poses, zero-weight components, the three
branches of safe_log_bessel_i).
"""

import os
import sys

import numpy as np

import IMP
import IMP.algebra
import IMP.core
import IMP.test
import IMP.bbm

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bbm_testutil as tu  # noqa: E402

BETAS = (0.25, 0.5, 1.0, 2.0, 10.0, 100.0)
PRIORS = ([1. / 3] * 3, [0.5, 0.3, 0.2])

# The group score and the closed form differ only by floating-point operation
# order (logconst is added then cancelled), so they agree to round-off on
# scores of O(10-1e4)
FORMULA_RTOL = 1e-10

# The NumPy re-computation follows the same formulas in the same order but
# NumPy and C++ may use different exp/log implementations
NUMPY_RTOL = 1e-12


class Tests(IMP.test.TestCase):

    @classmethod
    def setUpClass(cls):
        """Body A (chain A of model_1) and three copies B1, B2, B3 of chain
           B, each its own rigid body. B1 is at the model_1 (bound) pose,
           B2 and B3 are moved off it. Built once: tests that move a body
           put it back."""
        super().setUpClass()
        rng = np.random.default_rng(20)
        cls.m = IMP.Model()
        pdb = tu.MODEL_PDBS[0]
        ca, cb = tu.read_ca_coords(pdb, "A"), tu.read_ca_coords(pdb, "B")
        cls.rba, pisa = tu.make_rigid_body(cls.m, ca, "A")
        cls.rbs = []
        cls.ifaces = []
        for i in range(3):
            rb, pisb = tu.make_rigid_body(cls.m, cb, "B%d" % (i + 1))
            if i > 0:
                # moderate displacement, so that every copy pair contributes
                # to the sum and the beta dependence is visible
                c = tu.get_centroid(cls.m, pisb)
                tr = (IMP.algebra.Transformation3D(
                      IMP.algebra.Vector3D(*rng.normal(scale=2., size=3)))
                      * tu.rotation_about_point(c, rng.normal(size=3), 0.3))
                tu.set_frame(cls.m, rb, tr * tu.get_frame(rb))
            cls.rbs.append(rb)
            cls.ifaces.append(tu.make_interface(cls.m, pisa, pisb))

    def _single_scores(self, P):
        return np.array([tu.make_restraint(self.m, f, P).evaluate(False)
                         for f in self.ifaces])

    def _poses(self):
        return [tu.pose_array(f.get_pose_transform()) for f in self.ifaces]

    def test_single_ctor_equals_ambiguous_ctor_with_one_pair(self):
        """One copy pair, prior 1, beta 1: both constructors agree exactly"""
        for name, P in tu.PARAMETER_SETS.items():
            for f in self.ifaces:
                a = tu.make_restraint(self.m, f, P).evaluate(False)
                b = tu.make_restraint(self.m, [f], P, [1.0], 1.0).evaluate(
                    False)
                self.assertAlmostEqual(a, b, delta=1e-12, msg=name)

    def test_group_score_formula(self):
        """group score == -(1/beta) logsumexp(log pi - beta S_c), where S_c
           are the single-pair scores"""
        for name in ("P_MM", "P_TIGHT", "P_ZEROW"):
            P = tu.PARAMETER_SETS[name]
            S = self._single_scores(P)
            for priors in PRIORS:
                for beta in BETAS:
                    r = tu.make_restraint(self.m, self.ifaces, P, priors, beta)
                    expected = -tu.logsumexp(np.log(priors) - beta * S) / beta
                    self.assertAlmostEqual(
                        r.evaluate(False), expected,
                        delta=FORMULA_RTOL * abs(expected),
                        msg="%s priors=%s beta=%g" % (name, priors, beta))

    def test_beta_limits(self):
        """The group score is non-increasing in beta, and lies within
           [min S, min S + log(1/pi_min) / beta], so tends to min S"""
        # -(1/beta) log sum_c pi_c exp(-beta S_c) is minus the log of a
        # power mean (exponent beta) of exp(-S_c), and power means increase
        # with the exponent
        P = tu.P_MM
        S = self._single_scores(P)
        betas = np.geomspace(0.01, 1000, 40)
        for priors in PRIORS:
            g = np.array([tu.make_restraint(self.m, self.ifaces, P, priors,
                                            b).evaluate(False)
                          for b in betas])
            self.assertTrue(np.all(np.diff(g) <= 1e-9 * np.abs(g[1:])),
                            msg=str(g))
            bound = np.log(1. / min(priors)) / betas
            self.assertTrue(np.all(g >= S.min() - 1e-9))
            self.assertTrue(np.all(g <= S.min() + bound + 1e-9))
            self.assertAlmostEqual(g[-1], S.min(), delta=bound[-1] + 1e-9)

    def test_copy_pair_probabilities(self):
        """Probabilities are softmax(log pi - beta S) and favour the bound
           pair"""
        # P_MM is not centred on the model_1 pose (B2 or B3 can be closer
        # to one of its components), so centre a density on B1's pose
        pose = self._poses()[0]
        P = dict(weights=np.array([1.0]), mu_q=np.array([pose[:4]]),
                 kappa=50.0, mu_t=np.array([pose[4:]]),
                 sigma=np.array([1.0, 1.0, 1.0]))
        S = self._single_scores(P)
        self.assertEqual(int(np.argmin(S)), 0)
        for priors in PRIORS:
            for beta in BETAS:
                r = tu.make_restraint(self.m, self.ifaces, P, priors, beta)
                p = np.array(r.get_copy_pair_probabilities())
                self.assertAlmostEqual(p.sum(), 1.0, delta=1e-12)
                x = np.log(priors) - beta * S
                expected = np.exp(x - tu.logsumexp(x))
                self.assertLess(np.max(np.abs(p - expected)), 1e-12)
                self.assertEqual(int(np.argmax(p)), 0)

    def test_order_invariance(self):
        """Permuting the copy pairs together with their priors does not
           change the score"""
        P = tu.P_MM
        priors = np.array(PRIORS[1])
        for beta in BETAS:
            ref = tu.make_restraint(self.m, self.ifaces, P, priors,
                                    beta).evaluate(False)
            for perm in ([2, 0, 1], [1, 2, 0], [2, 1, 0]):
                r = tu.make_restraint(self.m, [self.ifaces[i] for i in perm],
                                      P, priors[perm], beta)
                self.assertAlmostEqual(r.evaluate(False), ref, delta=1e-12)

    def test_usage_checks(self):
        """Invalid copy-pair setups are refused (only in builds with usage
           checks)"""
        if IMP.get_check_level() < IMP.USAGE:
            self.skipTest("usage checks are off in this IMP build")
        P = tu.P_MM
        bad = (([], []),                               # no copy pairs
               (self.ifaces, [0.5, 0.5]),              # length mismatch
               (self.ifaces, [1.0, 0.0, 0.0]),         # non-positive prior
               (self.ifaces, [0.5, 0.5, 0.5]))         # does not sum to 1
        for ifaces, priors in bad:
            self.assertRaises(IMP.UsageException, tu.make_restraint,
                              self.m, ifaces, P, priors)
        for beta in (0.0, -1.0):
            self.assertRaises(IMP.UsageException, tu.make_restraint,
                              self.m, self.ifaces, P, None, beta)

    def test_far_pose_is_finite(self):
        """Body 1 1000 A away: huge but finite score"""
        rb = self.rbs[0]
        orig = tu.get_frame(rb)
        tu.set_frame(self.m, rb, IMP.algebra.Transformation3D(
            IMP.algebra.Vector3D(1000., 0, 0)) * orig)
        try:
            for name in ("P_MM", "P_TIGHT"):
                s = tu.make_restraint(self.m, self.ifaces[0],
                                      tu.PARAMETER_SETS[name]).evaluate(False)
                self.assertTrue(np.isfinite(s), msg=name)
                self.assertGreater(s, 1e3, msg=name)
        finally:
            tu.set_frame(self.m, rb, orig)

    def _check_numpy(self, P):
        poses = self._poses()
        for f, pose in zip(self.ifaces, poses):
            s = tu.make_restraint(self.m, f, P).evaluate(False)
            expected = tu.numpy_score([pose], P)
            self.assertTrue(np.isfinite(s))
            self.assertAlmostEqual(s, expected,
                                   delta=NUMPY_RTOL * max(1.0, abs(s)))
        for priors in PRIORS:
            for beta in BETAS:
                s = tu.make_restraint(self.m, self.ifaces, P, priors,
                                      beta).evaluate(False)
                expected = tu.numpy_score(poses, P, priors, beta)
                self.assertAlmostEqual(s, expected,
                                       delta=NUMPY_RTOL * max(1.0, abs(s)))

    def test_zero_weight_component(self):
        """A zero-weight component is harmless and matches NumPy"""
        self._check_numpy(tu.P_ZEROW)

    def test_bessel_branches(self):
        """Small (kappa <= 0.1) and large (kappa >= 700) kappa match NumPy"""
        self._check_numpy(tu.P_SMALLK)
        self._check_numpy(tu.P_BIGK)

    def test_all_parameter_sets_match_numpy(self):
        """Every parameter set matches the NumPy re-computation"""
        for P in tu.PARAMETER_SETS.values():
            self._check_numpy(P)


if __name__ == '__main__':
    IMP.test.main()
