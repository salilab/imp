import IMP
import IMP.test
import IMP.em2d
import pickle
import random


class Tests(IMP.test.TestCase):

    def test_pickle(self):
        """Test (un-)pickle of MatchTemplateResult"""
        r = IMP.em2d.MatchTemplateResult((1, 2), 42.0)
        dump = pickle.dumps(r)
        newr = pickle.loads(dump)
        self.assertEqual(newr.pair, (1, 2))
        self.assertAlmostEqual(newr.cross_correlation, 42.0, delta=1e-4)

    def test_best_template_matches(self):
        """Test finding the best matches of a template in an image"""
        srw = IMP.em2d.SpiderImageReaderWriter()
        image = IMP.em2d.Image(
            self.get_input_file_name("1z5s-projection-0.spi"), srw)
        # Template from the image (rows 20-35, columns 26-41), plus noise
        row, col, size = 20, 26, 16
        rng = random.Random(42)
        templ = IMP.em2d.Image(size, size)
        for i in range(size):
            for j in range(size):
                templ.set_value(i, j, image(row + i, col + j)
                                + rng.gauss(0., 0.05))
        matches = IMP.em2d.get_best_template_matches(
            image.get_data(), templ.get_data(), 3)
        self.assertEqual(len(matches), 3)
        self.assertEqual(matches[0].pair, (row, col))
        self.assertGreater(matches[0].cross_correlation, 0.99)
        self.assertLessEqual(matches[0].cross_correlation, 1.)
        # Matches are sorted by decreasing correlation
        self.assertGreaterEqual(matches[0].cross_correlation,
                                matches[1].cross_correlation)
        self.assertGreaterEqual(matches[1].cross_correlation,
                                matches[2].cross_correlation)

    def test_best_template_matches_reference(self):
        """Test best template matches against a direct computation"""
        rng = random.Random(7)
        rows, cols, trows, tcols = 6, 7, 3, 2
        image = IMP.em2d.Image(rows, cols)
        templ = IMP.em2d.Image(trows, tcols)
        for i in range(rows):
            for j in range(cols):
                image.set_value(i, j, rng.uniform(0., 1.))
        for i in range(trows):
            for j in range(tcols):
                templ.set_value(i, j, rng.uniform(0., 1.))
        expected = []
        tnorm = sum(templ(a, b) ** 2 for a in range(trows)
                    for b in range(tcols)) ** 0.5
        for i in range(rows - trows + 1):
            for j in range(cols - tcols + 1):
                num = sum(templ(a, b) * image(i + a, j + b)
                          for a in range(trows) for b in range(tcols))
                wnorm = sum(image(i + a, j + b) ** 2 for a in range(trows)
                            for b in range(tcols)) ** 0.5
                expected.append((-num / (wnorm * tnorm), (i, j)))
        expected.sort()
        for n in (0, 1, 5, len(expected), len(expected) + 3):
            matches = IMP.em2d.get_best_template_matches(
                image.get_data(), templ.get_data(), n)
            self.assertEqual(len(matches), min(n, len(expected)))
            for m, (cc, pair) in zip(matches, expected):
                self.assertEqual(m.pair, pair)
                self.assertAlmostEqual(m.cross_correlation, -cc, delta=1e-6)


if __name__ == '__main__':
    IMP.test.main()
