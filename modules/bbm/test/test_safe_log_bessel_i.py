import numpy as np
try:
    from scipy.special import ive
except ImportError:
    ive = None

import IMP.test
import IMP.bbm

# every branch of safe_log_bessel_i, and both sides of both switches
XVALS = [1e-6, 1e-4, 1e-2, 0.099999, 0.1, 0.100001, 1.0, 10.0, 100.0,
         699.999, 700.0, 700.001, 714.0, 730.0, 749.999, 750.0, 1e3, 1e4]


def _reference(x):
    return np.log(ive(1, x)) + x


class Tests(IMP.test.TestCase):

    def test_branch_switches(self):
        """The switches sit where the code says"""
        self.assertEqual(IMP.bbm.BESSEL_I_XMIN, 0.1)
        self.assertEqual(IMP.bbm.BESSEL_I_XMAX, 700.0)

    @IMP.test.skipIf(ive is None, "No scipy module")
    def test_all(self):
        """Matches scipy in every branch"""
        for x in XVALS:
            self.assertAlmostEqual(IMP.bbm.safe_log_bessel_i(x),
                                   _reference(x), delta=1e-6,
                                   msg="x = %r" % x)

    def test_continuity(self):
        """No jump across either branch switch"""
        for x0 in (IMP.bbm.BESSEL_I_XMIN, IMP.bbm.BESSEL_I_XMAX):
            for h in (1e-6, 1e-9):
                lo = IMP.bbm.safe_log_bessel_i(x0 - h)
                hi = IMP.bbm.safe_log_bessel_i(x0 + h)
                # the slope is at most about 10 (at x = 0.1)
                self.assertAlmostEqual(lo, hi, delta=1e-6 + 20 * h,
                                       msg="x0 = %r, h = %r" % (x0, h))

    def test_finite(self):
        """Finite up to large arguments, where boost would overflow"""
        for x in (713.0, 714.0, 750.0, 1e5, 1e8):
            self.assertTrue(np.isfinite(IMP.bbm.safe_log_bessel_i(x)))


if __name__ == "__main__":
    IMP.test.main()
