"""Tests of the JAX implementation of GaussianVMFMixturePairRestraint,
shared by test_jax.py (float32, the JAX default) and test_jax_x64.py
(float64). Not a test module itself.

Each concrete test class sets X64 and the tolerances below. The C++
restraint (and the NumPy pose of test_getters.py) is the reference.
"""

import dataclasses
import os
import subprocess
import sys

import numpy as np

import IMP
import IMP.algebra
import IMP.container
import IMP.core
import IMP.bbm

try:
    import jax
    import jax.numpy as jnp
except ImportError:
    jax = None
if jax is not None:
    # Not inside the try: if JAX is present but these fail to import
    # (e.g. an IMP API change), the tests must fail, not be skipped
    import IMP.jax
    import IMP.bbm._jax_util

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bbm_testutil as tu  # noqa: E402
from test_getters import numpy_pose  # noqa: E402

# Densities with the production-like sharpness of P_TIGHT (and the other
# sets' kappa/sigma), but centred on the model_1 pose, so that poses near
# the mode are easy to make
NEAR_MODE_SETS = ("P_MM", "P_TIGHT", "P_ZEROW", "P_SMALLK", "P_BIGK")


def centred(P, pose):
    """P with every component moved to pose (keeps weights, kappa,
       sigma)"""
    K = len(P["weights"])
    return dict(P, mu_q=np.tile(pose[:4], (K, 1)),
                mu_t=np.tile(pose[4:], (K, 1)))


class JAXScorer:
    """Evaluate a restraint with JAX on the current IMP Model state,
       compiling only once (r._evaluate_jax() recompiles every call)"""
    def __init__(self, r, space=None):
        self.ji = r._get_jax(space or IMP.jax.FreeSpace)
        self.f = jax.jit(self.ji.score_func)

    def jax_model(self):
        return self.ji.get_jax_model()

    def __call__(self, jm=None):
        return float(self.f(self.jax_model() if jm is None else jm))


def with_rigid_bodies(jm, xyz=None, quaternion=None):
    """Copy of JAX model jm with new xyz and/or rigid-body quaternions"""
    jm = dict(jm)
    if xyz is not None:
        jm['xyz'] = xyz
    if quaternion is not None:
        jm['rigid_bodies'] = dataclasses.replace(jm['rigid_bodies'],
                                                 quaternion=quaternion)
    return jm


def rb_index(m, rb):
    """Position of rigid body rb in jm['rigid_bodies'].quaternion"""
    pis = [int(p) for p in IMP.core._jax_rigid._get_rigid_body_indexes(m)]
    return pis.index(rb.get_particle_index())


def qmul(a, b):
    return IMP.bbm._jax_util._quaternion_multiply(a, b)


