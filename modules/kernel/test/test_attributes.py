import IMP
import IMP.core
import IMP.test
if IMP.IMP_KERNEL_HAS_NUMPY:
    import numpy
    import numpy.testing


xkey = IMP.FloatKey("x")
ykey = IMP.FloatKey("y")
zkey = IMP.FloatKey("z")
idkey = IMP.IntKey("id")
radkey = IMP.FloatKey("radius")


class IntLike:
    def __init__(self, val):
        self.val = val

    def __int__(self):
        return self.val

    def __index__(self):
        return self.val


class Tests(IMP.test.TestCase):

    """Test particles"""

    def test_no_model(self):
        """Check access of attributes from Python"""
        m = IMP.Model()
        p = IMP.Particle(m)
        ik = IMP.IntKey("hi")
        m.add_attribute(ik, p.get_index(), 1)
        self.assertEqual(m.get_attribute(ik, p.get_index()), 1)
        pisk = IMP.ParticleIndexesKey("hi")
        m.add_attribute(pisk, p.get_index(), [p.get_index()])
        self.assertEqual(m.get_attribute(pisk, p.get_index()), [p.get_index()])
        pik = IMP.ParticleIndexKey("hi")
        m.add_attribute(pik, p.get_index(), p.get_index())
        self.assertEqual(m.get_attribute(pik, p.get_index()), p.get_index())

    def test_intlike(self):
        """Test int-like objects as attributes"""
        m = IMP.Model()
        p = IMP.Particle(m)
        ik = IMP.IntKey("hi")
        isk = IMP.IntsKey("hi")
        m.add_attribute(ik, p.get_index(), IntLike(1))
        self.assertEqual(m.get_attribute(ik, p.get_index()), 1)
        m.add_attribute(isk, p.get_index(), [IntLike(9)])
        self.assertEqual(m.get_attribute(isk, p.get_index()), [9])

    def test_vector3d_attribute_sets(self):
        """Test attribute sets of Vector3DKeys"""
        self._test_vectord_attribute_sets(IMP.Vector3DKey, IMP.Vector3D, 3)
        self._test_vectord_external_attribute_sets(IMP.Vector3DKey,
                                                   IMP.Vector3D, 3)

    def test_vector4d_attribute_sets(self):
        """Test attribute sets of Vector4DKeys"""
        self._test_vectord_attribute_sets(IMP.Vector4DKey, IMP.Vector4D, 4)
        self._test_vectord_external_attribute_sets(IMP.Vector3DKey,
                                                   IMP.Vector3D, 3)

    def test_vector3d_deriv_attribute_sets(self):
        """Test attribute sets of Vector3DDerivKeys"""
        self._test_vectord_attribute_sets(
            IMP.Vector3DDerivKey, IMP.Vector3D, 3)
        self._test_vectord_external_attribute_sets(
            IMP.Vector3DDerivKey, IMP.Vector3D, 3)

    def test_vector4d_deriv_attribute_sets(self):
        """Test attribute sets of Vector4DDerivKeys"""
        self._test_vectord_attribute_sets(
            IMP.Vector4DDerivKey, IMP.Vector4D, 4)
        self._test_vectord_external_attribute_sets(
            IMP.Vector4DDerivKey, IMP.Vector4D, 4)

    def _test_vectord_attribute_sets(self, key_type, vector_type, dim):
        m = IMP.Model()
        vk = key_type("fk")
        # Before any attributes added, nset==1
        self.assertEqual(m.get_number_of_attribute_sets(vk), 1)

        p1 = IMP.Particle(m)
        p2 = IMP.Particle(m)
        m.add_attribute(vk, p1.get_index(), vector_type([42.] * dim))
        m.add_attribute(vk, p2.get_index(), vector_type([99.] * dim))
        self.assertEqual(m.get_number_of_attribute_sets(vk), 1)

        m.set_number_of_attribute_sets(vk, 4)
        self.assertEqual(m.get_number_of_attribute_sets(vk), 4)

        self.assertAlmostEqual(m.get_attribute(vk, p1.get_index())[0],
                               42.0, delta=1e-5)
        self.assertRaisesUsageException(m.set_active_attribute_set, vk, -1)
        self.assertRaisesUsageException(m.set_active_attribute_set, vk, 1000)
        m.set_active_attribute_set(vk, 2)

        # Cannot change number of sets when we're using the non-default set
        self.assertRaisesUsageException(m.set_number_of_attribute_sets, vk, 1)

        # Cannot add attributes when we have more than one set
        p3 = IMP.Particle(m)
        self.assertRaises(IndexError, m.add_attribute,
                          vk, p3.get_index(), vector_type([42.] * dim))
        if IMP.IMP_KERNEL_HAS_NUMPY:
            n = m.get_numpy(vk)
            self.assertEqual(n.shape, (4, 2, dim))
            self.assertAlmostEqual(n[0, 0, 2], 42.0, delta=1e-4)
            self.assertAlmostEqual(n[0, 1, 1], 99.0, delta=1e-4)

    def _test_vectord_external_attribute_sets(self, key_type,
                                              vector_type, dim):
        m = IMP.Model()
        vk = key_type("fk")
        p1 = IMP.Particle(m)
        p2 = IMP.Particle(m)
        m.add_attribute(vk, p1.get_index(), vector_type([42.] * dim))
        m.add_attribute(vk, p2.get_index(), vector_type([99.] * dim))
        m.set_attribute_sets_external(vk, True)
        m.set_number_of_attribute_sets(vk, 4)
        self.assertTrue(m.get_attribute_sets_external(vk))
        # Can't change active set when external
        self.assertRaisesUsageException(m.set_active_attribute_set, vk, 2)
        # Can't change external flag when sets>1
        self.assertRaisesUsageException(
            m.set_attribute_sets_external, vk, False)
        self.assertRaisesUsageException(
            m.set_attribute_sets_external, vk, True)
        # NumPy view should return all 4 sets, readonly
        if IMP.IMP_KERNEL_HAS_NUMPY:
            n = m.get_numpy(vk)
            self.assertFalse(n.flags.owndata)
            self.assertFalse(n.flags.writeable)
            self.assertEqual(n.shape, (4, 2, dim))
            self.assertAlmostEqual(n[0, 0, 2], 42.0, delta=1e-4)
            self.assertAlmostEqual(n[0, 1, 1], 99.0, delta=1e-4)
            # unless ignore_external is set
            n = m.get_numpy(vk, ignore_external=True)
            self.assertFalse(n.flags.owndata)
            self.assertTrue(n.flags.writeable)
            self.assertEqual(n.shape, (2, dim))
            self.assertAlmostEqual(n[0, 2], 42.0, delta=1e-4)
            self.assertAlmostEqual(n[1, 1], 99.0, delta=1e-4)

    def test_float_attribute_sets(self):
        """Test attribute sets of FloatKeys"""
        m = IMP.Model()
        fk = IMP.FloatKey("fk")
        # Before any attributes added, nset==1
        self.assertEqual(m.get_number_of_attribute_sets(fk), 1)

        p1 = IMP.Particle(m)
        p2 = IMP.Particle(m)
        m.add_attribute(fk, p1.get_index(), 42.0)
        m.add_attribute(fk, p2.get_index(), 99.0)
        self.assertEqual(m.get_number_of_attribute_sets(fk), 1)

        m.set_number_of_attribute_sets(fk, 4)
        self.assertEqual(m.get_number_of_attribute_sets(fk), 4)

        self.assertAlmostEqual(m.get_attribute(fk, p1.get_index()),
                               42.0, delta=1e-5)
        self.assertRaisesUsageException(m.set_active_attribute_set, fk, -1)
        self.assertRaisesUsageException(m.set_active_attribute_set, fk, 1000)
        m.set_active_attribute_set(fk, 2)

        # Check values in different sets
        m.add_attribute(fk, p1.get_index(), 19.0)
        self.assertAlmostEqual(m.get_attribute(fk, p1.get_index()),
                               19.0, delta=1e-5)
        m.set_active_attribute_set(fk, 0)
        self.assertAlmostEqual(m.get_attribute(fk, p1.get_index()),
                               42.0, delta=1e-5)

        m.set_active_attribute_set(fk, 2)
        # Cannot change number of sets when we're using the non-default set
        self.assertRaisesUsageException(m.set_number_of_attribute_sets, fk, 1)

        # Cannot add attributes when we have more than one set
        p3 = IMP.Particle(m)
        self.assertRaises(IndexError, m.add_attribute,
                          fk, p3.get_index(), 42.0)

        # Methods don't currently work on xyz, radius, internal coordinates
        self.assertRaises(TypeError, m.get_number_of_attribute_sets, xkey)
        self.assertRaises(TypeError, m.set_number_of_attribute_sets, xkey, 2)
        self.assertRaises(TypeError, m.set_active_attribute_set, xkey, 2)

        # NumPy view should return all 4 sets
        if IMP.IMP_KERNEL_HAS_NUMPY:
            n = m.get_numpy(fk)
            self.assertFalse(n.flags.owndata)
            self.assertEqual(n.shape, (4, 2))
            self.assertAlmostEqual(n[0,0], 42.0, delta=1e-4)
            self.assertAlmostEqual(n[0,1], 99.0, delta=1e-4)
            self.assertAlmostEqual(n[2,0], 19.0, delta=1e-4)

    def test_float_external_attribute_sets(self):
        """Test external attribute sets of FloatKeys"""
        m = IMP.Model()
        fk = IMP.FloatKey("fk")

        p1 = IMP.Particle(m)
        p2 = IMP.Particle(m)
        m.add_attribute(fk, p1.get_index(), 42.0)
        m.add_attribute(fk, p2.get_index(), 99.0)
        m.set_attribute_sets_external(fk, True)
        m.set_number_of_attribute_sets(fk, 4)
        self.assertTrue(m.get_attribute_sets_external(fk))
        # Can't change active set when external
        self.assertRaisesUsageException(m.set_active_attribute_set, fk, 2)
        # Can't change external flag when sets>1
        self.assertRaisesUsageException(
            m.set_attribute_sets_external, fk, False)
        self.assertRaisesUsageException(
            m.set_attribute_sets_external, fk, True)
        # NumPy view should return all 4 sets, readonly
        if IMP.IMP_KERNEL_HAS_NUMPY:
            n = m.get_numpy(fk)
            self.assertFalse(n.flags.owndata)
            self.assertFalse(n.flags.writeable)
            self.assertEqual(n.shape, (4, 2))
            self.assertAlmostEqual(n[0,0], 42.0, delta=1e-4)
            self.assertAlmostEqual(n[0,1], 99.0, delta=1e-4)
            # unless ignore_external is set
            n = m.get_numpy(fk, ignore_external=True)
            self.assertFalse(n.flags.owndata)
            self.assertTrue(n.flags.writeable)
            self.assertEqual(n.shape, (2,))
            self.assertAlmostEqual(n[0], 42.0, delta=1e-4)
            self.assertAlmostEqual(n[1], 99.0, delta=1e-4)

    def test_sphere_external_attribute_sets(self):
        """Test external attribute sets of spheres"""
        m = IMP.Model()
        p1 = IMP.Particle(m)
        p2 = IMP.Particle(m)
        d1 = IMP.core.XYZR.setup_particle(
            p1, IMP.algebra.Sphere3D(IMP.algebra.Vector3D(5.0, 7.0, 9.0), 1.5))
        d2 = IMP.core.XYZR.setup_particle(
            p2, IMP.algebra.Sphere3D(IMP.algebra.Vector3D(1.0, 2.0, 3.0), 2.5))
        m.set_sphere_attribute_sets_external(True)
        self.assertEqual(m.get_number_of_xyz_attribute_sets(), 1)
        self.assertEqual(m.get_number_of_radius_attribute_sets(), 1)
        m.set_number_of_xyz_attribute_sets(4)
        m.set_number_of_radius_attribute_sets(3)
        self.assertEqual(m.get_number_of_xyz_attribute_sets(), 4)
        self.assertEqual(m.get_number_of_radius_attribute_sets(), 3)
        self.assertTrue(m.get_sphere_attribute_sets_external())
        # Must use xyz/radius methods on external sets, not spheres
        self.assertRaisesUsageException(
            m.set_number_of_sphere_attribute_sets, 4)
        self.assertRaisesUsageException(
            m.get_number_of_sphere_attribute_sets)
        # Can't change active set when external
        self.assertRaisesUsageException(m.set_active_sphere_attribute_set, 2)
        # NumPy view should return all 4 XYZ sets and 3 R sets, readonly
        if IMP.IMP_KERNEL_HAS_NUMPY:
            xyz, r = m.get_spheres_numpy()
            self.assertFalse(xyz.flags.owndata)
            self.assertFalse(xyz.flags.writeable)
            self.assertFalse(r.flags.owndata)
            self.assertFalse(r.flags.writeable)
            self.assertEqual(xyz.shape, (4, 2, 3))
            self.assertEqual(r.shape, (3, 2))
            self.assertAlmostEqual(xyz[0,0,0], 5.0, delta=1e-4)
            self.assertAlmostEqual(xyz[2,0,0], 5.0, delta=1e-4)
            # unless ignore_external is set
            xyz, r = m.get_spheres_numpy(ignore_external=True)
            self.assertFalse(xyz.flags.owndata)
            self.assertTrue(xyz.flags.writeable)
            self.assertFalse(r.flags.owndata)
            self.assertTrue(r.flags.writeable)
            self.assertEqual(xyz.shape, (2, 3))
            self.assertEqual(r.shape, (2,))
            self.assertAlmostEqual(xyz[0,0], 5.0, delta=1e-4)

    def test_sphere_attribute_sets(self):
        """Test attribute sets of spheres"""
        m = IMP.Model()
        # Before any attributes added, nset==1
        self.assertEqual(m.get_number_of_sphere_attribute_sets(), 1)

        p1 = IMP.Particle(m)
        p2 = IMP.Particle(m)
        d1 = IMP.core.XYZR.setup_particle(
            p1, IMP.algebra.Sphere3D(IMP.algebra.Vector3D(5.0, 7.0, 9.0), 1.5))
        d2 = IMP.core.XYZR.setup_particle(
            p2, IMP.algebra.Sphere3D(IMP.algebra.Vector3D(1.0, 2.0, 3.0), 2.5))
        self.assertEqual(m.get_number_of_sphere_attribute_sets(), 1)

        m.set_number_of_sphere_attribute_sets(4)
        self.assertEqual(m.get_number_of_sphere_attribute_sets(), 4)

        # Must use sphere methods on internal sets, not xyz/radius
        self.assertRaisesUsageException(
            m.set_number_of_radius_attribute_sets, 4)
        self.assertRaisesUsageException(
            m.get_number_of_radius_attribute_sets)
        self.assertRaisesUsageException(
            m.set_number_of_xyz_attribute_sets, 4)
        self.assertRaisesUsageException(
            m.get_number_of_xyz_attribute_sets)

        self.assertAlmostEqual(d1.get_coordinates()[0], 5.0, delta=1e-5)
        self.assertAlmostEqual(d1.get_radius(), 1.5, delta=1e-5)
        self.assertRaisesUsageException(m.set_active_sphere_attribute_set, -1)
        self.assertRaisesUsageException(
            m.set_active_sphere_attribute_set, 1000)
        m.set_active_sphere_attribute_set(2)

        # Check values in different sets
        self.assertFalse(IMP.core.XYZR.get_is_setup(p1))
        d1 = IMP.core.XYZR.setup_particle(
            p1, IMP.algebra.Sphere3D(IMP.algebra.Vector3D(4.0, 5.0, 6.0), 3.5))
        self.assertAlmostEqual(d1.get_coordinates()[0], 4.0, delta=1e-5)
        m.set_active_sphere_attribute_set(0)
        self.assertAlmostEqual(d1.get_coordinates()[0], 5.0, delta=1e-5)

        m.set_active_sphere_attribute_set(2)
        # Cannot change number of sets when we're using the non-default set
        self.assertRaisesUsageException(
            m.set_number_of_sphere_attribute_sets, 1)

        # Cannot add attributes when we have more than one set
        p3 = IMP.Particle(m)
        self.assertRaises(IndexError, IMP.core.XYZR.setup_particle, p3)

        # NumPy view should return all 4 sets
        if IMP.IMP_KERNEL_HAS_NUMPY:
            xyz, r = m.get_spheres_numpy()
            self.assertFalse(xyz.flags.owndata)
            self.assertFalse(r.flags.owndata)
            self.assertEqual(xyz.shape, (4, 2, 3))
            self.assertEqual(r.shape, (4, 2))
            self.assertAlmostEqual(xyz[0,0,0], 5.0, delta=1e-4)
            self.assertAlmostEqual(xyz[2,0,0], 4.0, delta=1e-4)
            self.assertAlmostEqual(r[0,0], 1.5, delta=1e-4)
            self.assertAlmostEqual(r[0,1], 2.5, delta=1e-4)
            self.assertAlmostEqual(r[2,0], 3.5, delta=1e-4)
            r[2,0] = 4.5
            self.assertAlmostEqual(d1.get_radius(), 4.5, delta=1e-4)

    def test_internal_coordinate_attribute_sets(self):
        """Test attribute sets of internal coordinates"""
        m = IMP.Model()
        # Before any attributes added, nset==1
        self.assertEqual(
            m.get_number_of_internal_coordinate_attribute_sets(), 1)

        p1 = IMP.Particle(m)
        p2 = IMP.Particle(m)
        d1 = IMP.core.XYZR.setup_particle(
            p1, IMP.algebra.Sphere3D(IMP.algebra.Vector3D(5.0, 7.0, 9.0), 1.5))
        d2 = IMP.core.XYZR.setup_particle(
            p2, IMP.algebra.Sphere3D(IMP.algebra.Vector3D(1.0, 2.0, 3.0), 2.5))
        p3 = IMP.Particle(m)
        rbd = IMP.core.RigidBody.setup_particle(p3, (p1, p2))
        self.assertEqual(
            m.get_number_of_internal_coordinate_attribute_sets(), 1)

        m.set_number_of_internal_coordinate_attribute_sets(4)
        self.assertEqual(
            m.get_number_of_internal_coordinate_attribute_sets(), 4)

        self.assertTrue(IMP.core.RigidBodyMember.get_is_setup(p1))
        self.assertRaisesUsageException(
            m.set_active_internal_coordinate_attribute_set, -1)
        self.assertRaisesUsageException(
            m.set_active_internal_coordinate_attribute_set, 1000)
        m.set_active_internal_coordinate_attribute_set(2)

    @IMP.test.skipIf(not IMP.IMP_KERNEL_HAS_NUMPY, "No numpy support")
    def test_numpy_int(self):
        """Test using NumPy arrays as input/output for Ints attributes"""
        m = IMP.Model()
        p = IMP.Particle(m)
        isk = IMP.IntsKey("hi")
        m.add_attribute(isk, p.get_index(), [1])

        # 32-bit int should be copied directly from numpy to IMP; 64-bit should
        # use the normal per-element typemaps
        for dtype in (numpy.int32, numpy.int64):
            n = numpy.array([1,2,3,4,5,6], dtype=dtype)
            p.set_value(isk, n)
            val = p.get_value(isk)
            self.assertIsInstance(val, numpy.ndarray)
            numpy.testing.assert_array_equal(val, [1,2,3,4,5,6])

    @IMP.test.skipIf(not IMP.IMP_KERNEL_HAS_NUMPY, "No numpy support")
    def test_numpy_float(self):
        """Test using NumPy arrays as input/output for Floats attributes"""
        m = IMP.Model()
        p = IMP.Particle(m)
        fsk = IMP.FloatsKey("hi")
        m.add_attribute(fsk, p.get_index(), [1.])

        # double should be copied directly from numpy to IMP; float should
        # use the normal per-element typemaps
        for dtype in (numpy.float32, numpy.float64):
            n = numpy.array([1.,2.,3.,4.,5.,6.], dtype=dtype)
            p.set_value(fsk, n)
            val = p.get_value(fsk)
            self.assertIsInstance(val, numpy.ndarray)
            numpy.testing.assert_allclose(val, [1.,2.,3.,4.,5.,6.])

    def test_scoped_set_float_attribute(self):
        """Test ScopedSetFloatAttribute as a context manager"""
        m = IMP.Model()
        p = IMP.Particle(m)
        p.add_attribute(xkey, 1.0)
        with IMP.ScopedSetFloatAttribute(p, xkey, 5.0) as s:
            self.assertIsInstance(s, IMP.ScopedSetFloatAttribute)
            self.assertAlmostEqual(p.get_value(xkey), 5.0, delta=1e-6)
        # Original value should be restored at the end of the block, even
        # though the object still exists
        self.assertAlmostEqual(p.get_value(xkey), 1.0, delta=1e-6)

        # Value should not be restored again when the object is destroyed
        p.set_value(xkey, 9.0)
        del s
        self.assertAlmostEqual(p.get_value(xkey), 9.0, delta=1e-6)

    def test_scoped_set_float_attribute_exception(self):
        """Test ScopedSetFloatAttribute context manager with an exception"""
        m = IMP.Model()
        p = IMP.Particle(m)
        p.add_attribute(xkey, 1.0)
        with self.assertRaises(ZeroDivisionError):
            with IMP.ScopedSetFloatAttribute(p, xkey, 5.0) as s:
                self.assertAlmostEqual(p.get_value(xkey), 5.0, delta=1e-6)
                raise ZeroDivisionError()
        # Value should be restored, and the exception propagated
        self.assertAlmostEqual(p.get_value(xkey), 1.0, delta=1e-6)
        del s


if __name__ == '__main__':
    IMP.test.main()
