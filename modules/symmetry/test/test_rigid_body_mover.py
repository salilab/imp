import IMP
import IMP.test
import IMP.core
import IMP.symmetry
import IMP.algebra
import math

BOX = 10.0


def get_rotation_angle(r1, r2):
    """Get the magnitude of the rotation that maps r1 onto r2"""
    q = (r2 * r1.get_inverse()).get_quaternion()
    # q and -q represent the same rotation
    return 2. * math.acos(min(1., abs(q[0])))


class Tests(IMP.test.TestCase):

    def make_rigid_body(self, m, center):
        """Make a rigid body with a non-trivial orientation and
           three members"""
        rot = IMP.algebra.get_rotation_about_axis(
            IMP.algebra.Vector3D(1, 2, 3), 0.7)
        rb = IMP.core.RigidBody.setup_particle(
            IMP.Particle(m), IMP.algebra.ReferenceFrame3D(
                IMP.algebra.Transformation3D(rot, center)))
        members = []
        for c in [(1, 0, 0), (0, 2, 0), (0, 0, 3)]:
            p = IMP.Particle(m)
            IMP.core.XYZ.setup_particle(p, IMP.algebra.Vector3D(0, 0, 0))
            rb.add_member(p)
            IMP.core.RigidMember(p).set_internal_coordinates(
                IMP.algebra.Vector3D(c))
            members.append(p)
        rb.update_members()
        return rb, members

    def make_lattice(self):
        """Make a cubic lattice; the first cell is the primitive cell"""
        ctrs = [IMP.algebra.Vector3D(BOX * x, BOX * y, BOX * z)
                for x in (0, -1, 1) for y in (0, -1, 1) for z in (0, -1, 1)]
        return ctrs, [IMP.algebra.Transformation3D(c) for c in ctrs]

    def make_system(self, center, max_tr, max_ang, ctrs, trs):
        """Make a mover for a master rigid body at `center`, with slaves
           comprising one free particle and one rigid body"""
        m = IMP.Model()
        self.master, self.master_members = self.make_rigid_body(m, center)
        self.free = IMP.core.XYZ.setup_particle(
            IMP.Particle(m), center + IMP.algebra.Vector3D(1, 2, 3))
        self.slave, self.slave_members = self.make_rigid_body(
            m, center + IMP.algebra.Vector3D(-3, 1, 2))
        self.slaves = [self.free.get_particle()] + self.slave_members
        mover = IMP.symmetry.RigidBodyMover(
            self.master, self.slaves, max_tr, max_ang, ctrs, trs)
        return m, mover

    def get_member_coordinates(self):
        return [IMP.core.XYZ(p).get_coordinates()
                for p in self.master_members + self.slave_members]

    def get_state(self):
        return (self.master.get_reference_frame().get_transformation_to(),
                self.slave.get_reference_frame().get_transformation_to(),
                self.free.get_coordinates())

    def assertVectorsEqual(self, a, b, delta=1e-5):
        self.assertLess(IMP.algebra.get_distance(a, b), delta)

    def assertTransformationsEqual(self, a, b):
        self.assertVectorsEqual(a.get_translation(), b.get_translation())
        self.assertLess(
            get_rotation_angle(a.get_rotation(), b.get_rotation()), 1e-5)

    def assertStatesEqual(self, a, b):
        self.assertTransformationsEqual(a[0], b[0])
        self.assertTransformationsEqual(a[1], b[1])
        self.assertVectorsEqual(a[2], b[2])

    def test_moved_particles(self):
        """Test particles reported by RigidBodyMover"""
        m, mover = self.make_system(
            IMP.algebra.Vector3D(0, 0, 0), 1.0, 0.5, *self.make_lattice())
        expected = sorted(
            p.get_name()
            for p in [self.master.get_particle()] + self.slaves)
        res = mover.propose()
        self.assertEqual(
            sorted(m.get_particle_name(pi)
                   for pi in res.get_moved_particles()), expected)
        self.assertAlmostEqual(res.get_proposal_ratio(), 1.0, delta=1e-6)
        mover.reject()
        self.assertEqual(
            sorted(i.get_name() for i in mover.get_inputs()), expected)

    def test_propose_same_cell(self):
        """Test RigidBodyMover moves that stay in the primitive cell"""
        max_tr, max_ang = 1.0, 0.5
        m, mover = self.make_system(
            IMP.algebra.Vector3D(0, 0, 0), max_tr, max_ang,
            *self.make_lattice())
        old = self.get_state()
        max_dist = max_angle = 0.
        for _ in range(200):
            mover.propose()
            new = self.get_state()
            dist = IMP.algebra.get_distance(
                old[0].get_translation(), new[0].get_translation())
            angle = get_rotation_angle(
                old[0].get_rotation(), new[0].get_rotation())
            self.assertLessEqual(dist, max_tr + 1e-6)
            self.assertLessEqual(angle, max_ang + 1e-6)
            max_dist = max(dist, max_dist)
            max_angle = max(angle, max_angle)
            # Slaves only move when the master changes cell
            self.assertTransformationsEqual(old[1], new[1])
            self.assertVectorsEqual(old[2], new[2])
            mover.reject()
        # The master should have explored most of the allowed range
        self.assertGreater(max_dist, 0.5 * max_tr)
        self.assertGreater(max_angle, 0.5 * max_ang)

    def test_propose_cross_cell(self):
        """Test RigidBodyMover moves that cross a cell boundary"""
        max_tr, max_ang = 1.0, 0.5
        # Neighboring cell is both translated and rotated
        cell_tr = IMP.algebra.Transformation3D(
            IMP.algebra.get_rotation_about_axis(
                IMP.algebra.Vector3D(0, 0, 1), math.pi / 2.),
            IMP.algebra.Vector3D(BOX, 0, 0))
        ctrs = [IMP.algebra.Vector3D(0, 0, 0),
                IMP.algebra.Vector3D(BOX, 0, 0)]
        trs = [IMP.algebra.get_identity_transformation_3d(), cell_tr]
        inv = cell_tr.get_inverse()
        for _ in range(50):
            # Start so far into the neighboring cell that any move ends there
            m, mover = self.make_system(
                IMP.algebra.Vector3D(BOX - 2., 1., 0.), max_tr, max_ang,
                ctrs, trs)
            old = self.get_state()
            old_members = self.get_member_coordinates()
            mover.propose()
            m.update()
            new = self.get_state()
            # Master is mapped to the primitive cell, plus a random move
            expected = inv * old[0]
            self.assertLessEqual(
                IMP.algebra.get_distance(expected.get_translation(),
                                         new[0].get_translation()),
                max_tr + 1e-6)
            self.assertLessEqual(
                get_rotation_angle(expected.get_rotation(),
                                   new[0].get_rotation()), max_ang + 1e-6)
            # Slaves should be mapped exactly (and, for the rigid body,
            # only once, even though it has multiple members)
            self.assertTransformationsEqual(inv * old[1], new[1])
            self.assertVectorsEqual(inv.get_transformed(old[2]), new[2])
            nmaster = len(self.master_members)
            for o, n in zip(old_members[nmaster:],
                            self.get_member_coordinates()[nmaster:]):
                self.assertVectorsEqual(inv.get_transformed(o), n)

    def test_stays_in_primitive_cell(self):
        """Test that RigidBodyMover keeps the master in the primitive cell"""
        m, mover = self.make_system(
            IMP.algebra.Vector3D(0, 0, 0), 4.0, 0.5, *self.make_lattice())
        start_free = self.free.get_coordinates()
        crossed = False
        for _ in range(500):
            mover.propose()
            mover.accept()
            for x in self.master.get_coordinates():
                self.assertLessEqual(abs(x), BOX / 2. + 1e-6)
            if IMP.algebra.get_distance(
                    start_free, self.free.get_coordinates()) > 1.:
                crossed = True
        # Make sure that we actually tested boundary crossing
        self.assertTrue(crossed)

    def test_reject(self):
        """Test that RigidBodyMover.reject() restores all particles"""
        # Start near a corner of the cell so that many moves cross a boundary
        m, mover = self.make_system(
            IMP.algebra.Vector3D(4.9, 4.9, 4.9), 1.0, 0.5,
            *self.make_lattice())
        m.update()
        old = self.get_state()
        old_members = self.get_member_coordinates()
        crossed = False
        for _ in range(50):
            mover.propose()
            if IMP.algebra.get_distance(
                    old[2], self.free.get_coordinates()) > 1.:
                crossed = True
            mover.reject()
            m.update()
            self.assertStatesEqual(old, self.get_state())
            for o, n in zip(old_members, self.get_member_coordinates()):
                self.assertVectorsEqual(o, n)
        self.assertTrue(crossed)

    def test_no_slaves(self):
        """Test RigidBodyMover with no slave particles"""
        m = IMP.Model()
        rb, _ = self.make_rigid_body(m, IMP.algebra.Vector3D(BOX, 0, 0))
        mover = IMP.symmetry.RigidBodyMover(
            rb, [], 1.0, 0.5, *self.make_lattice())
        res = mover.propose()
        self.assertEqual(list(res.get_moved_particles()),
                         [rb.get_particle_index()])
        self.assertLessEqual(rb.get_coordinates().get_magnitude(), 1. + 1e-6)
        mover.reject()
        self.assertVectorsEqual(rb.get_coordinates(),
                                IMP.algebra.Vector3D(BOX, 0, 0))


if __name__ == '__main__':
    IMP.test.main()