class JAXTests:
    """Mixin; the concrete classes derive from it and IMP.test.TestCase"""

    # set by the concrete classes
    X64 = None
    # |q0| below which C++ and JAX may canonicalize the pose to opposite
    # signs (score difference ~2 kappa |q.mu|), so the pose is skipped
    Q0_SKIP = None
    # random frames: scores are large, compare relatively
    RANDOM_RTOL = None
    # near the mode: scores are O(1-100), compare absolutely
    NEAR_ATOL = None
    # pose components (q and t in A) vs. the NumPy pose
    POSE_ATOL = None

    def setUp(self):
        super().setUp()
        if jax is None:
            self.skipTest("No JAX support")
        self.assertEqual(jax.config.jax_enable_x64, self.X64)

    def assertScore(self, cpp, jx, atol, rtol=0.0, msg=None):
        self.assertLessEqual(abs(cpp - jx), atol + rtol * abs(cpp),
                             msg="C++ %r JAX %r (%s)" % (cpp, jx, msg))

    def _pose_sign_ambiguous(self, m, iface):
        return abs(numpy_pose(m, iface)[0]) < self.Q0_SKIP

    def test_single_pair_random_frames(self):
        """Random relative poses: JAX score == C++ score"""
        rng = np.random.default_rng(50)
        for name in NEAR_MODE_SETS:
            m, iface, rb0, rb1, _, _ = tu.make_rigid_pair(tu.MODEL_PDBS[0])
            r = tu.make_restraint(m, iface, tu.PARAMETER_SETS[name])
            score = JAXScorer(r)
            n_skipped = 0
            for _ in range(50):
                tu.set_frame(m, rb0, tu.random_transform(rng))
                tu.set_frame(m, rb1, tu.random_transform(rng))
                if self._pose_sign_ambiguous(m, iface):
                    n_skipped += 1
                    continue
                self.assertScore(r.evaluate(False), score(),
                                 self.NEAR_ATOL, self.RANDOM_RTOL, name)
            self.assertLess(n_skipped, 3)

    def _near_mode_poses(self, rng, m, rb0, rb1, pis1, n):
        """Yield n poses close to the starting (model_1) one: rotation of
           body 1 by up to 0.1 rad about its centroid, shift N(0, 0.2 A),
           and a random global transformation of both bodies"""
        f0, f1 = tu.get_frame(rb0), tu.get_frame(rb1)
        c1 = tu.get_centroid(m, pis1)
        for _ in range(n):
            T = tu.random_transform(rng)
            rot = tu.rotation_about_point(c1, rng.normal(size=3),
                                          rng.uniform(0, 0.1))
            shift = IMP.algebra.Transformation3D(
                IMP.algebra.Vector3D(*rng.normal(scale=0.2, size=3)))
            tu.set_frame(m, rb0, T * f0)
            tu.set_frame(m, rb1, T * shift * rot * f1)
            yield

    def test_single_pair_near_mode(self):
        """Poses close to the mode of a sharp density; this is where
           float32 error matters, since scores are small"""
        rng = np.random.default_rng(51)
        worst = 0.0
        for name in NEAR_MODE_SETS:
            m, iface, rb0, rb1, _, pis1 = tu.make_rigid_pair(
                tu.MODEL_PDBS[0])
            P = centred(tu.PARAMETER_SETS[name],
                        tu.pose_array(iface.get_pose_transform()))
            r = tu.make_restraint(m, iface, P)
            score = JAXScorer(r)
            for _ in self._near_mode_poses(rng, m, rb0, rb1, pis1, 50):
                cpp, jx = r.evaluate(False), score()
                worst = max(worst, abs(cpp - jx))
                self.assertScore(cpp, jx, self.NEAR_ATOL, msg=name)
        print("\n%s: max near-mode |C++ - JAX| = %.3g"
              % (type(self).__name__, worst))

    def test_many_pairs_near_mode(self):
        """Many copy pairs and several components, near a sharp mode. On
           GPU, XLA computes a float32 matrix product with 31 or more rows
           at reduced (TF32) precision, so a (pairs x 4) @ (4 x components)
           product would be off by ~4e-4, times kappa, in the score"""
        rng = np.random.default_rng(52)
        n_pairs = 40
        m, iface, rb0, rb1, pis0, pis1 = tu.make_rigid_pair(
            tu.MODEL_PDBS[0])
        pose = tu.pose_array(iface.get_pose_transform())
        f1 = tu.get_frame(rb1)
        c1 = tu.get_centroid(m, pis1)
        ifaces = [iface]
        for i in range(1, n_pairs):
            rb, pis = tu.make_rigid_body(
                m, tu.read_ca_coords(tu.MODEL_PDBS[0], "B"), "B%d" % i)
            rot = tu.rotation_about_point(c1, rng.normal(size=3),
                                          rng.uniform(0, 0.02))
            shift = IMP.algebra.Transformation3D(
                IMP.algebra.Vector3D(*rng.normal(scale=0.05, size=3)))
            tu.set_frame(m, rb, shift * rot * f1)
            ifaces.append(tu.make_interface(m, pis0, pis))
        # P_TIGHT (kappa 427) split into two components, and P_MM
        two_tight = dict(tu.P_TIGHT, weights=np.array([0.5, 0.5]))
        for name, P in (("P_TIGHT x2", two_tight), ("P_MM", tu.P_MM)):
            r = tu.make_restraint(m, ifaces, centred(P, pose))
            self.assertScore(r.evaluate(False), JAXScorer(r)(),
                             self.NEAR_ATOL, msg=name)

    def test_near_180(self):
        """P_180: relative rotations 179-181 degrees, where q0 ~ 0 and the
           canonicalization flips the sign"""
        rng = np.random.default_rng(52)
        m, iface, rb0, rb1, _, pis1 = tu.make_rigid_pair(tu.MODEL_PDBS[0])
        f0, f1 = tu.get_frame(rb0), tu.get_frame(rb1)
        c1 = tu.get_centroid(m, pis1)
        axis = rng.normal(size=3)
        # centre the density on the 180-degree pose about this axis
        tu.set_frame(m, rb1, tu.rotation_about_point(c1, axis, np.pi) * f1)
        P = centred(tu.P_180, tu.pose_array(iface.get_pose_transform()))
        r = tu.make_restraint(m, iface, P)
        score = JAXScorer(r)
        n_skipped = 0
        n_compared = {True: 0, False: 0}
        for deg in np.linspace(179., 181., 41):
            T = tu.random_transform(rng)
            tu.set_frame(m, rb0, T * f0)
            tu.set_frame(m, rb1, T * tu.rotation_about_point(
                c1, axis, np.radians(deg)) * f1)
            if self._pose_sign_ambiguous(m, iface):
                n_skipped += 1
                continue
            n_compared[deg < 180.] += 1
            self.assertScore(r.evaluate(False), score(), self.NEAR_ATOL,
                             self.RANDOM_RTOL, "%g deg" % deg)
        self.assertLess(n_skipped, 5)
        # compared on both sides of 180 degrees
        self.assertGreater(n_compared[True], 10)
        self.assertGreater(n_compared[False], 10)

    def _ambiguous_fixture(self):
        rng = np.random.default_rng(53)
        m = IMP.Model()
        pdb = tu.MODEL_PDBS[0]
        rba, pisa = tu.make_rigid_body(m, tu.read_ca_coords(pdb, "A"), "A")
        rbs, ifaces = [rba], []
        for i in range(3):
            rb, pisb = tu.make_rigid_body(m, tu.read_ca_coords(pdb, "B"),
                                          "B%d" % i)
            if i > 0:
                c = tu.get_centroid(m, pisb)
                tu.set_frame(m, rb, IMP.algebra.Transformation3D(
                    IMP.algebra.Vector3D(*rng.normal(scale=1., size=3)))
                    * tu.rotation_about_point(c, rng.normal(size=3), 0.2)
                    * tu.get_frame(rb))
            rbs.append(rb)
            ifaces.append(tu.make_interface(m, pisa, pisb))
        return m, rbs, ifaces

    def test_ambiguous_restraint(self):
        """Three copy pairs, uniform and non-uniform priors, several beta"""
        m, rbs, ifaces = self._ambiguous_fixture()
        P = centred(tu.P_TIGHT, tu.pose_array(ifaces[0].get_pose_transform()))
        for priors in (None, [0.5, 0.3, 0.2]):
            for beta in (0.5, 1.0, 2.0, 10.0):
                for PP in (tu.P_MM, P):
                    r = tu.make_restraint(m, ifaces, PP, priors, beta)
                    self.assertScore(r.evaluate(False), JAXScorer(r)(),
                                     self.NEAR_ATOL, self.RANDOM_RTOL,
                                     "%s %g" % (priors, beta))

    def test_against_numpy_oracle(self):
        """JAX pose == NumPy pose, component by component"""
        rng = np.random.default_rng(54)
        m, iface, rb0, rb1, _, _ = tu.make_rigid_pair(tu.MODEL_PDBS[0])
        r = tu.make_restraint(m, iface, tu.P_MM)
        ji = r._get_jax(IMP.jax.FreeSpace)
        i0, i1 = rb_index(m, rb0), rb_index(m, rb1)
        p0, p1 = rb0.get_particle_index(), rb1.get_particle_index()
        f = IMP.bbm._jax_util._vec
        A, B = iface.get_cached_alignment(0), iface.get_cached_alignment(1)
        consts = (f(A.get_rotation().get_quaternion()),
                  f(A.get_translation()),
                  f(B.get_rotation().get_quaternion()),
                  f(iface.get_centroid_local_1()),
                  f(iface.get_reference_centroid()))
        pose = jax.jit(IMP.bbm._jax_util.get_pose)
        for _ in range(100):
            tu.set_frame(m, rb0, tu.random_transform(rng))
            tu.set_frame(m, rb1, tu.random_transform(rng))
            jm = ji.get_jax_model()
            q, t = pose(jm['rigid_bodies'].quaternion[i0], jm['xyz'][p0],
                        jm['rigid_bodies'].quaternion[i1], jm['xyz'][p1],
                        *consts)
            expected = numpy_pose(m, iface)
            if abs(expected[0]) >= self.Q0_SKIP:
                self.assertLess(np.max(np.abs(np.asarray(q) - expected[:4])),
                                self.POSE_ATOL)
            self.assertLess(np.max(np.abs(np.asarray(t) - expected[4:])),
                            self.POSE_ATOL * 100)

    def test_global_invariance_jax(self):
        """Moving both bodies together inside the JAX model leaves the
           JAX score unchanged (independent of C++)"""
        rng = np.random.default_rng(55)
        m, iface, rb0, rb1, _, _ = tu.make_rigid_pair(tu.MODEL_PDBS[0])
        r = tu.make_restraint(m, iface, tu.P_MM)
        score = JAXScorer(r)
        jm = score.jax_model()
        s0 = score(jm)
        idx = jnp.array([rb_index(m, rb0), rb_index(m, rb1)])
        pis = jnp.array([rb0.get_particle_index(), rb1.get_particle_index()])
        rot = IMP.bbm._jax_util._quaternion_to_rotation_matrix
        for _ in range(20):
            q = rng.normal(size=4)
            q = jnp.asarray(q / np.linalg.norm(q))
            x = jnp.asarray(rng.normal(scale=20, size=3))
            quat = jm['rigid_bodies'].quaternion
            quat = quat.at[idx].set(jax.vmap(lambda p: qmul(q, p))(quat[idx]))
            xyz = jnp.asarray(jm['xyz'])
            xyz = xyz.at[pis].set(xyz[pis] @ rot(q) + x)
            s = score(with_rigid_bodies(jm, xyz, quat))
            self.assertScore(s0, s, self.NEAR_ATOL, self.RANDOM_RTOL)

    def test_restraint_weight(self):
        """The restraint weight and a RestraintSet weight are applied"""
        m, iface, _, _, _, _ = tu.make_rigid_pair(tu.MODEL_PDBS[0])
        r = tu.make_restraint(m, iface, tu.P_MM)
        unweighted = JAXScorer(r)()
        r.set_weight(3.0)
        self.assertScore(3.0 * unweighted, JAXScorer(r)(),
                         self.NEAR_ATOL, self.RANDOM_RTOL)
        rs = IMP.RestraintSet(m, 2.0)
        rs.add_restraint(r)
        ji = rs._get_jax(IMP.jax.FreeSpace)
        self.assertScore(rs.evaluate(False),
                         float(ji.score_func(ji.get_jax_model())),
                         self.NEAR_ATOL, self.RANDOM_RTOL)
        # evaluate() includes the restraint's own weight
        self.assertAlmostEqual(rs.evaluate(False), 2.0 * r.evaluate(False),
                               delta=1e-9 * abs(rs.evaluate(False)))

    def test_scoring_function(self):
        """A RestraintsScoringFunction over two BBM restraints"""
        m, rbs, ifaces = self._ambiguous_fixture()
        r1 = tu.make_restraint(m, ifaces[0], tu.P_MM)
        r2 = tu.make_restraint(m, ifaces[1:], tu.P_TIGHT, beta=2.0)
        sf = IMP.core.RestraintsScoringFunction([r1, r2])
        self.assertScore(sf.evaluate(False), float(sf._evaluate_jax()),
                         self.NEAR_ATOL, self.RANDOM_RTOL)

    def test_non_rigid_raises(self):
        """Copy pairs not between two rigid bodies have no JAX version"""
        ms, flex, _, _ = tu.make_flexible_pair(tu.MODEL_PDBS[0])
        r = tu.make_restraint(ms, flex, tu.P_MM)
        self.assertRaises(NotImplementedError, r._get_jax, IMP.jax.FreeSpace)

        # body 0 split between two rigid bodies
        m = IMP.Model()
        ca = tu.read_ca_coords(tu.MODEL_PDBS[0], "A")
        _, pa1 = tu.make_rigid_body(m, ca[:150], "A1")
        _, pa2 = tu.make_rigid_body(m, ca[150:], "A2")
        _, pb = tu.make_rigid_body(
            m, tu.read_ca_coords(tu.MODEL_PDBS[0], "B"), "B")
        iface = tu.make_interface(m, pa1 + pa2, pb)
        self.assertFalse(iface.get_use_rigid_bodies())
        r = tu.make_restraint(m, iface, tu.P_MM)
        self.assertRaises(NotImplementedError, r._get_jax, IMP.jax.FreeSpace)

    def test_periodic_space_raises(self):
        """Periodic boundaries are rejected, not silently ignored"""
        m, iface, _, _, _, _ = tu.make_rigid_pair(tu.MODEL_PDBS[0])
        r = tu.make_restraint(m, iface, tu.P_MM)
        space = IMP.jax.PeriodicSpace([100., 100., 100.])
        self.assertRaises(NotImplementedError, r._get_jax, space)
        # free space still works
        r._get_jax(IMP.jax.FreeSpace)

    def test_jit_and_repeat(self):
        """Repeated calls agree, and a new JAX model picks up moves made in
           IMP (nothing but true constants is baked in)"""
        rng = np.random.default_rng(56)
        m, iface, rb0, rb1, _, _ = tu.make_rigid_pair(tu.MODEL_PDBS[0])
        r = tu.make_restraint(m, iface, tu.P_MM)
        score = JAXScorer(r)
        jm = score.jax_model()
        self.assertEqual(score(jm), score(jm))
        for _ in range(5):
            tu.set_frame(m, rb1, tu.random_transform(rng))
            self.assertScore(r.evaluate(False), score(), self.NEAR_ATOL,
                             self.RANDOM_RTOL)

    def test_unnormalized_quaternion_input(self):
        """Scaled and sign-flipped rigid-body quaternions give the same
           score (MC proposals are not normalized)"""
        m, iface, rb0, rb1, _, _ = tu.make_rigid_pair(tu.MODEL_PDBS[0])
        r = tu.make_restraint(m, iface, tu.P_MM)
        score = JAXScorer(r)
        jm = score.jax_model()
        quat = jm['rigid_bodies'].quaternion
        i0, i1 = rb_index(m, rb0), rb_index(m, rb1)
        quat2 = quat.at[i0].multiply(1.7).at[i1].multiply(-0.6)
        self.assertScore(score(jm), score(with_rigid_bodies(jm,
                                                            quaternion=quat2)),
                         self.NEAR_ATOL, self.RANDOM_RTOL)

    def _grad(self, r):
        ji = r._get_jax(IMP.jax.FreeSpace)
        jm = ji.get_jax_model()

        def f(xyz, quat):
            return ji.score_func(with_rigid_bodies(jm, xyz, quat))
        return jax.grad(f, argnums=(0, 1))(
            jm['xyz'], jm['rigid_bodies'].quaternion)

    def test_gradient_finite(self):
        """Gradients are finite near the mode, far away and near 180 deg"""
        m, iface, rb0, rb1, _, pis1 = tu.make_rigid_pair(tu.MODEL_PDBS[0])
        P = centred(tu.P_TIGHT, tu.pose_array(iface.get_pose_transform()))
        r = tu.make_restraint(m, iface, P)
        f1 = tu.get_frame(rb1)
        c1 = tu.get_centroid(m, pis1)
        # (not exactly at the mode, where the gradient is exactly zero)
        for tr in (IMP.algebra.Transformation3D(
                       IMP.algebra.Vector3D(0.1, -0.05, 0.02)),
                   IMP.algebra.Transformation3D(
                       IMP.algebra.Vector3D(1000., 0, 0)),
                   tu.rotation_about_point(c1, [1., 2., 3.], np.pi - 1e-3)):
            tu.set_frame(m, rb1, tr * f1)
            gx, gq = self._grad(r)
            self.assertTrue(np.all(np.isfinite(np.asarray(gx))))
            self.assertTrue(np.all(np.isfinite(np.asarray(gq))))
            # the score only depends on the rigid-body frames
            self.assertTrue(np.any(np.asarray(gx) != 0))


