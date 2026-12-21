import IMP
import IMP.pmi
import IMP.pmi.topology
import IMP.pmi.macros
import os
import sys
import string
import warnings
import IMP.test
import IMP.rmf
import IMP.pmi.plotting
import IMP.pmi.plotting.topology


def children_as_dict(h):
    cdict={}
    for c in h.get_children():
        cdict[c.get_name()]=c
    return cdict


class Tests(IMP.test.TestCase):
    def test_old(self):
        """Test reading of old-style topology file"""
        topology_file = self.get_input_file_name("topology.txt")
        with IMP.allow_deprecated():
            t = IMP.pmi.topology.TopologyReader(topology_file)
        c = t.get_components()
        self.assertEqual(len(c), 3)
        self.assertEqual(c[0].molname, "Prot1")
        self.assertEqual(os.path.abspath(c[0].fasta_file),
                         self.get_input_file_name("seqs.fasta"))
        self.assertEqual(c[1].molname, "Prot2")
        self.assertEqual(c[1].get_unique_name(), "Prot2..0")
        self.assertEqual(c[2].get_unique_name(), "Prot2..1")

    def test_reading(self):
        """Test basic reading"""
        topology_file = self.get_input_file_name("topology_new.txt")
        t = IMP.pmi.topology.TopologyReader(topology_file)
        self.assertEqual(list(t.molecules.keys()),
                         ['Prot1', 'Prot2', 'Prot3', 'Prot4', 'Prot5',
                          'RNA1', 'DNA1'])
        c = t.get_components()
        self.assertEqual(len(c),11)
        self.assertEqual(c[0].molname,"Prot1")
        self.assertEqual(c[1].molname,"Prot1")
        self.assertEqual(c[1].copyname,"1")
        self.assertEqual(c[2].get_unique_name(),"Prot2..0")
        self.assertEqual(c[3].get_unique_name(),"Prot2..1")
        self.assertEqual(c[5].get_unique_name(),"Prot2.1.1")

    def test_gmm_file_names(self):
        """Test GMM file names do not contain invalid characters"""
        topology_file = self.get_input_file_name("1mda/1mda_topology.dat")
        gmm_dir = self.get_input_file_name("1mda/gmm")
        t = IMP.pmi.topology.TopologyReader(topology_file, gmm_dir=gmm_dir)
        c = t.get_components()
        self.assertEqual(c[0].get_unique_name(), "1MDA:A..0")
        self.assertEqual(c[0].density_prefix,
                         os.path.join(gmm_dir, "1MDA_A..0"))
        self.assertEqual(c[0].gmm_file,
                         os.path.join(gmm_dir, "1MDA_A..0.txt"))
        self.assertEqual(c[0].mrc_file,
                         os.path.join(gmm_dir, "1MDA_A..0.mrc"))
        self.assertEqual(c[1].gmm_file,
                         os.path.join(gmm_dir, "1MDA_A.1.0.txt"))
        for comp in c:
            self.assertTrue(os.path.exists(comp.gmm_file))

    @IMP.test.skipIf(sys.platform == 'win32',
                     "':' is not valid in Windows filenames")
    def test_gmm_file_names_old(self):
        """Test use of GMM files named by older versions of PMI"""
        topology_file = self.get_input_file_name("1mda/1mda_topology.dat")
        with IMP.test.temporary_directory() as tmpdir:
            old_name = os.path.join(tmpdir, "1MDA:A..0.txt")
            with open(old_name, 'w') as fh:
                fh.write("\n")
            t = IMP.pmi.topology.TopologyReader(topology_file, gmm_dir=tmpdir)
            c = t.get_components()
            self.assertEqual(c[0].gmm_file, old_name)
            self.assertEqual(c[0].density_prefix,
                             os.path.join(tmpdir, "1MDA:A..0"))
            # Components without old-style files get new names
            self.assertEqual(c[1].gmm_file,
                             os.path.join(tmpdir, "1MDA_A.1.0.txt"))
            # New-style names take precedence over old-style ones
            new_name = os.path.join(tmpdir, "1MDA_A..0.txt")
            with open(new_name, 'w') as fh:
                fh.write("\n")
            t.set_gmm_dir(tmpdir)
            self.assertEqual(t.get_components()[0].gmm_file, new_name)

    def test_round_trip(self):
        """Test reading and writing"""
        topology_file = self.get_input_file_name("topology_new.txt")
        t = IMP.pmi.topology.TopologyReader(topology_file)
        components_original = t.get_components()

        outfile = self.get_tmp_file_name("ttest.txt")
        t.write_topology_file(outfile)
        t_new = IMP.pmi.topology.TopologyReader(outfile)
        components_written = t_new.get_components()

        for original, written in zip(components_original, components_written):
            for key in original.__dict__:
                self.assertEqual(original.__dict__[key], written.__dict__[key])

    def test_beads(self):
        try:
            import sklearn  # noqa: F401
        except ImportError:
            self.skipTest("no sklearn package")
        mdl = IMP.Model()
        tfile = self.get_input_file_name('topology_beads.txt')
        input_dir = os.path.dirname(tfile)
        t = IMP.pmi.topology.TopologyReader(tfile,
                                            pdb_dir=input_dir,
                                            fasta_dir=input_dir,
                                            gmm_dir=input_dir)
        bs = IMP.pmi.macros.BuildSystem(mdl)
        bs.add_state(t)
        root_hier, dof = bs.execute_macro()

        sel = IMP.atom.Selection(root_hier,molecule="Prot2",
                                 residue_indexes=range(1,13),
                                 resolution=IMP.atom.ALL_RESOLUTIONS)
        self.assertEqual(len(sel.get_selected_particles()),2)
        IMP.atom.show_with_representations(root_hier)
        sel = IMP.atom.Selection(root_hier,molecule="Prot2",
                                 residue_indexes=range(13,30),
                                 resolution=IMP.atom.ALL_RESOLUTIONS)
        self.assertEqual(len(sel.get_selected_particles()),17+2)

        # check rigid and flexible parts
        rbs = dof.get_rigid_bodies()
        fbs = dof.get_flexible_beads()
        self.assertEqual(len(rbs),2)
        self.assertEqual(len(fbs),7)

    def test_flexible(self):
        """Check that movers are created for flexible regions"""
        mdl = IMP.Model()
        tfile = self.get_input_file_name('topology_flexible.txt')
        input_dir = os.path.dirname(tfile)
        t = IMP.pmi.topology.TopologyReader(tfile,
                                            pdb_dir=input_dir,
                                            fasta_dir=input_dir,
                                            gmm_dir=input_dir)
        bs = IMP.pmi.macros.BuildSystem(mdl)
        bs.add_state(t)
        with warnings.catch_warnings(record=True) as cw:
            warnings.simplefilter("always")
            root_hier, dof = bs.execute_macro()
        # Both domains (missing regions from PDB, one beads) should be flexible
        # There should be 6 flexible beads:
        # Beads 3, 4, 7, 8, 9, 10
        self.assertEqual(len(dof.get_movers()), 6)
        self.assertEqual(len(dof.get_rigid_bodies()), 0)
        self.assertEqual(len(dof.get_flexible_beads()), 6)
        # One warning should be emitted, for the PDB domain
        w, = cw
        self.assertIn("No rigid bodies set for Prot1..0.",
                      str(w.message))
        self.assertIs(w.category, IMP.pmi.StructureWarning)

    def test_custom_chain_ids(self):
        """Check that custom chain IDs can be given to BuildSystem"""
        mdl = IMP.Model()
        tfile = self.get_input_file_name('topology_simple.txt')
        input_dir = os.path.dirname(tfile)
        t = IMP.pmi.topology.TopologyReader(tfile,
                                            pdb_dir=input_dir,
                                            fasta_dir=input_dir,
                                            gmm_dir=input_dir)
        bs = IMP.pmi.macros.BuildSystem(mdl)
        state = bs.add_state(t, chain_ids='0123456789')
        self.assertEqual(state.short_name, "State_0")
        root_hier, dof = bs.execute_macro()
        chains = IMP.atom.get_by_type(root_hier, IMP.atom.CHAIN_TYPE)
        self.assertEqual([IMP.atom.Chain(c).get_id() for c in chains], ['0'])

    def test_custom_system_name(self):
        """Check that custom System name can be given to BuildSystem"""
        mdl = IMP.Model()
        tfile = self.get_input_file_name('topology_simple.txt')
        input_dir = os.path.dirname(tfile)
        t = IMP.pmi.topology.TopologyReader(tfile,
                                            pdb_dir=input_dir,
                                            fasta_dir=input_dir,
                                            gmm_dir=input_dir)
        bs = IMP.pmi.macros.BuildSystem(mdl, name="custom system")
        state = bs.add_state(t)
        root_hier, dof = bs.execute_macro()
        self.assertEqual(root_hier.get_name(), "custom system")

    def test_keep_chain_id(self):
        """Check that keep_chain_id works"""
        mdl = IMP.Model()
        tfile = self.get_input_file_name('topology_keep_chain.txt')
        input_dir = os.path.dirname(tfile)
        t = IMP.pmi.topology.TopologyReader(tfile,
                                            pdb_dir=input_dir,
                                            fasta_dir=input_dir,
                                            gmm_dir=input_dir)
        bs = IMP.pmi.macros.BuildSystem(mdl)
        with warnings.catch_warnings(record=True) as cw:
            warnings.simplefilter("always")
            bs.add_state(t, keep_chain_id=True)
        root_hier, dof = bs.execute_macro()
        chains = IMP.atom.get_by_type(root_hier, IMP.atom.CHAIN_TYPE)
        # First chain should be 'B', taken from the PDB file;
        # second chain should also be 'B', assigned sequentially
        self.assertEqual([IMP.atom.Chain(c).get_id() for c in chains],
                         ['B', 'B'])
        w, = cw
        self.assertIn("No PDBs specified for Prot3,", str(w.message))
        self.assertIs(w.category, IMP.pmi.ParameterWarning)

    def test_multi_char_chain(self):
        """Check that multi-char chain IDs work"""
        mdl = IMP.Model()
        tfile = self.get_input_file_name('topology_multi_char_chain.txt')
        input_dir = os.path.dirname(tfile)
        t = IMP.pmi.topology.TopologyReader(tfile,
                                            pdb_dir=input_dir,
                                            fasta_dir=input_dir,
                                            gmm_dir=input_dir)
        bs = IMP.pmi.macros.BuildSystem(mdl)
        bs.add_state(t)
        root_hier, dof = bs.execute_macro()
        chains = IMP.atom.get_by_type(root_hier, IMP.atom.CHAIN_TYPE)
        self.assertEqual([IMP.atom.Chain(c).get_id() for c in chains],
                         list(string.ascii_uppercase)
                         + ['A'+x for x in string.ascii_uppercase]
                         + ['B'+x for x in string.ascii_uppercase[:17]])

        # Cannot output PDB since we have multi-char chains
        output = IMP.pmi.output.Output()
        self.assertRaises(ValueError, output.init_pdb,
                          "test_multi_char.pdb", root_hier)
        os.unlink('test_multi_char.pdb')

        # Make sure chains in struct_asym are in the right order
        output = IMP.pmi.output.Output()
        output.init_pdb("test_multi_char.cif", root_hier, mmcif=True)
        output.write_pdb("test_multi_char.cif")
        asym = []
        with open('test_multi_char.cif') as fh:
            for line in fh:
                if line.startswith('_struct_asym.details'):
                    break
            for line in fh:
                if line.startswith('#'):
                    break
                asym.append(line.split()[0])
        self.assertEqual(asym,
                         list(string.ascii_uppercase)
                         + ['A'+x for x in string.ascii_uppercase]
                         + ['B'+x for x in string.ascii_uppercase[:17]])
        os.unlink('test_multi_char.cif')

    def test_draw_molecular_composition(self):
        try:
            import matplotlib  # noqa: F401
        except ImportError:
            self.skipTest("no matplotlib package")
        try:
            import sklearn  # noqa: F401
        except ImportError:
            self.skipTest("no sklearn package")
        mdl = IMP.Model()
        tfile = self.get_input_file_name('topology_new.txt')
        input_dir = os.path.dirname(tfile)
        t = IMP.pmi.topology.TopologyReader(tfile,
                                            pdb_dir=input_dir,
                                            fasta_dir=input_dir,
                                            gmm_dir=input_dir)
        bs = IMP.pmi.macros.BuildSystem(mdl)
        bs.add_state(t)
        root_hier, dof = bs.execute_macro()
        IMP.pmi.plotting.topology.draw_component_composition(dof)

    def test_set_movers(self):
        """Check if rigid bodies etc are set up as requested"""
        try:
            import sklearn  # noqa: F401
        except ImportError:
            self.skipTest("no sklearn package")
        mdl = IMP.Model()
        tfile = self.get_input_file_name('topology_new.txt')
        input_dir = os.path.dirname(tfile)
        t = IMP.pmi.topology.TopologyReader(tfile,
                                            pdb_dir=input_dir,
                                            fasta_dir=input_dir,
                                            gmm_dir=input_dir)
        comps = t.get_components()
        self.assertEqual(comps[0].pdb_file, os.path.join(input_dir,'prot.pdb'))
        rbs = t.get_rigid_bodies()
        srbs = t.get_super_rigid_bodies()
        csrbs = t.get_chains_of_super_rigid_bodies()

        expected_rbs = [['Prot1.1.0','Prot1..0'],
                        ['Prot2..0','Prot2..1','Prot2.1.0','Prot2.1.1'],
                        ['Prot4..0', 'Prot5..0'],
                        ['DNA1..0'], ['RNA1..0']]
        expected_srbs = [['Prot1.1.0','Prot1..0','Prot2..0','Prot2..1',
                          'Prot2.1.0','Prot2.1.1','Prot4..0','Prot3..0', 'Prot5..0'],
                         ['Prot1.1.0','Prot1..0','Prot3..0']]

        found1 = set(tuple(sorted(i)) for i in rbs)
        found2 = set(tuple(sorted(i)) for i in expected_rbs)
        self.assertEqual(found1,found2)

        found1 = set(tuple(sorted(i)) for i in srbs)
        found2 = set(tuple(sorted(i)) for i in expected_srbs)
        self.assertEqual(found1,found2)

    def test_build_system(self):
        """Test the new BuildSystem macro including beads and ideal helix"""
        try:
            import sklearn  # noqa: F401
        except ImportError:
            self.skipTest("no sklearn package")
        mdl = IMP.Model()
        tfile = self.get_input_file_name('topology_new.txt')
        input_dir = os.path.dirname(tfile)
        t = IMP.pmi.topology.TopologyReader(tfile,
                                            pdb_dir=input_dir,
                                            fasta_dir=input_dir,
                                            gmm_dir=input_dir)
        bs = IMP.pmi.macros.BuildSystem(mdl)
        bs.add_state(t)
        root_hier, dof = bs.execute_macro()

        # check a few selections
        sel1 = IMP.atom.Selection(root_hier,molecule="Prot1",
                                  resolution=1,copy_index=0).get_selected_particles()
        #                          res1 bead
        self.assertEqual(len(sel1), 7 + 2)

        sel1 = IMP.atom.Selection(root_hier,molecule="Prot1",
                                  resolution=1,copy_index=1).get_selected_particles()
        #                          res1 bead
        self.assertEqual(len(sel1), 7 + 2)

        sel1D = IMP.atom.Selection(root_hier,molecule="Prot1",
                                  representation_type=IMP.atom.DENSITIES).get_selected_particles()
        self.assertEqual(len(sel1D),6)  # 3 each

        sel2 = IMP.atom.Selection(root_hier,molecule="Prot2",
                                  resolution=10,
                                  copy_index=0).get_selected_particles()
        self.assertEqual(len(sel2),2)

        sel2 = IMP.atom.Selection(root_hier,molecule="Prot2",
                                  resolution=10,
                                  copy_index=1).get_selected_particles()
        self.assertEqual(len(sel2),2)

        sel3 = IMP.atom.Selection(root_hier,molecule="Prot3",resolution=5).get_selected_particles()
        self.assertEqual(len(sel3),2)

        sel4_1 = IMP.atom.Selection(root_hier,molecule="Prot4",
                                    resolution=1).get_selected_particles()
        sel4_10 = IMP.atom.Selection(root_hier,molecule="Prot4",
                                     resolution=10).get_selected_particles()
        sel4_D = IMP.atom.Selection(root_hier,molecule="Prot4",
                                    representation_type=IMP.atom.DENSITIES).get_selected_particles()

        sel5 = IMP.atom.Selection(root_hier, molecule='Prot5',
                                  resolution=1).get_selected_particles()

        rna = IMP.atom.Selection(root_hier, molecule='RNA1',
                                  resolution=1).get_selected_particles()
        self.assertTrue(all(IMP.atom.Residue.get_is_setup(r) for r in rna))
        self.assertEqual([IMP.atom.Residue(r).get_residue_type() for r in rna],
                         [IMP.atom.ADE, IMP.atom.CYT, IMP.atom.GUA,
                          IMP.atom.URA])

        dna = IMP.atom.Selection(root_hier, molecule='DNA1',
                                  resolution=1).get_selected_particles()
        self.assertTrue(all(IMP.atom.Residue.get_is_setup(r) for r in dna))
        self.assertEqual([IMP.atom.Residue(r).get_residue_type() for r in dna],
                         [IMP.atom.DADE, IMP.atom.DCYT, IMP.atom.DGUA,
                          IMP.atom.DTHY])

        color=IMP.display.Colored(sel5[0]).get_color()
        self.assertAlmostEqual(color.get_red(), 0.1, delta=1e-6)
        self.assertAlmostEqual(color.get_green(), 0.2, delta=1e-6)
        self.assertAlmostEqual(color.get_blue(), 0.3, delta=1e-6)
        self.assertEqual(len(sel4_1),10)
        self.assertEqual(len(sel4_10),1)
        self.assertEqual(len(sel4_D), 1)

        # check rigid bodies
        rbs = dof.get_rigid_bodies()
        fbs = dof.get_flexible_beads()
        self.assertEqual(len(rbs),5)
        #                         Prot1x2 Prot3
        self.assertEqual(len(fbs), 4 + 2)

    def test_build_system_mmcif(self):
        """Test BuildSystem macro with mmCIF input files"""
        try:
            import sklearn  # noqa: F401
        except ImportError:
            self.skipTest("no sklearn package")
        tfile = self.get_input_file_name('topology_mmcif.txt')
        self._internal_test_build_system(tfile)

    def test_build_system_binary_cif(self):
        """Test BuildSystem macro with BinaryCIF input files"""
        try:
            import sklearn  # noqa: F401
        except ImportError:
            self.skipTest("no sklearn package")
        tfile = self.get_input_file_name('topology_bcif.txt')
        self._internal_test_build_system(tfile)

    def _internal_test_build_system(self, tfile):
        mdl = IMP.Model()
        input_dir = os.path.dirname(tfile)
        t = IMP.pmi.topology.TopologyReader(tfile,
                                            pdb_dir=input_dir,
                                            fasta_dir=input_dir,
                                            gmm_dir=input_dir)
        bs = IMP.pmi.macros.BuildSystem(mdl)
        bs.add_state(t)
        root_hier, dof = bs.execute_macro()

        # check a few selections
        sel1 = IMP.atom.Selection(root_hier,molecule="Prot1",
                                  resolution=1,
                                  copy_index=0).get_selected_particles()
        self.assertEqual(len(sel1), 7 + 2)


if __name__=="__main__":
    IMP.test.main()
