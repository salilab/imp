"""Tests for the plateaued well and the one-motif-per-groove add-ons.

Both are optional: without set_well_depth() (well=False in the PMI layer)
the restraint is the original -log p(pose). With a well depth epsilon, a
copy pair scores

    E = -eps + Delta                                   Delta <= f eps
    E = -(eps - f eps) exp(-(Delta - f eps) / (eps - f eps))   beyond

Delta = u - u_min >= 0, the original score above its best pose: inside the
well the score is the original one shifted by a constant, beyond it decays
to 0. The default depth is the geometric one, ln(V0 / Z_site), and a
dissociation constant kd gives ln(V0 / Z_site) - ln(kd / 1 M).

The groove restraint lets a groove hold one motif:

    S = sum_g -log(1 + sum_{c in g} (exp(-E_c) - 1))
"""

import contextlib
import itertools
import math
import os

import numpy as np
try:
    import tensorflow as tf
except ImportError:
    tf = None
try:
    import scipy.special
    import sklearn
except ImportError:
    scipy = sklearn = None

import IMP
import IMP.algebra
import IMP.atom
import IMP.core
import IMP.test
import IMP.pmi.topology
import IMP.pmi.dof

# interface_cluster needs sklearn; scipy computes reference values
HAS_DEPS = tf is not None and scipy is not None and sklearn is not None
if HAS_DEPS:
    import IMP.bbm
    import IMP.bbm.interface_cluster as ifc
    import IMP.bbm.restraints

V0 = 1660.5390666          # A^3 per molecule at 1 M

_DATA = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "examples", "data")


@contextlib.contextmanager
def _quiet():
    with open(os.devnull, "w") as null:
        with contextlib.redirect_stdout(null):
            yield


def _usage_checks():
    return IMP.get_check_level() >= IMP.USAGE


