import IMP.algebra
import IMP.test
import math
import pickle


class Tests(IMP.test.TestCase):

    def test_magnitude(self):
        """Check VectorKD magnitude"""
        v = IMP.algebra.VectorKD([1.0, 2.0, 3.0, 4.0])
        self.assertEqual(v.get_squared_magnitude(), 30.0)
        self.assertAlmostEqual(v.get_magnitude(), math.sqrt(30.0), places=1)

    def test_unit_vector(self):
        """Check VectorKD get_unit_vector,
            assuming get_magnitude is correct"""
        v = IMP.algebra.VectorKD([1.0, 2.0, 3.0, 4.0])
        v_unit = v.get_unit_vector()
        self.assertAlmostEqual(v_unit.get_magnitude(), 1.0, places=6)
        # tests that a tiny vector is converted to a random unit vector
        for i in range(1, 5):
            tiny_v = IMP.algebra.VectorKD(
                [1.0e-16, 2.0e-16, 3.0e-16, 4.0e-16, 5.0e-16, 6.0e-16])
            tiny_v_unit = tiny_v.get_unit_vector()
            self.assertAlmostEqual(tiny_v_unit.get_magnitude(), 1.0, places=6)

    def test_component(self):
        """Check VectorKD components"""
        v = IMP.algebra.VectorKD([1.0, 2.0, 3.0, 4.0, 5.0])
        self.assertEqual(v[0], 1.0)
        self.assertEqual(v[1], 2.0)
        self.assertEqual(v[2], 3.0)
        self.assertEqual(v[3], 4.0)
        self.assertEqual(v[4], 5.0)

        self.assertEqual(v[-3], 3.0)
        self.assertEqual(v[-2], 4.0)
        self.assertEqual(v[-1], 5.0)
        v[0] = 10.0
        v[-1] = 30.0
        self.assertEqual(v[0], 10.0)
        self.assertEqual(v[4], 30.0)
        self.assertRaises(IndexError, lambda: v[5])
        self.assertRaises(IndexError, lambda: v[-6])

        def test_set(ind):
            v[ind] = 0.
        self.assertRaises(IndexError, test_set, 5)
        self.assertRaises(IndexError, test_set, -6)

    def test_to_list(self):
        """Check conversion of VectorKD to list"""
        v = IMP.algebra.VectorKD([1.0, 2.0, 3.0])
        l = list(v)
        self.assertEqual(len(l), 3)
        self.assertAlmostEqual(l[0], 1.0, delta=1e-6)
        self.assertAlmostEqual(l[1], 2.0, delta=1e-6)
        self.assertAlmostEqual(l[2], 3.0, delta=1e-6)

    def test_len(self):
        """Check VectorKD length"""
        v1 = IMP.algebra.VectorKD([1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
        self.assertEqual(len(v1), 6)

    def test_scalar_product(self):
        """Check VectorKD scalar product"""
        v1 = IMP.algebra.VectorKD([1.0, 2.0, 3.0, 4.0])
        v2 = IMP.algebra.VectorKD([10.0, 1.0, 2.0, 3.0])
        self.assertAlmostEqual(v1 * v2, v2.get_scalar_product(v1), delta=.1)
        self.assertAlmostEqual(v1 * v2, v1 * v2, delta=.1)
        self.assertAlmostEqual(v1.get_scalar_product(v2), v2 * v1, delta=.1)
        self.assertAlmostEqual(v1.get_scalar_product(v2), 30.0, delta=.1)

    def test_difference(self):
        """Check VectorKD difference"""
        v1 = IMP.algebra.VectorKD([1.0, 2.0, 3.0, 4.0])
        v2 = IMP.algebra.VectorKD([10.0, 1.0, 2.0, 3.0])
        diff = v1 - v2
        v1 -= v2
        expected_diff = IMP.algebra.VectorKD([-9.0, 1.0, 1.0, 1.0])
        self.assertAlmostEqual((diff - expected_diff).get_magnitude(),
                               0, delta=.1)
        self.assertAlmostEqual((v1 - expected_diff).get_magnitude(),
                               0, delta=.1)

    def test_addition(self):
        """Check VectorKD addition"""
        v1 = IMP.algebra.VectorKD([1.0, 2.0, 3.0, 4.0])
        idv1 = id(v1)
        cppobj = str(v1.this)
        v2 = IMP.algebra.VectorKD([10.0, 1.0, 2.0, 3.0])
        sum = v1 + v2
        v1 += v2
        # Inplace addition should not change the Python object identity:
        self.assertEqual(id(v1), idv1)
        # The underlying C++ object pointer should be unchanged too:
        self.assertEqual(str(v1.this), cppobj)
        expected_sum = IMP.algebra.VectorKD([11.0, 3.0, 5.0, 7.0])
        self.assertAlmostEqual((sum - expected_sum).get_magnitude(),
                               0, delta=.1)
        self.assertAlmostEqual((v1 - expected_sum).get_magnitude(),
                               0, delta=.1)

    def test_scalar_multiplication(self):
        """Check VectorKD multiplication by a scalar"""
        v1 = IMP.algebra.VectorKD([1.0, 2.0, 3.0, 4.0])
        idv1 = id(v1)
        s1 = 3.0
        prod = v1 * s1
        v1 *= s1
        # Inplace multiplication should not change the Python object identity:
        self.assertEqual(id(v1), idv1)
        expected_prod = (3.0, 6.0, 9.0, 12.0)
        for i in range(3):
            self.assertAlmostEqual(prod[i], expected_prod[i], delta=.1)
            self.assertAlmostEqual(v1[i], expected_prod[i], delta=.1)

    def test_scalar_division(self):
        """Check VectorKD division by a scalar"""
        v1 = IMP.algebra.VectorKD([3.0, 6.0, 9.0, 27.0])
        idv1 = id(v1)
        s1 = 3.0
        prod = v1 / s1
        v1 /= s1
        # Inplace division should not change the Python object identity:
        self.assertEqual(id(v1), idv1)
        expected_prod = (1.0, 2.0, 3.0, 9.0)
        for i in range(3):
            self.assertEqual(prod[i], expected_prod[i])
            self.assertEqual(v1[i], expected_prod[i])

    def test_grid_interior_cover(self):
        """Check grid interior cover of a KD bounding box"""
        bb = IMP.algebra.BoundingBoxKD(IMP.algebra.VectorKD([0., 0.]),
                                       IMP.algebra.VectorKD([2., 3.]))
        pts = IMP.algebra.get_grid_interior_cover_by_spacing(bb, 1.0)
        got = sorted((round(p[0], 6), round(p[1], 6)) for p in pts)
        self.assertEqual(got, [(x + .5, y + .5) for x in range(2)
                               for y in range(3)])

    def test_pickle(self):
        """Test (un-)pickle of VectorKD"""
        v1 = IMP.algebra.VectorKD([3.0, 6.0, 9.0, 12.0])
        v2 = IMP.algebra.VectorKD([1., 2., 3.])
        v2.foo = 'bar'
        vdump = pickle.dumps((v1, v2))

        newv1, newv2 = pickle.loads(vdump)
        self.assertEqual(len(newv1), 4)
        self.assertEqual(len(newv2), 3)
        self.assertLess(IMP.algebra.get_distance(v1, newv1), 1e-4)
        self.assertLess(IMP.algebra.get_distance(v2, newv2), 1e-4)
        self.assertEqual(newv2.foo, 'bar')

        self.assertRaises(TypeError, v1._set_from_binary, 42)


if __name__ == '__main__':
    IMP.test.main()
