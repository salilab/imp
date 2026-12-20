"""Characterization of the PMI wrapper IMP.bbm.restraints.
GaussianVMFMixturePairRestraint: ambiguity modes, grouping of copy pairs,
weights and stat output. Needs TensorFlow (imported by
IMP.bbm.interface_cluster) and PMI.
"""

import contextlib
import os
import sys

import numpy as np

import IMP
import IMP.algebra
import IMP.atom
import IMP.core
import IMP.test
import IMP.bbm

try:
    import IMP.pmi.dof
    import IMP.pmi.topology
    import IMP.bbm.interface_cluster as ifc
    import IMP.bbm.restraints
except ImportError:
    ifc = None

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bbm_testutil as tu  # noqa: E402

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(
    __file__))), "examples", "data")


@contextlib.contextmanager
def _quiet():
    with open(os.devnull, "w") as fh:
        with contextlib.redirect_stdout(fh):
            yield


def build_system(n_alpha=1, n_beta=1):
    """PMI system with n_alpha copies of alpha (chain A of 1gp2) and n_beta
       of beta (chain B), resolution 1 on atomic residues only, one rigid
       body per copy. Copies other than 0 are moved 50 A apart.
       Returns (m, hier, {(molecule, copy): rigid body})."""
    m = IMP.Model()
    with _quiet():
        s = IMP.pmi.topology.System(m)
        st = s.create_state()
        seqs = IMP.pmi.topology.Sequences(os.path.join(DATA, "sequences.fa"))
        mols = []
        chains = iter("CDEFGHIJ")
        for name, chain, n in (("alpha", "A", n_alpha), ("beta", "B", n_beta)):
            if n == 0:
                continue
            mol = st.create_molecule(name, seqs[name], chain_id=chain)
            mol.add_structure(os.path.join(DATA, "1gp2-%s.pdb" % name),
                              chain_id=chain)
            mol.add_representation(mol.get_atomic_residues(), resolutions=[1])
            mols.append((name, 0, mol))
            for c in range(1, n):
                mols.append((name, c, mol.create_clone(next(chains))))
        hier = s.build()
        dof = IMP.pmi.dof.DegreesOfFreedom(m)
        for name, c, mol in mols:
            dof.create_rigid_body(mol, max_trans=1.0, max_rot=0.05)
    rbs = {(name, c): IMP.core.RigidMember(
               select(hier, name, c)[0]).get_rigid_body()
           for name, c, _ in mols}
    k = 0
    for (name, c), rb in sorted(rbs.items()):
        if c > 0:
            k += 1
            tu.set_frame(m, rb, IMP.algebra.Transformation3D(
                IMP.algebra.Vector3D(50. * k, 0, 0)) * tu.get_frame(rb))
    return m, hier, rbs


def select(hier, molecule, copy_index=0):
    ps = IMP.atom.Selection(hier, molecule=molecule, copy_index=copy_index,
                            resolution=1).get_selected_particles()
    return [p for p in ps if IMP.core.RigidMember.get_is_setup(p)]


def residue_range(hier, molecule):
    idx = [IMP.atom.Residue(p).get_index() for p in select(hier, molecule)]
    return min(idx), max(idx)


def make_params(hier, mol0="alpha", mol1="beta", P=None, mle_pose=True):
    """Parameters built by hand from the copy-0 particles (no
       parameterization run)"""
    if P is None:
        P = dict(weights=np.array([1.0]), mu_q=np.array([[1., 0, 0, 0]]),
                 kappa=50.0, mu_t=np.zeros((1, 3)),
                 sigma=np.array([1.0, 1.0, 1.0]))
    ps0 = [IMP.core.XYZR(p) for p in select(hier, mol0)]
    ps1 = [IMP.core.XYZR(p) for p in select(hier, mol1)]
    rp = ifc.ReferencePoints()
    with _quiet():
        ri0, ri1 = rp(ps0), rp(ps1)
    kw = dict(P)
    kw.update(
        ref_coords_0=np.array([list(p.get_coordinates()) for p in ps0]),
        ref_coords_1=np.array([list(p.get_coordinates()) for p in ps1]),
        ref_indices_0=[int(i) for i in ri0],
        ref_indices_1=[int(i) for i in ri1],
        seq_0=ifc.get_residue_sequence(ps0),
        seq_1=ifc.get_residue_sequence(ps1),
        resolution=1,
        bead_layout_0=ifc.get_bead_layout(ps0),
        bead_layout_1=ifc.get_bead_layout(ps1))
    if mle_pose:
        kw["mle_pose"] = np.array([1., 0, 0, 0, 0, 0, 0])
    return IMP.bbm.restraints.GaussianVMFMixtureParameters(**kw)


