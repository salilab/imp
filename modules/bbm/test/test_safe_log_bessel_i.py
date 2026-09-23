import numpy as np
try:
    from scipy.special import ive
except ImportError:
    ive = None

import IMP.test
import IMP.bbm


class Tests(IMP.test.TestCase):
    def _test(self, x):
        cpp_result = IMP.bbm.safe_log_bessel_i(x)
        py_result = np.log(ive(1,x)) + x
        assert np.isclose(cpp_result, py_result, atol=1e-2)

    @IMP.test.skipIf(ive is None, "No scipy module")
    def test_all(self):
        xvals = [1e-4, 1e-3, 1e-2, 1e-1, 1.0, 1e1, 1e2, 1e3, 1e4]
        for x in xvals:
            self._test(x)

if __name__ == "__main__":
    IMP.test.main()
