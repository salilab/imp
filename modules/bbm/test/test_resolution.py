import numpy as np
try:
    import tensorflow as tf
except ImportError:
    tf = None

import IMP
import IMP.algebra
import IMP.atom
import IMP.core
import IMP.test
if tf:
    import IMP.bbm
    import IMP.bbm.interface_cluster as ifc
    import IMP.bbm.restraints


# Apply BBM restraint to a coarse-grained RB
RESOLUTION = 10


class Tests(IMP.test.TestCase):

    def _read(self, pdb_file, selection1="A", selection2="B", **kwargs):
        return ifc.get_particles_from_pdb(
            self.get_input_file_name(pdb_file), selection1, selection2,
            **kwargs)

    def _simplify_with_pmi(self, pdb_file, chain):
        """Coarse-grain a chain using same approach as IMP.pmi
        for comparison."""
        m = IMP.Model()
        rh = IMP.atom.read_pdb(self.get_input_file_name(pdb_file), m,
                               IMP.atom.get_default_pdb_selector())
        ch = None
        for c in IMP.atom.get_by_type(rh, IMP.atom.CHAIN_TYPE):
            if IMP.atom.Chain(c).get_id() == chain:
                ch = IMP.atom.Chain(c)
        self.assertIsNotNone(ch)

        simplified = IMP.atom.create_simplified_along_backbone(ch, RESOLUTION)
        return m, [IMP.core.XYZR(b.get_particle())
                   for b in simplified.get_children()]

    @IMP.test.skipIf(tf is None, "No tensorflow")
    def test_beads_match_imp_pmi(self):
        """Beads must be identical to the ones IMP.pmi builds"""
        pdb_file = "1gp2_alpha_beta_model_ref.pdb"

        for chain in ("A", "B"):
            m, _, ps = self._read(pdb_file, chain, chain,
                                  resolution=RESOLUTION)
            beads = ps[0]
            _m_ref, ref = self._simplify_with_pmi(pdb_file, chain)

            self.assertEqual(len(beads), len(ref))
            for b, r in zip(beads, ref):
                self.assertAlmostEqual(b.get_radius(), r.get_radius(),
                                       delta=1e-6)
                for k in range(3):
                    self.assertAlmostEqual(b.get_coordinates()[k],
                                           r.get_coordinates()[k], delta=1e-6)
                self.assertEqual(
                    list(IMP.atom.Fragment(
                        b.get_particle()).get_residue_indexes()),
                    list(IMP.atom.Fragment(
                        r.get_particle()).get_residue_indexes()))

    @IMP.test.skipIf(tf is None, "No tensorflow")
    def test_sequence_does_not_depend_on_resolution(self):
        """The residues in the beads are the same at any resolution"""
        pdb_file = "1gp2_alpha_beta_model_ref.pdb"

        m1, _, fine = self._read(pdb_file, resolution=1)
        m10, _, coarse = self._read(pdb_file, resolution=RESOLUTION)

        for i in (0, 1):
            self.assertEqual(ifc.get_residue_sequence(fine[i]),
                             ifc.get_residue_sequence(coarse[i]))
            self.assertGreater(len(fine[i]), len(coarse[i]))

    @IMP.test.skipIf(tf is None, "No tensorflow")
    def test_bead_layout(self):
        """The bead layout records how many residues are in each bead"""
        pdb_file = "1gp2_alpha_beta_model_ref.pdb"

        m1, _, fine = self._read(pdb_file, resolution=1)
        layout = ifc.get_bead_layout(fine[0])
        self.assertEqual(layout, [1] * len(fine[0]))

        m10, _, coarse = self._read(pdb_file, resolution=RESOLUTION)
        layout = ifc.get_bead_layout(coarse[0])
        self.assertEqual(layout[:2], [RESOLUTION, RESOLUTION])
        # every residue ends up in exactly one bead
        self.assertEqual(sum(layout), len(fine[0]))
        # only the last bead of a segment may be short
        self.assertTrue(all(x == RESOLUTION for x in layout[:-1]))

    @IMP.test.skipIf(tf is None, "No tensorflow")
    def test_bead_layout_survives_renumbering(self):
        """Renumbering residues must not change the bead layout

           IMP.pmi renumbers structures if pdb_offset is used.
           Test the same residues are carried independent of numbering."""
        pdb_file = "1gp2_alpha_beta_model_ref.pdb"

        m, _, ps = self._read(pdb_file, resolution=RESOLUTION)
        before = ifc.get_bead_layout(ps[0])

        # shift the two rigid bodies by different amounts, as independent
        # pdb_offset values on two molecules would
        for beads, offset in zip(ps, (880, -17)):
            for b in beads:
                frag = IMP.atom.Fragment(b.get_particle())
                frag.set_residue_indexes(
                    [i + offset for i in frag.get_residue_indexes()])

        self.assertEqual(ifc.get_bead_layout(ps[0]), before)

    @IMP.test.skipIf(tf is None, "No tensorflow")
    def test_pose_is_stable_across_resolution(self):
        """A rigid body's pose should barely move when beads are coarsened"""
        ref_file = "1gp2_alpha_beta_model_ref.pdb"
        pdb_file = "1gp2_alpha_beta_model_1.pdb"

        poses = {}
        for resolution in (1, RESOLUTION):
            ens = ifc.InterfacePoseEnsemble(
                selection1="A", selection2="B", resolution=resolution)
            poses[resolution] = ens.get_pose(
                [self.get_input_file_name(ref_file),
                 self.get_input_file_name(pdb_file)])

        for resolution, p in poses.items():
            self.assertEqual(p.shape, (2, 7))

        # Reference structure defines the reference frame, so its pose is
        # the identity rotation and a zero translation at any resolution
        for resolution, p in poses.items():
            self.assertAlmostEqual(abs(p[0][0]), 1.0, delta=1e-4)
            self.assertAlmostEqual(np.linalg.norm(p[0][4:]), 0.0, delta=1e-3)

        # Second structure lands
        dq, dt = ifc._get_pose_distance_components_numpy(
            poses[1][1], poses[RESOLUTION][1])
        self.assertLess(dq, 1e-2)
        self.assertLess(dt, 2.0)

    @IMP.test.skipIf(tf is None, "No tensorflow")
    def test_reference_info_records_resolution(self):
        """Resolution and bead layout travel with the reference info"""
        ens = ifc.InterfacePoseEnsemble(
            selection1="A", selection2="B", resolution=RESOLUTION)
        ens.get_pose([self.get_input_file_name(
            "1gp2_alpha_beta_model_ref.pdb")])
        info = ens.get_reference_info()

        self.assertEqual(info["resolution"], RESOLUTION)
        self.assertEqual(len(info["bead_layout_0"]),
                         len(info["ref_coords_0"]))
        self.assertEqual(len(info["bead_layout_1"]),
                         len(info["ref_coords_1"]))

    @IMP.test.skipIf(tf is None, "No tensorflow")
    def test_rejects_bad_resolution(self):
        """Resolutions that are not a positive whole number are rejected"""
        for bad in (0, -1, 1.5, "10", None, True):
            self.assertRaises(ValueError, ifc.check_resolution, bad)

    def _make_params(self, resolution):
        """Build a complete one-component parameter set at a resolution"""
        ens = ifc.InterfacePoseEnsemble(
            selection1="A", selection2="B", resolution=resolution)
        poses = ens.get_pose([self.get_input_file_name(
            "1gp2_alpha_beta_model_ref.pdb")])
        info = ens.get_reference_info()
        mu_q, mu_t = ens.get_pose_components(poses)

        return IMP.bbm.restraints.GaussianVMFMixtureParameters(
            weights=np.ones(1), mu_q=mu_q, kappa=10.0, mu_t=mu_t,
            sigma=[1.0] * 3,
            ref_coords_0=info["ref_coords_0"],
            ref_coords_1=info["ref_coords_1"],
            ref_indices_0=info["ref_indices_0"],
            ref_indices_1=info["ref_indices_1"],
            seq_0=info["seq_0"], seq_1=info["seq_1"],
            resolution=info["resolution"],
            bead_layout_0=info["bead_layout_0"],
            bead_layout_1=info["bead_layout_1"],
            mle_pose=poses[0])

    @IMP.test.skipIf(tf is None, "No tensorflow")
    def test_regrouped_beads_are_rejected(self):
        """Same residues grouped into different beads must be rejected
           """
        params = self._make_params(RESOLUTION)

        # same residues, but regrouped as a split representation would do
        regrouped = list(params.bead_layout_0)
        regrouped[0] -= 1
        regrouped.insert(1, 1)
        params._bead_layout_0 = regrouped
        params.bead_layout_0 = regrouped

        m, _, ps = self._read("1gp2_alpha_beta_model_ref.pdb",
                              resolution=RESOLUTION)
        r = IMP.bbm.restraints.GaussianVMFMixturePairRestraint.__new__(
            IMP.bbm.restraints.GaussianVMFMixturePairRestraint)
        r.resolution = RESOLUTION
        self.assertRaisesRegex(
            ValueError, "Bead layout mismatch",
            r._check_bead_layout, "A", ps[0], regrouped, "selection1")

    @IMP.test.skipIf(tf is None, "No tensorflow")
    def test_params_carry_resolution(self):
        """Parameters round-trip the resolution through pickle and JSON"""
        params = self._make_params(RESOLUTION)
        params.validate()

        self.assertEqual(params.resolution, RESOLUTION)
        self.assertEqual(len(params.bead_layout_0), len(params.ref_coords_0))
        self.assertTrue(all(x >= 1 for x in params.bead_layout_0))

        with IMP.test.temporary_directory() as tmp:
            pkl = tmp + "/params.pkl"
            params.write(pkl)
            back = IMP.bbm.restraints.GaussianVMFMixtureParameters.from_file(
                pkl)
            self.assertEqual(back.resolution, RESOLUTION)
            self.assertEqual(back.bead_layout_0, params.bead_layout_0)

            js = tmp + "/params.json"
            params.to_json(js, selection1="A", selection2="B")
            back = IMP.bbm.restraints.GaussianVMFMixtureParameters.from_json(
                js)
            self.assertEqual(back.resolution, RESOLUTION)
            self.assertEqual(back.bead_layout_0, params.bead_layout_0)


if __name__ == '__main__':
    IMP.test.main()
