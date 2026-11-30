import IMP
import IMP.test
import IMP.algebra


def get_nn(vs, i):
    bd = 1000000
    bi = []
    cv = vs[i]
    for ci in range(0, len(vs)):
        if ci == i:
            continue
        cd = (vs[i] - vs[ci]).get_magnitude()
        if cd < 1.1 * bd:
            # print "best is " + str(ci)
            bd = cd
            bi = [ci]
    for ci in range(0, len(vs)):
        if ci == i:
            continue
        cd = (vs[i] - vs[ci]).get_magnitude()
        if cd < 1.1 * bd:
            # print "best is " + str(ci)
            bd = cd
            bi.append(ci)
    return bi


class Tests(IMP.test.TestCase):

    def test_nn_query(self):
        """Check that NN queries work"""
        bb = IMP.algebra.BoundingBox3D(IMP.algebra.Vector3D(-50, -50, -50),
                                       IMP.algebra.Vector3D(50, 50, 50))

        vecs = []
        for i in range(10):
            vecs.append(IMP.algebra.get_random_vector_in(bb))
        nn = IMP.algebra.NearestNeighbor3D(vecs)
        for i in range(10):
            v = IMP.algebra.get_random_vector_in(bb)
            # find the nearest neighbor of v using nn:
            n1 = nn.get_nearest_neighbor(v)
            # find the nearest neighbor of v independently:
            closest_v = 0
            min_dist = IMP.algebra.get_distance(v, vecs[closest_v])
            for j in range(1, 10):
                if min_dist > IMP.algebra.get_distance(v, vecs[j]):
                    min_dist = IMP.algebra.get_distance(v, vecs[j])
                    closest_v = j
            print(n1, closest_v)
            # verify n1 is indeed nearest neighbor:
            self.assertEqual(n1, closest_v)

    def test_nn_functionality(self):
        """Check that nearest neighbor works"""
        nump = 60
        vs = []
        for i in range(0, nump):
            v = IMP.algebra.get_random_vector_in(
                IMP.algebra.get_unit_bounding_box_3d())
            vs.append(v)
        nn = IMP.algebra.NearestNeighbor3D(vs)
        for i in range(0, nump):
            cnn = nn.get_nearest_neighbor(i)
            self.assertNotEqual(cnn, i)
            rnn = get_nn(vs, i)
            # print i
            print("start", i)
            print("vs", vs[i])
            print("cnn", cnn)
            print("rnn", rnn)
            print(vs[cnn], (vs[i] - vs[cnn]).get_magnitude())
            for x in rnn:
                print(vs[x], (vs[x] - vs[i]).get_magnitude())
            # print
            self.assertNotEqual(rnn.index(cnn), -1)

    def get_line_points(self):
        V = IMP.algebra.Vector3D
        return [V(0, 0, 0), V(10, 0, 0), V(1, 0, 0), V(2, 0, 0)]

    def test_nn_query_vector(self):
        """Check k nearest neighbors of an arbitrary point"""
        nn = IMP.algebra.NearestNeighbor3D(self.get_line_points())
        q = IMP.algebra.Vector3D(1.1, 0, 0)
        self.assertEqual(list(nn.get_nearest_neighbors(q, 1)), [2])
        self.assertEqual(sorted(nn.get_nearest_neighbors(q, 2)), [2, 3])
        self.assertEqual(sorted(nn.get_nearest_neighbors(q, 3)), [0, 2, 3])
        # Asking for more neighbors than points returns all points
        self.assertEqual(sorted(nn.get_nearest_neighbors(q, 6)),
                         [0, 1, 2, 3])

    def test_in_ball_index(self):
        """Check points within a distance of a given point"""
        nn = IMP.algebra.NearestNeighbor3D(self.get_line_points())
        self.assertEqual(sorted(nn.get_in_ball(2, 1.5)), [0, 3])
        self.assertEqual(sorted(nn.get_in_ball(0, 2.5)), [2, 3])
        self.assertEqual(list(nn.get_in_ball(1, 1.0)), [])
        self.assertEqual(list(nn.get_in_ball(0, 0.0)), [])

    def test_nn_query_index(self):
        """Check k nearest neighbors of a given point"""
        nn = IMP.algebra.NearestNeighbor3D(self.get_line_points())
        self.assertEqual(list(nn.get_nearest_neighbors(3, 1)), [2])
        self.assertEqual(sorted(nn.get_nearest_neighbors(3, 2)), [0, 2])
        # Asking for more neighbors than there are returns all other points
        self.assertEqual(sorted(nn.get_nearest_neighbors(0, 5)), [1, 2, 3])
        self.assertEqual(sorted(nn.get_nearest_neighbors(1, 3)), [0, 2, 3])

    def test_object_info(self):
        """Test object get_type_name() and get_version_info()"""
        v1 = IMP.algebra.Vector3D(1, 2, 3)
        nn = IMP.algebra.NearestNeighbor3D([v1])
        self.assertEqual(nn.get_type_name(), "NearestNeighborD")
        self.assertEqual(nn.get_version_info().get_module(), "IMP::algebra")
        # Should get the same information using the Object base class
        m = IMP.Model()
        mk = IMP.ModelKey("data_key")
        m.add_data(mk, nn)
        obj_nn = m.get_data(mk)
        self.assertIs(type(obj_nn), IMP.Object)
        self.assertEqual(obj_nn.get_type_name(), "NearestNeighborD")
        self.assertEqual(obj_nn.get_version_info().get_module(),
                         "IMP::algebra")


if __name__ == '__main__':
    IMP.test.main()
