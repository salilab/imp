"""The generalized EM must optimize the EM objective.

do_one_M_step maximizes sum_n sum_c r_nc (log w_c + log p_c(x_n)), with the
responsibilities r_nc of the E step, over the 2K +/-mu_q components. These
tests check that the M step depends on the responsibilities (an earlier
version multiplied them into the scalar log likelihood, where they summed
out), and that a full run increases the log likelihood and converges.
"""

import contextlib
import math
import os
import sys

import numpy as np
try:
    import tensorflow as tf
except ImportError:
    tf = None
import IMP.test
if tf:
    import IMP.bbm.interface_cluster as ifc

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bbm_testutil as tu  # noqa: E402


def _quaternion(axis, angle):
    axis = np.asarray(axis, dtype=float)
    axis /= np.linalg.norm(axis)
    return np.concatenate([[np.cos(angle / 2)], np.sin(angle / 2) * axis])


def _two_modes(n=150, seed=0):
    """Poses around two binding modes, 90 deg and 20 A apart"""
    rng = np.random.default_rng(seed)
    modes = [(_quaternion([0, 0, 1], 0.0), np.zeros(3)),
             (_quaternion([0, 0, 1], np.pi / 2), np.array([20.0, 0, 0]))]
    poses = []
    for q0, t0 in modes:
        q = q0 + rng.normal(scale=0.15, size=(n, 4))
        q /= np.linalg.norm(q, axis=1)[:, None]
        q *= np.where(q[:, :1] < 0, -1.0, 1.0)
        t = t0 + rng.normal(scale=1.0, size=(n, 3))
        poses.append(np.hstack([q, t]))
    return np.vstack(poses), modes


def _start(modes):
    """Starting parameters a little off both modes"""
    return {
        "weights": np.array([0.5, 0.5]),
        "mu_q": np.array([_quaternion([0, 0, 1], 0.2),
                          _quaternion([0, 0, 1], np.pi / 2 - 0.2)]),
        "kappa": 20.0,
        "mu_t": np.array([modes[0][1] + [2.0, 1.0, 0.0],
                          modes[1][1] + [-2.0, 1.0, 0.0]]),
        "sigma": np.array([2.0, 2.0, 2.0]),
    }


@contextlib.contextmanager
def _quiet():
    with open(os.devnull, "w") as null:
        with contextlib.redirect_stdout(null):
            yield


class GEMTests(IMP.test.TestCase):

    def _gem(self, data, modes, **kwargs):
        with _quiet():
            mm = ifc.GaussianVMFMixtureModel(n_components=2)
            mm.init_dict(_start(modes))
            mm.build()
            gem = ifc.GeneralizedExpectationMaximization(
                mm, data, out_prefix="unused", lr=0.05, lrq=0.02,
                conv_tol=1e-3, **kwargs)
        return mm, gem

    @IMP.test.skipIf(tf is None, "No tensorflow")
    def test_m_step_follows_the_responsibilities(self):
        """With every pose given to mode 0 (both of its +/- twins), one M
        step moves mode 0 and leaves mode 1 where it was"""
        data, modes = _two_modes()
        mm, gem = self._gem(data, modes)
        before = mm.get_params()
        # components are ordered [+mu_0, +mu_1, -mu_0, -mu_1]
        resp = np.zeros((len(data), 4), dtype=np.float32)
        resp[:, 0] = resp[:, 2] = 0.5
        gem.do_one_M_step(gem.data, tf.constant(resp))
        after = mm.get_params()
        self.assertGreater(
            np.linalg.norm(after["mu_t"][0] - before["mu_t"][0]), 1e-3)
        np.testing.assert_allclose(after["mu_t"][1], before["mu_t"][1],
                                   atol=1e-6)
        np.testing.assert_allclose(after["mu_q"][1], before["mu_q"][1],
                                   atol=1e-6)

        # and the other way round
        mm, gem = self._gem(data, modes)
        resp = np.zeros((len(data), 4), dtype=np.float32)
        resp[:, 1] = resp[:, 3] = 0.5
        gem.do_one_M_step(gem.data, tf.constant(resp))
        after = mm.get_params()
        np.testing.assert_allclose(after["mu_t"][0], before["mu_t"][0],
                                   atol=1e-6)
        self.assertGreater(
            np.linalg.norm(after["mu_t"][1] - before["mu_t"][1]), 1e-3)

    @IMP.test.skipIf(tf is None, "No tensorflow")
    def test_run_finds_both_modes(self):
        data, modes = _two_modes()
        mm, gem = self._gem(data, modes)
        with _quiet():
            gem.run(maxiter=1000)
        history = [float(x) for x in gem.log_prob_history]
        self.assertGreater(history[-1], history[0] + 100.0)
        self.assertTrue(gem.get_config()["converged"])
        p = mm.get_params()
        for k, (q0, t0) in enumerate(modes):
            self.assertLess(np.linalg.norm(p["mu_t"][k] - t0), 0.5)
            self.assertGreater(abs(float(p["mu_q"][k] @ q0)), 0.995)
        np.testing.assert_allclose(p["weights"], [0.5, 0.5], atol=0.02)

    @IMP.test.skipIf(tf is None, "No tensorflow")
    def test_fixed_weights_stay_fixed(self):
        data, modes = _two_modes()
        mm, gem = self._gem(data, modes, weight_policy="fixed")
        w0 = mm.get_params()["weights"]
        with _quiet():
            gem.run(maxiter=50)
        np.testing.assert_allclose(mm.get_params()["weights"], w0,
                                   atol=1e-7)
        self.assertGreater(float(gem.log_prob_history[-1]),
                           float(gem.log_prob_history[0]))


