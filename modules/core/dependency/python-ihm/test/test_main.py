import utils
import os
import unittest
import warnings
import urllib.request

TOPDIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
utils.set_search_paths(TOPDIR)
import ihm
import ihm.location
import ihm.representation
import ihm.model
import ihm.source
import ihm.flr
import ihm.restraint
import ihm.multi_state_scheme


class Tests(unittest.TestCase):
    def test_system(self):
        """Test System class"""
        s = ihm.System(title='test system')
        self.assertEqual(s.title, 'test system')
        self.assertEqual(s.id, 'model')
        self.assertEqual(s.databases, [])

    def test_system_views_empty(self):
        """Test System flat views of an empty hierarchy"""
        s = ihm.System()
        for view in (s.states, s.model_groups, s.models):
            self.assertEqual(len(view), 0)
            self.assertEqual(list(view), [])
            self.assertEqual(view, [])
            self.assertEqual(repr(view), '[]')
            self.assertRaises(IndexError, view.__getitem__, 0)
        # Examining the views should not change the hierarchy
        self.assertEqual(s.state_groups, [])

    def test_system_views_contents(self):
        """Test System flat views of a populated hierarchy"""
        m1, m2, m3 = [ihm.model.Model(None, None, None) for _ in range(3)]
        mg1 = ihm.model.ModelGroup([m1, m2])
        mg2 = ihm.model.ModelGroup([m3])
        mg3 = ihm.model.ModelGroup()
        st1 = ihm.model.State([mg1])
        st2 = ihm.model.State([mg2, mg3])
        st3 = ihm.model.State()
        s = ihm.System()
        s.state_groups.extend([ihm.model.StateGroup([st1]),
                               ihm.model.StateGroup([st2, st3])])
        for view, expected in ((s.states, [st1, st2, st3]),
                               (s.model_groups, [mg1, mg2, mg3]),
                               (s.models, [m1, m2, m3])):
            self.assertEqual(len(view), 3)
            self.assertEqual([id(x) for x in view], [id(x) for x in expected])
            self.assertIs(view[0], expected[0])
            self.assertIs(view[-1], expected[-1])
            self.assertEqual(view[1:], expected[1:])
            self.assertEqual(view, expected)
            self.assertEqual(repr(view), repr(expected))
            self.assertIn(expected[1], view)
        self.assertEqual(s.models, s.models)
        self.assertNotEqual(s.models, s.states)
        self.assertNotEqual(s.models, (m1, m2, m3))
        self.assertRaises(TypeError, hash, s.models)

    def test_system_views_live(self):
        """Test that System flat views track changes to the hierarchy"""
        s = ihm.System()
        models = s.models
        m = ihm.model.Model(None, None, None)
        s.state_groups.append([[[m]]])
        self.assertEqual(models, [m])
        s.state_groups = []
        self.assertEqual(models, [])

    def test_system_views_read_only_attribute(self):
        """Test that System flat views cannot be replaced"""
        s = ihm.System()
        for name in ('states', 'model_groups', 'models'):
            self.assertRaises(AttributeError, setattr, s, name, [])

    def test_system_models_append_empty(self):
        """Test append to System.models with an empty hierarchy"""
        s = ihm.System()
        m1 = ihm.model.Model(None, None, None)
        m2 = ihm.model.Model(None, None, None)
        s.models.append(m1)
        self.assertEqual(len(s.state_groups), 1)
        sg = s.state_groups[0]
        self.assertIsInstance(sg, ihm.model.StateGroup)
        self.assertEqual(len(sg), 1)
        self.assertIsInstance(sg[0], ihm.model.State)
        self.assertIsNone(sg[0].name)
        self.assertEqual(len(sg[0]), 1)
        mg = sg[0][0]
        self.assertIsInstance(mg, ihm.model.ModelGroup)
        self.assertIsNone(mg.name)
        self.assertEqual(mg, [m1])
        # Second append should reuse the same hierarchy
        s.models.append(m2)
        self.assertEqual(s.models, [m1, m2])
        self.assertEqual(len(s.state_groups), 1)
        self.assertEqual(len(s.states), 1)
        self.assertEqual(len(s.model_groups), 1)
        self.assertIs(s.model_groups[0], mg)
        self.assertEqual(list(s._all_models()), [(mg, m1), (mg, m2)])

    def test_system_model_groups_append_empty(self):
        """Test append to System.model_groups with an empty hierarchy"""
        s = ihm.System()
        mg1 = ihm.model.ModelGroup(name='mg1')
        mg2 = ihm.model.ModelGroup(name='mg2')
        s.model_groups.append(mg1)
        self.assertIsInstance(s.state_groups[0], ihm.model.StateGroup)
        self.assertIsInstance(s.state_groups[0][0], ihm.model.State)
        self.assertIs(s.state_groups[0][0][0], mg1)
        s.model_groups.append(mg2)
        self.assertEqual(len(s.state_groups), 1)
        self.assertEqual(len(s.states), 1)
        self.assertIs(s.model_groups[1], mg2)

    def test_system_states_append_empty(self):
        """Test append to System.states with an empty hierarchy"""
        s = ihm.System()
        st1 = ihm.model.State(name='st1')
        st2 = ihm.model.State(name='st2')
        s.states.append(st1)
        self.assertIsInstance(s.state_groups[0], ihm.model.StateGroup)
        self.assertIs(s.state_groups[0][0], st1)
        s.states.append(st2)
        self.assertEqual(len(s.state_groups), 1)
        self.assertIs(s.states[1], st2)

    def test_system_views_append_partial(self):
        """Test System view append that fills in lower levels only"""
        s = ihm.System()
        sg = ihm.model.StateGroup()
        s.state_groups.append(sg)
        m = ihm.model.Model(None, None, None)
        s.models.append(m)
        self.assertEqual(len(s.state_groups), 1)
        self.assertIs(s.state_groups[0], sg)
        self.assertEqual(s.models, [m])

        # Existing user-provided objects should be used
        s = ihm.System()
        mg = ihm.model.ModelGroup(name='existing')
        s.state_groups.append(ihm.model.StateGroup([ihm.model.State([mg])]))
        s.models.append(m)
        self.assertEqual(mg, [m])
        self.assertEqual(len(s.model_groups), 1)

    def test_system_views_append_ambiguous(self):
        """Test System view append with an ambiguous insertion point"""
        def make_system(state_groups):
            s = ihm.System()
            s.state_groups.extend(state_groups)
            return s

        def snapshot(s):
            return repr(s.state_groups)

        mg = ihm.model.ModelGroup
        st = ihm.model.State
        sg = ihm.model.StateGroup
        m = ihm.model.Model(None, None, None)

        # Multiple state groups; all views are ambiguous, even if the
        # view is empty or only one of the groups has any content
        for groups in ([sg(), sg()],
                       [sg(), sg([st([mg([m])])])]):
            s = make_system(groups)
            before = snapshot(s)
            for view, obj in ((s.states, st()), (s.model_groups, mg()),
                              (s.models, m)):
                with self.assertRaises(ValueError) as cm:
                    view.append(obj)
                self.assertIn('ambiguous', str(cm.exception))
                self.assertIn('StateGroup', str(cm.exception))
            self.assertEqual(snapshot(s), before)

        # Multiple states in the single state group
        s = make_system([sg([st(), st()])])
        before = snapshot(s)
        s.states.append(st())
        self.assertEqual(len(s.states), 3)
        s = make_system([sg([st(), st()])])
        for view, obj in ((s.model_groups, mg()), (s.models, m)):
            with self.assertRaises(ValueError) as cm:
                view.append(obj)
            self.assertIn('State ', str(cm.exception))
        self.assertEqual(snapshot(s), before)

        # Multiple model groups in the single state
        s = make_system([sg([st([mg(), mg()])])])
        before = snapshot(s)
        with self.assertRaises(ValueError) as cm:
            s.models.append(m)
        self.assertIn('ModelGroup', str(cm.exception))
        self.assertEqual(snapshot(s), before)
        s.model_groups.append(mg())
        self.assertEqual(len(s.model_groups), 3)

    def test_system_models_insert_extend(self):
        """Test insert and extend on System.models"""
        s = ihm.System()
        m1 = ihm.model.Model(None, None, None)
        m2 = ihm.model.Model(None, None, None)
        m3 = ihm.model.Model(None, None, None)
        m4 = ihm.model.Model(None, None, None)
        s.models.append(m1)
        s.models.extend((m2, m3))
        s.models.insert(1, m4)
        self.assertEqual(len(s.state_groups), 1)
        self.assertEqual(len(s.state_groups[0]), 1)
        self.assertEqual(len(s.state_groups[0][0]), 1)
        mg = s.state_groups[0][0][0]
        self.assertEqual(len(mg), 4)
        self.assertIs(mg[0], m1)
        self.assertIs(mg[1], m4)
        self.assertIs(mg[2], m2)
        self.assertIs(mg[3], m3)

    def test_system_views_delitem(self):
        """Test deletion from System flat views"""
        def make_system():
            m1, m2, m3 = [ihm.model.Model(None, None, None)
                          for _ in range(3)]
            mg1 = ihm.model.ModelGroup([m1, m2])
            mg2 = ihm.model.ModelGroup([m3])
            mg3 = ihm.model.ModelGroup()
            st1 = ihm.model.State([mg1])
            st2 = ihm.model.State([mg2, mg3])
            st3 = ihm.model.State()
            s = ihm.System()
            s.state_groups.extend([ihm.model.StateGroup([st1]),
                                   ihm.model.StateGroup([st2, st3])])
            return (s, (m1, m2, m3), (mg1, mg2, mg3), (st1, st2, st3))

        # Delete a single model by positive or negative index
        s, (m1, m2, m3), (mg1, mg2, mg3), _ = make_system()
        del s.models[1]
        self.assertEqual(s.models, [m1, m3])
        self.assertEqual(mg1, [m1])
        del s.models[-1]
        self.assertEqual(s.models, [m1])
        # Empty parents should be left in place
        self.assertEqual(mg2, [])
        self.assertEqual(len(s.model_groups), 3)
        self.assertRaises(IndexError, s.models.__delitem__, 1)
        self.assertRaises(IndexError, s.models.__delitem__, -2)
        self.assertEqual(s.models, [m1])

        # Delete a slice spanning multiple parents
        s, (m1, m2, m3), (mg1, mg2, mg3), _ = make_system()
        del s.models[1:]
        self.assertEqual(s.models, [m1])
        self.assertEqual(mg1, [m1])
        self.assertEqual(mg2, [])
        s, (m1, m2, m3), _, _ = make_system()
        del s.models[::2]
        self.assertEqual(s.models, [m2])
        s, _, _, _ = make_system()
        del s.models[:]
        self.assertEqual(s.models, [])
        self.assertEqual(len(s.model_groups), 3)

        # Delete model groups and states
        s, (m1, m2, m3), (mg1, mg2, mg3), (st1, st2, st3) = make_system()
        del s.model_groups[1]
        self.assertEqual(s.model_groups, [mg1, mg3])
        self.assertEqual(st2, [mg3])
        self.assertEqual(s.models, [m1, m2])
        del s.states[0]
        self.assertEqual(s.states, [st2, st3])
        self.assertEqual(s.state_groups[0], [])
        self.assertEqual(s.models, [])

        # The same parent may appear more than once in the hierarchy
        m1, m2, m3 = [ihm.model.Model(None, None, None) for _ in range(3)]
        mg = ihm.model.ModelGroup([m1, m2, m3])
        s = ihm.System()
        s.state_groups.append(ihm.model.StateGroup([ihm.model.State([mg]),
                                                    ihm.model.State([mg])]))
        self.assertEqual(len(s.models), 6)
        del s.models[1:5]
        self.assertEqual(mg, [])

    def test_chem_comp(self):
        """Test ChemComp class"""
        cc1 = ihm.ChemComp(id='GLY', code='G', code_canonical='G')
        self.assertEqual(cc1.id, 'GLY')
        self.assertEqual(cc1.code, 'G')
        self.assertEqual(cc1.code_canonical, 'G')
        self.assertEqual(cc1.type, 'other')
        self.assertEqual(str(cc1), '<ihm.ChemComp(GLY)>')
        self.assertIsNone(cc1.formula)
        self.assertIsNone(cc1.formula_weight)
        cc2 = ihm.ChemComp(id='GLY', code='G', code_canonical='G')
        cc3 = ihm.ChemComp(id='G', code='G', code_canonical='G')
        self.assertEqual(cc1, cc2)
        self.assertEqual(hash(cc1), hash(cc2))
        self.assertNotEqual(cc1, cc3)
        cc4 = ihm.ChemComp(id='GLY', code='G', code_canonical='G',
                           formula=ihm.unknown)
        self.assertIsNone(cc4.formula_weight)

    def test_chem_comp_id_5(self):
        """Test new-style 5-character CCD IDs in ChemComp"""
        cc1 = ihm.ChemComp(id='MYGLY', code='G', code_canonical='G')
        self.assertEqual(cc1.id, 'MYGLY')
        self.assertEqual(cc1.code, 'G')
        self.assertEqual(cc1.code_canonical, 'G')
        self.assertEqual(cc1.type, 'other')

    def test_chem_comp_weight(self):
        """Test ChemComp.formula_weight"""
        # No formula
        cc = ihm.ChemComp('X', 'X', 'X', formula=None)
        self.assertIsNone(cc.formula_weight)
        # Bad formula
        cc = ihm.ChemComp('X', 'X', 'X', formula='C90H')
        self.assertRaises(ValueError, lambda x: x.formula_weight, cc)
        # Formula with unknown element
        cc = ihm.ChemComp('X', 'X', 'X', formula='C5 Es')
        self.assertIsNone(cc.formula_weight)
        # Formula with known elements and no charge
        cc = ihm.ChemComp('X', 'X', 'X', formula='C6 H12 P')
        self.assertAlmostEqual(cc.formula_weight, 115.136, delta=0.01)
        # Formula with element 'X' (e.g. GLX, ASX)
        cc = ihm.ChemComp('X', 'X', 'X', formula='C6 H12 P X2')
        self.assertAlmostEqual(cc.formula_weight, 115.136, delta=0.01)
        # Formula with known elements and formal charge
        cc = ihm.ChemComp('X', 'X', 'X', formula='C6 H12 P 1')
        self.assertAlmostEqual(cc.formula_weight, 115.136, delta=0.01)
        # User-specified weight
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            cc = ihm.ChemComp('X', 'X', 'X', formula='C6 H12 P 1',
                              formula_weight=999.00)
        self.assertEqual(len(w), 1)
        self.assertIn("differs from the weight calculated from the "
                      "chemical formula", str(w[0].message))
        self.assertAlmostEqual(cc.formula_weight, 999.000, delta=0.01)

    def test_peptide_chem_comp(self):
        """Test PeptideChemComp class"""
        cc1 = ihm.PeptideChemComp(id='GLY', code='G', code_canonical='G')
        self.assertEqual(cc1.type, 'peptide linking')

    def test_l_peptide_chem_comp(self):
        """Test LPeptideChemComp class"""
        cc1 = ihm.LPeptideChemComp(id='MET', code='M', code_canonical='M')
        self.assertEqual(cc1.type, 'L-peptide linking')

    def test_rna_chem_comp(self):
        """Test RNAChemComp class"""
        cc1 = ihm.RNAChemComp(id='G', code='G', code_canonical='G')
        self.assertEqual(cc1.type, 'RNA linking')

    def test_dna_chem_comp(self):
        """Test DNAChemComp class"""
        cc1 = ihm.DNAChemComp(id='DG', code='DG', code_canonical='G')
        self.assertEqual(cc1.type, 'DNA linking')

    def test_sugar_chem_comp(self):
        """Test SaccharideChemComp class and subclasses"""
        cc = ihm.SaccharideChemComp('NAG')
        self.assertEqual(cc.type, 'saccharide')

        cc = ihm.LSaccharideChemComp('NAG')
        self.assertEqual(cc.type, 'L-saccharide')

        cc = ihm.DSaccharideChemComp('NAG')
        self.assertEqual(cc.type, 'D-saccharide')

        cc = ihm.LSaccharideAlphaChemComp('NAG')
        self.assertEqual(cc.type, 'L-saccharide, alpha linking')

        cc = ihm.LSaccharideBetaChemComp('NAG')
        self.assertEqual(cc.type, 'L-saccharide, beta linking')

        cc = ihm.DSaccharideAlphaChemComp('NAG')
        self.assertEqual(cc.type, 'D-saccharide, alpha linking')

        cc = ihm.DSaccharideBetaChemComp('NAG')
        self.assertEqual(cc.type, 'D-saccharide, beta linking')

    def test_non_polymer_chem_comp(self):
        """Test NonPolymerChemComp class"""
        cc1 = ihm.NonPolymerChemComp('HEM')
        self.assertEqual(cc1.type, 'non-polymer')
        self.assertEqual(cc1.code_canonical, 'X')
        cc2 = ihm.NonPolymerChemComp('HEM', code_canonical='G')
        self.assertEqual(cc2.code_canonical, 'G')

    def test_water_chem_comp(self):
        """Test WaterChemComp class"""
        cc1 = ihm.WaterChemComp()
        self.assertEqual(cc1.type, 'non-polymer')

    def test_l_peptide_alphabet(self):
        """Test LPeptideAlphabet class"""
        a = ihm.LPeptideAlphabet
        self.assertEqual(a._comps['G'].type, 'peptide linking')

        self.assertEqual(a._comps['M'].id, 'MET')
        self.assertEqual(a._comps['M'].code, 'M')
        self.assertEqual(a._comps['M'].code_canonical, 'M')
        self.assertEqual(a._comps['M'].type, 'L-peptide linking')
        self.assertEqual(a._comps['M'].name, "METHIONINE")
        self.assertEqual(a._comps['M'].formula, 'C5 H11 N O2 S')
        self.assertAlmostEqual(a._comps['M'].formula_weight, 149.211,
                               delta=0.01)

        self.assertEqual(a._comps['Z'].id, 'GLX')
        self.assertEqual(a._comps['Z'].name, "GLU/GLN AMBIGUOUS")
        self.assertEqual(a._comps['Z'].formula, 'C5 H8 N O2 X2')
        self.assertAlmostEqual(a._comps['Z'].formula_weight, 114.124,
                               delta=0.01)

        self.assertEqual(a._comps['O'].id, 'PYL')
        self.assertEqual(a._comps['O'].name, "PYRROLYSINE")
        self.assertEqual(a._comps['O'].formula, 'C12 H21 N3 O3')
        self.assertAlmostEqual(a._comps['O'].formula_weight, 255.318,
                               delta=0.01)

        a = ihm.LPeptideAlphabet()
        self.assertIn('MSE', a)
        self.assertNotIn('DG', a)
        self.assertEqual(len(a.keys), 26)
        self.assertEqual(len(a.values), 26)
        self.assertEqual(sorted(a.keys)[0], 'A')
        self.assertEqual(len(a.items), 26)
        item0 = sorted(a.items)[0]
        self.assertEqual(item0[0], 'A')
        self.assertEqual(item0[1].id, 'ALA')
        self.assertEqual(a['MSE'].id, 'MSE')
        self.assertEqual(a['MSE'].code, 'MSE')
        self.assertEqual(a['MSE'].code_canonical, 'M')
        self.assertEqual(a['MSE'].type, 'L-peptide linking')
        self.assertEqual(a['UNK'].id, 'UNK')
        self.assertEqual(a['UNK'].code, 'UNK')
        self.assertEqual(a['UNK'].code_canonical, 'X')
        self.assertEqual(a['UNK'].type, 'L-peptide linking')

    def test_d_peptide_alphabet(self):
        """Test DPeptideAlphabet class"""
        dcode_from_canon = {'A': 'DAL', 'C': 'DCY', 'D': 'DAS', 'E': 'DGL',
                            'F': 'DPN', 'H': 'DHI', 'I': 'DIL', 'K': 'DLY',
                            'L': 'DLE', 'M': 'MED', 'N': 'DSG', 'P': 'DPR',
                            'Q': 'DGN', 'R': 'DAR', 'S': 'DSN', 'T': 'DTH',
                            'V': 'DVA', 'W': 'DTR', 'Y': 'DTY', 'G': 'G'}
        da = ihm.DPeptideAlphabet
        la = ihm.LPeptideAlphabet
        # Weights and formulae of all standard amino acids should be identical
        # between L- and D- forms (except for lysine, where the formal charge
        # differs between the two forms)
        for canon in 'ACDEFGHILMNPQRSTVWY':
            lcode = canon
            dcode = dcode_from_canon[canon]
            self.assertEqual(da._comps[dcode].formula,
                             la._comps[lcode].formula)
            self.assertAlmostEqual(da._comps[dcode].formula_weight,
                                   la._comps[lcode].formula_weight, delta=0.01)

    def test_rna_alphabet(self):
        """Test RNAAlphabet class"""
        a = ihm.RNAAlphabet
        self.assertEqual(a._comps['A'].id, 'A')
        self.assertEqual(a._comps['A'].code, 'A')
        self.assertEqual(a._comps['A'].code_canonical, 'A')

    def test_dna_alphabet(self):
        """Test DNAAlphabet class"""
        a = ihm.DNAAlphabet
        self.assertEqual(a._comps['DA'].id, 'DA')
        self.assertEqual(a._comps['DA'].code, 'DA')
        self.assertEqual(a._comps['DA'].code_canonical, 'A')

    def test_chem_descriptor(self):
        """Test ChemDescriptor class"""
        d1 = ihm.ChemDescriptor(
            'EDC', chemical_name='test-EDC',
            chem_comp_id='test-chem-comp',
            common_name='test-common-EDC', smiles='CCN=C=NCCCN(C)C')
        self.assertEqual(d1.auth_name, 'EDC')
        self.assertEqual(d1.chem_comp_id, 'test-chem-comp')
        self.assertEqual(d1.chemical_name, 'test-EDC')
        self.assertEqual(d1.common_name, 'test-common-EDC')
        self.assertEqual(d1.smiles, 'CCN=C=NCCCN(C)C')
        self.assertIsNone(d1.inchi)
        self.assertIsNone(d1.inchi_key)

    def test_entity(self):
        """Test Entity class"""
        e1 = ihm.Entity('AHCD', description='foo')
        # Should compare identical if sequences are the same, if not branched
        e2 = ihm.Entity('AHCD', description='bar')
        e3 = ihm.Entity('AHCDE', description='foo')
        heme = ihm.Entity([ihm.NonPolymerChemComp('HEM')])
        sugar = ihm.Entity([ihm.SaccharideChemComp('NAG'),
                            ihm.SaccharideChemComp('FUC')])
        self.assertEqual(e1, e2)
        self.assertNotEqual(e1, e3)
        self.assertEqual(e1.seq_id_range, (1, 4))
        self.assertEqual(e3.seq_id_range, (1, 5))
        sugar2 = ihm.Entity([ihm.SaccharideChemComp('NAG'),
                             ihm.SaccharideChemComp('FUC')])
        # Branched entities never compare equal unless they are the same object
        self.assertEqual(sugar, sugar)
        self.assertNotEqual(sugar, sugar2)
        # Neither do entities of only unknown residues
        unk1 = ihm.Entity(['UNK'] * 4)
        unk2 = ihm.Entity(['UNK'] * 4)
        self.assertEqual(unk1, unk1)
        self.assertNotEqual(unk1, unk2)
        self.assertNotEqual(hash(unk1), hash(unk2))
        # A partially known sequence still compares by sequence
        self.assertEqual(ihm.Entity(['UNK', 'A']),
                         ihm.Entity(['UNK', 'A']))
        # seq_id does not exist for nonpolymers
        self.assertEqual(heme.seq_id_range, (None, None))
        # We do have an internal seq_id_range for branched entities
        self.assertEqual(sugar.seq_id_range, (1, 2))

    def test_entity_weight(self):
        """Test Entity.formula_weight"""
        e1 = ihm.Entity('AHCD')
        self.assertAlmostEqual(e1.formula_weight, 445.471, delta=0.1)
        e1 = ihm.Entity('ACGA', alphabet=ihm.RNAAlphabet)
        self.assertAlmostEqual(e1.formula_weight, 1263.852, delta=0.1)
        e1 = ihm.Entity(('DA', 'DC'), alphabet=ihm.DNAAlphabet)
        self.assertAlmostEqual(e1.formula_weight, 557.437, delta=0.1)
        # Entity containing a component with unknown weight
        heme = ihm.Entity([ihm.NonPolymerChemComp('HEM')])
        self.assertIsNone(heme.formula_weight)
        # Entity with user-provided weight
        e1 = ihm.Entity('AHCD', formula_weight=999.000)
        self.assertAlmostEqual(e1.formula_weight, 999.000, delta=0.1)

    def test_entity_type(self):
        """Test Entity.type"""
        protein = ihm.Entity('AHCD')
        heme = ihm.Entity([ihm.NonPolymerChemComp('HEM')])
        water = ihm.Entity([ihm.WaterChemComp()])
        sugar = ihm.Entity([ihm.SaccharideChemComp('NAG'),
                            ihm.SaccharideChemComp('FUC')])
        self.assertEqual(protein.type, 'polymer')
        self.assertTrue(protein.is_polymeric())
        self.assertFalse(protein.is_branched())
        self.assertEqual(heme.type, 'non-polymer')
        self.assertFalse(heme.is_polymeric())
        self.assertFalse(heme.is_branched())
        self.assertEqual(water.type, 'water')
        self.assertFalse(water.is_polymeric())
        self.assertFalse(water.is_branched())
        self.assertEqual(sugar.type, 'branched')
        self.assertFalse(sugar.is_polymeric())
        self.assertTrue(sugar.is_branched())

        # A single sugar should be classified non-polymer
        single_sugar = ihm.Entity([ihm.SaccharideChemComp('NAG')])
        self.assertEqual(single_sugar.type, 'non-polymer')
        self.assertFalse(single_sugar.is_polymeric())
        self.assertFalse(single_sugar.is_branched())

        # A single amino acid should be classified non-polymer
        single_aa = ihm.Entity('A')
        self.assertEqual(single_aa.type, 'non-polymer')
        self.assertFalse(single_aa.is_polymeric())
        self.assertFalse(single_aa.is_branched())

        # ... unless forced polymer
        single_aa._force_polymer = True
        self.assertEqual(single_aa.type, 'polymer')
        self.assertTrue(single_aa.is_polymeric())
        self.assertFalse(single_aa.is_branched())

        # An entity with no sequence is a polymer
        empty = ihm.Entity([])
        self.assertEqual(empty.type, 'polymer')
        self.assertTrue(empty.is_polymeric())
        self.assertFalse(empty.is_branched())

        # ... unless hint branched
        empty._hint_branched = True
        self.assertEqual(empty.type, 'branched')
        self.assertFalse(empty.is_polymeric())
        self.assertTrue(empty.is_branched())

    def test_entity_src_method_default(self):
        """Test default values of Entity.src_method"""
        protein = ihm.Entity('AHCD')
        water = ihm.Entity([ihm.WaterChemComp()])
        self.assertEqual(protein.src_method, "man")
        self.assertEqual(water.src_method, "nat")

        # src_method is readonly
        def try_set():
            protein.src_method = 'foo'

        self.assertRaises(TypeError, try_set)

    def test_entity_source(self):
        """Test setting Entity source"""
        man = ihm.Entity('AHCD', source=ihm.source.Manipulated())
        self.assertEqual(man.src_method, "man")

        nat = ihm.Entity('AHCD', source=ihm.source.Natural())
        self.assertEqual(nat.src_method, "nat")

        syn = ihm.Entity('AHCD', source=ihm.source.Synthetic())
        self.assertEqual(syn.src_method, "syn")

    def test_software(self):
        """Test Software class"""
        s1 = ihm.Software(name='foo', version='1.0',
                          classification='1', description='2', location='3')
        s2 = ihm.Software(name='foo', version='2.0',
                          classification='4', description='5', location='6')
        s3 = ihm.Software(name='foo', version='1.0',
                          classification='7', description='8', location='9')
        s4 = ihm.Software(name='bar', version='1.0',
                          classification='a', description='b', location='c')
        s5 = ihm.Software(name='bar', version=ihm.unknown,
                          classification='a', description='b', location='c',
                          citation='foo')
        # Should compare equal iff name and version both match
        self.assertEqual(s1, s3)
        self.assertEqual(hash(s1), hash(s3))
        self.assertNotEqual(s1, s2)
        self.assertNotEqual(s1, s4)
        # Unknown values should not compare equal to known
        self.assertNotEqual(s4, s5)
        self.assertNotEqual(hash(s4), hash(s5))

    def test_citation(self):
        """Test Citation class"""
        s = ihm.Citation(title='Test paper', journal='J Mol Biol',
                         volume=45, issue=99, page_range=(1, 20), year=2016,
                         authors=['Smith A', 'Jones B'],
                         doi='10.2345/S1384107697000225',
                         pmid='1234')
        self.assertEqual(s.title, 'Test paper')

    def _get_from_pubmed_id(self, json_fname, is_primary=False):
        def mock_urlopen(url):
            self.assertTrue(url.endswith('&id=29539637'))
            fname = utils.get_input_file_name(TOPDIR, json_fname)
            return open(fname)
        # Need to mock out urllib.request so we don't hit the network
        # (expensive) every time we test
        try:
            orig_urlopen = urllib.request.urlopen
            urllib.request.urlopen = mock_urlopen
            return ihm.Citation.from_pubmed_id(29539637, is_primary=is_primary)
        finally:
            urllib.request.urlopen = orig_urlopen

    def test_citation_from_pubmed_id(self):
        """Test Citation.from_pubmed_id()"""
        c = self._get_from_pubmed_id('pubmed_api.json')
        self.assertEqual(
            c.title,
            'Integrative structure and functional anatomy of a nuclear '
            'pore complex (test of python-ihm lib).')
        self.assertEqual(c.journal, 'Nature')
        self.assertEqual(c.volume, '555')
        self.assertEqual(c.issue, '7697')
        self.assertEqual(c.page_range, ['475', '482'])
        self.assertEqual(c.year, '2018')
        self.assertEqual(c.pmid, 29539637)
        self.assertEqual(c.doi, '10.1038/nature26003')
        self.assertEqual(len(c.authors), 32)
        self.assertEqual(c.authors[0], 'Kim, S.J.')
        self.assertFalse(c.is_primary)
        c = self._get_from_pubmed_id('pubmed_api.json', is_primary=True)
        self.assertTrue(c.is_primary)
        self.assertEqual(c.journal_issn, '0028-0836')

    def test_citation_from_pubmed_id_one_page(self):
        """Test Citation.from_pubmed_id() with page rather than range"""
        c = self._get_from_pubmed_id('pubmed_api_one_page.json')
        self.assertEqual(c.page_range, '475')

    def test_citation_from_pubmed_id_no_volume_page(self):
        """Test Citation.from_pubmed_id() with no volume or page info"""
        c = self._get_from_pubmed_id('pubmed_api_no_pages.json')
        self.assertIsNone(c.page_range)
        self.assertIsNone(c.volume)
        self.assertIsNone(c.issue)

    def test_citation_from_pubmed_id_no_doi(self):
        """Test Citation.from_pubmed_id() with no DOI"""
        c = self._get_from_pubmed_id('pubmed_api_no_doi.json')
        self.assertEqual(
            c.title,
            'Integrative structure and functional anatomy of a nuclear '
            'pore complex (test of python-ihm lib).')
        self.assertIsNone(c.doi)
        # Make sure that page range "475-82" is handled as 475,482
        self.assertEqual(c.page_range, ['475', '482'])

    def test_entity_residue(self):
        """Test Residue derived from an Entity"""
        e = ihm.Entity('AHCDAH')
        r = e.residue(3)
        self.assertEqual(r.entity, e)
        self.assertIsNone(r.asym)
        self.assertEqual(r.seq_id, 3)
        self.assertEqual(r.comp.id, 'CYS')
        self.assertRaises(IndexError, e.residue, -3)
        self.assertRaises(IndexError, e.residue, 30)

    def test_water_asym(self):
        """Test WaterAsymUnit class"""
        e = ihm.Entity('AHCDAH')
        water = ihm.Entity([ihm.WaterChemComp()])
        a = ihm.AsymUnit(e)
        self.assertEqual(a.seq_id_range, (1, 6))
        self.assertEqual(len(a.sequence), 6)
        self.assertEqual(a.number_of_molecules, 1)

        a = ihm.WaterAsymUnit(water, number=3)
        self.assertEqual(a.seq_id_range, (1, 3))
        self.assertEqual(len(a.sequence), 3)
        self.assertEqual(a.number_of_molecules, 3)

        self.assertRaises(TypeError, ihm.AsymUnit, water)
        self.assertRaises(TypeError, ihm.WaterAsymUnit, e, number=3)

        # Residue range checks are not done for waters, currently
        _ = a.residue(-3)
        _ = a.residue(30)

    def test_asym_unit_residue(self):
        """Test Residue derived from an AsymUnit"""
        e = ihm.Entity('AHCDAH')
        a = ihm.AsymUnit(e, auth_seq_id_map=5)
        r = a.residue(3)
        self.assertEqual(r.entity, e)
        self.assertEqual(r.asym, a)
        self.assertEqual(r.seq_id, 3)
        self.assertEqual(r.auth_seq_id, 8)
        self.assertIsNone(r.ins_code)
        self.assertEqual(r.comp.id, 'CYS')
        self.assertRaises(IndexError, e.residue, -3)
        self.assertRaises(IndexError, e.residue, 30)

    def test_atom_entity(self):
        """Test Atom class built from an Entity"""
        e = ihm.Entity('AHCDAH')
        a = e.residue(3).atom('CA')
        self.assertEqual(a.id, 'CA')
        self.assertEqual(a.residue.entity, e)
        self.assertEqual(a.residue.seq_id, 3)
        self.assertEqual(a.entity, e)
        self.assertIsNone(a.asym)
        self.assertEqual(a.seq_id, 3)

    def test_atom_asym(self):
        """Test Atom class built from an AsymUnit"""
        e = ihm.Entity('AHCDAH')
        asym = ihm.AsymUnit(e)
        a = asym.residue(3).atom('CA')
        self.assertEqual(a.id, 'CA')
        self.assertEqual(a.residue.seq_id, 3)
        self.assertEqual(a.entity, e)
        self.assertEqual(a.asym, asym)
        self.assertEqual(a.seq_id, 3)

    def test_entity_range(self):
        """Test EntityRange class"""
        e = ihm.Entity('AHCDAH')
        heme = ihm.Entity([ihm.NonPolymerChemComp('HEM')])
        sugar = ihm.Entity([ihm.SaccharideChemComp('NAG')])
        e._id = 42
        self.assertEqual(e.seq_id_range, (1, 6))
        r = e(3, 4)
        self.assertEqual(r.seq_id_range, (3, 4))
        self.assertEqual(r._id, 42)
        # Cannot create ranges for nonpolymeric or branched entities
        self.assertRaises(TypeError, heme.__call__, 1, 1)
        self.assertRaises(TypeError, sugar.__call__, 1, 1)
        samer = e(3, 4)
        otherr = e(2, 4)
        self.assertEqual(r, samer)
        self.assertEqual(hash(r), hash(samer))
        self.assertNotEqual(r, otherr)
        self.assertNotEqual(r, e)  # entity_range != entity
        # Cannot create reversed range
        self.assertRaises(ValueError, e.__call__, 3, 1)
        # Cannot create out-of-range range
        self.assertRaises(IndexError, e.__call__, -3, 1)
        self.assertRaises(IndexError, e.__call__, 1, 10)

    def test_asym_range(self):
        """Test AsymUnitRange class"""
        e = ihm.Entity('AHCDAH')
        heme = ihm.Entity([ihm.NonPolymerChemComp('HEM')])
        sugar = ihm.Entity([ihm.SaccharideChemComp('NAG'),
                            ihm.SaccharideChemComp('FUC')])
        a = ihm.AsymUnit(e, "testdetail")
        aheme = ihm.AsymUnit(heme)
        asugar = ihm.AsymUnit(sugar)
        a._id = 42
        self.assertEqual(a.seq_id_range, (1, 6))
        # seq_id is not defined for nonpolymers
        self.assertEqual(aheme.seq_id_range, (None, None))
        # We use seq_id internally for branched entities
        self.assertEqual(asugar.seq_id_range, (1, 2))
        r = a(3, 4)
        self.assertEqual(r.seq_id_range, (3, 4))
        self.assertEqual(r._id, 42)
        self.assertEqual(r.entity, e)
        self.assertEqual(r.details, "testdetail")
        # Cannot create ranges for nonpolymeric or branched entities
        self.assertRaises(TypeError, aheme.__call__, 1, 1)
        self.assertRaises(TypeError, asugar.__call__, 1, 1)
        samer = a(3, 4)
        otherr = a(2, 4)
        self.assertEqual(r, samer)
        self.assertEqual(hash(r), hash(samer))
        self.assertNotEqual(r, otherr)
        self.assertNotEqual(r, a)        # asym_range != asym
        self.assertNotEqual(r, e(3, 4))  # asym_range != entity_range
        self.assertNotEqual(r, e)        # asym_range != entity
        # Cannot create reversed range
        self.assertRaises(ValueError, a.__call__, 3, 1)
        # Cannot create out-of-range range
        self.assertRaises(IndexError, a.__call__, -3, 1)
        self.assertRaises(IndexError, a.__call__, 1, 10)

    def test_asym_segment(self):
        """Test AsymUnitSegment class"""
        e = ihm.Entity('AHCDAH')
        a = ihm.AsymUnit(e)
        seg = a.segment('AH--CD', 1, 4)
        self.assertEqual(seg.gapped_sequence, 'AH--CD')
        self.assertEqual(seg.seq_id_range, (1, 4))

    def test_auth_seq_id_offset(self):
        """Test auth_seq_id offset from seq_id"""
        e = ihm.Entity('AHCDAH')
        a = ihm.AsymUnit(e, auth_seq_id_map=5)
        self.assertEqual(a._get_auth_seq_id_ins_code(1), (6, None))

    def test_auth_seq_id_dict(self):
        """Test auth_seq_id dict map from seq_id"""
        e = ihm.Entity('AHCDAH')
        a = ihm.AsymUnit(e, auth_seq_id_map={1: 0, 2: (4, 'A')})
        self.assertEqual(a._get_auth_seq_id_ins_code(1), (0, None))
        self.assertEqual(a._get_auth_seq_id_ins_code(2), (4, 'A'))
        self.assertEqual(a._get_auth_seq_id_ins_code(3), (3, None))

    def test_auth_seq_id_list(self):
        """Test auth_seq_id list map from seq_id"""
        e = ihm.Entity('AHCDAH')
        a = ihm.AsymUnit(e, auth_seq_id_map=[None, 0, 4])
        self.assertEqual(a._get_auth_seq_id_ins_code(1), (0, None))
        self.assertEqual(a._get_auth_seq_id_ins_code(2), (4, None))
        self.assertEqual(a._get_auth_seq_id_ins_code(3), (3, None))

    def test_orig_auth_seq_id_none(self):
        """Test default orig_auth_seq_idm_map (None)"""
        e = ihm.Entity('AHCDAH')
        a = ihm.AsymUnit(e, auth_seq_id_map={1: 0, 2: (4, 'A')})
        self.assertIsNone(a.orig_auth_seq_id_map)
        self.assertEqual(a._get_pdb_auth_seq_id_ins_code(1), (0, 0, None))
        self.assertEqual(a._get_pdb_auth_seq_id_ins_code(2), (4, 4, 'A'))
        self.assertEqual(a._get_pdb_auth_seq_id_ins_code(3), (3, 3, None))

    def test_orig_auth_seq_id_dict(self):
        """Test orig_auth_seq_id_map as dict"""
        e = ihm.Entity('AHCDAH')
        a = ihm.AsymUnit(e, auth_seq_id_map={1: 0, 2: (4, 'A')},
                         orig_auth_seq_id_map={1: 5})
        self.assertEqual(a._get_pdb_auth_seq_id_ins_code(1), (0, 5, None))
        self.assertEqual(a._get_pdb_auth_seq_id_ins_code(2), (4, 4, 'A'))
        self.assertEqual(a._get_pdb_auth_seq_id_ins_code(3), (3, 3, None))

    def test_water_orig_auth_seq_id_none(self):
        """Test default water orig_auth_seq_id_map (None)"""
        water = ihm.Entity([ihm.WaterChemComp()])
        a = ihm.WaterAsymUnit(water, number=3,
                              auth_seq_id_map={1: 0, 2: (4, 'A')})
        self.assertIsNone(a.orig_auth_seq_id_map)
        self.assertEqual(a._get_pdb_auth_seq_id_ins_code(1), (0, 0, None))
        self.assertEqual(a._get_pdb_auth_seq_id_ins_code(2), (4, 4, 'A'))
        self.assertEqual(a._get_pdb_auth_seq_id_ins_code(3), (3, 3, None))

    def test_water_orig_auth_seq_id_dict(self):
        """Test water orig_auth_seq_id_map as dict"""
        water = ihm.Entity([ihm.WaterChemComp()])
        a = ihm.WaterAsymUnit(water, number=3,
                              auth_seq_id_map={1: 0, 2: (4, 'A')},
                              orig_auth_seq_id_map={1: 5})
        self.assertEqual(a._get_pdb_auth_seq_id_ins_code(1), (0, 5, None))
        self.assertEqual(a._get_pdb_auth_seq_id_ins_code(2), (4, 4, 'A'))
        self.assertEqual(a._get_pdb_auth_seq_id_ins_code(3), (3, 3, None))

    def test_assembly(self):
        """Test Assembly class"""
        e1 = ihm.Entity('AHCD')
        e2 = ihm.Entity('AHC')
        a = ihm.Assembly([e1, e2], name='foo', description='bar')
        self.assertEqual(a.name, 'foo')
        self.assertEqual(a.description, 'bar')

    def test_assembly_signature(self):
        """Test Assembly._signature method"""
        e1 = ihm.Entity('AHCD')
        a1 = ihm.AsymUnit(e1)
        e2 = ihm.Entity('AHC')
        a2 = ihm.AsymUnit(e2)
        enonpol = ihm.Entity([ihm.NonPolymerChemComp('HEM')],
                             description='heme')
        anonpol = ihm.AsymUnit(enonpol)
        asm = ihm.Assembly([a1, a2, anonpol], name='foo', description='bar')

        # Component order, name, description do not affect signature
        asm2 = ihm.Assembly([a2, a1, anonpol],
                            name='other', description='other')
        self.assertEqual(asm._signature(), asm2._signature())

        # Different components, different signatures
        asm2 = ihm.Assembly([a1, anonpol])
        self.assertNotEqual(asm._signature(), asm2._signature())

        # Different component ranges, different signatures
        asm2 = ihm.Assembly([a1, a2(1, 2), anonpol])
        self.assertNotEqual(asm._signature(), asm2._signature())

        # Same signature if ranges completely overlap
        asm2 = ihm.Assembly([a1, a2(1, 2), a2(3, 3), anonpol])
        self.assertEqual(asm._signature(), asm2._signature())

        # Assembly can contain bare entities or ranges
        asm2 = ihm.Assembly([e1, e1(1, 2)])
        self.assertIsNotNone(asm2._signature())

        # Incomplete assembly has a signature of None
        asm2 = ihm.Assembly([ihm.AsymUnit(None)])
        self.assertIsNone(asm2._signature())

    def test_remove_identical(self):
        """Test remove_identical function"""
        x = {}
        y = {}
        all_objs = ihm._remove_identical([x, x, y])
        # Order should be preserved, but only one x should be returned
        self.assertEqual(list(all_objs), [x, y])

    def test_all_model_groups(self):
        """Test _all_model_groups() method"""
        model_group1 = 'mg1'
        model_group2 = 'mg2'
        model_group3 = 'mg3'
        model_group4 = 'mg4'
        state1 = [model_group1, model_group2]
        state2 = [model_group2, model_group2]
        s = ihm.System()
        s.state_groups.append([state1, state2])

        proc = ihm.model.OrderedProcess("time steps")
        edge = ihm.model.ProcessEdge(model_group1, model_group2)
        step = ihm.model.ProcessStep([edge], "Linear reaction")
        proc.steps.append(step)
        s.ordered_processes.append(proc)

        e1 = ihm.model.Ensemble(model_group=model_group3, num_models=10,
                                post_process=None, name='cluster1',
                                clustering_method='Hierarchical',
                                clustering_feature='RMSD',
                                precision=4.2)
        ss1 = ihm.model.Subsample(name='foo', num_models=1)
        ss2 = ihm.model.Subsample(name='foo', num_models=1,
                                  model_group=model_group4)
        e1.subsamples.extend((ss1, ss2))
        s.ensembles.append(e1)
        # Ensemble without a model_group
        e2 = ihm.model.Ensemble(model_group=None, num_models=10,
                                post_process=None, name='cluster1',
                                clustering_method='Hierarchical',
                                clustering_feature='RMSD',
                                precision=4.2)
        s.ensembles.append(e2)

        mg = s._all_model_groups()
        # List may contain duplicates but only includes states
        self.assertEqual(list(mg), [model_group1, model_group2,
                                    model_group2, model_group2])

        mg = s._all_model_groups(only_in_states=False)
        # List contains all model groups
        self.assertEqual(list(mg), [model_group1, model_group2,
                                    model_group2, model_group2,
                                    model_group3, model_group4,
                                    model_group1, model_group2])

        model_group5 = 'mg5'
        model_group6 = 'mg6'
        model_group7 = 'mg7'
        state3 = [model_group5]
        state4 = [model_group6]
        state5 = [model_group7]
        mssc1 = ihm.multi_state_scheme.Connectivity(
            begin_state=state3,
            end_state=state4)
        mssc2 = ihm.multi_state_scheme.Connectivity(
            begin_state=state5)
        mssc3 = ihm.multi_state_scheme.Connectivity(
            begin_state=state3,
            end_state=state4)
        mss = ihm.multi_state_scheme.MultiStateScheme(
            name='mss',
            connectivities=[mssc1, mssc2, mssc3])
        s.multi_state_schemes.append(mss)
        mg = s._all_model_groups()
        self.assertEqual(list(mg), [model_group1, model_group2,
                                    model_group2, model_group2,
                                    model_group5, model_group6,
                                    model_group7])

    def test_all_models(self):
        """Test _all_models() method"""
        class MockModel:
            pass
        model1 = MockModel()
        model2 = MockModel()
        model_group1 = [model1, model2]
        model_group2 = [model1, model1]
        s = ihm.System()
        s.state_groups.append([[model_group1, model_group2]])
        ms = s._all_models()
        models = [model for group, model in ms]
        # duplicates should be filtered within groups, but not between groups
        self.assertEqual(models, [model1, model2, model1])

    def test_all_protocols(self):
        """Test _all_protocols() method"""
        class MockObject:
            pass
        model1 = MockObject()
        model2 = MockObject()
        model3 = MockObject()
        model_group1 = [model1, model2, model3]
        s = ihm.System()
        s.state_groups.append([[model_group1]])
        p1 = MockObject()
        p2 = MockObject()
        s.orphan_protocols.append(p1)
        model1.protocol = None
        model2.protocol = p2
        model3.protocol = p1
        # duplicates should be filtered globally
        self.assertEqual(list(s._all_protocols()), [p1, p2])

    def test_all_representations(self):
        """Test _all_representations() method"""
        class MockObject:
            pass
        model1 = MockObject()
        model2 = MockObject()
        model3 = MockObject()
        model_group1 = [model1, model2, model3]
        s = ihm.System()
        s.state_groups.append([[model_group1]])
        r1 = MockObject()
        r2 = MockObject()
        s.orphan_representations.append(r1)
        model1.representation = None
        model2.representation = r2
        model3.representation = r1
        # duplicates should be filtered globally
        self.assertEqual(list(s._all_representations()), [r1, r2])

    def test_all_assemblies(self):
        """Test _all_assemblies() method"""
        class MockObject:
            pass
        model1 = MockObject()
        model2 = MockObject()
        model_group1 = [model1, model2]
        s = ihm.System()
        s.state_groups.append([[model_group1]])
        asmb1 = MockObject()
        asmb2 = MockObject()
        s.orphan_assemblies.append(asmb1)
        model1.assembly = None
        model1.protocol = None
        model2.assembly = asmb2
        step = MockObject()
        step.assembly = asmb1
        prot = MockObject()
        prot.steps = [step]

        analysis1 = MockObject()
        astep1 = MockObject()
        astep1.assembly = asmb2
        analysis1.steps = [astep1]
        prot.analyses = [analysis1]

        model2.protocol = prot
        rsr1 = MockObject()
        rsr1.assembly = asmb2
        rsr2 = MockObject()
        rsr2.assembly = None
        s.restraints.extend((rsr1, rsr2))
        # duplicates should be present; complete assembly is always first
        self.assertEqual(list(s._all_assemblies()),
                         [s.complete_assembly, asmb1, asmb2, asmb1,
                          asmb2, asmb2])

    def test_all_citations(self):
        """Test _all_citations() method"""
        class MockObject:
            pass

        c1 = ihm.Citation(title='Test paper', journal='J Mol Biol',
                          volume=45, page_range=(1, 20), year=2016,
                          authors=['Smith A', 'Jones B'],
                          doi='10.2345/S1384107697000225',
                          pmid='1234')
        c2 = ihm.Citation(title='Test paper', journal='J Mol Biol',
                          volume=45, page_range=(1, 20), year=2016,
                          authors=['Smith A', 'Jones B'],
                          doi='1.2.3.4',
                          pmid='1234')
        c3 = ihm.Citation(title='Test paper2', journal='J Mol Biol2',
                          volume=46, page_range=(1, 20), year=2017,
                          authors=['Smith A', 'Jones B'],
                          doi='5.6.7.8',
                          pmid='5678')
        rsr1 = MockObject()  # Not a 3dem restraint
        rsr2 = MockObject()  # 3dem but with no provided citation
        rsr2.fitting_method_citation_id = None
        rsr3 = MockObject()
        rsr2.fitting_method_citation_id = c1

        s1 = ihm.Software(name='test', classification='test code',
                          description='Some test program',
                          version=1, location='http://test.org')
        s2 = ihm.Software(name='test', classification='test code',
                          description='Some test program',
                          version=1, location='http://test.org',
                          citation=c3)

        s = ihm.System()
        s.restraints.extend((rsr1, rsr2, rsr3))
        s.citations.extend((c2, c2))
        s.software.extend((s1, s2))
        # duplicates should be filtered globally
        self.assertEqual(list(s._all_citations()), [c2, c3, c1])

    def test_all_software(self):
        """Test _all_software() method"""
        class MockObject:
            pass

        s1 = ihm.Software(name='test', classification='test code',
                          description='Some test program',
                          version=1, location='http://test.org')
        s2 = ihm.Software(name='foo', classification='test code',
                          description='Other test program',
                          location='http://test2.org')

        sm1 = MockObject()
        sm1.software = None
        sm2 = MockObject()
        sm2.software = s1

        s = ihm.System()
        s.orphan_starting_models.extend((sm1, sm2))
        s.software.extend((s2, s2))

        step1 = MockObject()
        step2 = MockObject()
        step1.software = None
        step2.software = s2
        protocol1 = MockObject()
        protocol1.steps = [step1, step2]
        analysis1 = MockObject()
        astep1 = MockObject()
        astep1.software = s2
        analysis1.steps = [astep1]
        protocol1.analyses = [analysis1]
        s.orphan_protocols.append(protocol1)

        r1 = MockObject()
        r2 = MockObject()
        r3 = MockObject()
        r2.software = None
        r3.software = s1
        s.restraints.extend((r1, r2, r3))

        # duplicates are kept
        self.assertEqual(list(s._all_software()), [s2, s2, s1, s2, s2, s1])

    def test_all_dataset_groups(self):
        """Test _all_dataset_groups() method"""
        class MockObject:
            pass
        dg1 = MockObject()
        dg2 = MockObject()
        s = ihm.System()
        s.orphan_dataset_groups.append(dg1)
        step1 = MockObject()
        step2 = MockObject()
        step3 = MockObject()
        step1.dataset_group = None
        step2.dataset_group = dg2
        step3.dataset_group = dg1
        protocol1 = MockObject()
        protocol1.steps = [step1, step2, step3]
        analysis1 = MockObject()
        astep1 = MockObject()
        astep1.dataset_group = dg2
        analysis1.steps = [astep1]
        protocol1.analyses = [analysis1]
        s.orphan_protocols.append(protocol1)
        # duplicates should not be filtered
        self.assertEqual(list(s._all_dataset_groups()), [dg1, dg2, dg1, dg2])

    def test_all_locations(self):
        """Test _all_locations() method"""
        class MockObject:
            pass

        class MockDataset:
            parents = []
        loc1 = MockObject()
        loc2 = MockObject()
        loc3 = MockObject()
        loc4 = MockObject()

        s = ihm.System()
        dataset1 = MockDataset()
        dataset2 = MockDataset()
        dataset2.location = None
        dataset3 = MockDataset()
        dataset3.location = loc1

        s.locations.append(loc1)
        s.orphan_datasets.extend((dataset1, dataset2, dataset3))

        ensemble = MockObject()
        ensemble.file = loc2
        density = MockObject()
        density.file = loc1
        ss1 = MockObject()
        ss1.file = None
        ss2 = MockObject()
        ss2.file = loc4
        ensemble.densities = [density]
        ensemble.subsamples = [ss1, ss2]

        ensemble2 = MockObject()
        ensemble2.file = None
        ensemble2.densities = []
        ensemble2.subsamples = []
        s.ensembles.extend((ensemble, ensemble2))

        start_model = MockObject()
        start_model.dataset = None
        start_model.script_file = loc2
        template = MockObject()
        template.dataset = None
        template.alignment_file = loc3
        start_model.templates = [template]
        s.orphan_starting_models.append(start_model)

        step1 = MockObject()
        step2 = MockObject()
        step1.dataset_group = None
        step2.dataset_group = None
        step1.script_file = None
        step2.script_file = loc2
        protocol1 = MockObject()
        protocol1.steps = [step1, step2]
        analysis1 = MockObject()
        astep1 = MockObject()
        astep1.dataset_group = None
        astep1.script_file = loc2
        analysis1.steps = [astep1]
        protocol1.analyses = [analysis1]
        s.orphan_protocols.append(protocol1)

        # duplicates should not be filtered
        self.assertEqual(list(s._all_locations()), [loc1, loc1, loc2, loc4,
                                                    loc1, loc2, loc3,
                                                    loc2, loc2])

    def test_all_datasets(self):
        """Test _all_datasets() method"""
        class MockObject:
            pass

        class MockDataset:
            parents = []

        s = ihm.System()
        d1 = MockDataset()
        d2 = MockDataset()
        d3 = MockDataset()
        d4 = MockDataset()

        s.orphan_datasets.append(d1)

        dg1 = [d2]
        s.orphan_dataset_groups.append(dg1)

        start_model1 = MockObject()
        start_model1.dataset = None

        start_model2 = MockObject()
        start_model2.dataset = d3

        template = MockObject()
        template.dataset = None
        start_model1.templates = [template]
        start_model2.templates = []
        s.orphan_starting_models.extend((start_model1, start_model2))

        rsr1 = MockObject()
        rsr1.dataset = d4
        d4.parents = [d2]
        # Handle parent being a TransformedDataset
        trand = MockObject()
        trand.transform = None
        trand.dataset = d1
        d2.parents = [trand]
        d1.parents = d3.parents = []
        s.restraints.append(rsr1)

        # duplicates should not be filtered
        self.assertEqual(list(s._all_datasets()), [d1, d1, d2, d3, d1, d2, d4])

    def test_all_starting_models(self):
        """Test _all_starting_models() method"""
        class MockObject:
            pass

        s = ihm.System()
        sm1 = MockObject()
        sm2 = MockObject()
        s.orphan_starting_models.append(sm1)
        rep = ihm.representation.Representation()
        seg1 = ihm.representation.Segment()
        seg1.starting_model = None
        seg2 = ihm.representation.Segment()
        seg2.starting_model = sm2
        seg3 = ihm.representation.Segment()
        seg3.starting_model = sm2
        rep.extend((seg1, seg2, seg3))
        s.orphan_representations.append(rep)
        # duplicates should be filtered
        self.assertEqual(list(s._all_starting_models()), [sm1, sm2])

    def test_all_geometric_objects(self):
        """Test _all_geometric_objects() method"""
        class MockObject:
            pass

        geom1 = MockObject()
        geom2 = MockObject()

        s = ihm.System()
        r1 = MockObject()
        r2 = MockObject()
        r2.geometric_object = None
        r3 = MockObject()
        r3.geometric_object = geom1

        s.orphan_geometric_objects.extend((geom1, geom2))
        s.restraints.extend((r1, r2, r3))

        # duplicates should not be filtered
        self.assertEqual(list(s._all_geometric_objects()),
                         [geom1, geom2, geom1])

    def test_all_features(self):
        """Test _all_features() method"""
        class MockObject:
            pass

        f1 = MockObject()
        f2 = MockObject()

        s = ihm.System()
        r1 = MockObject()
        r2 = MockObject()
        r2._all_features = (None,)
        r3 = MockObject()
        r3._all_features = (f1,)

        s.orphan_features.extend((f1, f2))
        s.restraints.extend((r1, r2, r3))

        # duplicates should not be filtered
        self.assertEqual(list(s._all_features()), [f1, f2, f1])

    def test_all_pseudo_sites(self):
        """Test _all_pseudo_sites() method"""
        class MockObject:
            pass

        s1 = MockObject()
        s2 = MockObject()

        r1 = MockObject()
        xl = MockObject()
        ps = MockObject()
        ps.site = s2
        xl.pseudo1 = [ps]
        xl.pseudo2 = None
        r1.cross_links = [xl]

        r2 = MockObject()
        xl = MockObject()
        xl.pseudo1 = None
        ps = MockObject()
        ps.site = s1
        xl.pseudo2 = [ps]
        r2.cross_links = [xl]

        s = ihm.System()
        s.orphan_pseudo_sites.extend((s1, s2))
        s.restraints.extend((r1, r2))

        f1 = MockObject()
        f1.site = s2
        s.orphan_features.append(f1)

        # duplicates should not be filtered
        self.assertEqual(list(s._all_pseudo_sites()), [s1, s2, s2, s1, s2])

    def test_all_chem_descriptors(self):
        """Test _all_chem_descriptors() method"""
        class MockObject:
            pass

        d1 = ihm.ChemDescriptor("d1")
        d2 = ihm.ChemDescriptor("d2")
        d3 = ihm.ChemDescriptor("d3")
        d4 = ihm.ChemDescriptor("d4")

        s = ihm.System()
        f = ihm.flr.FLRData()
        s.flr_data.append(f)
        r1 = MockObject()
        r2 = MockObject()
        r2.linker = d3
        s.restraints.extend((r1, r2))

        r2.feature = None
        s.orphan_chem_descriptors.extend((d1, d2, d1))

        # FLR chemical descriptors
        conj = ihm.flr.PolyProbeConjugate(
            sample_probe=None, chem_descriptor=d4,
            ambiguous_stoichiometry=False)
        f.poly_probe_conjugates.append(conj)

        # duplicates should not be filtered
        self.assertEqual(list(s._all_chem_descriptors()), [d1, d2, d1, d3, d4])

    def test_all_entity_ranges(self):
        """Test _all_entity_ranges() method"""
        class MockObject:
            pass

        s = ihm.System()
        e1 = ihm.Entity('AHCD', description='foo')
        a1 = ihm.AsymUnit(e1)
        s.entities.append(e1)
        s.asym_units.append(a1)
        e1rng = e1(1, 3)
        a1rng = a1(1, 2)
        a1rng2 = a1(3, 4)

        sm1 = MockObject()
        sm1.asym_unit = e1rng
        s.orphan_starting_models.append(sm1)

        rep = ihm.representation.Representation()
        seg1 = ihm.representation.Segment()
        seg1.starting_model = None
        seg1.asym_unit = a1
        rep.append(seg1)
        s.orphan_representations.append(rep)

        # Ranges listed in ResidueFeature should not be included
        # in _all_entity_ranges()
        s.orphan_features.append(ihm.restraint.ResidueFeature([a1rng2]))

        asmb1 = ihm.Assembly([e1, a1])
        s.orphan_assemblies.append(asmb1)

        ensemble = MockObject()
        density = MockObject()
        density.asym_unit = a1rng
        ensemble.densities = [density]
        s.ensembles.append(ensemble)

        # duplicates should not be filtered
        self.assertEqual(list(s._all_entity_ranges()),
                         [e1rng, a1, e1, a1, a1rng])

    def test_all_multi_state_schemes(self):
        """Test _all_multi_state_schemes() method"""
        class MockObject:
            pass

        s = ihm.System()
        m1 = MockObject()
        m2 = MockObject()
        m3 = MockObject()
        s.multi_state_schemes.append(m1)
        s.multi_state_schemes.append(m2)
        s.multi_state_schemes.append(m3)

        self.assertEqual(list(s._all_multi_state_schemes()),
                         [m1, m2, m3])

    def test_all_multi_state_scheme_connectivities(self):
        """Test _all_multi_state_scheme_connectivities() method"""
        class MockObject:
            pass

        s = ihm.System()
        # Multi-state schemes
        mss1 = ihm.multi_state_scheme.MultiStateScheme('mss1')
        mss2 = ihm.multi_state_scheme.MultiStateScheme('mss2')
        # States
        s1 = MockObject()
        s2 = MockObject()
        s3 = MockObject()
        # Connectivities
        c1 = ihm.multi_state_scheme.Connectivity(s1)
        c2 = ihm.multi_state_scheme.Connectivity(s2)
        c3 = ihm.multi_state_scheme.Connectivity(s3)
        mss1.add_connectivity(c1)
        mss1.add_connectivity(c2)
        mss2.add_connectivity(c1)
        mss2.add_connectivity(c3)
        s.multi_state_schemes.append(mss1)
        s.multi_state_schemes.append(mss2)
        # Duplicates are kept
        self.assertEqual(list(s._all_multi_state_scheme_connectivities()),
                         [c1, c2, c1, c3])

    def test_all_kinetic_rates(self):
        """Test _all_kinetic_rates() method"""
        class MockObject:
            pass

        s = ihm.System()
        # Multi-state schemes
        mss1 = ihm.multi_state_scheme.MultiStateScheme('mss1')
        mss2 = ihm.multi_state_scheme.MultiStateScheme('mss2')
        # States
        s1 = MockObject()
        s2 = MockObject()
        s3 = MockObject()
        # Kinetic rates
        k1 = MockObject()
        k2 = MockObject()
        k3 = MockObject()

        # Connectivities
        c1 = ihm.multi_state_scheme.Connectivity(
            begin_state=s1,
            kinetic_rate=k1)
        c2 = ihm.multi_state_scheme.Connectivity(
            begin_state=s2,
            kinetic_rate=k2)
        c3 = ihm.multi_state_scheme.Connectivity(
            begin_state=s3,
            kinetic_rate=k3)
        c4 = ihm.multi_state_scheme.Connectivity(
            begin_state=s3,
            kinetic_rate=None)

        mss1.add_connectivity(c1)
        mss1.add_connectivity(c2)
        mss2.add_connectivity(c1)
        mss2.add_connectivity(c3)
        mss2.add_connectivity(c4)
        s.multi_state_schemes.append(mss1)
        s.multi_state_schemes.append(mss2)

        # Does not contain duplicates
        self.assertEqual(list(s._all_kinetic_rates()),
                         [k1, k2, k3])

        # From kinetic_rate_fret_analysis_connections in FLRData
        k4 = MockObject()
        kfc = MockObject()
        kfc.kinetic_rate = k4
        f = ihm.flr.FLRData()
        f.kinetic_rate_fret_analysis_connections.append(kfc)
        s.flr_data.append(f)
        # Does not contain duplicates
        self.assertEqual(list(s._all_kinetic_rates()),
                         [k1, k2, k3, k4])

    def test_all_relaxation_times(self):
        """Test _all_relaxation_times() method"""
        class MockObject:
            pass
        s = ihm.System()
        # Multi-state schemes
        mss1 = ihm.multi_state_scheme.MultiStateScheme('mss1')
        mss2 = ihm.multi_state_scheme.MultiStateScheme('mss2')
        # States
        s1 = MockObject()
        s2 = MockObject()
        s3 = MockObject()
        # Kinetic rates
        r1 = MockObject()
        r2 = MockObject()
        r3 = MockObject()
        r4 = MockObject()
        r5 = MockObject()

        # Connectivities
        c1 = ihm.multi_state_scheme.Connectivity(
            begin_state=s1,
            relaxation_time=r1)
        c2 = ihm.multi_state_scheme.Connectivity(
            begin_state=s2,
            relaxation_time=r2)
        c3 = ihm.multi_state_scheme.Connectivity(
            begin_state=s3,
            relaxation_time=r3)
        c4 = ihm.multi_state_scheme.Connectivity(
            begin_state=s3,
            relaxation_time=None,
            kinetic_rate='rate'
        )

        mss1.add_relaxation_time(r4)
        mss2.add_relaxation_time(r5)

        mss1.add_connectivity(c1)
        mss1.add_connectivity(c2)
        mss2.add_connectivity(c1)
        mss2.add_connectivity(c3)
        mss2.add_connectivity(c4)
        s.multi_state_schemes.append(mss1)
        s.multi_state_schemes.append(mss2)
        # Does not contain duplicates
        self.assertEqual(list(s._all_relaxation_times()),
                         [r4, r5, r1, r2, r3])

        # From relaxation_time_fret_analysis_connections in FLRData
        r6 = MockObject()
        rfc = MockObject()
        rfc.relaxation_time = r6
        f = ihm.flr.FLRData()
        f.relaxation_time_fret_analysis_connections.append(rfc)
        s.flr_data.append(f)
        # Does not contain duplicates
        self.assertEqual(list(s._all_relaxation_times()),
                         [r4, r5, r1, r2, r3, r6])

    def test_update_locations_in_repositories(self):
        """Test update_locations_in_repositories() method"""
        s = ihm.System()
        loc = ihm.location.InputFileLocation(path='foo', repo='bar')
        s.locations.append(loc)
        r = ihm.location.Repository(doi='foo', root='..')
        s.update_locations_in_repositories([r])

    def test_unknown(self):
        """Test the 'unknown' special object"""
        u = ihm.unknown
        self.assertEqual(str(u), '?')
        self.assertEqual(repr(u), '?')
        # Should only be equal to itself
        self.assertEqual(u, u)
        self.assertLessEqual(u, u)
        self.assertGreaterEqual(u, u)
        self.assertNotEqual(u, '?')
        self.assertNotEqual(u, None)
        self.assertFalse(u < u)
        self.assertFalse(u > u)
        # Should act like False
        self.assertFalse(u)

    def test_branch_descriptor(self):
        """Test the BranchDescriptor class"""
        bd = ihm.BranchDescriptor(text='foo', type='bar', program='baz',
                                  program_version="1.0")
        self.assertEqual(bd.text, 'foo')
        self.assertEqual(bd.type, 'bar')
        self.assertEqual(bd.program, 'baz')
        self.assertEqual(bd.program_version, '1.0')

    def test_branch_link(self):
        """Test the BranchLink class"""
        lnk = ihm.BranchLink(num1=1, atom_id1='CA', leaving_atom_id1='H1',
                             num2=2, atom_id2='N', leaving_atom_id2='H2',
                             order='sing', details='foo')
        self.assertEqual(lnk.num1, 1)
        self.assertEqual(lnk.atom_id1, 'CA')
        self.assertEqual(lnk.leaving_atom_id1, 'H1')
        self.assertEqual(lnk.num2, 2)
        self.assertEqual(lnk.atom_id2, 'N')
        self.assertEqual(lnk.leaving_atom_id2, 'H2')
        self.assertEqual(lnk.order, 'sing')
        self.assertEqual(lnk.details, 'foo')

    def test_data_usage(self):
        """Test DataUsage classes"""
        d = ihm.DataUsage("foo", name="fooname", url="foourl")
        d = ihm.License("foo", name="fooname", url="foourl")
        self.assertEqual(d.type, "license")
        d = ihm.Disclaimer("foo", name="fooname", url="foourl")
        self.assertEqual(d.type, "disclaimer")

    def test_get_representative_model(self):
        """Test get_representative_model()"""
        s = ihm.System()
        # No models should raise an error
        self.assertRaises(ValueError, s.get_representative_model)

        e = ihm.Entity('AHC')
        a1 = ihm.AsymUnit(e, 'foo')
        a2 = ihm.AsymUnit(e, 'bar')
        s.entities.append(e)
        s.asym_units.extend((a1, a2))
        s1 = ihm.representation.AtomicSegment(
            a1, starting_model=None, rigid=True)
        s2 = ihm.representation.AtomicSegment(
            a2, starting_model=None, rigid=True)
        m1 = ihm.model.Model(assembly=None, protocol=None,
                             representation=[s1])
        m2 = ihm.model.Model(assembly=None, protocol=None,
                             representation=[s1, s2])
        mg = ihm.model.ModelGroup((m1, m2))
        state = ihm.model.State([mg])
        s.state_groups.append(ihm.model.StateGroup([state]))

        # m2 contains two chains to m1's one, so it should be selected
        # by default (as an auto-generated model)
        r = s.get_representative_model()
        self.assertIs(r.model, m2)
        self.assertEqual(r.selection_criteria, 'auto')

        # If we explicitly denote m1 as the representative, it should
        # be returned instead
        mr = ihm.model.ModelRepresentative(m1, "medoid")
        mg.representatives.append(mr)
        self.assertIs(s.get_representative_model(), mr)


if __name__ == '__main__':
    unittest.main()
