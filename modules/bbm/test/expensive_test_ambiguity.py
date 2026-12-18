"""Tests for the exchangeable-copies extension of the BBM restraint.

When a species has several indistinguishable copies the contacting pair is
unknown, so the restraint marginalizes over the type-compatible copy pairs
rather than asserting one. That adds a mixture layer outside the existing
one over binding modes:

    S = -(1/beta) log sum_c pi_c [ sum_k w_k p(u_c | u_k) ]^beta

The tests are split in two. The maths (T1-T3, T5, T7-T10, T13, T14) is
exercised on interfaces built straight from PDB particles, which needs no
representation and runs fast. The copy enumeration (T4) needs a real PMI
system with cloned molecules and is tested through the Python layer.

Numbering follows section 4 of add_ambiguity.md.
"""

import contextlib
import itertools
import os

import numpy as np

import IMP
import IMP.algebra
import IMP.atom
import IMP.core
import IMP.test
import IMP.pmi.topology
import IMP.pmi.dof

try:
    import tensorflow as tf
except ImportError:
    tf = None
import IMP.bbm
if tf:
    import IMP.bbm.interface_cluster as ifc
    import IMP.bbm.restraints

EPS = 1e-9

_DATA = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "examples", "data")


@contextlib.contextmanager
def _quiet():
    with open(os.devnull, "w") as null:
        with contextlib.redirect_stdout(null):
            yield


