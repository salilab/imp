import IMP
import IMP.test
import IMP.algebra
import random
import math


class Tests(IMP.test.TestCase):

    """Test rotations"""
    @IMP.test.expectedFailure
    def test_euler_angles(self):
        """test conversion of euler angles"""
        # Currently fails (see issue #303)
        n_tests = 1000
        print("Testing %d times" % n_tests)
        for i in range(n_tests):
            phi = math.radians(random.randint(0, 360))
            theta = math.radians(random.randint(0, 180))
            psi = math.radians(random.randint(0, 360))
            rot = IMP.algebra.get_rotation_from_fixed_zxz(phi, theta, psi)
            eu_angles = IMP.algebra.get_fixed_zxz_from_rotation(rot)
            phi1 = eu_angles.get_phi()
            psi1 = eu_angles.get_psi()
            theta1 = eu_angles.get_theta()
            rot1 = IMP.algebra.get_rotation_from_fixed_zxz(phi1, theta1, psi1)
            print("Test #%3d:" % i, end=' ')
            print("phi %5.2f / %5.2f theta %5.2f / %5.2f psi %5.2f / %5.2f"
                  % (phi, phi1, theta, theta1, psi, psi1))
            self.assertAlmostEqual(IMP.algebra.get_distance(rot, rot1), 0, 3)
        print()

    def test_euler_sampling(self):
        rots = IMP.algebra.get_uniformly_sampled_rotations(math.radians(30))
        print("number of rots", len(rots))
        self.assertEqual(552, len(rots))


    def test_euler_sampling_counts(self):
        """Check number of Euler samples for awkward step sizes"""
        def expected(deg):
            # phi_steps phis; theta over [0, 180] inclusive with one psi at
            # each pole, else ~360 * sin(theta) / deg psis
            phi_steps = int(360. / deg + 0.499 + 0.5)
            theta_steps = int(180. / deg + 0.499 + 0.5)
            dtheta = 180. / theta_steps
            n = 2
            for j in range(1, theta_steps):
                n += max(1, int(360. * math.sin(math.radians(j * dtheta))
                                / deg + 0.5))
            return phi_steps * n
        # Accumulating floating point steps used to add or drop samples
        # for these step sizes
        for deg in (7, 10, 11, 13, 17):
            rots = IMP.algebra.get_uniformly_sampled_rotations(
                math.radians(deg))
            self.assertEqual(len(rots), expected(deg))

if __name__ == '__main__':
    IMP.test.main()