def _one_mode(n, q_scale, t_scale, seed=1):
    """Poses around the identity rotation and the origin"""
    rng = np.random.default_rng(seed)
    q = np.array([1.0, 0, 0, 0]) + rng.normal(scale=q_scale, size=(n, 4))
    q /= np.linalg.norm(q, axis=1)[:, None]
    q *= np.where(q[:, :1] < 0, -1.0, 1.0)
    t = rng.normal(scale=t_scale, size=(n, 3))
    return np.hstack([q, t])


@IMP.test.skipIf(tf is None, "No tensorflow")
class BoundsTests(IMP.test.TestCase):
    """kappa and sigma stay within their bounds through the fit"""

    def _fit(self, data, kappa, sigma, maxiter=300):
        with _quiet():
            mm = ifc.GaussianVMFMixtureModel(n_components=1)
            mm.init_dict({"weights": np.array([1.0]),
                          "mu_q": np.array([[1.0, 0, 0, 0]]),
                          "kappa": kappa,
                          "mu_t": np.zeros((1, 3)),
                          "sigma": np.full(3, sigma)})
            mm.build()
            gem = ifc.GeneralizedExpectationMaximization(
                mm, data, out_prefix="unused", lr=0.5, lrq=0.01,
                early_stop=False)
            gem.run(maxiter=maxiter)
        history = np.array([float(x) for x in gem.log_prob_history])
        self.assertTrue(np.all(np.isfinite(history)))
        p = mm.get_params()
        tol = 1e-5
        self.assertGreaterEqual(float(p["kappa"]), ifc.KAPPA_MIN * (1 - tol))
        self.assertLessEqual(float(p["kappa"]), ifc.KAPPA_MAX * (1 + tol))
        self.assertTrue(np.all(p["sigma"] >= ifc.SIGMA_MIN * (1 - tol)))
        self.assertTrue(np.all(p["sigma"] <= ifc.SIGMA_MAX * (1 + tol)))
        # the C++ restraint accepts and scores the fitted parameters
        m, iface, _, _, _, _ = tu.make_rigid_pair(tu.MODEL_PDBS[0])
        r = tu.make_restraint(m, iface, p)
        self.assertTrue(math.isfinite(r.get_log_constant()))
        self.assertTrue(math.isfinite(r.unprotected_evaluate(None)))
        return p

    def test_tight_poses_stop_at_the_narrow_bounds(self):
        """Near-identical poses would drive sigma to 0 and kappa up
        without limit"""
        data = _one_mode(100, 1e-4, 1e-3)
        p = self._fit(data, kappa=700.0, sigma=0.3)
        self.assertAlmostEqual(float(p["kappa"]), ifc.KAPPA_MAX,
                               delta=1e-2)
        np.testing.assert_allclose(p["sigma"], ifc.SIGMA_MIN, rtol=1e-4)

    def test_cpp_accepts_every_fitted_kappa(self):
        """The C++ restraint scores any kappa GEM can return

        The tight fits above end at exactly KAPPA_MAX in float32, but a fit
        can stop anywhere below it; boost's I_1 overflows just below 714.
        """
        m, iface, _, _, _, _ = tu.make_rigid_pair(tu.MODEL_PDBS[0])
        below = float(np.nextafter(np.float32(ifc.KAPPA_MAX), np.float32(0)))
        kappas = list(np.linspace(ifc.KAPPA_MIN, ifc.KAPPA_MAX, 76))
        for kappa in kappas + [713.99, 714.0, 730.0, below]:
            p = dict(tu.P_TIGHT, kappa=float(kappa))
            r = tu.make_restraint(m, iface, p)
            self.assertTrue(math.isfinite(r.get_log_constant()),
                            msg="kappa = %r" % kappa)
            self.assertTrue(math.isfinite(r.unprotected_evaluate(None)),
                            msg="kappa = %r" % kappa)

    def test_starting_on_the_bounds_stays_finite(self):
        data = _one_mode(100, 1e-4, 1e-3)
        p = self._fit(data, kappa=ifc.KAPPA_MAX, sigma=ifc.SIGMA_MIN,
                      maxiter=50)
        self.assertAlmostEqual(float(p["kappa"]), ifc.KAPPA_MAX,
                               delta=1e-2)
        data = _one_mode(100, 10.0, 500.0)
        self._fit(data, kappa=ifc.KAPPA_MIN, sigma=ifc.SIGMA_MAX,
                  maxiter=50)

    def test_broad_poses_stop_at_the_wide_bounds(self):
        """Translations spread over 500 A would drive sigma beyond
        SIGMA_MAX; uniform rotations lower kappa (slowly: the likelihood
        is flat in kappa near 0, and the lower bound is checked by
        starting on it)"""
        data = _one_mode(200, 10.0, 500.0)
        p = self._fit(data, kappa=1.0, sigma=80.0)
        self.assertLess(float(p["kappa"]), 1.0)
        np.testing.assert_allclose(p["sigma"], ifc.SIGMA_MAX, rtol=1e-4)