class X64OnlyTests:
    """Checks that need float64"""

    def test_gradient_vs_finite_difference(self):
        """JAX derivatives == C++ central differences, for translation of
           body 1 along each axis and rotation about a fixed axis"""
        rng = np.random.default_rng(57)
        m, iface, rb0, rb1, _, pis1 = tu.make_rigid_pair(tu.MODEL_PDBS[0])
        P = centred(tu.P_MM, tu.pose_array(iface.get_pose_transform()))
        r = tu.make_restraint(m, iface, P)
        h = 1e-5
        i1, p1 = rb_index(m, rb1), rb1.get_particle_index()
        for _ in self._near_mode_poses(rng, m, rb0, rb1, pis1, 10):
            f1 = tu.get_frame(rb1)
            gx, _ = self._grad(r)
            for k in range(3):
                d = [0., 0., 0.]
                d[k] = h
                s = []
                for sign in (1, -1):
                    tu.set_frame(m, rb1, IMP.algebra.Transformation3D(
                        f1.get_rotation(), f1.get_translation()
                        + sign * IMP.algebra.Vector3D(*d)))
                    s.append(r.evaluate(False))
                tu.set_frame(m, rb1, f1)
                fd = (s[0] - s[1]) / (2 * h)
                self.assertAlmostEqual(float(gx[p1][k]), fd,
                                       delta=1e-5 * max(1., abs(fd)))

            # rotation of body 1's frame by theta about a fixed axis
            axis = np.array([0.3, -0.5, 0.8])
            axis /= np.linalg.norm(axis)
            ji = r._get_jax(IMP.jax.FreeSpace)
            jm = ji.get_jax_model()
            quat = jm['rigid_bodies'].quaternion

            def g(theta):
                dq = jnp.concatenate([jnp.cos(theta / 2)[None],
                                      jnp.sin(theta / 2) * axis])
                return ji.score_func(with_rigid_bodies(
                    jm, quaternion=quat.at[i1].set(qmul(dq, quat[i1]))))
            _, jvp = jax.jvp(g, (0.0,), (1.0,))
            s = []
            for sign in (1, -1):
                rot = IMP.algebra.get_rotation_about_axis(
                    IMP.algebra.Vector3D(*axis), sign * h)
                tu.set_frame(m, rb1, IMP.algebra.Transformation3D(
                    rot * f1.get_rotation(), f1.get_translation()))
                s.append(r.evaluate(False))
            tu.set_frame(m, rb1, f1)
            fd = (s[0] - s[1]) / (2 * h)
            self.assertAlmostEqual(float(jvp), fd,
                                   delta=1e-5 * max(1., abs(fd)))