@IMP.test.skipIf(tf is None, "No tensorflow")
class MathTests(IMP.test.TestCase):
    """The marginalization itself, on interfaces built from PDB files"""

    def setUp(self):
        super().setUp()
        ref = self.get_input_file_name("1gp2_alpha_beta_model_ref.pdb")
        self.m_ref, _, ps_ref = ifc.get_particles_from_pdb(ref, "A", "B")
        self.rc0 = [p.get_coordinates() for p in ps_ref[0]]
        self.rc1 = [p.get_coordinates() for p in ps_ref[1]]
        rp = ifc.ReferencePoints()
        with _quiet():
            self.ri0, self.ri1 = rp(ps_ref[0]), rp(ps_ref[1])
        self.params = \
            IMP.bbm.restraints.GaussianVMFMixtureParameters.from_file(
                self.get_input_file_name("mm_params.pkl"))

    def _iface(self, pdb_file, shift=None):
        """One interface, optionally displaced to make it a poor match"""
        m, _, ps = ifc.get_particles_from_pdb(
            self.get_input_file_name(pdb_file), "A", "B")
        if shift is not None:
            tr = IMP.algebra.Transformation3D(
                IMP.algebra.get_identity_rotation_3d(),
                IMP.algebra.Vector3D(*shift))
            for p in ps[1]:
                IMP.core.transform(IMP.core.XYZ(p), tr)
        iface = IMP.bbm.RigidInterface(m, ps[0], ps[1])
        iface.set_reference(self.rc0, self.rc1, self.ri0, self.ri1)
        # the model owns the particles, so it has to stay referenced
        self._keep = getattr(self, "_keep", [])
        self._keep.append(m)
        return iface

    def _restraint(self, ifaces, priors=None, beta=1.0):
        p = self.params
        if priors is None:
            priors = [1.0 / len(ifaces)] * len(ifaces)
        return IMP.bbm.GaussianVMFMixturePairRestraint(
            self.m_ref, ifaces, priors, p.weights, p.mu_q, p.kappa,
            p.mu_t, p.sigma, beta)

    def _single(self, iface):
        p = self.params
        return IMP.bbm.GaussianVMFMixturePairRestraint(
            self.m_ref, iface, p.weights, p.mu_q, p.kappa, p.mu_t, p.sigma)

    # -- T1 ------------------------------------------------------------
    def test_T1_single_copy_equals_legacy_exactly(self):
        """One copy pair with beta=1 must equal the two-body restraint

           The anchor test. log pi = log(1) is exactly 0 and the outer
           log-sum-exp over one term returns its input exactly, so this is
           bit-for-bit, not merely close."""
        for pdb in ("1gp2_alpha_beta_model_1.pdb",
                    "1gp2_alpha_beta_model_2.pdb"):
            iface = self._iface(pdb)
            legacy = self._single(iface).unprotected_evaluate(None)
            marg = self._restraint([iface]).unprotected_evaluate(None)
            self.assertEqual(legacy, marg)

    # -- T2 ------------------------------------------------------------
    def test_T2_identical_pairs_give_the_single_pair_score(self):
        """Uniform priors over identical copies cancel exactly

           All inner likelihoods are equal, so the pi_c sum to 1 and factor
           out: the marginal is the single-pair score with NO offset. The
           log|C| offset belongs to T13, where one pair dominates."""
        base = self._iface("1gp2_alpha_beta_model_1.pdb")
        single = self._single(base).unprotected_evaluate(None)

        for n in (2, 3, 5):
            ifaces = [self._iface("1gp2_alpha_beta_model_1.pdb")
                      for _ in range(n)]
            marg = self._restraint(ifaces).unprotected_evaluate(None)
            self.assertAlmostEqual(marg, single, delta=1e-9,
                                   msg="n=%d" % n)

    # -- T3 ------------------------------------------------------------
    def test_T3_permutation_invariance(self):
        """Relabelling the copies must not change the score

           To a relative tolerance, not exactly: permuting the interfaces
           permutes the summation order inside the outer log-sum-exp, and
           the max-shift can pick a different index among near ties."""
        specs = [("1gp2_alpha_beta_model_1.pdb", None),
                 ("1gp2_alpha_beta_model_2.pdb", None),
                 ("1gp2_alpha_beta_model_1.pdb", (12.0, -4.0, 7.0)),
                 ("1gp2_alpha_beta_model_2.pdb", (-30.0, 15.0, 3.0))]
        ifaces = [self._iface(f, s) for f, s in specs]
        base = self._restraint(ifaces).unprotected_evaluate(None)

        rng = np.random.default_rng(0)
        for _ in range(12):
            order = rng.permutation(len(ifaces))
            shuffled = [ifaces[i] for i in order]
            s = self._restraint(shuffled).unprotected_evaluate(None)
            self.assertAlmostEqual(s, base, delta=abs(base) * 1e-12 + 1e-12,
                                   msg="order %s" % order)

    # -- T5 ------------------------------------------------------------
    def test_T5_restraints_are_independent(self):
        """Two restraints score the same apart or together"""
        a = [self._iface("1gp2_alpha_beta_model_1.pdb"),
             self._iface("1gp2_alpha_beta_model_1.pdb", (20.0, 0.0, 0.0))]
        b = [self._iface("1gp2_alpha_beta_model_2.pdb"),
             self._iface("1gp2_alpha_beta_model_2.pdb", (0.0, 25.0, 0.0))]

        sa = self._restraint(a).unprotected_evaluate(None)
        sb = self._restraint(b).unprotected_evaluate(None)

        rs = IMP.RestraintSet(self.m_ref)
        rs.add_restraint(self._restraint(a))
        rs.add_restraint(self._restraint(b))
        self.assertAlmostEqual(rs.unprotected_evaluate(None), sa + sb,
                               delta=1e-9)

    # -- T7 / T8 -------------------------------------------------------
    def test_T7_large_beta_approaches_the_hard_minimum(self):
        """beta -> infinity turns the marginal into min over pairs"""
        ifaces = [self._iface("1gp2_alpha_beta_model_1.pdb"),
                  self._iface("1gp2_alpha_beta_model_1.pdb",
                              (40.0, 0.0, 0.0)),
                  self._iface("1gp2_alpha_beta_model_2.pdb",
                              (0.0, 60.0, 0.0))]
        best = min(self._single(i).unprotected_evaluate(None)
                   for i in ifaces)

        prev = None
        for beta in (1.0, 10.0, 100.0, 1000.0):
            s = self._restraint(ifaces, beta=beta).unprotected_evaluate(None)
            gap = abs(s - best)
            if prev is not None:
                self.assertLessEqual(gap, prev + 1e-9,
                                     "beta=%g moved away from the min"
                                     % beta)
            prev = gap
        self.assertLess(prev, 1e-2,
                        "did not converge to the hard min, gap %.3e" % prev)

    def test_T8_beta_one_matches_the_plain_marginal(self):
        """The beta == 1 short circuit must agree with the general path"""
        ifaces = [self._iface("1gp2_alpha_beta_model_1.pdb"),
                  self._iface("1gp2_alpha_beta_model_2.pdb",
                              (10.0, 5.0, 0.0))]
        a = self._restraint(ifaces, beta=1.0).unprotected_evaluate(None)
        b = self._restraint(ifaces,
                            beta=1.0 + 1e-12).unprotected_evaluate(None)
        self.assertAlmostEqual(a, b, delta=1e-6)

    # -- T9 / T10 ------------------------------------------------------
    def test_T9_stability_across_many_orders_of_magnitude(self):
        """Likelihoods spanning a huge range must stay finite

           One pair at a mode, the rest far enough that their densities
           underflow. Compared against a high-precision reference."""
        shifts = [None, (60.0, 0.0, 0.0), (0.0, 250.0, 0.0),
                  (0.0, 0.0, 900.0)]
        ifaces = [self._iface("1gp2_alpha_beta_model_1.pdb", s)
                  for s in shifts]

        s = self._restraint(ifaces).unprotected_evaluate(None)
        self.assertTrue(np.isfinite(s), "non-finite score %r" % s)

        # reference: -log mean(exp(-S_c)) built from the per-pair scores in
        # extended precision
        per = np.array([self._single(i).unprotected_evaluate(None)
                        for i in ifaces], dtype=np.longdouble)
        ref = -(np.log(np.mean(np.exp(-per))))
        self.assertAlmostEqual(float(s), float(ref), delta=1e-6)

    def test_T10_underflow_floor_stays_finite(self):
        """Every pair far from every mode: finite, not nan"""
        ifaces = [self._iface("1gp2_alpha_beta_model_1.pdb", s)
                  for s in ((500.0, 0.0, 0.0), (0.0, 800.0, 0.0),
                            (0.0, 0.0, 1200.0))]
        s = self._restraint(ifaces).unprotected_evaluate(None)
        self.assertTrue(np.isfinite(s), "non-finite score %r" % s)
        self.assertGreater(s, 0.0)

    # -- T13 / T14 -----------------------------------------------------
    def test_T13_planted_pair_dominates(self):
        """One good pair among decoys carries the marginal

           Here the log|C| offset does appear: with uniform priors the
           marginal is the planted pair's score plus log|C|."""
        n_decoys = 3
        ifaces = [self._iface("1gp2_alpha_beta_model_1.pdb")]
        for k in range(n_decoys):
            ifaces.append(self._iface("1gp2_alpha_beta_model_1.pdb",
                                      (300.0 * (k + 1), 0.0, 0.0)))

        planted = self._single(ifaces[0]).unprotected_evaluate(None)
        marg = self._restraint(ifaces).unprotected_evaluate(None)
        self.assertAlmostEqual(marg, planted + np.log(len(ifaces)),
                               delta=1e-6)

    def test_T14_responsibilities_sum_to_one_and_find_the_pair(self):
        """gamma_c is a distribution and peaks on the planted pair"""
        ifaces = [self._iface("1gp2_alpha_beta_model_1.pdb", (400.0, 0, 0)),
                  self._iface("1gp2_alpha_beta_model_1.pdb"),
                  self._iface("1gp2_alpha_beta_model_1.pdb", (0, 600.0, 0))]
        r = self._restraint(ifaces)
        gamma = list(r.get_copy_pair_probabilities())

        self.assertEqual(len(gamma), 3)
        self.assertAlmostEqual(sum(gamma), 1.0, delta=1e-9)
        self.assertEqual(int(np.argmax(gamma)), 1,
                         "responsibilities %s" % gamma)

    def test_priors_are_validated(self):
        """Malformed copy-pair priors must be rejected at construction"""
        ifaces = [self._iface("1gp2_alpha_beta_model_1.pdb"),
                  self._iface("1gp2_alpha_beta_model_2.pdb")]
        for bad in ([0.5], [0.5, 0.7], [-0.5, 1.5]):
            self.assertRaisesUsageException(self._restraint, ifaces, bad)


