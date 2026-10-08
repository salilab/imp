"""Read-only getters of RigidInterface and GaussianVMFMixturePairRestraint,
and NumPy re-implementations of the rigid-body pose and the score built
from them. These NumPy versions are the reference for the JAX
implementation.
"""

import os
import sys

import numpy as np
try:
    from scipy.special import ive
except ImportError:
    ive = None

import IMP
import IMP.algebra
import IMP.core
import IMP.test
import IMP.bbm

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bbm_testutil as tu  # noqa: E402

# |q0| below which the pose sign may legitimately differ on round-off
Q0_SIGN_AMBIGUOUS = 1e-9


def qmul(a, b):
    """Hamilton product, same formula as IMP::algebra::compose"""
    a0, a1, a2, a3 = a
    b0, b1, b2, b3 = b
    return np.array([a0 * b0 - a1 * b1 - a2 * b2 - a3 * b3,
                     a0 * b1 + a1 * b0 + a2 * b3 - a3 * b2,
                     a0 * b2 - a1 * b3 + a2 * b0 + a3 * b1,
                     a0 * b3 + a1 * b2 - a2 * b1 + a3 * b0])


def qconj(q):
    return q * np.array([1., -1., -1., -1.])


def qrot(q, v):
    """Rotate v by unit quaternion q (textbook matrix, R @ v)"""
    w, x, y, z = q
    R = np.array([[w*w + x*x - y*y - z*z, 2*(x*y - w*z), 2*(x*z + w*y)],
                  [2*(x*y + w*z), w*w - x*x + y*y - z*z, 2*(y*z - w*x)],
                  [2*(x*z - w*y), 2*(y*z + w*x), w*w - x*x - y*y + z*z]])
    return R @ v


def _tr(t):
    return (np.array(list(t.get_rotation().get_quaternion())),
            np.array(list(t.get_translation())))


def numpy_pose(m, iface):
    """The rigid-body path of RigidInterface::get_pose_transform(), from
       the getters and the rigid-body frames only"""
    rb0, rb1 = iface.get_rigid_bodies()
    q0, x0 = _tr(tu.get_frame(IMP.core.RigidBody(m, rb0)))
    q1, x1 = _tr(tu.get_frame(IMP.core.RigidBody(m, rb1)))
    qA, tA = _tr(iface.get_cached_alignment(0))
    qB, _ = _tr(iface.get_cached_alignment(1))
    cen1 = np.array(list(iface.get_centroid_local_1()))
    cref = np.array(list(iface.get_reference_centroid()))
    # tr_align = A * rf0^-1, with (q, x)^-1 = (q*, -R(q*) x)
    qa = qmul(qA, qconj(q0))
    ta = qrot(qA, qrot(qconj(q0), -x0)) + tA
    # rotation of B * (tr_align * rf1)^-1
    q = qmul(qB, qconj(qmul(qa, q1)))
    if q[0] < 0:
        q = -q
    # c_cur = tr_align * (rf1 * cen_local_1)
    c = qrot(qa, qrot(q1, cen1) + x1) + ta
    return np.concatenate([q, c - cref])


def numpy_score_from_getters(m, r):
    """unprotected_evaluate() from the restraint's getters, using the NumPy
       pose; logconst comes from get_log_constant()"""
    P = dict(weights=np.array(r.get_component_weights()),
             mu_q=np.array([list(x) for x in r.get_mu_q()]),
             kappa=r.get_kappa(),
             mu_t=np.array([list(x) for x in r.get_mu_t()]),
             sigma=np.array(r.get_sigma()))
    L = np.array([tu.log_likelihood(numpy_pose(m, f), P)
                  for f in r.get_interfaces()])
    beta = r.get_beta()
    terms = np.array(r.get_log_priors()) + beta * L
    return -(r.get_log_constant() + tu.logsumexp(terms) / beta)