@IMP.test.skipIf(tf is None, "No tensorflow")
class SmallClusterTests(IMP.test.TestCase):
    """Clusters of fewer than 2 poses give finite starting parameters"""

    def _check(self, mm):
        p = mm.get_params()
        for v in p.values():
            self.assertTrue(np.all(np.isfinite(v)))
        self.assertTrue(np.all(p["sigma"] >= ifc.SIGMA_MIN * (1 - 1e-5)))

    def test_dbscan_singletons(self):
        # 6 distinct poses and an eps below every distance: with
        # min_samples=1 every pose is a cluster of its own
        data = np.array([np.concatenate([_quaternion([0, 0, 1], 0.4 * i),
                                         [30.0 * i, 0.0, 0.0]])
                         for i in range(6)])
        mm = ifc.GaussianVMFMixtureModel()
        with _quiet():
            mm.init_dbscan(data=data, eps=1e-6, min_samples=1)
        self.assertEqual(mm.n_components, 6)
        self._check(mm)
        np.testing.assert_allclose(mm.get_params()["sigma"],
                                   ifc.SIGMA_MIN, rtol=1e-5)

    def test_kmeans_singleton(self):
        # two groups of 30 and one outlier: 3 clusters, one a singleton
        a = _one_mode(30, 0.01, 1.0, seed=2)
        b = _one_mode(30, 0.01, 1.0, seed=3)
        b[:, 4] += 40.0
        c = _one_mode(1, 0.01, 1.0, seed=4)
        c[:, 5] += 200.0
        data = np.vstack([a, b, c])
        mm = ifc.GaussianVMFMixtureModel(n_components=3)
        with _quiet():
            mm.init_kmeans(data, n_init=10, random_state=0)
        self._check(mm)
        # the spread comes from the two real clusters
        self.assertGreater(float(np.min(mm.get_params()["sigma"])), 0.5)


if __name__ == "__main__":
    IMP.test.main()
