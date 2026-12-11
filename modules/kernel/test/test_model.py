import IMP
import IMP.test
import io
import random
import IMP.core
import pickle
try:
    import jax
except ImportError:
    jax = None


class DummyRestraint(IMP.Restraint):

    """Dummy do-nothing restraint"""

    def __init__(self, m, ps=[], cs=[], name="DummyRestraint %1%"):
        super().__init__(m, name)
        self.ps = ps
        self.cs = cs

    def unprotected_evaluate(self, accum):
        return 0.

    def get_version_info(self):
        return IMP.get_module_version_info()

    def do_get_inputs(self):
        return self.ps + self.cs


class CustomError(Exception):
    pass


class FailingRestraint(IMP.Restraint):

    """Restraint that fails in evaluate"""

    def __init__(self, m):
        super().__init__(m, "FailingRestraint %1%")

    def unprotected_evaluate(self, accum):
        raise CustomError("Custom error message")

    def get_version_info(self):
        return IMP.get_module_version_info()

    def do_get_inputs(self):
        return []


class DummyScoreState(IMP.ScoreState):

    """Dummy do-nothing score state"""

    def __init__(self, m, ips=[], ics=[], ops=[], ocs=[],
                 name="DummyScoreState%1%"):
        super().__init__(m, name)
        self.ips = ips
        self.ics = ics
        self.ops = ops
        self.ocs = ocs
        self.updated = False

    def do_before_evaluate(self):
        IMP.add_to_log(
            IMP.TERSE,
            "Updating dummy " + self.get_name() + "\n")
        self.updated = True

    def do_after_evaluate(self, da):
        self.updated = True

    def do_get_inputs(self):
        return self.ips + self.ics

    def do_get_outputs(self):
        return self.ops + self.ocs


class ClassScoreState(IMP.ScoreState):

    """Score state that shows the filehandle class"""

    def __init__(self, m):
        super().__init__(m, "ClassScoreState%1%")

    def update(self):
        pass

    def do_show(self, fh):
        fh.write(str(fh.__class__))
        fh.write("; ")

    def get_type_name(self):
        return "ScoreStateTest"

    def get_version_info(self):
        return IMP.get_module_version_info()

    def do_get_inputs(self):
        return []

    def do_get_outputs(self):
        return []


