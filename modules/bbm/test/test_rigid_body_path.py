"""Characterization of RigidInterface's rigid-body (fast) path.

The existing tests build interfaces with ifc.get_particles_from_pdb, which
creates no rigid bodies, so they only exercise the fallback path. Production
(PMI) uses the rigid-body path, and the JAX port copies it, so these tests
pin down what it computes against the unmodified C++.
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

# Below this |q0| the pose rotation is within ~1e-7 deg of 180 deg and the two
# paths may legitimately disagree on the sign of q (the C++ canonicalization
# q0 >= 0 can flip on round-off). t is unaffected and still compared.
Q0_SIGN_AMBIGUOUS = 1e-9

# Both paths compute the same pose with different floating-point operation
# orders (Kabsch on current coordinates vs. cached Kabsch on internal
# coordinates composed with the RB frames), so they agree to round-off.
# Coordinates are ~50 A, so ~1e-12 relative is ~1e-11 absolute; 1e-8 is a
# loose bound that still catches any convention error.
POSE_ATOL = 1e-8


def _pose(iface):
    return tu.pose_array(iface.get_pose_transform())


class Tests(IMP.test.TestCase):

    def assertPoseEqual(self, a, b, atol, compare_q=True):
        if compare_q:
            self.assertLess(np.max(np.abs(a[:4] - b[:4])), atol,
                            msg="q: %s vs %s" % (a[:4], b[:4]))
        self.assertLess(np.max(np.abs(a[4:] - b[4:])), atol,
                        msg="t: %s vs %s" % (a[4:], b[4:]))

    def test_fast_path_enabled(self):
        """The fast path is used iff each side is one rigid body that exists
           when set_reference() is called"""
        m, iface, rb0, rb1, _, _ = tu.make_rigid_pair(tu.MODEL_PDBS[0])
        self.assertEqual(list(iface.get_rigid_bodies()),
                         [rb0.get_particle_index(), rb1.get_particle_index()])

        ms, iface, _, _ = tu.make_flexible_pair(tu.MODEL_PDBS[0])
        self.assertEqual(len(iface.get_rigid_bodies()), 0)

        # rigid bodies created after set_reference(): the cache is never set
        # up, so the interface silently uses the fallback path
        m = IMP.Model()
        pis0 = tu.make_flexible_body(
            m, tu.read_ca_coords(tu.MODEL_PDBS[0], "A"), "A")
        pis1 = tu.make_flexible_body(
            m, tu.read_ca_coords(tu.MODEL_PDBS[0], "B"), "B")
        iface = tu.make_interface(m, pis0, pis1)
        for name, pis in (("A", pis0), ("B", pis1)):
            IMP.core.RigidBody.setup_particle(
                IMP.Particle(m, name),
                IMP.core.XYZs([m.get_particle(pi) for pi in pis]))
        self.assertEqual(len(iface.get_rigid_bodies()), 0)

    def test_reference_is_identity(self):
        """Bodies at the reference coordinates have the identity pose"""
        for with_indices in (True, False):
            m, iface, _, _, _, _ = tu.make_rigid_pair(tu.REF_PDB,
                                                      with_indices)
            self.assertEqual(len(iface.get_rigid_bodies()), 2)
            self.assertPoseEqual(_pose(iface),
                                 np.array([1., 0, 0, 0, 0, 0, 0]), 1e-6)

    def test_fast_equals_fallback_static(self):
        """Fast and fallback paths give the same pose on the test models"""
        for pdb in tu.MODEL_PDBS:
            for with_indices in (True, False):
                m, fast, _, _, _, _ = tu.make_rigid_pair(pdb, with_indices)
                ms, slow, _, _ = tu.make_flexible_pair(pdb, with_indices)
                self.assertEqual(len(fast.get_rigid_bodies()), 2)
                self.assertEqual(len(slow.get_rigid_bodies()), 0)
                # 1e-9 as in the plan: no motion, so no accumulated error
                self.assertPoseEqual(_pose(fast), _pose(slow), 1e-9)

    def test_fast_equals_fallback_moving(self):
        """Fast and fallback paths agree as the rigid bodies move,
           including relative rotations close to 180 degrees"""
        rng = np.random.default_rng(10)
        m, fast, rb0, rb1, pis0, pis1 = tu.make_rigid_pair(tu.MODEL_PDBS[0])
        ms, slow, spis0, spis1 = tu.make_flexible_pair(tu.MODEL_PDBS[0])
        f0, f1 = tu.get_frame(rb0), tu.get_frame(rb1)
        c1 = tu.get_centroid(m, pis1)
        n_skipped_q = 0
        n_near_180 = 0
        for i in range(50):
            if i < 40:
                tu.set_frame(m, rb0, tu.random_transform(rng))
                tu.set_frame(m, rb1, tu.random_transform(rng))
            else:
                # model_1 is close to the reference, so rotating body 1 by
                # 180 deg (+- 0.1 deg) about its centroid gives a pose
                # rotation of ~180 deg; then move both bodies together
                rot = tu.rotation_about_point(
                    c1, rng.normal(size=3),
                    np.pi + np.radians(rng.uniform(-0.1, 0.1)))
                T = tu.random_transform(rng)
                tu.set_frame(m, rb0, T * f0)
                tu.set_frame(m, rb1, T * rot * f1)
            tu.copy_coordinates(m, pis0, ms, spis0)
            tu.copy_coordinates(m, pis1, ms, spis1)
            a, b = _pose(fast), _pose(slow)
            if a[0] < 0.01:
                n_near_180 += 1
            compare_q = abs(a[0]) >= Q0_SIGN_AMBIGUOUS
            if not compare_q:
                n_skipped_q += 1
            self.assertPoseEqual(a, b, POSE_ATOL, compare_q)
        self.assertGreater(n_near_180, 0)
        self.assertLess(n_skipped_q, 5)

    def test_fast_path_matches_stored_scores(self):
        """Fast-path scores equal the TFP-validated values stored in
           test_GaussianVMFMixturePairRestraint.py"""
        # same values and tolerance as that test
        tf_log_probs = [-18.570402145385742, -18.564451217651367]
        for pdb, expected in zip(tu.MODEL_PDBS, tf_log_probs):
            m, iface, _, _, _, _ = tu.make_rigid_pair(pdb)
            self.assertEqual(len(iface.get_rigid_bodies()), 2)
            r = tu.make_restraint(m, iface, tu.P_MM)
            self.assertAlmostEqual(-r.unprotected_evaluate(None), expected,
                                   delta=1e-4)

    def test_global_invariance(self):
        """Moving both bodies by the same transformation changes nothing"""
        rng = np.random.default_rng(11)
        m, iface, rb0, rb1, _, _ = tu.make_rigid_pair(tu.MODEL_PDBS[0])
        rs = [tu.make_restraint(m, iface, P) for P in (tu.P_MM, tu.P_TIGHT)]
        pose0 = _pose(iface)
        scores0 = [r.evaluate(False) for r in rs]
        for _ in range(50):
            T = tu.random_transform(rng)
            f0, f1 = tu.get_frame(rb0), tu.get_frame(rb1)
            tu.set_frame(m, rb0, T * f0)
            tu.set_frame(m, rb1, T * f1)
            self.assertPoseEqual(_pose(iface), pose0, POSE_ATOL)
            for r, s0 in zip(rs, scores0):
                self.assertAlmostEqual(r.evaluate(False), s0,
                                       delta=1e-9 * abs(s0))

    def test_known_relative_motions(self):
        """Convention-free checks: pure translation and pure rotation of
           body 1 relative to body 0"""
        rng = np.random.default_rng(12)
        m, iface, rb0, rb1, pis0, pis1 = tu.make_rigid_pair(tu.REF_PDB)
        start = tu.get_frame(rb1)
        identity = np.array([1., 0, 0, 0])

        for _ in range(10):
            d = rng.normal(scale=10, size=3)
            tu.set_frame(m, rb1, IMP.algebra.Transformation3D(
                IMP.algebra.Vector3D(*d)) * start)
            p = _pose(iface)
            self.assertLess(np.max(np.abs(p[:4] - identity)), 1e-8)
            self.assertAlmostEqual(np.linalg.norm(p[4:]), np.linalg.norm(d),
                                   delta=1e-8)

        for theta in (0.1, 1.0, 2.5, 3.1):
            tu.set_frame(m, rb1, start)
            c = tu.get_centroid(m, pis1)
            tu.set_frame(m, rb1, tu.rotation_about_point(
                c, rng.normal(size=3), theta) * start)
            p = _pose(iface)
            self.assertLess(np.max(np.abs(p[4:])), 1e-8)
            self.assertAlmostEqual(2 * np.arccos(min(1.0, abs(p[0]))), theta,
                                   delta=1e-8)

    def test_pose_is_canonical(self):
        """Fast-path pose quaternions have q0 >= 0"""
        rng = np.random.default_rng(13)
        m, iface, rb0, rb1, _, _ = tu.make_rigid_pair(tu.MODEL_PDBS[0])
        for _ in range(100):
            tu.set_frame(m, rb1, tu.random_transform(rng))
            self.assertGreaterEqual(_pose(iface)[0], 0.0)


if __name__ == '__main__':
    IMP.test.main()
