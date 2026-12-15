import IMP
import IMP.test
import IMP.core
import IMP.container
import IMP.algebra
import pickle
try:
    import jax
except ImportError:
    jax = None


class Tests(IMP.test.TestCase):

    def make_system(self):
        m = IMP.Model()
        ps = IMP.get_indexes(self.create_particles_in_box(m, 4))
        for p in ps:
            IMP.core.XYZR.setup_particle(m, p, 0)
        pc = IMP.container.ListSingletonContainer(m, ps)
        cpss = IMP.container.ClosePairContainer(
            pc, 1, IMP.core.GridClosePairsFinder(), 100.)
        return m, cpss

    def test_pickle(self):
        """Test (un-)pickle of ClosePairContainer"""
        m, cpss = self.make_system()
        cpss.set_name("foo")
        dump = pickle.dumps(cpss)

        newcpss = pickle.loads(dump)
        self.assertEqual(newcpss.get_name(), "foo")
        m.update()
        # should contain all interactions for 4 particles, since slack is large
        self.assertEqual(len(newcpss.get_contents()), 6)

    def test_range_indexes_rigid(self):
        """Test filtered range indexes exclude same-rigid-body pairs"""
        m = IMP.Model()
        ps = [IMP.Particle(m) for _ in range(4)]
        for i, p in enumerate(ps):
            IMP.core.XYZR.setup_particle(
                p, IMP.algebra.Sphere3D(IMP.algebra.Vector3D(i, 0, 0), 2.0))
        IMP.core.RigidBody.setup_particle(IMP.Particle(m), ps[:2])
        ind = IMP.get_indexes(ps)
        pc = IMP.container.ListSingletonContainer(m, ind)
        # Default finder: all pairs
        cpc = IMP.container.ClosePairContainer(pc, 0.0, 1.0)
        self.assertEqual(len(cpc.get_range_indexes()), 6)
        self.assertEqual(len(cpc.get_filtered_range_indexes()), 6)
        # Rigid finder: pair within the rigid body is excluded
        cpc = IMP.container.ClosePairContainer(
            pc, 0.0, IMP.core.RigidClosePairsFinder(), 1.0)
        self.assertEqual(len(cpc.get_range_indexes()), 6)
        rng = [tuple(sorted(p)) for p in cpc.get_filtered_range_indexes()]
        self.assertEqual(len(rng), 5)
        self.assertNotIn(tuple(sorted(ind[:2])), rng)
        r = IMP.container.PairsRestraint(IMP.core.SoftSpherePairScore(1.0),
                                         cpc)
        self.assertAlmostEqual(r.evaluate(False), 13.5, delta=1e-4)
        if jax is not None:
            with self.assertWarns(IMP.JAXWarning):
                self.assertAlmostEqual(r._evaluate_jax(), 13.5, delta=1e-4)
        # Every pair actually found must be in the range
        m.update()
        for p in cpc.get_indexes():
            self.assertIn(tuple(sorted(p)), rng)


if __name__ == '__main__':
    IMP.test.main()
