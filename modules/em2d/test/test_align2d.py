import IMP
import IMP.test
import IMP.core
import IMP.atom
import IMP.em2d
import IMP.em
import random
import math


class Tests(IMP.test.TestCase):

    def test_rotational_alignment(self):
        """ Test the rotational alignment in 2D routine (new) """
        random.seed()
        name = self.get_input_file_name("1z5s-projection-2.spi")
        srw = IMP.em2d.SpiderImageReaderWriter()
        image = IMP.em2d.Image()
        image.read(name, srw)
        rotated = IMP.em2d.Image()
        # random rotation
        angle = random.random() * 2 * math.pi
        rot = IMP.algebra.Rotation2D(angle)
        transformation = IMP.algebra.Transformation2D(rot)
        IMP.em2d.get_transformed(image.get_data(), rotated.get_data(),
                                 transformation)

        result = IMP.em2d.get_rotational_alignment(
            image.get_data(), rotated.get_data(), True)
        determined_angle = result[0].get_rotation().get_angle()
        # approximately 6 degrees tolerance, 0.1 rad.
        x = angle + determined_angle
        modulo = (
            abs(x %
                (2 * math.pi)) < 0.1) or (abs(x %
                                          (2 * math.pi) - 2 * math.pi) < 0.1)
        self.assertEqual(
            modulo, True, msg="Angles applied %f and "
            "determined %f are different, difference %f"
            % (angle, determined_angle, x))

    def test_translational_alignment(self):
        """ Test the translational alignment in 2D routine """
        random.seed()
        name = self.get_input_file_name("1z5s-projection-2.spi")
        srw = IMP.em2d.SpiderImageReaderWriter()
        image = IMP.em2d.Image()
        image.read(name, srw)
        translated = IMP.em2d.Image()
        # random translation
        trans = IMP.algebra.Vector2D(
            random.random() * 10,
            random.random() * 10)
        transformation = IMP.algebra.Transformation2D(trans)
        IMP.em2d.get_transformed(image.get_data(), translated.get_data(),
                                 transformation)
        result = IMP.em2d.get_translational_alignment(
            image.get_data(), translated.get_data(), True)
        # -1 to get the translation applied to reference.
        # Result contains the translation required for align the second matrix
        determined_trans = (-1) * result[0].get_translation()
        # Tolerate 1 pixel error
        self.assertAlmostEqual(
            abs(determined_trans[0] - trans[0]), 0, delta=1,
            msg="1st coordinate is incorrect: Applied %f Determined %f"
                % (trans[0], determined_trans[0]))
        self.assertAlmostEqual(
            abs(determined_trans[1] - trans[1]), 0, delta=1,
            msg="2nd coordinate is incorrect: Applied %f Determined %f"
                % (trans[1], determined_trans[1]))

    def test_subpixel_translational_alignment(self):
        """Test the axis of subpixel refinement in translational alignment"""
        def blob(row, col):
            img = IMP.em2d.Image(64, 64)
            for i in range(64):
                for j in range(64):
                    img.set_value(i, j, math.exp(
                        -((i - row) ** 2 + (j - col) ** 2) / 8.))
            return img
        reference = blob(32., 32.)
        # Shift by a whole number of rows but a fraction of a column
        moved = blob(33., 35.3)
        result = IMP.em2d.get_translational_alignment(
            reference.get_data(), moved.get_data())
        # The translation is (column, row) and moves the blob back
        shift = result[0].get_translation()
        self.assertAlmostEqual(shift[1], -1., delta=1e-6)
        self.assertLess(shift[0], -3.01)
        self.assertGreater(shift[0], -3.5)

    def test_complete_alignment(self):
        """ Test the complete alignment in 2D routine (new) """
        random.seed()
        name = self.get_input_file_name("1z5s-projection-2.spi")
        srw = IMP.em2d.SpiderImageReaderWriter()
        image = IMP.em2d.Image()
        image.read(name, srw)
        transformed = IMP.em2d.Image()

        rot = IMP.algebra.Rotation2D(random.random() * 2 * math.pi)
        trans = IMP.algebra.Vector2D(
            random.random() * 10,
            random.random() * 10)

        T = IMP.algebra.Transformation2D(rot, trans)
        IMP.em2d.get_transformed(image.get_data(), transformed.get_data(), T)

        result = IMP.em2d.get_complete_alignment(image.get_data(),
                                                 transformed.get_data(), True)
        cross_correlation_coefficient = result.second
        # The rotation is only determined to within a few degrees (the polar
        # resampling uses ~4.5 degree steps), so for some random
        # transformations the score is only ~0.96 even for a correct alignment
        self.assertAlmostEqual(
            cross_correlation_coefficient, 1, delta=0.05,
            msg="Error in the complete alignment routine,"
                "ccc %f less than 0.95" % (cross_correlation_coefficient))

    def _get_polar_autocorrelation(self, image):
        """Get the polar-resampled autocorrelation of an image"""
        autoc = IMP.em2d.Image()
        IMP.em2d.get_autocorrelation2d(image, autoc)
        params = IMP.em2d.PolarResamplingParameters(image.get_data())
        params.set_estimated_number_of_angles(
            image.get_header().get_number_of_columns())
        params.create_maps_for_resampling()
        polar = IMP.em2d.Image()
        IMP.em2d.do_resample_polar(autoc.get_data(), polar.get_data(), params)
        return polar

    def _get_polar_autocorrelation_fft(self, image):
        """Get the Fourier transform of the polar-resampled autocorrelation
           of an image"""
        polar = self._get_polar_autocorrelation(image)
        return IMP.em2d.get_fourier_transform(polar.get_data())

    def _get_packed_fft(self, m):
        """Get the FFT of a matrix in OpenCV's packed format"""
        fft = IMP.em2d.Image()
        with IMP.allow_deprecated():
            IMP.em2d.get_fft_using_optimal_size(m, fft.get_data())
        return fft

    def _get_packed_polar_autocorrelation_fft(self, image):
        """Get the FFT of the polar-resampled autocorrelation of an image,
           in OpenCV's packed format"""
        polar = self._get_polar_autocorrelation(image)
        return self._get_packed_fft(polar.get_data())

    def _read_image(self):
        name = self.get_input_file_name("1z5s-projection-2.spi")
        srw = IMP.em2d.SpiderImageReaderWriter()
        return IMP.em2d.Image(name, srw)

    def _get_transformed(self, image, angle, shift):
        T = IMP.algebra.Transformation2D(IMP.algebra.Rotation2D(angle),
                                         IMP.algebra.Vector2D(*shift))
        transformed = IMP.em2d.Image()
        IMP.em2d.get_transformed(image.get_data(), transformed.get_data(), T)
        transformed.set_size(image)
        return transformed

    def assertImagesAlmostEqual(self, im1, im2, delta):
        rows = im1.get_header().get_number_of_rows()
        cols = im1.get_header().get_number_of_columns()
        for i in range(int(rows)):
            for j in range(int(cols)):
                self.assertAlmostEqual(im1(i, j), im2(i, j), delta=delta)

    def assertTransformationsAlmostEqual(self, t1, t2, delta):
        self.assertAlmostEqual(t1.get_rotation().get_angle(),
                               t2.get_rotation().get_angle(), delta=delta)
        for i in range(2):
            self.assertAlmostEqual(t1.get_translation()[i],
                                   t2.get_translation()[i], delta=delta)

    def test_complete_alignment_no_preprocessing_apply(self):
        """Test complete alignment without preprocessing applies result"""
        image = self._read_image()
        INPUT = IMP.em2d.get_fourier_transform(image.get_data())
        POLAR1 = self._get_polar_autocorrelation_fft(image)
        # Rotations that are best aligned with either of the two
        # candidate rotations (which differ by pi) that are tried
        for angle in (0.7, 2.5, 3.9, 5.5):
            transformed = self._get_transformed(image, angle, (3., -2.))
            POLAR2 = self._get_polar_autocorrelation_fft(transformed)
            aligned = IMP.em2d.Image()
            aligned.set_data(transformed.get_data())
            result = IMP.em2d.get_complete_alignment_no_preprocessing(
                image.get_data(), INPUT, POLAR1, aligned.get_data(), POLAR2,
                True)
            self.assertGreater(result[1], 0.95)
            # The returned transformation should have been applied
            expected = IMP.em2d.Image()
            IMP.em2d.get_transformed(transformed.get_data(),
                                     expected.get_data(), result[0])
            expected.set_size(image)
            self.assertImagesAlmostEqual(aligned, expected, delta=1e-6)
            self.assertAlmostEqual(
                IMP.em2d.get_cross_correlation_coefficient(
                    image.get_data(), aligned.get_data()),
                result[1], delta=1e-6)

    def test_complete_alignment_no_preprocessing_packed(self):
        """Test complete alignment with native and packed FFT formats"""
        image = self._read_image()
        INPUT = IMP.em2d.get_fourier_transform(image.get_data())
        POLAR1 = self._get_polar_autocorrelation_fft(image)
        packed_INPUT = self._get_packed_fft(image.get_data())
        packed_POLAR1 = self._get_packed_polar_autocorrelation_fft(image)
        for angle in (0.7, 3.9):
            transformed = self._get_transformed(image, angle, (3., -2.))
            POLAR2 = self._get_polar_autocorrelation_fft(transformed)
            packed_POLAR2 = self._get_packed_polar_autocorrelation_fft(
                transformed)
            aligned = IMP.em2d.Image()
            aligned.set_data(transformed.get_data())
            result = IMP.em2d.get_complete_alignment_no_preprocessing(
                image.get_data(), INPUT, POLAR1, aligned.get_data(), POLAR2,
                True)
            packed_aligned = IMP.em2d.Image()
            packed_aligned.set_data(transformed.get_data())
            with IMP.allow_deprecated():
                packed_result = \
                    IMP.em2d.get_complete_alignment_no_preprocessing(
                        image.get_data(), packed_INPUT.get_data(),
                        packed_POLAR1.get_data(), packed_aligned.get_data(),
                        packed_POLAR2.get_data(), True)
            self.assertTransformationsAlmostEqual(result[0],
                                                  packed_result[0], 1e-6)
            self.assertAlmostEqual(result[1], packed_result[1], delta=1e-6)
            self.assertImagesAlmostEqual(aligned, packed_aligned, 1e-6)

    def test_translational_alignment_no_preprocessing(self):
        """Test translational alignment with preprocessed data"""
        image = self._read_image()
        translated = self._get_transformed(image, 0., (4., -3.))
        F1 = IMP.em2d.get_fourier_transform(image.get_data())
        F2 = IMP.em2d.get_fourier_transform(translated.get_data())
        result = IMP.em2d.get_translational_alignment_no_preprocessing(F1, F2)
        # Should move the translated image back
        shift = result[0].get_translation()
        self.assertAlmostEqual(shift[0], -4., delta=0.1)
        self.assertAlmostEqual(shift[1], 3., delta=0.1)
        # Should match alignment without preprocessing
        ref_result = IMP.em2d.get_translational_alignment(
            image.get_data(), translated.get_data())
        self.assertTransformationsAlmostEqual(result[0], ref_result[0], 1e-6)
        self.assertAlmostEqual(result[1], ref_result[1], delta=1e-6)
        # Should match the same alignment with OpenCV's packed format
        P1 = self._get_packed_fft(image.get_data())
        P2 = self._get_packed_fft(translated.get_data())
        with IMP.allow_deprecated():
            packed_result = \
                IMP.em2d.get_translational_alignment_no_preprocessing(
                    P1.get_data(), P2.get_data())
        self.assertTransformationsAlmostEqual(result[0], packed_result[0],
                                              1e-6)
        self.assertAlmostEqual(result[1], packed_result[1], delta=1e-6)

    def test_translational_alignment_no_preprocessing_padded(self):
        """Test translational alignment of padded Fourier transforms"""
        def blob(row, col):
            img = IMP.em2d.Image(61, 61)
            for i in range(61):
                for j in range(61):
                    img.set_value(i, j, math.exp(
                        -((i - row) ** 2 + (j - col) ** 2) / 8.))
            return img
        reference = blob(30., 30.)
        moved = blob(33., 25.)
        F1 = IMP.em2d.get_fourier_transform(reference.get_data())
        F2 = IMP.em2d.get_fourier_transform(moved.get_data())
        # 61 is not 5-smooth, so the matrices are padded to 64x64
        self.assertEqual(F1.get_number_of_rows(), 64)
        self.assertEqual(F1.get_number_of_columns(), 64)
        result = IMP.em2d.get_translational_alignment_no_preprocessing(F1, F2)
        # The translation is (column, row) and moves the blob back
        shift = result[0].get_translation()
        self.assertAlmostEqual(shift[0], 5., delta=0.1)
        self.assertAlmostEqual(shift[1], -3., delta=0.1)

    def test_rotational_alignment_no_preprocessing(self):
        """Test rotational alignment with preprocessed data"""
        image = self._read_image()
        rotated = self._get_transformed(image, 0.8, (0., 0.))
        POLAR1 = self._get_polar_autocorrelation_fft(image)
        POLAR2 = self._get_polar_autocorrelation_fft(rotated)
        result = IMP.em2d.get_rotational_alignment_no_preprocessing(POLAR1,
                                                                    POLAR2)
        # The autocorrelation is symmetric, so the angle is determined only
        # up to a multiple of pi
        angle = result[0].get_rotation().get_angle() + 0.8
        self.assertAlmostEqual(math.fmod(angle, math.pi), 0.,
                               delta=0.1)
        self.assertEqual(result[0].get_translation()[0], 0.)
        self.assertEqual(result[0].get_translation()[1], 0.)
        # Should match the same alignment with OpenCV's packed format
        P1 = self._get_packed_polar_autocorrelation_fft(image)
        P2 = self._get_packed_polar_autocorrelation_fft(rotated)
        with IMP.allow_deprecated():
            packed_result = \
                IMP.em2d.get_rotational_alignment_no_preprocessing(
                    P1.get_data(), P2.get_data())
        self.assertTransformationsAlmostEqual(result[0], packed_result[0],
                                              1e-6)
        # Rotational scores are large (~1e10), so use a relative tolerance
        self.assertAlmostEqual(result[1], packed_result[1],
                               delta=1e-9 * abs(packed_result[1]))

    def test_complete_alignment_with_centers_no_preprocessing(self):
        """Test alignment with centers and preprocessed data"""
        image = self._read_image()
        rotated = self._get_transformed(image, 0.8, (0., 0.))
        POLAR1 = self._get_polar_autocorrelation_fft(image)
        POLAR2 = self._get_polar_autocorrelation_fft(rotated)
        c1 = IMP.algebra.Vector2D(1., 2.)
        c2 = IMP.algebra.Vector2D(-3., 4.)
        result = IMP.em2d.get_complete_alignment_with_centers_no_preprocessing(
            c1, c2, POLAR1, POLAR2)
        # The rotation should map c2 onto c1
        mapped = result[0].get_transformed(c2)
        self.assertLess(IMP.algebra.get_distance(mapped, c1), 1e-6)
        rot_result = IMP.em2d.get_rotational_alignment_no_preprocessing(
            POLAR1, POLAR2)
        self.assertAlmostEqual(result[1], rot_result[1], delta=1e-6)
        # Should match the same alignment with OpenCV's packed format
        P1 = self._get_packed_polar_autocorrelation_fft(image)
        P2 = self._get_packed_polar_autocorrelation_fft(rotated)
        with IMP.allow_deprecated():
            packed_result = \
                IMP.em2d.get_complete_alignment_with_centers_no_preprocessing(
                    c1, c2, P1.get_data(), P2.get_data())
        self.assertTransformationsAlmostEqual(result[0], packed_result[0],
                                              1e-6)
        # Rotational scores are large (~1e10), so use a relative tolerance
        self.assertAlmostEqual(result[1], packed_result[1],
                               delta=1e-9 * abs(packed_result[1]))


if __name__ == '__main__':
    IMP.test.main()
