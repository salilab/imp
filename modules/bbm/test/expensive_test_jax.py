"""JAX implementation of the BBM restraint in float32 (the JAX default,
used by IMP.pmi under use_jax=True). Tests are in bbm_jaxtests.py."""

import os
import sys
import warnings

# By default JAX reserves most of the GPU memory per process, so two JAX
# test files run in parallel (ctest -j) fail to start on the GPU
os.environ.setdefault("XLA_PYTHON_CLIENT_PREALLOCATE", "false")

import IMP  # noqa: E402
import IMP.test  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bbm_jaxtests as jt  # noqa: E402


class Tests(jt.JAXTests, jt.MonteCarloTests, jt.WellGrooveTests,
            IMP.test.TestCase):
    X64 = False
    # float32 quaternion components carry ~1e-7 error; 1e-3 keeps a wide
    # margin around the sign flip at q0 = 0
    Q0_SKIP = 1e-3
    # Observed max errors (200-500 poses, CPU and GPU, 2026-10-08):
    # random poses 4.4e-6 relative; near the mode 4.2e-4 absolute, which
    # matches an estimate from coordinate rounding (~1e-5 A on ~100 A)
    # times the slope of the sigma = 0.114 A Gaussian; pose q 2.2e-7,
    # t 2.6e-5 A. Tolerances are ~5-10x those.
    RANDOM_RTOL = 2e-5
    NEAR_ATOL = 2e-3
    # q; t is compared at 100x this
    POSE_ATOL = 2e-6

    def test_monte_carlo_with_ev(self):
        """Smoke test: JAX MC with BBM and excluded volume (which scores
           all pairs under JAX) runs and agrees with C++ afterwards"""
        if jt.jax is None:
            self.skipTest("No JAX support")
        if not jt.HAS_IMP_JAX:
            self.skipTest("IMP before IMP.jax cannot move rigid bodies "
                          "in JAX Monte Carlo")
        m, mc, r, rbs, sf = jt.setup_mc(n_extra_copies=1, ev=True)
        with warnings.catch_warnings():
            # "No JAX support for close pairs, so using all possible pairs"
            warnings.simplefilter("ignore", IMP.JAXWarning)
            mc._optimize_jax(200)
            ji = jt.get_jax(sf)
        self.assertScore(sf.evaluate(False),
                         float(ji.score_func(ji.get_jax_model())),
                         self.NEAR_ATOL, self.RANDOM_RTOL)

    def test_import_without_jax(self):
        """import IMP.bbm works without JAX"""
        jt.run_import_without_jax(self)


if __name__ == '__main__':
    IMP.test.main()