class Tests(IMP.test.TestCase):

    def _ambiguous_fixture(self):
        """Body A and three copies of B, two of them moved off the bound
           pose. Returns (m, rigid bodies, interfaces)"""
        rng = np.random.default_rng(40)
        m = IMP.Model()
        pdb = tu.MODEL_PDBS[0]
        rba, pisa = tu.make_rigid_body(m, tu.read_ca_coords(pdb, "A"), "A")
        rbs, ifaces = [rba], []
        for i in range(3):
            rb, pisb = tu.make_rigid_body(m, tu.read_ca_coords(pdb, "B"),
                                          "B%d" % i)
            if i > 0:
                tu.set_frame(m, rb, tu.random_transform(rng, 3.0)
                             * tu.get_frame(rb))
            rbs.append(rb)
            ifaces.append(tu.make_interface(m, pisa, pisb))
        return m, rbs, ifaces

    def test_parameter_round_trip(self):
        """Every getter returns what was passed to the constructor"""
        m, iface, _, _, _, _ = tu.make_rigid_pair(tu.MODEL_PDBS[0])
        for name, P in tu.PARAMETER_SETS.items():
            for priors, beta in ((None, None), ([1.0], 2.5)):
                ifaces = iface if priors is None else [iface]
                r = tu.make_restraint(m, ifaces, P, priors, beta)
                self.assertEqual(list(r.get_component_weights()),
                                 list(P["weights"]))
                self.assertEqual([list(x) for x in r.get_mu_q()],
                                 P["mu_q"].tolist())
                self.assertEqual(r.get_kappa(), P["kappa"])
                self.assertEqual([list(x) for x in r.get_mu_t()],
                                 P["mu_t"].tolist())
                self.assertEqual(list(r.get_sigma()), list(P["sigma"]))
                self.assertEqual(r.get_beta(), 1.0 if beta is None else beta)
                self.assertEqual(list(r.get_log_priors()), [0.0])
        r = tu.make_restraint(m, [iface] * 3, tu.P_MM, [0.5, 0.3, 0.2], 2.)
        self.assertLess(np.max(np.abs(np.array(r.get_log_priors())
                                      - np.log([0.5, 0.3, 0.2]))), 1e-12)

    def test_log_constant(self):
        """get_log_constant() is the formula of init(), and agrees with
           scipy's Bessel function in the exact-Bessel branch"""
        m, iface, _, _, _, _ = tu.make_rigid_pair(tu.MODEL_PDBS[0])
        for name, P in tu.PARAMETER_SETS.items():
            r = tu.make_restraint(m, iface, P)
            self.assertAlmostEqual(r.get_log_constant(), tu.log_constant(P),
                                   delta=1e-12, msg=name)
            k = P["kappa"]
            if ive is not None and 0.1 < k < 750:
                exact = (np.log(k) - 3.5 * np.log(2 * np.pi)
                         - (np.log(ive(1, k)) + k)
                         - np.sum(np.log(P["sigma"])))
                self.assertAlmostEqual(r.get_log_constant(), exact,
                                       delta=1e-6, msg=name)

    def test_interfaces(self):
        """get_interfaces() returns copies of the interfaces passed in"""
        m, rbs, ifaces = self._ambiguous_fixture()
        r = tu.make_restraint(m, ifaces, tu.P_MM)
        got = r.get_interfaces()
        self.assertEqual(len(got), r.get_number_of_copy_pairs())
        for a, b in zip(got, ifaces):
            self.assertEqual(list(a.get_rigid_bodies()),
                             list(b.get_rigid_bodies()))
            self.assertLess(np.max(np.abs(
                tu.pose_array(a.get_pose_transform())
                - tu.pose_array(b.get_pose_transform()))), 1e-15)

    def test_fast_path_flags(self):
        """get_use_rigid_bodies() and its usage checks"""
        m, iface, _, _, _, _ = tu.make_rigid_pair(tu.MODEL_PDBS[0])
        self.assertTrue(iface.get_use_rigid_bodies())
        ms, flex, _, _ = tu.make_flexible_pair(tu.MODEL_PDBS[0])
        self.assertFalse(flex.get_use_rigid_bodies())
        # the reference centroid does not need rigid bodies
        self.assertLess((flex.get_reference_centroid()
                         - iface.get_reference_centroid()).get_magnitude(),
                        1e-15)
        if IMP.get_check_level() >= IMP.USAGE:
            self.assertRaises(IMP.UsageException, flex.get_cached_alignment,
                              0)
            self.assertRaises(IMP.UsageException, flex.get_centroid_local_1)
            self.assertRaises(IMP.UsageException,
                              iface.get_cached_alignment, 2)

    def test_reference_centroid(self):
        """get_reference_centroid() is the centroid of the body 1
           reference coordinates"""
        m, iface, _, _, _, _ = tu.make_rigid_pair(tu.MODEL_PDBS[0])
        c = np.mean([list(x) for x in tu.read_ca_coords(tu.REF_PDB, "B")],
                    axis=0)
        self.assertLess(np.max(np.abs(
            np.array(list(iface.get_reference_centroid())) - c)), 1e-10)

    def test_numpy_pose_reference(self):
        """The NumPy pose from the getters equals get_pose_transform()"""
        rng = np.random.default_rng(41)
        for with_indices in (True, False):
            m, iface, rb0, rb1, _, _ = tu.make_rigid_pair(tu.MODEL_PDBS[0],
                                                          with_indices)
            for _ in range(100):
                tu.set_frame(m, rb0, tu.random_transform(rng))
                tu.set_frame(m, rb1, tu.random_transform(rng))
                a = numpy_pose(m, iface)
                b = tu.pose_array(iface.get_pose_transform())
                if abs(b[0]) >= Q0_SIGN_AMBIGUOUS:
                    self.assertLess(np.max(np.abs(a[:4] - b[:4])), 1e-10)
                self.assertLess(np.max(np.abs(a[4:] - b[4:])), 1e-10)

    def test_numpy_score_reference(self):
        """The NumPy score from the getters equals unprotected_evaluate()"""
        m, iface, _, _, _, _ = tu.make_rigid_pair(tu.MODEL_PDBS[1])
        ma, _, ifaces = self._ambiguous_fixture()
        for name, P in tu.PARAMETER_SETS.items():
            r = tu.make_restraint(m, iface, P)
            s = r.unprotected_evaluate(None)
            self.assertAlmostEqual(numpy_score_from_getters(m, r), s,
                                   delta=1e-12 * max(1., abs(s)), msg=name)
            for priors in (None, [0.5, 0.3, 0.2]):
                for beta in (0.5, 1.0, 2.0, 10.0):
                    r = tu.make_restraint(ma, ifaces, P, priors, beta)
                    s = r.unprotected_evaluate(None)
                    self.assertAlmostEqual(
                        numpy_score_from_getters(ma, r), s,
                        delta=1e-12 * max(1., abs(s)),
                        msg="%s %s %g" % (name, priors, beta))


if __name__ == '__main__':
    IMP.test.main()
