"""The VMF component must be antipodally symmetric.

A unit quaternion and its negative are the same rotation, but a plain VMF
density is not antipodally symmetric: with the exponent kappa*(q.mu) the
same physical pose scores +kappa or -kappa depending only on which of the
two equivalent quaternions came out of the pose extraction. Canonicalizing
to q0 >= 0 (which IMP does, see test_quaternion_convention.py) does not fix
it, because the q0 == 0 equator stays double covered -- exactly where a
binding mode near a 180 degree relative rotation sits.

Each component is therefore the equal-weight mixture

    0.5*VMF(mu) + 0.5*VMF(-mu) = C4(kappa) * cosh(kappa * q.mu),

evaluated in C++ as log_cosh(kappa * q.mu) and built on the Python side by
pairing every mode with a -mu_q twin at half weight. Both halves are proper
VMF densities, so the mixture still integrates to 1 over S^3 and the
normalizing constant is unchanged.

These tests cover the three places that has to hold: the log_cosh helper,
the assembled restraint score, and the KMeans initialization that has to
stop splitting a near-180-degree mode in two.
"""

import contextlib
import os

import numpy as np
try:
    import tensorflow as tf
except ImportError:
    tf = None
try:
    from scipy.special import ive
    from sklearn.cluster import KMeans
except ImportError:
    ive = KMeans = None

import IMP
import IMP.algebra
import IMP.test
HAS_DEPS = tf is not None and KMeans is not None
if HAS_DEPS:
    import IMP.bbm
    import IMP.bbm.interface_cluster as ifc
    import IMP.bbm.restraints


def _log_c4(kappa):
    """log of the VMF normalizer on S^3: kappa / ((2 pi)^2 I_1(kappa))"""
    return (np.log(kappa) - 2 * np.log(2 * np.pi)
            - (np.log(ive(1, kappa)) + kappa))


class LogCoshTests(IMP.test.TestCase):
    """The C++ helper that carries the symmetrization"""

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_matches_naive_log_cosh(self):
        """Agrees with log(cosh(x)) wherever the naive form is computable"""
        for x in (0.0, 1e-8, 1e-3, 0.5, 1.0, 5.0, 40.0, 300.0, 700.0):
            for s in (1.0, -1.0):
                self.assertAlmostEqual(IMP.bbm.log_cosh(s * x),
                                       float(np.log(np.cosh(s * x))),
                                       delta=1e-9,
                                       msg="x = %r" % (s * x))

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_is_even(self):
        """log_cosh(x) == log_cosh(-x): this is what makes p(q) == p(-q)"""
        for x in (1e-8, 1.0, 40.0, 700.0, 5000.0):
            self.assertEqual(IMP.bbm.log_cosh(x), IMP.bbm.log_cosh(-x))

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_does_not_overflow(self):
        """Naive log(cosh(x)) overflows past x ~ 710; this must not

           kappa*(q.mu) reaches that range for a sharply peaked mode, so the
           overflow would be reachable with real parameters, not just in
           principle.
        """
        with np.errstate(over="ignore"):                # the overflow is the point
            self.assertTrue(np.isinf(np.cosh(800.0)))   # the naive route dies
        for x in (750.0, 800.0, 1e4, 1e8):
            self.assertTrue(np.isfinite(IMP.bbm.log_cosh(x)))
            # for large x, log(cosh(x)) -> |x| - log(2)
            self.assertAlmostEqual(IMP.bbm.log_cosh(x), x - np.log(2.0),
                                   delta=1e-9)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_equals_the_plus_minus_mixture(self):
        """log_cosh is exactly the log of the equal-weight +/-mu mixture"""
        rng = np.random.default_rng(0)
        for _ in range(200):
            kappa = float(rng.uniform(0.1, 200.0))
            d = float(rng.uniform(-1.0, 1.0))
            # 0.5*exp(kappa*d) + 0.5*exp(-kappa*d), in log space
            mixture = np.logaddexp(kappa * d, -kappa * d) - np.log(2.0)
            self.assertAlmostEqual(IMP.bbm.log_cosh(kappa * d), float(mixture),
                                   delta=1e-9)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_symmetric_density_is_normalized(self):
        """The +/-mu mixture still integrates to 1, so logconst is unchanged

           Monte Carlo over S^3, whose surface area is 2 pi^2.
        """
        rng = np.random.default_rng(1)
        x = rng.normal(size=(400000, 4))
        x /= np.linalg.norm(x, axis=1, keepdims=True)
        mu = np.array([0.3, -0.6, 0.74, 0.0])
        mu /= np.linalg.norm(mu)
        for kappa in (0.5, 2.0, 10.0):
            dens = np.exp(_log_c4(kappa) + np.log(np.cosh(kappa * (x @ mu))))
            integral = dens.mean() * 2 * np.pi ** 2
            self.assertAlmostEqual(integral, 1.0, delta=0.02,
                                   msg="kappa = %r" % kappa)


