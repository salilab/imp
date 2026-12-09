import IMP
import IMP.test
import IMP.core
import IMP.atom
import IMP.em2d


class Tests(IMP.test.TestCase):

    def _get_particles(self, m):
        prot = IMP.atom.read_pdb(self.get_input_file_name("1z5s.pdb"), m,
                                 IMP.atom.ATOMPDBSelector())
        return IMP.core.get_leaves(prot)

    def _check_coarse_registration(self, method):
        m = IMP.Model()
        particles = self._get_particles(m)
        pixel_size = 1.5
        resolution = 8.5
        rows = cols = 64
        n_projections = 6
        options = IMP.em2d.ProjectingOptions(pixel_size, resolution)
        regs = IMP.em2d.get_evenly_distributed_registration_results(
            n_projections)
        projections = IMP.em2d.get_projections(particles, regs, rows, cols,
                                               options)
        # Use two of the projections (generated separately) as the subjects
        subject_indexes = [4, 1]
        subjects = IMP.em2d.get_projections(
            particles, [regs[i] for i in subject_indexes], rows, cols,
            options)
        params = IMP.em2d.Em2DRestraintParameters(pixel_size, resolution,
                                                  n_projections)
        params.save_match_images = False
        params.coarse_registration_method = method
        finder = IMP.em2d.ProjectionFinder()
        finder.setup(IMP.em2d.EM2DScore(), params)
        finder.set_model_particles(particles)
        finder.set_subjects(subjects)
        finder.set_projections(projections)
        finder.get_coarse_registration()
        results = finder.get_registration_results()
        self.assertEqual(len(results), len(subject_indexes))
        for i, r in zip(subject_indexes, results):
            # Each subject should match its own projection
            self.assertEqual(r.get_projection_index(), i)
            self.assertGreater(r.get_ccc(), 0.99)

    def test_coarse_registration_preprocessing(self):
        """Test coarse registration with FFT preprocessing"""
        self._check_coarse_registration(IMP.em2d.ALIGN2D_PREPROCESSING)

    def test_coarse_registration_no_preprocessing(self):
        """Test coarse registration without preprocessing"""
        self._check_coarse_registration(IMP.em2d.ALIGN2D_NO_PREPROCESSING)

    def test_coarse_registration_with_centers(self):
        """Test coarse registration using centers of gravity"""
        self._check_coarse_registration(IMP.em2d.ALIGN2D_WITH_CENTERS)


if __name__ == '__main__':
    IMP.test.main()