class WellTests(IMP.test.TestCase):
    """The well on single interfaces built from PDB files"""

    @classmethod
    def setUpClass(cls):
        # the reference surfaces are slow to compute: once for all tests
        super().setUpClass()
        # All tests are skipped (and ifc is not present)
        # if tensorflow, scipy or sklearn is not available
        if not HAS_DEPS:
            return
        t = WellTests("test_energy_shape")
        ref = t.get_input_file_name("1gp2_alpha_beta_model_ref.pdb")
        cls.m_ref, _, ps_ref = ifc.get_particles_from_pdb(ref, "A", "B")
        cls.rc0 = [p.get_coordinates() for p in ps_ref[0]]
        cls.rc1 = [p.get_coordinates() for p in ps_ref[1]]
        rp = ifc.ReferencePoints()
        with _quiet():
            cls.ri0, cls.ri1 = rp(ps_ref[0]), rp(ps_ref[1])
        cls.params = \
            IMP.bbm.restraints.GaussianVMFMixtureParameters.from_file(
                t.get_input_file_name("mm_params.pkl"))

    def setUp(self):
        super().setUp()
        self._keep = []

    def _iface(self, pdb_file="1gp2_alpha_beta_model_1.pdb"):
        m, _, ps = ifc.get_particles_from_pdb(
            self.get_input_file_name(pdb_file), "A", "B")
        iface = IMP.bbm.RigidInterface(m, ps[0], ps[1])
        iface.set_reference(self.rc0, self.rc1, self.ri0, self.ri1)
        # the model owns the particles, so it has to stay referenced
        self._keep.append(m)
        return iface

    def _fitted(self, ifaces, shift, sigma=(3.0, 3.0, 3.0), kappa=50.0):
        """A one-mode restraint centred on the pose of ifaces[0], moved by
        shift: the pose sits at Delta = 0.5 |shift / sigma|^2 exactly"""
        tr = ifaces[0].get_pose_transform()
        q = tr.get_rotation().get_quaternion()
        t = tr.get_translation() + IMP.algebra.Vector3D(*shift)
        n = len(ifaces)
        return IMP.bbm.GaussianVMFMixturePairRestraint(
            self.m_ref, ifaces, [1.0 / n] * n, [1.0], [q], kappa, [t],
            list(sigma), 1.0)

    def _original(self, iface):
        p = self.params
        return IMP.bbm.GaussianVMFMixturePairRestraint(
            self.m_ref, iface, p.weights, p.mu_q, p.kappa, p.mu_t, p.sigma)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_default_is_the_original_restraint(self):
        """No well unless asked, and clear_well() restores the original
        score bit for bit"""
        r = self._original(self._iface())
        self.assertFalse(r.get_has_well())
        s0 = r.unprotected_evaluate(None)
        # the value stored by test_GaussianVMFMixturePairRestraint
        self.assertAlmostEqual(-s0, -19.2635498046875, delta=1e-4)
        r.set_well_depth(5.0)
        self.assertNotEqual(r.unprotected_evaluate(None), s0)
        r.clear_well()
        self.assertEqual(r.unprotected_evaluate(None), s0)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_energy_shape(self):
        """-eps at the bottom, C1 at the switch, monotone, 0 far away"""
        f = IMP.bbm.get_plateaued_well_energy
        for eps, frac in ((10.0, 0.75), (3.0, 0.5), (25.0, 0.9)):
            dt = frac * eps
            self.assertAlmostEqual(f(0.0, eps, frac), -eps, delta=1e-12)
            # negative excesses (overlapping modes) are clamped
            self.assertAlmostEqual(f(-2.0, eps, frac), -eps, delta=1e-12)
            h = 1e-6
            self.assertAlmostEqual(f(dt - h, eps, frac),
                                   f(dt + h, eps, frac), delta=1e-5)
            slope_in = (f(dt - h, eps, frac) - f(dt - 2 * h, eps, frac)) / h
            slope_out = (f(dt + 2 * h, eps, frac) - f(dt + h, eps, frac)) / h
            self.assertAlmostEqual(slope_in, 1.0, delta=1e-4)
            self.assertAlmostEqual(slope_out, 1.0, delta=1e-4)
            d = np.linspace(0, 20 * eps, 400)
            e = np.array([f(x, eps, frac) for x in d])
            self.assertTrue(np.all(np.diff(e) >= 0))
            self.assertTrue(np.all(e <= 0))
            self.assertAlmostEqual(e[-1], 0.0, delta=1e-6)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_inside_the_well_is_the_original_shifted(self):
        """Within the well the score differs from the original by one
        constant, -eps - u_min; beyond it follows the tail"""
        iface = self._iface()
        eps, frac = 12.0, 0.75
        offsets = []
        for dx in (0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 8.0, 12.0, 40.0):
            r = self._fitted([iface], (dx, 0.0, 0.0))
            delta = 0.5 * (dx / 3.0) ** 2
            self.assertAlmostEqual(r.get_pose_excesses()[0], delta,
                                   delta=1e-6)
            orig = r.unprotected_evaluate(None)
            r.set_well_depth(eps, frac)
            well = r.unprotected_evaluate(None)
            self.assertAlmostEqual(
                well, IMP.bbm.get_plateaued_well_energy(delta, eps, frac),
                delta=1e-9)
            if delta <= frac * eps:
                offsets.append(well - orig)
        # the shift is the same at every pose inside the well
        self.assertGreater(len(offsets), 3)
        self.assertLess(max(offsets) - min(offsets), 1e-9)
        # and far from the mode nothing is left
        self.assertAlmostEqual(well, 0.0, delta=1e-6)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_geometric_depth_single_mode(self):
        """ln Z_site = ln[(2 pi)^1.5 prod sigma] + ln[2 I1(k) / (k cosh k)]"""
        iface = self._iface()
        for sigma, kappa in (((3.0, 3.0, 3.0), 50.0),
                             ((1.0, 2.0, 4.0), 5.0),
                             ((0.5, 0.5, 0.5), 300.0)):
            r = self._fitted([iface], (0, 0, 0), sigma, kappa)
            ln_t = 1.5 * math.log(2 * math.pi) + sum(map(math.log, sigma))
            ln_r = (math.log(2.0) + math.log(scipy.special.ive(1, kappa))
                    + kappa - math.log(kappa) - IMP.bbm.log_cosh(kappa))
            self.assertAlmostEqual(r.get_log_site_volume(), ln_t + ln_r,
                                   delta=1e-6)
            self.assertAlmostEqual(r.get_geometric_depth(),
                                   math.log(V0) - ln_t - ln_r, delta=1e-6)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_rotation_fraction_by_sampling(self):
        """The orientation part of Z_site is the fraction of rotation
        space in the well: checked against uniform random rotations"""
        iface = self._iface()
        kappa, sigma = 8.0, (2.0, 2.0, 2.0)
        r = self._fitted([iface], (0, 0, 0), sigma, kappa)
        mu = np.array(list(iface.get_pose_transform().get_rotation()
                           .get_quaternion()))
        rng = np.random.default_rng(0)
        q = rng.normal(size=(400000, 4))
        q /= np.linalg.norm(q, axis=1)[:, None]
        # the symmetric VMF scores q and -q alike, so the fraction of
        # rotations is the fraction of S^3
        frac = np.mean(np.cosh(kappa * (q @ mu)) / np.cosh(kappa))
        ln_t = 1.5 * math.log(2 * math.pi) + sum(map(math.log, sigma))
        self.assertAlmostEqual(r.get_log_site_volume() - ln_t,
                               math.log(frac), delta=0.02)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_kd_shifts_the_geometric_depth(self):
        r = self._original(self._iface())
        g = r.get_geometric_depth()
        self.assertAlmostEqual(r.get_depth_from_kd(1.0), g, delta=1e-12)
        for kd in (1e-3, 1e-6, 1e-9):
            self.assertAlmostEqual(r.get_depth_from_kd(kd) - g,
                                   -math.log(kd), delta=1e-9)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_narrower_modes_are_deeper(self):
        iface = self._iface()
        broad = self._fitted([iface], (0, 0, 0), (6, 6, 6), 10.0)
        narrow = self._fitted([iface], (0, 0, 0), (1, 1, 1), 100.0)
        self.assertGreater(narrow.get_geometric_depth(),
                           broad.get_geometric_depth())

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_copy_pairs_marginalize_the_wells(self):
        """Two candidate pairs: -log sum pi_c exp(-E_c), and the docked
        pair takes the probability"""
        docked, far = self._iface(), self._iface()
        tr = IMP.algebra.Transformation3D(
            IMP.algebra.get_identity_rotation_3d(),
            IMP.algebra.Vector3D(40.0, 0.0, 0.0))
        for p in far.get_particles(1):
            IMP.core.transform(IMP.core.XYZ(self._keep[-1], p), tr)
        r = self._fitted([docked, far], (1.0, 0.0, 0.0))
        r.set_well_depth(10.0)
        e = list(r.get_well_energies())
        self.assertLess(e[0], -9.0)
        self.assertGreater(e[1], -1e-3)
        expected = -math.log(0.5 * math.exp(-e[0]) + 0.5 * math.exp(-e[1]))
        self.assertAlmostEqual(r.unprotected_evaluate(None), expected,
                               delta=1e-9)
        prob = list(r.get_copy_pair_probabilities())
        self.assertAlmostEqual(sum(prob), 1.0, delta=1e-12)
        self.assertGreater(prob[0], 0.999)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_bad_settings_are_rejected(self):
        if not _usage_checks():
            self.skipTest("usage checks are off in this build")
        r = self._original(self._iface())
        for depth, frac in ((0.0, 0.75), (-1.0, 0.75), (5.0, 0.0),
                            (5.0, 1.0)):
            self.assertRaises(IMP.UsageException, r.set_well_depth,
                              depth, frac)
        self.assertRaises(IMP.UsageException, r.get_well_energies)
        self.assertRaises(IMP.UsageException, r.get_depth_from_kd, 0.0)