class Tests(IMP.test.TestCase):

    def test_state_show(self):
        """Test score state show method"""
        m = IMP.Model("score state show")
        IMP.set_log_level(IMP.VERBOSE)
        s = ClassScoreState(m)
        sio = io.BytesIO()
        s.show(sio)
        m.add_score_state(s)
        for s in m.get_score_states():
            s.show(sio)
        # Output should work for a direct call (in which the filehandle is
        # just the Python file-like object) or via a C++ proxy (in which case
        # the filehandle is a std::ostream adapter)
        self.assertGreater(len(sio.getvalue()), 0)

    def test_score_state(self):
        """Check score state methods"""
        m = IMP.Model("score state model")
        IMP.set_log_level(IMP.VERBOSE)
        # self.assertRaises(IndexError, m.get_score_state,
        #                  0);
        s = DummyScoreState(m)
        m.add_score_state(s)
        news = m.get_score_state(0)
        self.assertIsInstance(news, IMP.ScoreState)
        # self.assertRaises(IndexError, m.get_score_state,
        #                  1);
        for s in m.get_score_states():
            s.show()
        dg = IMP.get_dependency_graph(m)

    def test_show(self):
        """Check Model.show() method"""
        class BrokenFile:

            def write(self, str):
                raise NotImplementedError()
        m = IMP.Model("model show")
        IMP.set_log_level(IMP.VERBOSE)
        self.assertRaises(NotImplementedError, m.show, BrokenFile())
        self.assertRaises(AttributeError, m.show, None)
        s = io.BytesIO()
        m.show(s)
        self.assertGreater(len(s.getvalue()), 0)

    def test_refcount_director_score_state(self):
        """Refcounting should prevent director ScoreStates from being deleted"""
        dirchk = IMP.test.DirectorObjectChecker(self)
        m = IMP.Model("ref counting score states")
        IMP.set_log_level(IMP.VERBOSE)
        s = DummyScoreState(m)
        s.python_member = 'test string'
        m.add_score_state(s)
        # Since C++ now holds a reference to s, it should be safe to delete the
        # Python object (director objects should not be freed while C++ holds
        # a reference)
        del s
        news = m.get_score_state(0)
        self.assertEqual(news.python_member, 'test string')
        # Make sure we kept a reference somewhere to this director object
        dirchk.assert_number(1)
        # Cleanup should touch nothing as long as we have Python reference news
        dirchk.assert_number(1)
        del news
        # Should also touch nothing as long as we have C++ references (from m)
        dirchk.assert_number(1)
        del m
        # No refs remain, so make sure all director objects are cleaned up
        dirchk.assert_number(0)

    def test_director_python_exceptions(self):
        """Check that exceptions raised in directors are handled"""
        with IMP.SetNumberOfThreads(1):
            m = IMP.Model("director exceptions")
            IMP.set_log_level(IMP.VERBOSE)
            r = FailingRestraint(m)
            self.assertRaises(CustomError, r.evaluate, False)
        # print "done"

    def test_temp_restraints(self):
        """Check free restraint methods"""
        m = IMP.Model("free restraint methods")
        IMP.set_log_level(IMP.VERBOSE)
        r = DummyRestraint(m)
        r.set_name("dummy")
        print(r.evaluate(False))
        del r

    def test_refcount_director_restraints(self):
        """Refcounting should prevent director Restraints from being deleted"""
        dirchk = IMP.test.DirectorObjectChecker(self)
        m = IMP.Model("ref count dir restraints")
        rs = IMP.RestraintSet(m)
        IMP.set_log_level(IMP.VERBOSE)
        r = DummyRestraint(m)
        r.python_member = 'test string'
        rs.add_restraint(r)
        # Since C++ now holds a reference to r, it should be safe to delete the
        # Python object (director objects should not be freed while C++ holds
        # a reference)
        del r
        newr = rs.get_restraint(0)
        self.assertEqual(newr.python_member, 'test string')
        # Make sure that all director objects are cleaned up
        dirchk.assert_number(1)
        del newr, m, rs
        dirchk.assert_number(0)

    def test_particles(self):
        """Check particle methods"""
        m = IMP.Model("particle methods")
        IMP.set_log_level(IMP.VERBOSE)
        p = IMP.Particle(m)
        self.assertEqual(len(m.get_particle_indexes()), 1)

    def _select(self, ps, n):
        ret = []
        for i in range(0, n):
            ret.append(random.choice(ps))
        return ret

    def test_ranges(self):
        """Test float attribute ranges"""
        m = IMP.Model("float ranges")
        IMP.set_log_level(IMP.VERBOSE)
        ps = [IMP.Particle(m) for i in range(0, 2)]
        for k in [IMP.FloatKey(0), IMP.FloatKey(4), IMP.FloatKey(7)]:
            ps[0].add_attribute(k, k.get_index())
            ps[1].add_attribute(k, k.get_index() + 1)
            rg = IMP._get_range(m, k)
            self.assertEqual(rg[0], k.get_index())
            self.assertEqual(rg[1], k.get_index() + 1)

    def test_dependencies(self):
        """Check dependencies with restraints and score states"""
        IMP.set_log_level(IMP.VERBOSE)
        m = IMP.Model("dependencies")
        ps = [IMP.Particle(m) for i in range(0, 20)]
        cs = [DummyScoreState(m, ips=self._select(ps[:5], 2),
                              ops=self._select(ps[5:], 2),
                              name="BSS%1%")
              for i in range(5)] +\
            [DummyScoreState(m, ops=self._select(ps[:5], 2),
                             ips=[], name="ASS%1%")
             for i in range(5)]
        for c in cs:
            m.add_score_state(c)
        rs = [DummyRestraint(m, ps=self._select(ps, 4), name="R%1%")
              for i in range(5)]
        for r in rs:
            r.set_was_used(True)
        selected = self._select(rs, 4)
        rss = IMP.RestraintSet(selected, 1.0)
        sf = rss.create_scoring_function()

        dg = IMP.get_dependency_graph(m)
        IMP.show_graphviz(dg)

        # test is broken
        return
        required = []
        for r in selected:
            inputs = r.get_inputs()
            for i in inputs:
                for j in cs:
                    if i in j.get_outputs():
                        required.append(j)
        required = sorted(set(required))
        print(required)
        sf.set_has_required_score_states(True)
        found = sorted(sf.get_required_score_states())
        self.assertEqual(required, found)
        sf.evaluate(False)
        for s in cs:
            print(s.get_name())
            self.assertEqual(s.updated, s in required)
            # IMP.show_graphviz(rdg)
        for p in ps:
            p.set_has_required_score_states(True)

    def test_save_restore_dependencies(self):
        """Test save_dependencies() and restore_dependencies()"""
        m = IMP.Model()
        # No dependencies yet
        self.assertEqual(m.get_dependencies_updated(), 0)
        m.save_dependencies()
        p2 = IMP.Particle(m)
        # Adding p2 should update the dependency graph
        self.assertEqual(m.get_dependencies_updated(), 1)
        m.remove_particle(p2)
        m.restore_dependencies()
        # Should be back to "no dependencies" state after restore
        self.assertEqual(m.get_dependencies_updated(), 0)

    def test_save_restore_dependencies_bad(self):
        """Test save/restore_dependencies() with incorrect state"""
        m = IMP.Model()
        m.save_dependencies()
        p2 = IMP.Particle(m)
        # Cannot restore dependencies since graph does not match original
        # (as p2 was added)
        self.assertRaisesInternalException(m.restore_dependencies)

    def test_unique_id(self):
        """Each Model should get a unique ID"""
        m1 = IMP.Model()
        m2 = IMP.Model()
        self.assertNotEqual(m1.get_unique_id(), m2.get_unique_id())
        self.assertIsInstance(m1.get_unique_id(), int)

        m1id = m1.get_unique_id()
        self.assertEqual(IMP.Model.get_by_unique_id(m1id), m1)
        del m1
        self.assertIsNone(IMP.Model.get_by_unique_id(m1id))

    def test_unique_id_duplication(self):
        """Duplicating a Model should not duplicate the unique ID"""
        m1 = IMP.Model()
        m1_orig_id = m1.get_unique_id()
        # Duplicate m1 via pickle
        dump = pickle.dumps(m1)
        m2 = pickle.loads(dump)

        # New model (m2) should keep the ID; old model should get a new one
        self.assertEqual(m2.get_unique_id(), m1_orig_id)
        self.assertNotEqual(m1.get_unique_id(), m1_orig_id)

    def test_serialize_object(self):
        """Check that Object properties are (de-)serialized"""
        m = IMP.Model("test model")

        dump = pickle.dumps(m)
        m2 = pickle.loads(dump)
        self.assertEqual(m2.get_name(), "test model")

    def test_serialize_int_attributes(self):
        """Check that Model int attributes are (de-)serialized"""
        m = IMP.Model()
        ik = IMP.IntKey("hi")
        p = IMP.Particle(m)
        m.add_attribute(ik, p.get_index(), 42)

        dump = pickle.dumps(m)
        m2 = pickle.loads(dump)
        self.assertEqual(m2.get_attribute(ik, p.get_index()), 42)

    def test_serialize_sparse_int_attributes(self):
        """Check that Model sparse int attributes are (de-)serialized"""
        m = IMP.Model()
        ik = IMP.SparseIntKey("hi")
        p = IMP.Particle(m)
        m.add_attribute(ik, p.get_index(), 42)

        dump = pickle.dumps(m)
        m2 = pickle.loads(dump)
        self.assertEqual(m2.get_attribute(ik, p.get_index()), 42)

    def test_serialize_ints_attributes(self):
        """Check that Model ints attributes are (de-)serialized"""
        m = IMP.Model()
        ik = IMP.IntsKey("hi")
        p = IMP.Particle(m)
        m.add_attribute(ik, p.get_index(), [1, 2, 42])

        dump = pickle.dumps(m)
        m2 = pickle.loads(dump)
        self.assertEqual(list(m2.get_attribute(ik, p.get_index())), [1, 2, 42])

    def test_serialize_cache_int_attributes(self):
        """Check that Model cache int attributes are (de-)serialized"""
        m = IMP.Model()
        ik = IMP.IntKey("hi")
        p = IMP.Particle(m)
        m.add_cache_attribute(ik, p.get_index(), 42)

        dump = pickle.dumps(m)
        m2 = pickle.loads(dump)
        self.assertEqual(m2.get_attribute(ik, p.get_index()), 42)

    def test_serialize_float_attributes(self):
        """Check that Model float attributes are (de-)serialized"""
        m = IMP.Model()
        fk = IMP.FloatKey("hi")
        p = IMP.Particle(m)
        m.add_attribute(fk, p.get_index(), 5.4)

        dump = pickle.dumps(m)
        m2 = pickle.loads(dump)
        self.assertAlmostEqual(m2.get_attribute(fk, p.get_index()), 5.4,
                               delta=0.1)

    def test_serialize_float_attributes_sets(self):
        """Check that multiple sets of float attributes are (de-)serialized"""
        m = IMP.Model()
        fk = IMP.FloatKey("hi")
        p = IMP.Particle(m)
        m.add_attribute(fk, p.get_index(), 5.4)
        m.set_number_of_attribute_sets(fk, 2)
        m.set_active_attribute_set(fk, 1)
        m.add_attribute(fk, p.get_index(), 9.9)

        dump = pickle.dumps(m)
        m2 = pickle.loads(dump)
        self.assertEqual(m2.get_number_of_attribute_sets(fk), 2)
        self.assertAlmostEqual(m2.get_attribute(fk, p.get_index()), 9.9,
                               delta=0.1)
        m2.set_active_attribute_set(fk, 0)
        self.assertAlmostEqual(m2.get_attribute(fk, p.get_index()), 5.4,
                               delta=0.1)

    def test_serialize_sparse_float_attributes(self):
        """Check that Model sparse float attributes are (de-)serialized"""
        m = IMP.Model()
        fk = IMP.SparseFloatKey("hi")
        p = IMP.Particle(m)
        m.add_attribute(fk, p.get_index(), 5.4)

        dump = pickle.dumps(m)
        m2 = pickle.loads(dump)
        self.assertAlmostEqual(m2.get_attribute(fk, p.get_index()), 5.4,
                               delta=0.1)

    def test_serialize_floats_attributes(self):
        """Check that Model floats attributes are (de-)serialized"""
        m = IMP.Model()
        fk = IMP.FloatsKey("hi")
        p = IMP.Particle(m)
        m.add_attribute(fk, p.get_index(), [1.0, 3.2, 5.4])

        dump = pickle.dumps(m)
        m2 = pickle.loads(dump)
        att = list(m2.get_attribute(fk, p.get_index()))
        self.assertEqual(len(att), 3)
        self.assertAlmostEqual(att[0], 1.0, delta=0.1)
        self.assertAlmostEqual(att[1], 3.2, delta=0.1)
        self.assertAlmostEqual(att[2], 5.4, delta=0.1)

    def test_serialize_string_attributes(self):
        """Check that Model string attributes are (de-)serialized"""
        m = IMP.Model()
        sk = IMP.StringKey("hi")
        p = IMP.Particle(m)
        m.add_attribute(sk, p.get_index(), "test attribute")

        dump = pickle.dumps(m)
        m2 = pickle.loads(dump)
        self.assertEqual(m2.get_attribute(sk, p.get_index()), "test attribute")

    def test_serialize_sparse_string_attributes(self):
        """Check that Model sparse string attributes are (de-)serialized"""
        m = IMP.Model()
        sk = IMP.SparseStringKey("hi")
        p = IMP.Particle(m)
        m.add_attribute(sk, p.get_index(), "test attribute")

        dump = pickle.dumps(m)
        m2 = pickle.loads(dump)
        self.assertEqual(m2.get_attribute(sk, p.get_index()), "test attribute")

    def test_serialize_object_attributes(self):
        """Check that Model object attributes are (de-)serialized"""
        m = IMP.Model()
        ok = IMP.ObjectKey("hi")
        p = IMP.Particle(m)
        t = IMP._TestObject()
        t.set_name("testobj")
        m.add_attribute(ok, p.get_index(), t)

        dump = pickle.dumps(m)
        m2 = pickle.loads(dump)
        newt = m2.get_attribute(ok, p.get_index())
        self.assertEqual(newt.get_name(), "testobj")

    def test_serialize_particle_attributes(self):
        """Check that Model particle attributes are (de-)serialized"""
        m = IMP.Model()
        pk = IMP.ParticleIndexKey("hi")
        p = IMP.Particle(m)
        p2 = IMP.Particle(m)
        m.add_attribute(pk, p.get_index(), p2)

        dump = pickle.dumps(m)
        m2 = pickle.loads(dump)
        newp2 = m2.get_attribute(pk, p.get_index())
        self.assertEqual(newp2, p2.get_index())

    def test_serialize_sparse_particle_attributes(self):
        """Check that Model sparse particle attributes are (de-)serialized"""
        m = IMP.Model()
        pk = IMP.SparseParticleIndexKey("hi")
        p = IMP.Particle(m)
        p2 = IMP.Particle(m)
        m.add_attribute(pk, p.get_index(), p2)

        dump = pickle.dumps(m)
        m2 = pickle.loads(dump)
        newp2 = m2.get_attribute(pk, p.get_index())
        self.assertEqual(newp2, p2.get_index())

    def test_serialize_particles_attributes(self):
        """Check that Model particles attributes are (de-)serialized"""
        m = IMP.Model()
        pk = IMP.ParticleIndexesKey("hi")
        p = IMP.Particle(m)
        p2 = IMP.Particle(m)
        p3 = IMP.Particle(m)
        m.add_attribute(pk, p.get_index(), [p2, p3])

        dump = pickle.dumps(m)
        m2 = pickle.loads(dump)
        newp2, newp3 = m2.get_attribute(pk, p.get_index())
        self.assertEqual(newp2, p2.get_index())
        self.assertEqual(newp3, p3.get_index())

    def test_serialize_particles(self):
        """Check that Model particles are (de-)serialized"""
        m = IMP.Model()
        p1 = m.add_particle("first")
        p2 = m.add_particle("second")
        p3 = m.add_particle("third")
        m.remove_particle(p2)

        dump = pickle.dumps(m)
        m2 = pickle.loads(dump)
        self.assertEqual(m2.get_particle_name(IMP.ParticleIndex(0)), "first")
        self.assertEqual(m2.get_particle_name(IMP.ParticleIndex(2)), "third")
        self.assertFalse(m2.get_has_particle(IMP.ParticleIndex(1)))
        p4 = m2.add_particle("fourth")
        # p2 was deleted, so new particle should use this index
        self.assertEqual(p4, p2)

    def test_serialize_triggers(self):
        """Check that Model triggers are correctly handled by serialization"""
        m = IMP.Model()
        tk = IMP.TriggerKey("test_trigger")
        self.assertEqual(m.get_age(), 1)
        m.update()
        m.set_trigger_updated(tk)
        self.assertEqual(m.get_age(), 2)
        self.assertEqual(m.get_trigger_last_updated(tk), 2)

        dump = pickle.dumps(m)
        m2 = pickle.loads(dump)
        # Model age should be reset
        self.assertEqual(m2.get_age(), 1)
        # All triggers should be reset
        self.assertEqual(m2.get_trigger_last_updated(tk), 0)

    def test_serialize_data(self):
        """Check that Model data are (de-)serialized"""
        m = IMP.Model()
        mk = IMP.ModelKey("data_key")
        t = IMP._TestObject()
        t.set_name("testobj")
        m.add_data(mk, t)

        dump = pickle.dumps(m)
        m2 = pickle.loads(dump)
        self.assertTrue(m2.get_has_data(mk))
        newt = m2.get_data(mk)
        self.assertEqual(newt.get_name(), "testobj")

    def test_serialize_track_polymorphic(self):
        """Check that serialization tracks polymorphic pointers"""
        m = IMP.Model()
        mk = IMP.ModelKey("data_key1")
        mk2 = IMP.ModelKey("data_key2")
        mk3 = IMP.ModelKey("data_key3")
        t = IMP._TestObject()
        t.set_name("testobj")
        m.add_data(mk, t)
        m.add_data(mk2, t)
        t3 = IMP._TestObject()
        t3.set_name("testobj3")
        m.add_data(mk3, t3)

        dump = pickle.dumps(m)
        m2 = pickle.loads(dump)
        self.assertTrue(m2.get_has_data(mk))
        self.assertTrue(m2.get_has_data(mk2))
        newt = m2.get_data(mk)
        self.assertEqual(newt.get_name(), "testobj")
        newt2 = m2.get_data(mk2)
        self.assertEqual(newt2.get_name(), "testobj")
        newt3 = m2.get_data(mk3)
        self.assertEqual(newt3.get_name(), "testobj3")
        # newt and newt2 should point to the same underlying C++ object
        self.assertEqual(newt, newt2)
        # They should be distinct from the objects in the original model though
        self.assertNotEqual(t, newt)

    def test_serialize_score_states(self):
        """Check that Model ScoreStates are (de-)serialized"""
        m = IMP.Model()
        m.score_states.append(IMP.core.ChecksScoreState(m, 0.0))

        dump = pickle.dumps(m)
        m2 = pickle.loads(dump)
        self.assertEqual(len(m2.score_states), 1)

    def test_serialize_score_states_deleted(self):
        """Check that Model ScoreState serialization survives model deletion"""
        m = IMP.Model()
        m.score_states.append(IMP.core.ChecksScoreState(m, 0.0))

        dump = pickle.dumps(m)
        # Make sure that the new ScoreState does not require (or get
        # a pointer to) the old model
        del m
        m2 = pickle.loads(dump)
        self.assertEqual(len(m2.score_states), 1)

    def test_model_object_same_model_python(self):
        "ModelObject.get_model() should return the same Python Model object"
        m = IMP.Model()
        r = IMP._ConstRestraint(m, [], 1)
        newm = r.get_model()
        self.assertEqual(id(newm), id(m))

    def test_decorator_same_model_python(self):
        "Decorator.get_model() should return the same Python Model object"
        m = IMP.Model()
        p = IMP.Particle(m)
        td = IMP._TrivialDecorator.setup_particle(p)
        newm = td.get_model()
        self.assertEqual(id(newm), id(m))

    @IMP.test.skipIf(jax is None, "No JAX support")
    def test_get_jax_model(self):
        """Test _get_jax_model"""
        import IMP._jax_util
        m = IMP.Model()
        p1 = IMP.Particle(m)
        d1 = IMP.core.XYZR.setup_particle(p1)
        jm = IMP._jax_util._get_jax_model(m, ())
        self.assertTrue(isinstance(jm, IMP.jax._JAXModel))
        self.assertTrue('r' in jm)
        self.assertFalse('not-attr' in jm)
        self.assertEqual(jm.multi_attr_keys, frozenset())
        jm['foo'] = 42
        self.assertEqual(jm['foo'], 42)
        self.assertEqual(len(jm.keys()), 3)
        self.assertEqual(len(jm.values()), 3)
        self.assertEqual(len(jm.items()), 3)

        new_jm = jm.copy()
        self.assertTrue(isinstance(new_jm, IMP.jax._JAXModel))
        self.assertTrue('r' in new_jm)

        jm = IMP._jax_util._get_jax_model(m, keys=(), attributes=False)
        self.assertIsNone(jm['r'])
        self.assertIsNone(jm['xyz'])
        self.assertEqual(jm.multi_attr_keys, frozenset())

    @IMP.test.skipIf(jax is None, "No JAX support")
    def test_get_jax_model_multi_attr(self):
        """Test _get_jax_model with multiple attrsets"""
        import IMP._jax_util
        m = IMP.Model()
        p1 = IMP.Particle(m)
        d1 = IMP.core.XYZR.setup_particle(p1)
        # Second set
        m.set_number_of_sphere_attribute_sets(2)
        m.set_active_sphere_attribute_set(1)
        d1 = IMP.core.XYZR.setup_particle(p1)

        jm = IMP._jax_util._get_jax_model(m, ())
        self.assertEqual(jm.multi_attr_keys, frozenset(('xyz', 'r')))

    @IMP.test.skipIf(jax is None, "No JAX support")
    def test_get_jax_model_external_multi_attr(self):
        """Test _get_jax_model with multiple attrsets, external storage"""
        import IMP._jax_util
        m = IMP.Model()
        p1 = IMP.Particle(m)
        p2 = IMP.Particle(m)
        d1 = IMP.core.XYZR.setup_particle(p1)
        d2 = IMP.core.XYZR.setup_particle(p2)
        m.set_sphere_attribute_sets_external(True)
        # Multiple radii, single XYZ
        m.set_number_of_xyz_attribute_sets(1)
        m.set_number_of_radius_attribute_sets(4)
        jm = IMP._jax_util._get_jax_model(m, ())
        self.assertEqual(jm['xyz'].shape, (2, 3))
        self.assertEqual(jm['r'].shape, (4, 2))
        self.assertEqual(jm.multi_attr_keys, frozenset(('r',)))

        # Multiple XYZ, single radius
        m.set_number_of_xyz_attribute_sets(5)
        m.set_number_of_radius_attribute_sets(1)
        jm = IMP._jax_util._get_jax_model(m, ())
        self.assertEqual(jm['xyz'].shape, (5, 2, 3))
        self.assertEqual(jm['r'].shape, (2,))
        self.assertEqual(jm.multi_attr_keys, frozenset(('xyz',)))

        # Multiple XYZ, multiple radii
        m.set_number_of_xyz_attribute_sets(5)
        m.set_number_of_radius_attribute_sets(4)
        jm = IMP._jax_util._get_jax_model(m, ())
        self.assertEqual(jm['xyz'].shape, (5, 2, 3))
        self.assertEqual(jm['r'].shape, (4, 2))
        self.assertEqual(jm.multi_attr_keys, frozenset(('xyz', 'r')))

    @IMP.test.skipIf(jax is None, "No JAX support")
    def test_get_jax_model_rigid_bodies(self):
        """Test _get_jax_model with rigid bodies"""
        import IMP._jax_util
        m1 = IMP.Model()
        p1 = IMP.Particle(m1)
        p2 = IMP.Particle(m1)
        p3 = IMP.Particle(m1)
        p4 = IMP.Particle(m1)

        d1 = IMP.core.XYZR.setup_particle(p1)
        d1.set_coordinates(IMP.algebra.Vector3D(1,2,3))
        d1.set_radius(4)
        rb2 = IMP.core.RigidBody.setup_particle(p2, [p1])

        d3 = IMP.core.XYZR.setup_particle(p3)
        d3.set_coordinates(IMP.algebra.Vector3D(4,5,6))
        d3.set_radius(4)
        rb4 = IMP.core.RigidBody.setup_particle(p4, [p3])
        rb4.set_is_rigid_member(p3, False)

        ms = IMP._jax_util._get_jax_model(m1, ('rigid_bodies',))
        rbs = ms['rigid_bodies']
        # 2 rigid bodies
        self.assertEqual(len(rbs.quaternion), 2)
        self.assertEqual(rbs.rb_index_from_particle, {1: 0, 3: 1})
        self.assertEqual(rbs.bodies[0].rb_index, 0)
        self.assertEqual(rbs.bodies[0].particle_index, 1)
        self.assertEqual(rbs.bodies[0].member_particle_indexes, [0])
        self.assertEqual(rbs.bodies[1].rb_index, 1)
        self.assertEqual(rbs.bodies[1].particle_index, 3)
        self.assertEqual(rbs.bodies[1].member_particle_indexes, [2])
        # No internal coordinate for rb4, so len==3
        self.assertEqual(len(rbs.intcoord), 3)
        self.assertEqual([int(x) for x in rbs.quaternion[0]], [1, 0, 0, 0])
        self.assertEqual([int(x) for x in rbs.quaternion[1]], [1, 0, 0, 0])
        # A single non-rigid member
        self.assertEqual(rbs.non_rigid_members, [2])

    @IMP.test.skipIf(jax is None, "No JAX support")
    def test_jax_model_rigid_transform(self):
        """Test JAX rigid body transform"""
        import jax.numpy as jnp
        import IMP._jax_util
        m = IMP.Model()
        members = []
        for v in [[1., 2., 3.], [4., 5., 6.], [7, 8, 9.],
                  [10., -3., 6.], [12., 3., 8.], [102., 104, 106.],
                  [90, 98., 102.], [96., 90., 99.]]:
            p = IMP.Particle(m)
            d = IMP.core.XYZR.setup_particle(p)
            d.set_coordinates(IMP.algebra.Vector3D(v))
            d.set_radius(4)
            members.append(p)
        p = IMP.Particle(m)
        rb1 = IMP.core.RigidBody.setup_particle(p, members[:3])
        p = IMP.Particle(m)
        rb2 = IMP.core.RigidBody.setup_particle(p, members[3:6])
        p = IMP.Particle(m)
        rb3 = IMP.core.RigidBody.setup_particle(p, members[6:] + [rb2])
        # Test with both rigid and non-rigid members
        rb3.set_is_rigid_member(members[6], False)
        rb3.set_is_rigid_member(members[7], False)

        jm = IMP._jax_util._get_jax_model(m, ('rigid_bodies',))
        jm['xyz'] = jnp.asarray(jm['xyz'])
        rbs = jm['rigid_bodies']
        self.assertEqual(len(rbs.bodies), 3)
        body2 = rbs.bodies[2]
        # rb3 should contain rb2
        self.assertEqual(body2.nested_bodies.rb_indexes, [1])
        self.assertEqual(body2.nested_bodies.nrb_indexes, [0])
        self.assertEqual(rbs.lquaternion.shape, (1, 4))
        self.assertEqual(rbs.particle_from_nrb_index, [9])

        # Test that applying rigid body transformation to all members
        # (including rigid bodies) yields the correct global coordinates

        # Non-body members
        old_coord = jm['xyz'][body2.member_particle_indexes]
        # Wipe old coordinates so we can be sure we are seeing the updated ones
        jm['xyz'] = jm['xyz'].at[body2.member_particle_indexes].set(0.0)
        trans = body2.get_transformation(jm)
        jm = body2.set_transformation(trans, jm)
        coord = jm['xyz'][body2.member_particle_indexes]
        self.assertTrue(jnp.allclose(coord, old_coord))

        # Body member
        tr = rb1.get_reference_frame().get_transformation_to()
        new_trans = rbs.bodies[0].get_transformation(jm)
        self.assertTrue(jnp.allclose(
            new_trans.translation, jnp.asarray(list(tr.get_translation()))))
        self.assertTrue(jnp.allclose(
            new_trans.rotation,
            jnp.asarray(list(tr.get_rotation().get_quaternion()))))


if __name__ == '__main__':
    IMP.test.main()
