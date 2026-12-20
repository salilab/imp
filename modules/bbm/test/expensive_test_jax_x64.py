"""JAX implementation of the BBM restraint in float64. Tests are in
bbm_jaxtests.py. x64 is process-global, which is why this is a separate
file (the IMP test runner runs one process per file)."""

import os
import sys

# By default JAX reserves most of the GPU memory per process, so two JAX
# test files run in parallel (ctest -j) fail to start on the GPU
os.environ.setdefault("XLA_PYTHON_CLIENT_PREALLOCATE", "false")

try:
    import jax
    # must happen before any JAX array is created
    jax.config.update("jax_enable_x64", True)
except ImportError:
    pass

import IMP.test  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bbm_jaxtests as jt  # noqa: E402


class Tests(jt.JAXTests, jt.X64OnlyTests, jt.MonteCarloTests,
            jt.WellGrooveTests, jt.X64WellGrooveTests,
            IMP.test.TestCase):
    X64 = True
    Q0_SKIP = 1e-6
    # Observed max errors (2026-10-08): random poses 1e-14 relative, near
    # the mode 6.8e-13 absolute, pose q 4.4e-16, t 4.3e-14 A; i.e. round-off
    RANDOM_RTOL = 1e-10
    NEAR_ATOL = 1e-8
    POSE_ATOL = 1e-10


if __name__ == '__main__':
    IMP.test.main()