class GrooveTests(IMP.test.TestCase):
    """One motif per groove, on restraints with known well energies"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        WellTests.setUpClass()

    def setUp(self):
        super().setUp()
        self.w = WellTests("test_energy_shape")
        self.w.setUp()
        # the energies depend only on the offset of each restraint's mode,
        # so the restraints can share one interface
        self.iface = self.w._iface()

    def _pair(self, dx, eps=10.0):
        r = self.w._fitted([self.iface], (dx, 0.0, 0.0))
        r.set_well_depth(eps)
        return r

    def _groove(self, rs, grooves):
        return IMP.bbm.GaussianVMFMixtureGrooveRestraint(
            self.w.m_ref, rs, grooves)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_one_candidate_per_groove_is_the_sum_of_wells(self):
        rs = [self._pair(0.0), self._pair(3.0), self._pair(30.0)]
        g = self._groove(rs, [[0], [1], [2]])
        self.assertEqual(g.get_number_of_grooves(), 3)
        e = [r.get_well_energies()[0] for r in rs]
        self.assertAlmostEqual(g.unprotected_evaluate(None), sum(e),
                               delta=1e-9)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_two_motifs_compete_for_one_groove(self):
        """Both docked: -log(1 + 2(e^eps - 1)) ~ -eps - log 2, not -2 eps"""
        eps = 10.0
        a, b = self._pair(0.0, eps), self._pair(0.0, eps)
        shared = self._groove([a, b], [[7], [7]])
        apart = self._groove([a, b], [[7], [8]])
        self.assertEqual(shared.get_number_of_grooves(), 1)
        self.assertAlmostEqual(shared.unprotected_evaluate(None),
                               -math.log1p(2 * math.expm1(eps)),
                               delta=1e-9)
        self.assertAlmostEqual(apart.unprotected_evaluate(None), -2 * eps,
                               delta=1e-9)
        self.assertAlmostEqual(shared.unprotected_evaluate(None),
                               -eps - math.log(2.0), delta=1e-4)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_far_candidates_do_not_count(self):
        docked, far = self._pair(0.0), self._pair(60.0)
        alone = self._groove([docked], [[0]])
        both = self._groove([docked, far], [[0], [0]])
        self.assertAlmostEqual(both.unprotected_evaluate(None),
                               alone.unprotected_evaluate(None), delta=1e-6)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_occupancies(self):
        rs = [self._pair(0.0), self._pair(2.0), self._pair(60.0)]
        g = self._groove(rs, [[0], [0], [1]])
        occ = list(g.get_candidate_occupancies())
        groove = list(g.get_groove_occupancies())
        self.assertAlmostEqual(occ[0] + occ[1], groove[0], delta=1e-12)
        self.assertAlmostEqual(occ[2], groove[1], delta=1e-12)
        self.assertTrue(all(0.0 <= x <= 1.0 for x in occ + groove))
        self.assertGreater(groove[0], 0.999)
        self.assertLess(groove[1], 1e-3)
        # the better-docked candidate holds the groove
        self.assertGreater(occ[0], occ[1])

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_deep_wells_stay_finite(self):
        eps = 800.0
        rs = [self._pair(0.0, eps) for _ in range(3)]
        g = self._groove(rs, [[0], [0], [0]])
        self.assertAlmostEqual(g.unprotected_evaluate(None),
                               -eps - math.log(3.0), delta=1e-6)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_deep_well_occupancies_stay_finite(self):
        """e^-E_c overflows for eps > 709; the occupancies must not"""
        eps = 800.0
        rs = [self._pair(0.0, eps) for _ in range(3)] + [self._pair(60.0)]
        g = self._groove(rs, [[0], [0], [0], [1]])
        groove = list(g.get_groove_occupancies())
        occ = list(g.get_candidate_occupancies())
        self.assertTrue(all(math.isfinite(x) for x in groove + occ))
        self.assertAlmostEqual(groove[0], 1.0, delta=1e-12)
        for x in occ[:3]:
            self.assertAlmostEqual(x, 1.0 / 3.0, delta=1e-12)
        self.assertAlmostEqual(sum(occ[:3]), groove[0], delta=1e-12)
        self.assertLess(groove[1], 1e-3)
        self.assertAlmostEqual(occ[3], groove[1], delta=1e-15)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_both_regimes_agree(self):
        """The direct sum (shallow) and the shifted sum (deep) meet at the
        switch depth"""
        dx = 0.0
        for eps in (29.0, 29.999, 30.001, 31.0):
            rs = [self._pair(dx, eps), self._pair(dx, eps),
                  self._pair(4.0, eps)]
            g = self._groove(rs, [[0], [0], [0]])
            e = np.array([r.get_well_energies()[0] for r in rs])
            expected = -math.log1p(np.expm1(-e).sum())
            self.assertAlmostEqual(g.unprotected_evaluate(None), expected,
                                   delta=1e-9)
            w = np.expm1(-e)
            occ = list(g.get_candidate_occupancies())
            for x, y in zip(occ, w / (1.0 + w.sum())):
                self.assertAlmostEqual(x, y, delta=1e-12)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_many_far_candidates_score_zero(self):
        """No positive scores from rounding when several candidates share a
        groove far from all of them"""
        for n in (1, 2, 5, 8):
            rs = [self._pair(200.0) for _ in range(n)]
            g = self._groove(rs, [[0]] * n)
            s = g.unprotected_evaluate(None)
            self.assertLessEqual(s, 0.0)
            self.assertAlmostEqual(s, 0.0, delta=1e-12)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_getters(self):
        rs = [self._pair(0.0), self._pair(1.0)]
        g = self._groove(rs, [[5], [2]])
        self.assertEqual(list(g.get_groove_indices()), [0, 1])
        self.assertEqual([r.get_name() for r in g.get_pair_restraints()],
                         [r.get_name() for r in rs])

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_inputs_cover_every_pair(self):
        rs = [self._pair(0.0), self._pair(1.0)]
        g = self._groove(rs, [[0], [1]])
        inputs = set(o.get_name() for o in g.get_inputs())
        for r in rs:
            self.assertTrue(set(o.get_name() for o in r.get_inputs())
                            <= inputs)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_bad_input_is_rejected(self):
        if not _usage_checks():
            self.skipTest("usage checks are off in this build")
        r = self._pair(0.0)
        r.clear_well()
        self.assertRaises(IMP.UsageException, self._groove, [r], [[0]])
        r.set_well_depth(5.0)
        self.assertRaises(IMP.UsageException, self._groove, [r], [[0, 1]])
        self.assertRaises(IMP.UsageException, self._groove, [r], [[-1]])


class PMITests(IMP.test.TestCase):
    """The well and the groove through the PMI layer: 3 alpha, 2 beta"""

    @classmethod
    def setUpClass(cls):
        cls.model = IMP.Model()
        with _quiet():
            s = IMP.pmi.topology.System(cls.model)
            st = s.create_state()
            seqs = IMP.pmi.topology.Sequences(
                os.path.join(_DATA, "sequences.fa"))
            alpha = st.create_molecule("alpha", sequence=seqs["alpha"],
                                       chain_id="A")
            a_st = alpha.add_structure(
                os.path.join(_DATA, "1gp2-alpha.pdb"), chain_id="A")
            alpha.add_representation(a_st, resolutions=[1])
            mols = [alpha] + [alpha.create_clone(c) for c in ("C", "D")]
            beta = st.create_molecule("beta", sequence=seqs["beta"],
                                      chain_id="B")
            b_st = beta.add_structure(
                os.path.join(_DATA, "1gp2-beta.pdb"), chain_id="B")
            beta.add_representation(b_st, resolutions=[1])
            mols += [beta, beta.create_clone("E")]
            cls.root_hier = s.build()
            dof = IMP.pmi.dof.DegreesOfFreedom(cls.model)
            for mol in mols:
                dof.create_rigid_body(mol, max_trans=1.0, max_rot=0.05)

    def _side(self, name):
        ps = IMP.atom.Selection(self.root_hier, molecule=name,
                                copy_index=0,
                                resolution=1).get_selected_particles()
        return [p for p in ps if IMP.core.RigidMember.get_is_setup(p)]

    def _params(self):
        """mm_params.pkl, with the stored sequences and reference made to
        match alpha and beta (as in expensive_test_ambiguity)"""
        if getattr(PMITests, "_cached_params", None) is not None:
            return PMITests._cached_params
        p = self._params_for(self._side("alpha"), self._side("beta"))
        PMITests._cached_params = p
        return p

    def _params_for(self, ps0, ps1):
        """mm_params.pkl, with the stored sequences and reference made to
        match the particles ps0 and ps1"""
        p = IMP.bbm.restraints.GaussianVMFMixtureParameters.from_file(
            self.get_input_file_name("mm_params.pkl"))
        p._seq_0 = p.seq_0 = ifc.get_residue_sequence(ps0)
        p._seq_1 = p.seq_1 = ifc.get_residue_sequence(ps1)
        p._bead_layout_0 = p.bead_layout_0 = ifc.get_bead_layout(ps0)
        p._bead_layout_1 = p.bead_layout_1 = ifc.get_bead_layout(ps1)
        p.ref_coords_0 = [IMP.core.XYZ(x).get_coordinates() for x in ps0]
        p.ref_coords_1 = [IMP.core.XYZ(x).get_coordinates() for x in ps1]
        p.ref_indices_0 = list(range(7))
        p.ref_indices_1 = list(range(7))
        if not hasattr(p, "_mle_pose"):
            p._mle_pose = None
        return p

    def _small_system(self, n_alpha, n_beta):
        """A new system with n_alpha copies of alpha and n_beta of beta,
        each a rigid body. The model is kept on self."""
        self._small_model = m = IMP.Model()
        with _quiet():
            s = IMP.pmi.topology.System(m)
            st = s.create_state()
            seqs = IMP.pmi.topology.Sequences(
                os.path.join(_DATA, "sequences.fa"))
            mols = []
            for name, chains, n in (("alpha", "ACD", n_alpha),
                                    ("beta", "BEF", n_beta)):
                if n == 0:
                    continue
                mol = st.create_molecule(name, sequence=seqs[name],
                                         chain_id=chains[0])
                pdb_st = mol.add_structure(
                    os.path.join(_DATA, "1gp2-%s.pdb" % name),
                    chain_id=chains[0])
                mol.add_representation(pdb_st, resolutions=[1])
                mols += [mol] + [mol.create_clone(c)
                                 for c in chains[1:n]]
            root_hier = s.build()
            dof = IMP.pmi.dof.DegreesOfFreedom(m)
            for mol in mols:
                dof.create_rigid_body(mol)
        return root_hier

    def _rigid(self, root_hier, **kw):
        ps = IMP.atom.Selection(root_hier, resolution=1,
                                **kw).get_selected_particles()
        return [p for p in ps if IMP.core.RigidMember.get_is_setup(p)]

    def _pair(self, **kw):
        kw.setdefault("ambiguity", "single")
        return IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
            root_hier=self.root_hier, selection1="alpha",
            selection2="beta", params=self._params(), **kw)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_default_has_no_well(self):
        r = self._pair(label="plain")
        self.assertIsNone(r.well_depth)
        self.assertFalse(any(x.get_has_well() for x in r._restraints))

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_depth_options(self):
        geo = self._pair(well=True, label="geo")
        g = geo._restraints[0].get_geometric_depth()
        self.assertAlmostEqual(geo.well_depth, g, delta=1e-12)
        kd = self._pair(well=True, kd=1e-6, label="kd")
        self.assertAlmostEqual(kd.well_depth, g - math.log(1e-6),
                               delta=1e-9)
        dep = self._pair(well=True, depth=7.5, tail_fraction=0.6,
                         label="dep")
        for r in dep._restraints:
            self.assertEqual(r.get_well_depth(), 7.5)
            self.assertEqual(r.get_tail_fraction(), 0.6)
        # a well score is never positive
        self.assertLessEqual(geo.evaluate(), 0.0)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_depth_options_are_checked(self):
        self.assertRaises(ValueError, self._pair, kd=1e-6, label="x1")
        self.assertRaises(ValueError, self._pair, depth=5.0, label="x2")
        self.assertRaises(ValueError, self._pair, well=True, kd=1e-6,
                          depth=5.0, label="x3")

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_groove_restraint(self):
        """alpha motifs on beta grooves: 2 grooves, shared by two
        restraints that select the same beta particles"""
        a = self._pair(well=True, depth=6.0, label="ga")
        b = self._pair(well=True, depth=6.0, ambiguity="all", label="gb")
        g = IMP.bbm.restraints.GaussianVMFMixtureGrooveRestraint(
            [a, b], label="groove")
        self.assertEqual(g.get_number_of_grooves(), 2)
        out = g.get_output()
        self.assertIn("GaussianVMFMixtureGrooveScore_groove", out)
        self.assertIn("GaussianVMFMixtureGrooveOccupied_groove", out)
        self.assertIn("GaussianVMFMixtureGrooveBound_ga", out)
        self.assertIn("GaussianVMFMixtureGrooveBound_gb", out)
        # the groove score from the energies of every copy pair
        e = np.concatenate([list(r.get_well_energies())
                            for r in g._pairs])
        grooves = np.concatenate(g._grooves)
        expected = sum(-math.log1p(np.expm1(-e[grooves == k]).sum())
                       for k in set(grooves))
        self.assertAlmostEqual(float(out["_TotalScore"]), expected,
                               delta=1e-6)
        self.assertLessEqual(float(out["_TotalScore"]), 0.0)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_groove_labels_must_differ(self):
        a = self._pair(well=True, depth=6.0, label="same")
        b = self._pair(well=True, depth=6.0, label="same")
        self.assertRaises(
            ValueError, IMP.bbm.restraints.GaussianVMFMixtureGrooveRestraint,
            [a, b])

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_named_copy_with_ambiguity_is_rejected(self):
        self.assertRaises(
            ValueError, IMP.bbm.restraints.GaussianVMFMixturePairRestraint,
            root_hier=self.root_hier, selection1=(1, 400, "alpha", 1),
            selection2="beta", params=self._params(), ambiguity="single",
            label="pinned")

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_identical_groups_are_scored_once(self):
        """ambiguity="all" with one copy of each species, or two copies
        of a species with itself, drives one interface, not two"""
        hetero = self._small_system(1, 1)
        params = self._params_for(self._rigid(hetero, molecule="alpha"),
                                  self._rigid(hetero, molecule="beta"))
        r = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
            root_hier=hetero, selection1="alpha", selection2="beta",
            params=params, ambiguity="all", label="dedup_ab")
        self.assertEqual(r.copy_pairs, [(0, 0)])
        self._check_one_group(r)

        homo = self._small_system(2, 0)
        ps = self._rigid(homo, molecule="alpha", copy_index=0)
        r = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
            root_hier=homo, selection1="alpha", selection2="alpha",
            params=self._params_for(ps, ps), ambiguity="all",
            label="dedup_aa")
        self.assertTrue(r._self_pair)
        self.assertEqual(r.copy_pairs, [(0, 1), (1, 0)])
        self._check_one_group(r)
        self.assertEqual(r.pair_groups[0][1], [0, 1])

    def _check_one_group(self, r):
        self.assertEqual(len(r.pair_groups), 1)
        self.assertEqual(len(r._restraints), 1)
        self.assertEqual(r.group_weight, 1.0)
        score = r.evaluate()
        self.assertTrue(math.isfinite(score))
        self.assertAlmostEqual(
            score, r._restraints[0].unprotected_evaluate(None), delta=1e-9)

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_two_domains_of_one_molecule_are_not_a_self_pair(self):
        """Different particles on the two sides: both sides grouped, with
        keys that tell them apart"""
        sel1, sel2 = (1, 100, "alpha"), (200, 300, "alpha")
        params = self._params_for(
            self._rigid(self.root_hier, molecule="alpha", copy_index=0,
                        residue_indexes=range(1, 101)),
            self._rigid(self.root_hier, molecule="alpha", copy_index=0,
                        residue_indexes=range(200, 301)))
        r = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
            root_hier=self.root_hier, selection1=sel1, selection2=sel2,
            params=params, ambiguity="all", label="domains")
        self.assertFalse(r._self_pair)
        # the two domains of one copy are a candidate pair too
        self.assertEqual(sorted(r.copy_pairs),
                         list(itertools.product(range(3), range(3))))
        keys = [k for k, _ in r.pair_groups]
        self.assertEqual(sorted(keys),
                         ["alpha.s%d.%d" % (s, c)
                          for s in (1, 2) for c in range(3)])
        self.assertEqual(len(r._restraints), 6)
        self.assertEqual(r.group_weight, 0.5)
        self.assertTrue(math.isfinite(r.evaluate()))

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_flexible_only_selection_is_rejected(self):
        """A selection made only of flexible beads has no particles for
        the restraint"""
        m = IMP.Model()
        with _quiet():
            s = IMP.pmi.topology.System(m)
            st = s.create_state()
            seqs = IMP.pmi.topology.Sequences(
                os.path.join(_DATA, "sequences.fa"))
            alpha = st.create_molecule("alpha", sequence=seqs["alpha"],
                                       chain_id="A")
            alpha.add_representation(resolutions=[10])
            beta = st.create_molecule("beta", sequence=seqs["beta"],
                                      chain_id="B")
            b_st = beta.add_structure(
                os.path.join(_DATA, "1gp2-beta.pdb"), chain_id="B")
            beta.add_representation(b_st, resolutions=[1])
            root_hier = s.build()
            IMP.pmi.dof.DegreesOfFreedom(m).create_rigid_body(beta)
        with self.assertRaisesRegex(ValueError, "no rigid-body particles"):
            IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
                root_hier=root_hier, selection1="alpha",
                selection2="beta", params=self._params(),
                ambiguity="single", label="flexible")

    @IMP.test.skipIf(not HAS_DEPS, "No tensorflow, scipy or sklearn")
    def test_groove_needs_wells(self):
        self.assertRaises(
            ValueError, IMP.bbm.restraints.GaussianVMFMixtureGrooveRestraint,
            [self._pair(label="nowell")])


if __name__ == '__main__':
    IMP.test.main()