def make_wrapper(hier, sel1, sel2, params, **kw):
    with _quiet():
        return IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
            hier, sel1, sel2, params, resolution=1, **kw)


@IMP.test.skipIf(ifc is None, "No TensorFlow or PMI")
class Tests(IMP.test.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.m, cls.hier, cls.rbs = build_system(2, 2)
        cls.params = make_params(cls.hier)

    def test_explicit_unnamed_copies_raises(self):
        """explicit ambiguity needs the copy named when there are copies"""
        self.assertRaises(ValueError, make_wrapper, self.hier, "alpha",
                          "beta", self.params)

    def test_explicit_named_copies(self):
        """Named copies: one restraint on one pair, equal to a hand-built
           C++ restraint on the same particles"""
        a0, a1 = residue_range(self.hier, "alpha")
        b0, b1 = residue_range(self.hier, "beta")
        w = make_wrapper(self.hier, (a0, a1, "alpha", 0),
                         (b0, b1, "beta", 0), self.params)
        self.assertEqual(len(w._restraints), 1)
        self.assertEqual(w.copy_pairs, [(None, None)])

        p = self.params
        iface = IMP.bbm.RigidInterface(
            self.m, [x.get_index() for x in select(self.hier, "alpha")],
            [x.get_index() for x in select(self.hier, "beta")])
        iface.set_reference(p.ref_coords_0, p.ref_coords_1,
                            p.ref_indices_0, p.ref_indices_1)
        self.assertEqual(len(iface.get_rigid_bodies()), 2)
        r = IMP.bbm.GaussianVMFMixturePairRestraint(
            self.m, iface, p.weights, p.mu_q, p.kappa, p.mu_t, p.sigma)
        self.assertAlmostEqual(w._restraints[0].unprotected_evaluate(None),
                               r.unprotected_evaluate(None), delta=1e-12)

    def test_group_pairs_single(self):
        """single: one group with all 2x2 pairs"""
        w = make_wrapper(self.hier, "alpha", "beta", self.params,
                         ambiguity="single")
        self.assertEqual(len(w.copy_pairs), 4)
        self.assertEqual(w.pair_groups, [(None, [0, 1, 2, 3])])
        self.assertEqual(len(w._restraints), 1)
        self.assertEqual(w._restraints[0].get_number_of_copy_pairs(), 4)

    def test_group_pairs_all_hetero_equal(self):
        """all, 2 alpha x 2 beta: equal counts saturate both species, one
           group per copy of each, each weighted 1/2 so that every formed
           interface counts once"""
        w = make_wrapper(self.hier, "alpha", "beta", self.params,
                         ambiguity="all")
        self.assertEqual(w.copy_pairs, [(0, 0), (0, 1), (1, 0), (1, 1)])
        self.assertEqual(w.pair_groups, [("alpha.0", [0, 1]),
                                         ("alpha.1", [2, 3]),
                                         ("beta.0", [0, 2]),
                                         ("beta.1", [1, 3])])
        self.assertEqual(w.group_weight, 0.5)
        self.assertEqual(w.get_number_of_interfaces(), 2)

    def test_group_pairs_all_hetero_unequal(self):
        """all: groups are keyed by the species with fewer copies (key
           "<molecule>.<copy>"), weight 1; the surplus species stays free"""
        if IMP.get_check_level() >= IMP.USAGE_AND_INTERNAL:
            self.skipTest("test too slow to run in debug mode")
        m, hier, _ = build_system(2, 3)
        w = make_wrapper(hier, "alpha", "beta", make_params(hier),
                         ambiguity="all")
        self.assertEqual([k for k, _ in w.pair_groups],
                         ["alpha.0", "alpha.1"])
        self.assertEqual(w.group_weight, 1.0)
        for k, (_, members) in enumerate(w.pair_groups):
            self.assertEqual([w.copy_pairs[i] for i in members],
                             [(k, b) for b in range(3)])

        m, hier, _ = build_system(3, 2)
        w = make_wrapper(hier, "alpha", "beta", make_params(hier),
                         ambiguity="all")
        self.assertEqual([k for k, _ in w.pair_groups],
                         ["beta.0", "beta.1"])
        self.assertEqual(w.group_weight, 1.0)
        for k, (_, members) in enumerate(w.pair_groups):
            self.assertEqual([w.copy_pairs[i] for i in members],
                             [(a, k) for a in range(3)])

    def test_group_pairs_homotypic(self):
        """all, alpha-alpha with 3 copies: one group per copy holding every
           pair it is in, in either role; no self pairs"""
        m, hier, _ = build_system(3, 0)
        w = make_wrapper(hier, "alpha", "alpha",
                         make_params(hier, "alpha", "alpha"), ambiguity="all")
        self.assertEqual(len(w.copy_pairs), 6)
        self.assertTrue(all(a != b for a, b in w.copy_pairs))
        self.assertEqual([k for k, _ in w.pair_groups], [0, 1, 2])
        for k, members in w.pair_groups:
            self.assertEqual(
                sorted(w.copy_pairs[i] for i in members),
                sorted(p for p in w.copy_pairs if k in p))

    def test_rs_score_is_weighted_sum(self):
        """The wrapper score is weight x the sum of its C++ restraints,
           each scaled by its group weight (1/2 when both species are
           saturated)"""
        a0, a1 = residue_range(self.hier, "alpha")
        b0, b1 = residue_range(self.hier, "beta")
        specs = ((((a0, a1, "alpha", 0), (b0, b1, "beta", 0)), "explicit"),
                 (("alpha", "beta"), "single"),
                 (("alpha", "beta"), "all"))
        for (s1, s2), amb in specs:
            for weight in (1.0, 10.0):
                w = make_wrapper(self.hier, s1, s2, self.params,
                                 ambiguity=amb, weight=weight)
                expected = weight * sum(r.get_weight()
                                        * r.unprotected_evaluate(None)
                                        for r in w._restraints)
                self.assertAlmostEqual(w.evaluate(), expected,
                                       delta=1e-12 * abs(expected))
                self.assertEqual(w.rs.get_weight(), weight)

    def test_get_output_keys(self):
        """BestCopy keys only appear with more than one copy pair"""
        a0, a1 = residue_range(self.hier, "alpha")
        b0, b1 = residue_range(self.hier, "beta")
        w = make_wrapper(self.hier, (a0, a1, "alpha", 0),
                         (b0, b1, "beta", 0), self.params, label="x")
        out = w.get_output()
        self.assertIn("GaussianVMFMixturePairScore_x", out)
        self.assertFalse(any("BestCopy" in k for k in out))

        w = make_wrapper(self.hier, "alpha", "beta", self.params,
                         ambiguity="all", label="y")
        out = w.get_output()
        keys = ("alpha.0", "alpha.1", "beta.0", "beta.1")
        for key in keys:
            self.assertIn("GaussianVMFMixturePairBestCopy_y_%s" % key, out)
            prob = float(out["GaussianVMFMixturePairBestCopyProb_y_%s"
                             % key])
            self.assertTrue(0.0 <= prob <= 1.0)
        self.assertEqual(sum("BestCopy_" in k for k in out), len(keys))

    def test_missing_mle_pose_accepted(self):
        """mle_pose is optional: validate() accepts params without it"""
        params = make_params(self.hier, mle_pose=False)
        params.validate()


class ReferenceIndexTests(IMP.test.TestCase):

    @IMP.test.skipIf(ifc is None, "No TensorFlow")
    def test_testutil_matches_interface_cluster(self):
        """bbm_testutil reads the same particles as get_particles_from_pdb
           and its hard-coded reference indices are still current"""
        for pdb in [tu.REF_PDB] + tu.MODEL_PDBS:
            m, _, ps = ifc.get_particles_from_pdb(pdb, "A", "B")
            for chain, ps_chain in zip("AB", ps):
                coords = tu.read_ca_coords(pdb, chain)
                self.assertEqual(len(coords), len(ps_chain))
                for a, b in zip(coords, ps_chain):
                    self.assertEqual(list(a), list(b.get_coordinates()))
        m, _, ps = ifc.get_particles_from_pdb(tu.REF_PDB, "A", "B")
        rp = ifc.ReferencePoints()
        self.assertEqual([int(i) for i in rp(ps[0])], tu.REF_INDICES_0)
        self.assertEqual([int(i) for i in rp(ps[1])], tu.REF_INDICES_1)


if __name__ == '__main__':
    IMP.test.main()