class RestraintSymmetryTests(IMP.test.TestCase):
    """The symmetry as it reaches the assembled restraint score"""

    def _score(self, mu_q):
        """Restraint score for the stored test system with these mean dirs"""
        ref = self.get_input_file_name("1gp2_alpha_beta_model_ref.pdb")
        m_ref, _, ps_ref = ifc.get_particles_from_pdb(ref, "A", "B")
        self._ref_model = m_ref          # the Model owns the particles
        rp = ifc.ReferencePoints()

        m, _, ps = ifc.get_particles_from_pdb(
            self.get_input_file_name("1gp2_alpha_beta_model_1.pdb"),
            selection1="A", selection2="B")
        self._model = m

        iface = IMP.bbm.RigidInterface(m, *ps)
        iface.set_reference(
            [p.get_coordinates() for p in ps_ref[0]],
            [p.get_coordinates() for p in ps_ref[1]],
            rp(ps_ref[0]), rp(ps_ref[1]))

        params = IMP.bbm.restraints.GaussianVMFMixtureParameters.from_file(
            self.get_input_file_name("mm_params.pkl"))

        r = IMP.bbm.GaussianVMFMixturePairRestraint(
            m, iface, params.weights,
            IMP.algebra.Vector4Ds([IMP.algebra.Vector4D(*v) for v in mu_q]),
            params.kappa, params.mu_t, params.sigma)
        return float(r.unprotected_evaluate(None))

    def _stored_mu_q(self):
        params = IMP.bbm.restraints.GaussianVMFMixtureParameters.from_file(
            self.get_input_file_name("mm_params.pkl"))
        return np.array(params._mu_q)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_flipping_every_mean_direction_leaves_the_score_unchanged(self):
        """p(q; mu) == p(q; -mu)

           Equivalent to p(q) == p(-q) by the symmetry of the dot product,
           and reachable through the public interface, which p(-q) is not:
           get_pose_transform() only ever returns canonical quaternions.
        """
        mu = self._stored_mu_q()
        self.assertAlmostEqual(self._score(mu), self._score(-mu), delta=1e-9)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_flipping_one_mode_leaves_the_score_unchanged(self):
        """Each component is symmetric on its own, not just all of them"""
        mu = self._stored_mu_q()
        base = self._score(mu)
        for i in range(len(mu)):
            flipped = mu.copy()
            flipped[i] = -flipped[i]
            self.assertAlmostEqual(self._score(flipped), base, delta=1e-9,
                                   msg="flipping mode %d changed the score" % i)


