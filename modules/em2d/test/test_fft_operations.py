import IMP
import IMP.test
import IMP.core
import IMP.atom
import IMP.em2d
import IMP.em
import cmath
import math
import pickle
import random


def make_image(rows, cols, values=None):
    """Make an image with the given values (all zero by default)"""
    img = IMP.em2d.Image(rows, cols)
    for i in range(rows):
        for j in range(cols):
            img.set_value(i, j, 0. if values is None else values(i, j))
    return img


def make_random_image(rows, cols):
    return make_image(rows, cols, lambda i, j: random.uniform(-1., 1.))


class Tests(IMP.test.TestCase):

    def read_test_images(self):
        names = [self.get_input_file_name(n) for n in (
            "1e6v-subject-4-set-16-1.5-apix-0.5-SNR.spi",
            "1e6v-subject-15-set-16-1.5-apix-0.5-SNR.spi")]
        return IMP.em2d.read_images(names, IMP.em2d.SpiderImageReaderWriter())

    def assertImagesAlmostEqual(self, im1, im2, delta):
        rows = im1.get_header().get_number_of_rows()
        cols = im1.get_header().get_number_of_columns()
        self.assertEqual(rows, im2.get_header().get_number_of_rows())
        self.assertEqual(cols, im2.get_header().get_number_of_columns())
        for i in range(int(rows)):
            for j in range(int(cols)):
                self.assertAlmostEqual(im1(i, j), im2(i, j), delta=delta)

    def test_fourier_transform_empty(self):
        """Test empty FourierTransform2D"""
        f = IMP.em2d.FourierTransform2D()
        self.assertEqual(f.get_number_of_rows(), 0)
        self.assertEqual(f.get_number_of_columns(), 0)
        f = IMP.em2d.FourierTransform2D(3, 5)
        self.assertEqual(f.get_number_of_rows(), 3)
        self.assertEqual(f.get_number_of_columns(), 5)
        self.assertEqual(f.get_number_of_stored_columns(), 3)
        self.assertAlmostEqual(f.get_real(2, 4), 0., delta=1e-12)
        self.assertAlmostEqual(f.get_imaginary(2, 4), 0., delta=1e-12)
        self.assertEqual(str(f), "FourierTransform2D(3x5)")

    def test_get_fourier_transform(self):
        """Test get_fourier_transform() of a delta function"""
        for rows, cols in ((4, 6), (5, 9), (6, 5)):
            # Value 1 at (1, 2), zero elsewhere
            img = make_image(rows, cols, lambda i, j: float((i, j) == (1, 2)))
            f = IMP.em2d.get_fourier_transform(img.get_data())
            self.assertEqual(f.get_number_of_rows(), rows)
            self.assertEqual(f.get_number_of_columns(), cols)
            self.assertEqual(f.get_number_of_stored_columns(), cols // 2 + 1)
            # All values, including those that are not stored, are available
            for k in range(rows):
                for l in range(cols):
                    expected = cmath.exp(-2j * math.pi * (k / rows
                                                          + 2 * l / cols))
                    self.assertAlmostEqual(f.get_real(k, l), expected.real,
                                           delta=1e-9)
                    self.assertAlmostEqual(f.get_imaginary(k, l),
                                           expected.imag, delta=1e-9)

    def test_get_fourier_transform_padded(self):
        """Test get_fourier_transform() pads to an optimal size"""
        img = make_image(7, 11, lambda i, j: 1.)
        f = IMP.em2d.get_fourier_transform(img.get_data())
        self.assertEqual(IMP.em2d.get_optimal_dft_size(7), 8)
        self.assertEqual(IMP.em2d.get_optimal_dft_size(11), 12)
        self.assertEqual(f.get_number_of_rows(), 8)
        self.assertEqual(f.get_number_of_columns(), 12)
        # Zero-frequency term is the sum of all values
        self.assertAlmostEqual(f.get_real(0, 0), 77., delta=1e-9)
        self.assertAlmostEqual(f.get_imaginary(0, 0), 0., delta=1e-9)

    def test_fourier_transform_pickle(self):
        """Test (un-)pickle of FourierTransform2D"""
        img = make_random_image(6, 10)
        f = IMP.em2d.get_fourier_transform(img.get_data())
        newf = pickle.loads(pickle.dumps(f))
        self.assertEqual(newf.get_number_of_rows(), 6)
        self.assertEqual(newf.get_number_of_columns(), 10)
        for k in range(6):
            for l in range(10):
                self.assertEqual(newf.get_real(k, l), f.get_real(k, l))
                self.assertEqual(newf.get_imaginary(k, l),
                                 f.get_imaginary(k, l))

    def test_fourier_transform_packed_format(self):
        """Test native and packed (OpenCV) formats hold the same values"""
        for rows, cols in ((6, 8), (5, 9), (6, 9), (5, 8)):
            img = make_random_image(rows, cols)
            f = IMP.em2d.get_fourier_transform(img.get_data())
            packed = IMP.em2d.Image()
            with IMP.allow_deprecated():
                IMP.em2d.get_fft_using_optimal_size(img.get_data(),
                                                    packed.get_data())
            packed.set_size(rows, cols)

            def check(row, col, value):
                self.assertAlmostEqual(packed(row, col), value, delta=1e-9)
            # Columns 0 and (if cols is even) cols/2 of the transform are
            # stored as Re(0), Re(1), Im(1), Re(2), Im(2), ...
            # and Re(rows/2) last if rows is even
            for col, l in ((0, 0), (cols - 1, cols // 2)):
                if l == 0 or cols % 2 == 0:
                    check(0, col, f.get_real(0, l))
                    for k in range(1, (rows - 1) // 2 + 1):
                        check(2 * k - 1, col, f.get_real(k, l))
                        check(2 * k, col, f.get_imaginary(k, l))
                    if rows % 2 == 0:
                        check(rows - 1, col, f.get_real(rows // 2, l))
            # Other columns hold (Re, Im) pairs for every row
            for k in range(rows):
                for l in range(1, (cols - 1) // 2 + 1):
                    check(k, 2 * l - 1, f.get_real(k, l))
                    check(k, 2 * l, f.get_imaginary(k, l))

    def test_get_correlation2d_fourier_transform(self):
        """Test correlation of two images given their Fourier transforms"""
        images = self.read_test_images()
        corr = IMP.em2d.Image()
        IMP.em2d.get_correlation2d(images[0], images[1], corr)
        f0 = IMP.em2d.get_fourier_transform(images[0].get_data())
        f1 = IMP.em2d.get_fourier_transform(images[1].get_data())
        fcorr = IMP.em2d.Image()
        IMP.em2d.get_correlation2d(f0, f1, fcorr.get_data())
        fcorr.set_size(corr)
        self.assertImagesAlmostEqual(fcorr, corr, delta=1e-6)

    def test_get_correlation2d_fourier_transform_shift(self):
        """Test correlation of Fourier transforms finds the shift"""
        for rows, cols in ((8, 10), (9, 15), (8, 15)):
            img = make_random_image(rows, cols)
            # Circularly shift by 2 rows and 3 columns
            shifted = make_image(rows, cols,
                                 lambda i, j: img((i - 2) % rows,
                                                  (j - 3) % cols))
            f = IMP.em2d.get_fourier_transform(img.get_data())
            fs = IMP.em2d.get_fourier_transform(shifted.get_data())
            corr = IMP.em2d.Image()
            IMP.em2d.get_correlation2d(fs, f, corr.get_data())
            corr.set_size(rows, cols)
            peak = max(((corr(i, j), i, j) for i in range(rows)
                        for j in range(cols)))
            # Zero shift is at (rows // 2, cols // 2)
            self.assertEqual(peak[1:], (rows // 2 + 2, cols // 2 + 3))
            # Peak value is the sum of squares
            sumsq = sum(img(i, j) ** 2 for i in range(rows)
                        for j in range(cols))
            self.assertAlmostEqual(peak[0], sumsq, delta=1e-6)

    def test_get_correlation2d_fourier_transform_packed(self):
        """Test correlation of native and packed (OpenCV) formats agree"""
        images = self.read_test_images()
        packed = [IMP.em2d.Image(), IMP.em2d.Image()]
        pcorr = IMP.em2d.Image()
        pcorr.set_size(images[0])
        with IMP.allow_deprecated():
            for img, p in zip(images, packed):
                IMP.em2d.get_fft_using_optimal_size(img.get_data(),
                                                    p.get_data())
            IMP.em2d.get_correlation2d_no_preprocessing(
                packed[0].get_data(), packed[1].get_data(), pcorr.get_data())
        f = [IMP.em2d.get_fourier_transform(img.get_data())
             for img in images]
        fcorr = IMP.em2d.Image()
        IMP.em2d.get_correlation2d(f[0], f[1], fcorr.get_data())
        fcorr.set_size(images[0])
        self.assertImagesAlmostEqual(fcorr, pcorr, delta=1e-6)

    def test_get_correlation2d_fourier_transform_size(self):
        """Test correlation of Fourier transforms of different sizes"""
        f1 = IMP.em2d.FourierTransform2D(4, 6)
        f2 = IMP.em2d.FourierTransform2D(4, 8)
        corr = IMP.em2d.Image()
        if IMP.get_check_level() >= IMP.USAGE:
            self.assertRaisesUsageException(
                IMP.em2d.get_correlation2d, f1, f2, corr.get_data())

    def test_get_autocorrelation2d(self):
        """ Test autocorrelation of an image"""
        name = self.get_input_file_name("1z5s-projection-2.spi")
        srw = IMP.em2d.SpiderImageReaderWriter()
        image = IMP.em2d.Image(name, srw)
        corr = IMP.em2d.Image()
        IMP.em2d.get_autocorrelation2d(image, corr)
        IMP.em2d.do_normalize(corr, True)
        rows = image.get_header().get_number_of_rows()
        cols = image.get_header().get_number_of_columns()
        fn_corr = self.get_input_file_name("autocorrelation_img.spi")
        stored_corr = IMP.em2d.Image(fn_corr, srw)
        for i in range(0, int(rows)):
            for j in range(0, int(cols)):
                self.assertAlmostEqual(
                    corr(i, j), stored_corr(i, j), delta=0.001,
                    msg="Autocorrelation image is different than stored")

    def test_get_correlation2d(self):
        """ Test the correlation between two images using FFT"""
        names = [0, 0]
        names[0] = self.get_input_file_name(
            "1e6v-subject-4-set-16-1.5-apix-0.5-SNR.spi")
        names[1] = self.get_input_file_name(
            "1e6v-subject-15-set-16-1.5-apix-0.5-SNR.spi")

        srw = IMP.em2d.SpiderImageReaderWriter()
        images = IMP.em2d.read_images(names, srw)
        corr = IMP.em2d.Image()
        IMP.em2d.get_correlation2d(images[0], images[1], corr)
        IMP.em2d.do_normalize(corr)
        name = self.get_input_file_name("correlation_img.spi")
        stored_corr = IMP.em2d.Image(name, srw)
        rows = stored_corr.get_header().get_number_of_rows()
        cols = stored_corr.get_header().get_number_of_columns()
        for i in range(0, int(rows)):
            for j in range(0, int(cols)):
                self.assertAlmostEqual(
                    corr(i, j), stored_corr(i, j), delta=0.001,
                    msg="Correlation image is different than stored")


if __name__ == '__main__':
    IMP.test.main()
