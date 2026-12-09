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
        # Tolerate 1 pixel error
        self.assertAlmostEqual(
            cross_correlation_coefficient, 1, delta=0.035,
            msg="Error in the complete alignment routine,"
                "ccc %f less than 0.965" % (cross_correlation_coefficient))

    def _get_polar_autocorrelation_fft(self, image):
        """Get the FFT of the polar-resampled autocorrelation of an image"""
        autoc = IMP.em2d.Image()
        IMP.em2d.get_autocorrelation2d(image, autoc)
        params = IMP.em2d.PolarResamplingParameters(image.get_data())
        params.set_estimated_number_of_angles(
            image.get_header().get_number_of_columns())
        params.create_maps_for_resampling()
        polar = IMP.em2d.Image()
        IMP.em2d.do_resample_polar(autoc.get_data(), polar.get_data(), params)
        fft = IMP.em2d.Image()
        IMP.em2d.get_fft_using_optimal_size(polar.get_data(), fft.get_data())
        return fft

    def assertImagesAlmostEqual(self, im1, im2, delta):
        rows = im1.get_header().get_number_of_rows()
        cols = im1.get_header().get_number_of_columns()
        for i in range(int(rows)):
            for j in range(int(cols)):
                self.assertAlmostEqual(im1(i, j), im2(i, j), delta=delta)

    def test_complete_alignment_no_preprocessing_apply(self):
        """Test complete alignment without preprocessing applies result"""
        name = self.get_input_file_name("1z5s-projection-2.spi")
        srw = IMP.em2d.SpiderImageReaderWriter()
        image = IMP.em2d.Image(name, srw)
        INPUT = IMP.em2d.Image()
        IMP.em2d.get_fft_using_optimal_size(image.get_data(),
                                            INPUT.get_data())
        POLAR1 = self._get_polar_autocorrelation_fft(image)
        # Rotations that are best aligned with either of the two
        # candidate rotations (which differ by pi) that are tried
        for angle in (0.7, 2.5, 3.9, 5.5):
            T = IMP.algebra.Transformation2D(
                IMP.algebra.Rotation2D(angle), IMP.algebra.Vector2D(3., -2.))
            transformed = IMP.em2d.Image()
            IMP.em2d.get_transformed(image.get_data(),
                                     transformed.get_data(), T)
            transformed.set_size(image)
            POLAR2 = self._get_polar_autocorrelation_fft(transformed)
            aligned = IMP.em2d.Image()
            aligned.set_data(transformed.get_data())
            result = IMP.em2d.get_complete_alignment_no_preprocessing(
                image.get_data(), INPUT.get_data(), POLAR1.get_data(),
                aligned.get_data(), POLAR2.get_data(), True)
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


if __name__ == '__main__':
    IMP.test.main()