class KMeansInitTests(IMP.test.TestCase):
    """init_kmeans must not split one mode into two antipodal clusters"""

    @staticmethod
    def _mode_near(angle_deg, n=300, spread_deg=6.0, seed=0):
        """Poses drawn from ONE mode at the given relative rotation angle"""
        rng = np.random.default_rng(seed)
        axis = np.array([0.3, -0.6, 0.74])
        axis /= np.linalg.norm(axis)
        out = []
        for _ in range(n):
            ang = np.deg2rad(angle_deg + rng.normal(scale=spread_deg))
            ax = axis + rng.normal(scale=0.05, size=3)
            ax /= np.linalg.norm(ax)
            q = np.concatenate([[np.cos(ang / 2)], np.sin(ang / 2) * ax])
            if q[0] < 0:            # the convention BBM poses arrive in
                q = -q
            out.append(np.concatenate([q, rng.normal(scale=1.0, size=3)]))
        return np.array(out)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_lift_is_blind_to_quaternion_sign(self):
        """q and -q must land on the same point of the lift"""
        rng = np.random.default_rng(2)
        q = rng.normal(size=(50, 4))
        q /= np.linalg.norm(q, axis=1, keepdims=True)
        self.assertLess(
            np.abs(ifc._quaternion_outer_lift(q)
                   - ifc._quaternion_outer_lift(-q)).max(), 1e-12)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_lift_preserves_the_geodesic_ordering(self):
        """Distance in the lift is sqrt(2(1 - (q.p)^2)), an honest metric

           Blind to sign, but NOT collapsing genuinely different rotations.
        """
        rng = np.random.default_rng(3)
        q = rng.normal(size=(40, 4))
        q /= np.linalg.norm(q, axis=1, keepdims=True)
        lift = ifc._quaternion_outer_lift(q)
        for i in range(len(q)):
            for j in range(i + 1, len(q)):
                expect = np.sqrt(max(0.0, 2 * (1 - float(q[i] @ q[j]) ** 2)))
                got = float(np.linalg.norm(lift[i] - lift[j]))
                self.assertAlmostEqual(got, expect, delta=1e-9)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_mean_direction_survives_antipodal_members(self):
        """A plain mean would cancel; the eigenvector mean must not"""
        mu = np.array([0.0, 0.3, -0.6, 0.74])
        mu /= np.linalg.norm(mu)
        q = np.array([mu, -mu, mu, -mu])
        self.assertLess(np.abs(np.mean(q, axis=0)).max(), 1e-12)   # cancels
        got = ifc._mean_quaternion_direction(q)
        self.assertAlmostEqual(abs(float(got @ mu)), 1.0, delta=1e-9)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_near_180_degree_mode_is_not_split(self):
        """One mode at ~180 deg must stay one cluster

           Euclidean KMeans on the raw quaternions puts the two halves of
           such a mode nearly a full diameter apart (~2.0 in R^4, the maximum
           possible for unit vectors) even though they are the same rotation.
           Clustering the lift instead has to keep them together.
        """
        data = self._mode_near(179.0)
        q = data[:, :4]

        raw = KMeans(n_clusters=2, n_init=10, random_state=0).fit(q)
        raw_sep = float(np.linalg.norm(raw.cluster_centers_[0]
                                       - raw.cluster_centers_[1]))
        self.assertGreater(raw_sep, 1.5)      # the bug this guards against

        lift = ifc._quaternion_outer_lift(q)
        km = KMeans(n_clusters=2, n_init=10, random_state=0).fit(lift)
        centers = []
        for i in range(2):
            members = q[km.labels_ == i]
            if len(members):
                centers.append(ifc._mean_quaternion_direction(members))
        # both halves describe the SAME rotation, so their mean directions
        # agree up to sign: |mu_a . mu_b| ~ 1
        if len(centers) == 2:
            self.assertGreater(abs(float(centers[0] @ centers[1])), 0.97)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_init_kmeans_recovers_one_mode_at_180_degrees(self):
        """End to end: fitting 1 component to a 180 deg mode must concentrate

           With the old Euclidean init the cluster held both signs, the
           resultant length collapsed and kappa came out near zero.
        """
        data = self._mode_near(179.0)
        mm = ifc.GaussianVMFMixtureModel(n_components=1)
        with contextlib.redirect_stdout(open(os.devnull, "w")):
            mm.init_kmeans(data, n_init=10, random_state=0)
        params = mm.get_params()

        # a tight mode must give a large concentration, not kappa -> 0
        self.assertGreater(float(params["kappa"]), 10.0)

        # and mu_q must actually point at the mode, up to sign
        mu = params["mu_q"][0]
        agree = np.abs(data[:, :4] @ mu)
        self.assertGreater(float(np.mean(agree)), 0.97)


if __name__ == "__main__":
    IMP.test.main()