@IMP.test.skipIf(tf is None, "No tensorflow")
class EnumerationTests(IMP.test.TestCase):
    """Copy enumeration through the PMI layer, on cloned molecules"""

    @classmethod
    def setUpClass(cls):
        """3 copies of alpha, 2 of beta, as rigid bodies"""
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
            alpha_copies = [alpha]
            for cid in ("C", "D"):
                alpha_copies.append(alpha.create_clone(cid))

            beta = st.create_molecule("beta", sequence=seqs["beta"],
                                      chain_id="B")
            b_st = beta.add_structure(
                os.path.join(_DATA, "1gp2-beta.pdb"), chain_id="B")
            beta.add_representation(b_st, resolutions=[1])
            beta_copies = [beta, beta.create_clone("E")]

            cls.root_hier = s.build()

            dof = IMP.pmi.dof.DegreesOfFreedom(cls.model)
            for mol in alpha_copies + beta_copies:
                dof.create_rigid_body(mol, max_trans=1.0, max_rot=0.05)

        cls.n_alpha = len(alpha_copies)
        cls.n_beta = len(beta_copies)

    def _side(self, spec, copy_index=0):
        """Rigid-body particles for a selection spec, at one copy

        Takes the same specs the restraint does, so params can be built for
        a list of tuples spanning several molecules as easily as for a
        molecule name.
        """
        def item_fn(hier, item):
            if isinstance(item, str):
                sel = IMP.atom.Selection(hier, molecule=item,
                                         copy_index=copy_index,
                                         resolution=1)
            else:
                cn = item[3] if len(item) == 4 else copy_index
                sel = IMP.atom.Selection(
                    hier, molecule=item[2],
                    residue_indexes=range(item[0], item[1] + 1),
                    copy_index=cn, resolution=1)
            return sel.get_selected_particles()

        ps = ifc.get_particles_from_spec(self.root_hier, spec, item_fn)
        return [p for p in ps if IMP.core.RigidMember.get_is_setup(p)]

    def _params(self, mol0, mol1):
        """Parameters whose stored sequences match the two given molecules

           The reference has to describe each side separately: alpha and
           beta differ in length, so reusing one for both fails the
           sequence check."""
        p = IMP.bbm.restraints.GaussianVMFMixtureParameters.from_file(
            self.get_input_file_name("mm_params.pkl"))

        ps0, ps1 = self._side(mol0), self._side(mol1)

        p._seq_0 = p.seq_0 = ifc.get_residue_sequence(ps0)
        p._seq_1 = p.seq_1 = ifc.get_residue_sequence(ps1)
        p._bead_layout_0 = p.bead_layout_0 = ifc.get_bead_layout(ps0)
        p._bead_layout_1 = p.bead_layout_1 = ifc.get_bead_layout(ps1)
        p.ref_coords_0 = [IMP.core.XYZ(x).get_coordinates() for x in ps0]
        p.ref_coords_1 = [IMP.core.XYZ(x).get_coordinates() for x in ps1]
        p.ref_indices_0 = list(range(7))
        p.ref_indices_1 = list(range(7))
        # mm_params.pkl predates mle_pose, which validate() looks for
        if not hasattr(p, "_mle_pose"):
            p._mle_pose = None
        return p

    def test_copies_are_discovered(self):
        """Copy counts come from IMP.pmi.tools, not from our own walk"""
        n = {name: len(mols) for name, mols in
             IMP.pmi.tools.get_molecules_dictionary(self.root_hier).items()}
        self.assertEqual(n["alpha"], self.n_alpha)
        self.assertEqual(n["beta"], self.n_beta)

    def test_selections_are_expanded_one_per_copy(self):
        """The ambiguity modes hand one selection per copy to the item fn

           A bare molecule name becomes a residue range over the whole
           molecule, which selects exactly the same particles."""
        r = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
            root_hier=self.root_hier, selection1="alpha", selection2="beta",
            params=self._params("alpha", "beta"),
            ambiguity="single", label="expand")

        n = {name: len(mols) for name, mols in
             IMP.pmi.tools.get_molecules_dictionary(self.root_hier).items()}
        copies, selections = r._expand_copies(
            self.root_hier, "alpha", n, "selection1")

        self.assertEqual(copies, list(range(self.n_alpha)))
        self.assertEqual(len(selections), self.n_alpha)
        for c, sel in zip(copies, selections):
            self.assertEqual(sel[2], "alpha")
            self.assertEqual(sel[3], c)

        # the expanded range must select what the bare name selects
        bare = IMP.atom.Selection(self.root_hier, molecule="alpha",
                                  copy_index=0, resolution=1)
        lo, hi, _, _ = selections[0]
        ranged = IMP.atom.Selection(self.root_hier, molecule="alpha",
                                    copy_index=0, resolution=1,
                                    residue_indexes=range(lo, hi + 1))
        self.assertEqual(
            [p.get_index() for p in bare.get_selected_particles()],
            [p.get_index() for p in ranged.get_selected_particles()])

    # -- T4 ------------------------------------------------------------
    def test_T4_hetero_pair_count(self):
        """A-B enumerates n_A * n_B ordered pairs"""
        r = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
            root_hier=self.root_hier, selection1="alpha", selection2="beta",
            params=self._params("alpha", "beta"),
            ambiguity="single", label="ab")
        self.assertEqual(len(r.copy_pairs), self.n_alpha * self.n_beta)
        self.assertEqual(len(set(r.copy_pairs)), len(r.copy_pairs))

    def test_T4_self_pair_count_is_ordered(self):
        """A-A enumerates n(n-1) ordered pairs, never i == i

           Ordered, not n(n-1)/2: the restraint is not symmetric in its two
           arguments, so (i, j) and (j, i) are different hypotheses."""
        r = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
            root_hier=self.root_hier, selection1="alpha", selection2="alpha",
            params=self._params("alpha", "alpha"),
            ambiguity="single", label="aa")
        n = self.n_alpha
        self.assertEqual(len(r.copy_pairs), n * (n - 1))
        self.assertFalse([p for p in r.copy_pairs if p[0] == p[1]],
                         "a copy was paired with itself")
        self.assertEqual(sorted(r.copy_pairs),
                         sorted(itertools.permutations(range(n), 2)))

    def test_responsibilities_are_reported_per_pair(self):
        """The Python accessor pairs gammas with their copy pairs"""
        r = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
            root_hier=self.root_hier, selection1="alpha", selection2="beta",
            params=self._params("alpha", "beta"),
            ambiguity="single", label="resp")
        out = r.get_copy_pair_probabilities()

        # "single" scores one group, so one entry keyed None
        self.assertEqual(len(out), 1)
        key, per_pair = out[0]
        self.assertIsNone(key)
        self.assertEqual(len(per_pair), self.n_alpha * self.n_beta)
        self.assertEqual([p for p, _ in per_pair], r.copy_pairs)
        self.assertAlmostEqual(sum(g for _, g in per_pair), 1.0, delta=1e-9)

    def test_responsibilities_are_reported_per_group(self):
        """Under "all" each saturated copy gets its own distribution"""
        r = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
            root_hier=self.root_hier, selection1="alpha", selection2="beta",
            params=self._params("alpha", "beta"), ambiguity="all",
            label="resp_all")
        out = r.get_copy_pair_probabilities()

        # 3 alpha, 2 beta: only beta, the scarcer species, is saturated
        self.assertEqual(len(out), self.n_beta)
        for key, per_pair in out:
            self.assertAlmostEqual(sum(g for _, g in per_pair), 1.0,
                                   delta=1e-9)
            # every pair in this group involves the copy it is keyed on,
            # on that copy's own side
            name, copy = key.split(".")
            side = 0 if name == "alpha" else 1
            for pair, _ in per_pair:
                self.assertEqual(pair[side], int(copy))

    def test_unnamed_copy_is_rejected(self):
        """"explicit" must name the copy when there is more than one

           Without a copy index the selection returns every copy at once,
           3 x 353 = 1059 residues for alpha here, merged into one rigid
           body. The sequence check would only catch that when the lengths
           happen to disagree, so the mode rejects it up front."""
        self.assertRaisesRegex(
            ValueError, "has 3 copies",
            IMP.bbm.restraints.GaussianVMFMixturePairRestraint,
            root_hier=self.root_hier, selection1="alpha",
            selection2="beta", params=self._params("alpha", "beta"),
            ambiguity="explicit", label="unnamed")

    # -- stat file output ----------------------------------------------
    def test_get_output_reports_the_chosen_copy_pair(self):
        """The stat file has to say which pair each interface used

           The score alone cannot distinguish a restraint satisfied by the
           right pair from one satisfied by a spurious pair."""
        r = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
            root_hier=self.root_hier, selection1="alpha", selection2="beta",
            params=self._params("alpha", "beta"), ambiguity="all",
            label="out_all")
        out = r.get_output()

        # one entry per group, i.e. per copy of the saturated species
        best = {k: (pair, prob) for k, pair, prob in r.get_best_copy_pairs()}
        self.assertEqual(len(best), len(r.pair_groups))

        for key in best:
            tag = "out_all" if key is None else f"out_all_{key}"
            self.assertIn("GaussianVMFMixturePairBestCopy_" + tag, out)
            self.assertIn("GaussianVMFMixturePairBestCopyProb_" + tag, out)
            self.assertEqual(
                out["GaussianVMFMixturePairBestCopy_" + tag],
                str(best[key][0]))
            self.assertGreater(
                float(out["GaussianVMFMixturePairBestCopyProb_" + tag]), 0.0)

        # the score keys are still there and unchanged in form
        self.assertIn("_TotalScore", out)
        self.assertIn("GaussianVMFMixturePairScore_out_all", out)

    def test_get_output_unchanged_without_ambiguity(self):
        """A single candidate pair must not add keys to the stat file"""
        r = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
            root_hier=self.root_hier,
            selection1=(1, 353, "alpha", 0),
            selection2=(1, 340, "beta", 0),
            params=self._params("alpha", "beta"), ambiguity="explicit",
            label="out_one")
        self.assertEqual(sorted(r.get_output()),
                         ["GaussianVMFMixturePairScore_out_one",
                          "_TotalScore"])

    def test_probabilities_are_uniform_when_copies_coincide(self):
        """Clones start superimposed, so no pair is distinguishable

           create_clone() places every copy on the same coordinates, so all
           the poses are identical and the posterior is flat. This is T2
           seen from the copy-pair side."""
        r = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
            root_hier=self.root_hier, selection1="alpha", selection2="beta",
            params=self._params("alpha", "beta"), ambiguity="single",
            label="flat")
        _, pairs = r.get_copy_pair_probabilities()[0]
        for _, prob in pairs:
            self.assertAlmostEqual(prob, 1.0 / len(r.copy_pairs), delta=1e-9)

    def test_best_copy_pair_tracks_the_planted_geometry(self):
        """Displace every copy but one, and that pair must be reported"""
        r = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
            root_hier=self.root_hier, selection1="alpha", selection2="beta",
            params=self._params("alpha", "beta"), ambiguity="single",
            label="planted")

        # Move every copy except alpha 0 and beta 0 far away, so only the
        # (0, 0) pair is left at the reference geometry. The offsets must
        # differ per molecule: the restraint measures the RELATIVE pose, so
        # translating both sides of a pair by the same vector would leave
        # that pair just as satisfied as (0, 0).
        offsets = {"alpha": IMP.algebra.Vector3D(500.0, 0, 0),
                   "beta": IMP.algebra.Vector3D(0, 0, 900.0)}
        moved = []
        try:
            for mol, n in (("alpha", self.n_alpha), ("beta", self.n_beta)):
                for c in range(1, n):
                    ps = IMP.atom.Selection(
                        self.root_hier, molecule=mol, copy_index=c,
                        resolution=1).get_selected_particles()
                    rb = IMP.core.RigidMember(ps[0]).get_rigid_body()
                    moved.append((rb, rb.get_reference_frame()))
                    tr = rb.get_reference_frame().get_transformation_to()
                    rb.set_reference_frame(IMP.algebra.ReferenceFrame3D(
                        IMP.algebra.Transformation3D(
                            tr.get_rotation(),
                            tr.get_translation() + offsets[mol] * c)))
            self.model.update()

            _, pair, prob = r.get_best_copy_pairs()[0]
            self.assertEqual(pair, (0, 0), "reported %s" % (pair,))
            self.assertGreater(prob, 0.99)
        finally:
            for rb, frame in moved:
                rb.set_reference_frame(frame)
            self.model.update()

    # -- list-of-tuples selections -------------------------------------
    def test_list_selection_explicit(self):
        """A rigid body built from several tuples, copies named

           The selection spec has always accepted a list mixing molecules
           and residue ranges. Naming the copy in each tuple keeps that
           working unchanged."""
        sel0 = [(1, 100, "alpha", 1), (200, 300, "alpha", 1)]
        sel1 = (1, 340, "beta", 0)
        r = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
            root_hier=self.root_hier, selection1=sel0, selection2=sel1,
            params=self._params(sel0, sel1), ambiguity="explicit",
            label="list_explicit")
        self.assertEqual(len(r.copy_pairs), 1)
        self.assertEqual(r.get_number_of_interfaces(), 1)

    def test_list_selection_is_expanded_per_copy(self):
        """Every tuple in the list picks up the enumerated copy index"""
        sel0 = [(1, 100, "alpha"), (200, 300, "alpha")]
        sel1 = "beta"
        params = self._params(sel0, sel1)

        one = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
            root_hier=self.root_hier, selection1=sel0, selection2=sel1,
            params=params, ambiguity="single", label="list_single")
        self.assertEqual(len(one.copy_pairs), self.n_alpha * self.n_beta)
        self.assertEqual(one.get_number_of_interfaces(), 1)

        every = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
            root_hier=self.root_hier, selection1=sel0, selection2=sel1,
            params=params, ambiguity="all", label="list_all")
        self.assertEqual(len(every.copy_pairs), self.n_alpha * self.n_beta)
        # beta is the scarcer species, so it sets the count
        self.assertEqual(every.get_number_of_interfaces(), self.n_beta)

        # each expanded selection keeps every tuple of the list, all of
        # them carrying the same copy index
        n = {name: len(mols) for name, mols in
             IMP.pmi.tools.get_molecules_dictionary(self.root_hier).items()}
        copies, selections = every._expand_copies(
            self.root_hier, sel0, n, "selection1")
        self.assertEqual(copies, list(range(self.n_alpha)))
        for c, sel in zip(copies, selections):
            self.assertEqual(len(sel), len(sel0))
            self.assertEqual({item[3] for item in sel}, {c})

    def test_list_with_mismatched_copy_counts_is_rejected(self):
        """One rigid body cannot have more copies than its parts do

           alpha has 3 copies and beta 2, so a body built from both has no
           well defined number of copies to enumerate."""
        sel0 = [(1, 100, "alpha"), (1, 100, "beta")]
        sel1 = (200, 300, "alpha")
        self.assertRaisesRegex(
            ValueError, "different numbers of copies",
            IMP.bbm.restraints.GaussianVMFMixturePairRestraint,
            root_hier=self.root_hier, selection1=sel0, selection2=sel1,
            params=self._params(sel0, sel1), ambiguity="single",
            label="list_mismatch")

    def test_named_copy_is_accepted(self):
        """Naming the copy in the selection satisfies "explicit\""""
        r = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
            root_hier=self.root_hier,
            selection1=(1, 353, "alpha", 1),
            selection2=(1, 340, "beta", 0),
            params=self._params("alpha", "beta"),
            ambiguity="explicit", label="named")
        self.assertEqual(len(r.copy_pairs), 1)
        self.assertEqual(r.get_number_of_interfaces(), 1)

    def test_self_pair_with_one_copy_is_rejected(self):
        """A-A needs two copies to have any candidate pair at all"""
        params = self._params("alpha", "alpha")
        lo, hi = IMP.bbm.restraints.GaussianVMFMixturePairRestraint \
            ._get_residue_range(self.root_hier, "alpha")
        # one named copy with itself
        with self.assertRaisesRegex(ValueError, "No candidate copy pairs"):
            IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
                root_hier=self.root_hier, selection1=(lo, hi, "alpha", 0),
                selection2=(lo, hi, "alpha", 0), params=params,
                ambiguity="explicit", label="bad")
        # a species with a single copy, in every mode
        m = IMP.Model()
        with _quiet():
            s = IMP.pmi.topology.System(m)
            st = s.create_state()
            seqs = IMP.pmi.topology.Sequences(
                os.path.join(_DATA, "sequences.fa"))
            alpha = st.create_molecule("alpha", sequence=seqs["alpha"],
                                       chain_id="A")
            a_st = alpha.add_structure(
                os.path.join(_DATA, "1gp2-alpha.pdb"), chain_id="A")
            alpha.add_representation(a_st, resolutions=[1])
            root_hier = s.build()
            IMP.pmi.dof.DegreesOfFreedom(m).create_rigid_body(alpha)
        for ambiguity in ("explicit", "single", "all"):
            with self.subTest(ambiguity=ambiguity):
                with self.assertRaisesRegex(ValueError,
                                            "No candidate copy pairs"):
                    IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
                        root_hier=root_hier, selection1="alpha",
                        selection2="alpha", params=params,
                        ambiguity=ambiguity, label="bad_" + ambiguity)

    # -- ambiguity modes ----------------------------------------------
    def test_ambiguity_all_saturates_the_scarcer_species(self):
        """A-B groups every copy of each species that can all bind

           A species is saturated only if it has no more copies than its
           partner. 3 alpha and 2 beta form 2 interfaces and one alpha
           stays free; requiring every alpha to bind would force two onto
           a beta that is already taken."""
        r = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
            root_hier=self.root_hier, selection1="alpha", selection2="beta",
            params=self._params("alpha", "beta"), ambiguity="all",
            label="all_ab")
        self.assertEqual(r.get_number_of_interfaces(), self.n_beta)
        self.assertEqual(len(r.copy_pairs), self.n_alpha * self.n_beta)
        self.assertEqual([k for k, _ in r.pair_groups],
                         [f"beta.{c}" for c in range(self.n_beta)])
        for key, members in r.pair_groups:
            self.assertEqual(len(members), self.n_alpha)
            for i in members:
                self.assertEqual(r.copy_pairs[i][1], int(key.split(".")[1]))

        # The grouping depends only on the copy counts, so the other cases
        # are checked on synthetic pairs: 4 A and 6 B saturate A, equal
        # counts saturate both
        for (n0, n1), saturated in [((4, 6), ["alpha"]), ((6, 4), ["beta"]),
                                    ((5, 5), ["alpha", "beta"])]:
            r.copy_pairs = list(itertools.product(range(n0), range(n1)))
            r.pair_groups = r._group_pairs(
                "alpha", "beta", list(range(n0)), list(range(n1)))
            names = sorted({k.split(".")[0] for k, _ in r.pair_groups})
            self.assertEqual(names, saturated, (n0, n1))
            self.assertEqual(r.get_number_of_interfaces(), min(n0, n1))
            for key, members in r.pair_groups:
                name, copy = key.split(".")
                side = 0 if name == "alpha" else 1
                self.assertEqual(len(members), n1 if side == 0 else n0)
                for i in members:
                    self.assertEqual(r.copy_pairs[i][side], int(copy))

    def test_ambiguity_all_self_pair_covers_every_copy(self):
        """A-A drives one interface per copy, in either role

           Saturating a role rather than a copy would force the last member
           of a chain to acquire a side-0 partner, closing it into a ring."""
        r = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
            root_hier=self.root_hier, selection1="alpha",
            selection2="alpha", params=self._params("alpha", "alpha"),
            ambiguity="all", label="all_aa")
        self.assertEqual(len(r.pair_groups), self.n_alpha)
        # one interface serves two copies
        self.assertEqual(r.get_number_of_interfaces(),
                         (self.n_alpha + 1) // 2)
        for key, members in r.pair_groups:
            # every group holds the pairs where this copy appears on either
            # side, so 2*(n-1) of them
            self.assertEqual(len(members), 2 * (self.n_alpha - 1))
            for i in members:
                self.assertIn(key, r.copy_pairs[i])

    def test_ambiguity_all_counts_each_interface_once(self):
        """Groups weigh 1/2 when every interface satisfies two of them: both
        species saturated, or a species with itself and 3+ copies. Not
        when one side is saturated or deduplication left one group"""
        r = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
            root_hier=self.root_hier, selection1="alpha", selection2="beta",
            params=self._params("alpha", "beta"), ambiguity="all",
            label="w_ab")
        # 3 alpha, 2 beta: only beta saturated
        self.assertEqual(r.group_weight, 1.0)
        self.assertTrue(all(x.get_weight() == 1.0 for x in r._restraints))
        for (n0, n1), weight, n_groups in [((5, 5), 0.5, 10),
                                           ((1, 1), 1.0, 1),
                                           ((4, 6), 1.0, 4)]:
            r.copy_pairs = list(itertools.product(range(n0), range(n1)))
            groups = r._group_pairs("alpha", "beta", list(range(n0)),
                                    list(range(n1)))
            self.assertEqual(len(groups), n_groups, (n0, n1))
            self.assertEqual(r.group_weight, weight, (n0, n1))
        r._self_pair = True
        for n, weight, n_groups in [(2, 1.0, 1), (3, 0.5, 3), (4, 0.5, 4)]:
            r.copy_pairs = [(a, b) for a, b in itertools.product(
                range(n), range(n)) if a != b]
            groups = r._group_pairs("alpha", "alpha", list(range(n)),
                                    list(range(n)))
            self.assertEqual(len(groups), n_groups, n)
            self.assertEqual(r.group_weight, weight, n)

        # a species with itself, 3 copies: the score is half the sum of the
        # group scores
        aa = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
            root_hier=self.root_hier, selection1="alpha",
            selection2="alpha", params=self._params("alpha", "alpha"),
            ambiguity="all", label="w_aa")
        self.assertEqual(aa.group_weight, 0.5)
        groups = [x.unprotected_evaluate(None) for x in aa._restraints]
        self.assertAlmostEqual(aa.evaluate(), 0.5 * sum(groups), delta=1e-6)
        # sampling sees the same score as the stat file
        sf = IMP.core.RestraintsScoringFunction([aa.get_restraint_set()])
        self.assertAlmostEqual(sf.evaluate(False), 0.5 * sum(groups),
                               delta=1e-6)
        self.assertAlmostEqual(float(aa.get_output()["_TotalScore"]),
                               0.5 * sum(groups), delta=1e-6)

    def test_ambiguity_single_drives_one_interface(self):
        """"single" marginalizes but is satisfied by any one pair"""
        r = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
            root_hier=self.root_hier, selection1="alpha", selection2="beta",
            params=self._params("alpha", "beta"), ambiguity="single",
            label="single_ab")
        self.assertEqual(r.get_number_of_interfaces(), 1)
        self.assertEqual(r.pair_groups[0][0], None)
        self.assertEqual(len(r.pair_groups[0][1]), len(r.copy_pairs))

    def test_ambiguity_all_scores_worse_than_single(self):
        """Driving every copy cannot score better than driving one

           "all" sums one marginal per saturated copy, so it is a sum of
           terms each at least as large as the best single marginal."""
        kw = dict(root_hier=self.root_hier, selection1="alpha",
                  selection2="beta", params=self._params("alpha", "beta"))
        one = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
            ambiguity="single", label="cmp_single", **kw)
        every = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
            ambiguity="all", label="cmp_all", **kw)
        self.assertGreater(every.evaluate(), one.evaluate())

    def test_unknown_ambiguity_is_rejected(self):
        self.assertRaises(
            ValueError,
            IMP.bbm.restraints.GaussianVMFMixturePairRestraint,
            root_hier=self.root_hier, selection1="alpha", selection2="beta",
            params=self._params("alpha", "beta"), ambiguity="saturate",
            label="bogus")


if __name__ == '__main__':
    IMP.test.main()
