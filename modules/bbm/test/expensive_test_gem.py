"""The generalized EM must optimize the EM objective.

do_one_M_step maximizes sum_n sum_c r_nc (log w_c + log p_c(x_n)), with the
responsibilities r_nc of the E step, over the 2K +/-mu_q components. These
tests check that the M step depends on the responsibilities (an earlier
version multiplied them into the scalar log likelihood, where they summed
out), and that a full run increases the log likelihood and converges.
"""

import contextlib
import os

import numpy as np
try:
    import tensorflow as tf
except ImportError:
    tf = None
import IMP.test
if tf:
    import IMP.bbm.interface_cluster as ifc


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


if __name__ == "__main__":
    IMP.test.main()
