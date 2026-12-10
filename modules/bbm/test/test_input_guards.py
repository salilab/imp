"""Bad inputs to RigidInterface and GaussianVMFMixturePairRestraint raise
UsageException instead of crashing or returning NaN.

Imports only the C++ module (no TensorFlow), so it runs as a cheap test.
"""

import math

import IMP
import IMP.algebra
import IMP.core
import IMP.test
import IMP.bbm


def _usage_checks():
    return IMP.get_check_level() >= IMP.USAGE


def _body(m, coords):
    ps = []
    for c in coords:
        p = IMP.Particle(m)
        IMP.core.XYZ.setup_particle(p, IMP.algebra.Vector3D(*c))
        ps.append(p.get_index())
    return ps


# two small bodies of 5 particles, any 4 of them not coplanar
_C0 = [(0, 0, 0), (3, 0, 0), (0, 3, 0), (0, 0, 3), (2, 2, 2)]
_C1 = [(10, 0, 0), (13, 1, 0), (10, 3, 1), (11, 0, 3), (12, 2, 3)]


def _v(coords):
    return [IMP.algebra.Vector3D(*c) for c in coords]


@IMP.test.skipIf(not _usage_checks(), "needs usage checks")
class RigidInterfaceTests(IMP.test.TestCase):

    def _iface(self):
        self.m = m = IMP.Model()
        iface = IMP.bbm.RigidInterface(m, _body(m, _C0), _body(m, _C1))
        return m, iface

    def test_unset_interface(self):
        iface = IMP.bbm.RigidInterface()
        self.assertFalse(iface.get_has_reference())
        self.assertEqual(str(iface), "unset RigidInterface")
        self.assertRaises(IMP.UsageException, iface.get_pose_transform)
        m, iface = self._iface()
        self.assertIn("unset", str(iface))
        self.assertRaises(IMP.UsageException, iface.get_pose_transform)

    def test_reference_is_checked(self):
        m, iface = self._iface()
        bad = [([], _v(_C1)),                       # empty
               (_v(_C0[:3]), _v(_C1)),              # one short
               (_v(_C0), _v(_C1 + [(0, 0, 9)]))]    # one too many
        for c0, c1 in bad:
            self.assertRaises(IMP.UsageException,
                              iface.set_reference, c0, c1)
            self.assertRaises(IMP.UsageException, iface.set_reference,
                              c0, c1, [0], [0])
        for i0, i1 in (([], [0]), ([0], []), ([5], [0]), ([0], [-1])):
            self.assertRaises(IMP.UsageException, iface.set_reference,
                              _v(_C0), _v(_C1), i0, i1)
        self.assertFalse(iface.get_has_reference())

    def test_repeated_set_reference(self):
        """A later set_reference replaces the earlier one"""
        m, iface = self._iface()
        # distort body 1, so that each subset of points gives its own pose
        for k, pi in enumerate(iface.get_particles(1)):
            d = IMP.core.XYZ(m, pi)
            d.set_coordinates(d.get_coordinates()
                              + IMP.algebra.Vector3D(0.3 * k, -0.2 * k**2,
                                                     0.1))
        fresh = IMP.bbm.RigidInterface(
            m, iface.get_particles(0), iface.get_particles(1))
        fresh.set_reference(_v(_C0), _v(_C1), [0, 1, 3, 4], [1, 2, 3, 4])
        expected = fresh.get_pose_transform()

        # 2-arg, then 4-arg
        iface.set_reference(_v(_C0), _v(_C1))
        self.assertEqual(list(iface.get_reference_indices(0)),
                         [0, 1, 2, 3, 4])
        iface.set_reference(_v(_C0), _v(_C1))
        self.assertEqual(list(iface.get_reference_indices(1)),
                         [0, 1, 2, 3, 4])
        iface.set_reference(_v(_C0), _v(_C1), [0, 1, 3, 4], [1, 2, 3, 4])
        self._assert_same(iface.get_pose_transform(), expected)

        # 4-arg, then 4-arg
        iface.set_reference(_v(_C0), _v(_C1), [0, 1, 2, 3], [0, 1, 2, 3])
        iface.set_reference(_v(_C0), _v(_C1), [0, 1, 3, 4], [1, 2, 3, 4])
        self.assertEqual(list(iface.get_reference_indices(0)),
                         [0, 1, 3, 4])
        self._assert_same(iface.get_pose_transform(), expected)
        self.assertNotIn("nan", str(iface))

    def _assert_same(self, a, b):
        qa = a.get_rotation().get_quaternion()
        qb = b.get_rotation().get_quaternion()
        for x, y in zip(list(qa) + list(a.get_translation()),
                        list(qb) + list(b.get_translation())):
            self.assertTrue(math.isfinite(x))
            self.assertAlmostEqual(x, y, delta=1e-6)

    def test_principal_axes_of_nothing(self):
        self.assertRaises(IMP.UsageException,
                          IMP.bbm.get_principal_axes_reference_frame, [])


@IMP.test.skipIf(not _usage_checks(), "needs usage checks")
class PairRestraintTests(IMP.test.TestCase):

    def _restraint(self, iface=None, **kw):
        # restraints hold only a weak pointer to the model
        self.m = m = IMP.Model()
        if iface is None:
            iface = IMP.bbm.RigidInterface(m, _body(m, _C0), _body(m, _C1))
            iface.set_reference(_v(_C0), _v(_C1))
        p = {"weights": [0.5, 0.5],
             "mu_q": [IMP.algebra.Vector4D(1, 0, 0, 0)] * 2,
             "kappa": 10.0,
             "mu_t": [IMP.algebra.Vector3D(0, 0, 0)] * 2,
             "sigma": [1.0, 1.0, 1.0]}
        p.update(kw)
        return IMP.bbm.GaussianVMFMixturePairRestraint(
            m, iface, p["weights"], p["mu_q"], p["kappa"], p["mu_t"],
            p["sigma"])

    def test_good_inputs(self):
        r = self._restraint()
        self.assertTrue(math.isfinite(r.unprotected_evaluate(None)))
        # float32 rounding of the weights is accepted
        self._restraint(weights=[0.5 + 4e-6, 0.5])

    def test_bad_inputs(self):
        v4 = IMP.algebra.Vector4D(1, 0, 0, 0)
        v3 = IMP.algebra.Vector3D(0, 0, 0)
        bad = [{"weights": [], "mu_q": [], "mu_t": []},
               {"mu_q": [v4]},
               {"mu_t": [v3] * 3},
               {"weights": [1.5, -0.5]},
               {"weights": [0.5, 0.6]},
               {"sigma": [1.0, 1.0]},
               {"sigma": [1.0, 0.0, 1.0]},
               {"kappa": 0.0},
               {"kappa": -1.0}]
        for kw in bad:
            with self.subTest(**{k: str(v) for k, v in kw.items()}):
                self.assertRaises(IMP.UsageException,
                                  self._restraint, **kw)

    def test_interface_needs_reference(self):
        m = IMP.Model()
        iface = IMP.bbm.RigidInterface(m, _body(m, _C0), _body(m, _C1))
        self.assertRaises(IMP.UsageException, self._restraint, iface)


if __name__ == "__main__":
    IMP.test.main()