def setup_mc(n_extra_copies=1, ev=False):
    """Body A, the bound copy B0 and n_extra_copies more copies of B, each
       a rigid body; one BBM restraint over all copy pairs (density
       centred on the model_1 pose, so the bound copy can relax back);
       B0 starts perturbed. Returns (m, mc, r, rbs, sf)."""
    rng = np.random.default_rng(58)
    m = IMP.Model()
    pdb = tu.MODEL_PDBS[0]
    rba, pisa = tu.make_rigid_body(m, tu.read_ca_coords(pdb, "A"), "A")
    rbs, ifaces, members = [rba], [], list(pisa)
    for i in range(1 + n_extra_copies):
        rb, pisb = tu.make_rigid_body(m, tu.read_ca_coords(pdb, "B"),
                                      "B%d" % i)
        members.extend(pisb)
        rbs.append(rb)
        ifaces.append(tu.make_interface(m, pisa, pisb))
        if i == 0:
            P = centred(tu.P_MM, tu.pose_array(ifaces[0].get_pose_transform()))
        else:
            # extra copies far away
            tu.set_frame(m, rb, IMP.algebra.Transformation3D(
                IMP.algebra.Vector3D(80. * i, 0, 0)) * tu.get_frame(rb))
    c = tu.get_centroid(m, members[len(pisa):len(pisa) + len(pisb)])
    tu.set_frame(m, rbs[1], IMP.algebra.Transformation3D(
        IMP.algebra.Vector3D(*rng.normal(scale=2., size=3)))
        * tu.rotation_about_point(c, [1., 0., 0.], 0.3) * tu.get_frame(rbs[1]))
    r = tu.make_restraint(m, ifaces, P)
    restraints = [r]
    if ev:
        # no pair filter needed: CA beads (radius 1 A, 3.8 A apart) of one
        # body never overlap, so intra-body pairs score 0
        lsc = IMP.container.ListSingletonContainer(m, members)
        cpc = IMP.container.ClosePairContainer(lsc, 0.0, 2.0)
        restraints.append(IMP.container.PairsRestraint(
            IMP.core.SoftSpherePairScore(1.0), cpc))
    sf = IMP.core.RestraintsScoringFunction(restraints)
    mc = IMP.core.MonteCarlo(m)
    mc.set_scoring_function(sf)
    mc.set_kt(0.1)
    mc.set_return_best(True)
    for rb in rbs:
        rb.set_coordinates_are_optimized(True)
        mc.add_mover(IMP.core.RigidBodyMover(m, rb.get_particle_index(),
                                             0.5, 0.05))
    return m, mc, r, rbs, sf


class MonteCarloTests:
    """Monte Carlo driven entirely by JAX"""

    def test_monte_carlo_jax(self):
        """JAX MC lowers the BBM score and moves the bodies; afterwards the
           synced IMP model scores the same in C++ and JAX"""
        m, mc, r, rbs, sf = setup_mc()
        start_score = r.evaluate(False)
        start_frames = [tu.pose_array(tu.get_frame(rb)) for rb in rbs]
        mc._optimize_jax(2000)
        end_score = r.evaluate(False)
        self.assertLess(end_score, start_score - 1.0)
        moved = [np.max(np.abs(tu.pose_array(tu.get_frame(rb)) - f)) > 1e-3
                 for rb, f in zip(rbs, start_frames)]
        self.assertTrue(moved[1])
        self.assertScore(end_score, JAXScorer(r)(), self.NEAR_ATOL,
                         self.RANDOM_RTOL)


def run_import_without_jax(test):
    """import IMP.bbm works without JAX; _get_jax then raises ImportError"""
    code = """
import sys
sys.modules['jax'] = None
import IMP, IMP.bbm
sys.path.insert(0, %r)
import bbm_testutil as tu
m, iface, *_ = tu.make_rigid_pair(tu.MODEL_PDBS[0])
r = tu.make_restraint(m, iface, tu.P_MM)
try:
    r._get_jax(None)
except ImportError:
    print("ImportError")
""" % os.path.dirname(os.path.abspath(__file__))
    out = subprocess.run([sys.executable, "-c", code], capture_output=True,
                         text=True, env=os.environ.copy())
    test.assertEqual(out.returncode, 0, msg=out.stderr)
    test.assertIn("ImportError", out.stdout)
