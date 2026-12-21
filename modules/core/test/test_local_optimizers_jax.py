import functools
import IMP
import IMP.test
import IMP.core
import IMP.algebra
try:
    import jax
except ImportError:
    jax = None


class CountingOptimizerState(IMP.OptimizerState):
    """Count updates, and record the score at each update"""

    def __init__(self, m, sf, period=1):
        super().__init__(m, "CountingOptimizerState%1%")
        self.sf = sf
        self.scores = []
        self.set_period(period)

    def do_update(self, call):
        self.scores.append(self.sf.evaluate(False))

    def _get_jax(self, state_index):
        return None


class PlateauRestraint(IMP.Restraint):
    """Near-linear slope leading to a minimum at x=-4, with a high,
       completely flat, plateau beyond x=-10. This is the same function
       as PlateauFunc in test_cg_optimizer.py, but implemented in JAX."""

    def __init__(self, m, p, key):
        super().__init__(m, "PlateauRestraint%1%")
        self.p, self.key = p, key

    def do_get_inputs(self):
        return [self.p]

    def _get_jax(self, space):
        import jax.numpy as jnp

        def score(jm, pi, name):
            x = jm[name][pi]
            return jnp.where(
                x < -10.0, 10.0,
                jnp.where(x < -3.0, 0.497 * (x + 4.0) ** 2 - 3.488,
                          x + 0.001 * x * x))
        f = functools.partial(score, pi=int(self.p.get_index()),
                              name=self.key.get_string())
        return self._wrap_jax(f, keys=[self.key])


def setup_chain(n=6, fix_first=True):
    """Make a chain of particles connected by harmonic springs, starting
       from random coordinates"""
    IMP.random_number_generator.seed(42)
    m = IMP.Model()
    bb = IMP.algebra.BoundingBox3D(IMP.algebra.Vector3D(0, 0, 0),
                                   IMP.algebra.Vector3D(10, 10, 10))
    ps = []
    for i in range(n):
        d = IMP.core.XYZ.setup_particle(
            IMP.Particle(m), IMP.algebra.get_random_vector_in(bb))
        d.set_coordinates_are_optimized(not (fix_first and i == 0))
        ps.append(d)
    rs = [IMP.core.DistanceRestraint(m, IMP.core.Harmonic(2.0, 1.0), a, b)
          for a, b in zip(ps[:-1], ps[1:])]
    sf = IMP.core.RestraintsScoringFunction(rs)
    return m, ps, sf


def get_coords(ps):
    return [d.get_coordinates() for d in ps]


class Tests(IMP.test.TestCase):

    def run_both(self, make_opt, nsteps):
        """Run the optimizer in C++ and JAX from the same starting point.
           Return the (score, coordinates) for each."""
        results = []
        for use_jax in (False, True):
            m, ps, sf = setup_chain()
            opt = make_opt(m)
            opt.set_scoring_function(sf)
            if use_jax:
                score = opt._optimize_jax(nsteps)
            else:
                score = opt.optimize(nsteps)
            # The returned score should match the model state
            self.assertAlmostEqual(score, sf.evaluate(False), delta=1e-3)
            results.append((score, get_coords(ps)))
        return results

    @IMP.test.skipIf(jax is None, "No JAX support")
    def test_steepest_descent(self):
        """Compare JAX and C++ SteepestDescent"""
        def make_opt(m):
            sd = IMP.core.SteepestDescent(m)
            sd.set_step_size(0.1)
            return sd
        (cpp_score, cpp_coords), (jax_score, jax_coords) = self.run_both(
            make_opt, 50)
        self.assertAlmostEqual(cpp_score, jax_score, delta=1e-3)
        for c, j in zip(cpp_coords, jax_coords):
            self.assertLess(IMP.algebra.get_distance(c, j), 1e-3)

    @IMP.test.skipIf(jax is None, "No JAX support")
    def test_steepest_descent_threshold(self):
        """Test JAX SteepestDescent stops at the threshold"""
        m, ps, sf = setup_chain()
        sd = IMP.core.SteepestDescent(m)
        sd.set_scoring_function(sf)
        sd.set_threshold(5.0)
        score = sd._optimize_jax(1000)
        self.assertLess(score, 5.0)
        self.assertGreater(score, 1.0)

    @IMP.test.skipIf(jax is None, "No JAX support")
    def test_conjugate_gradients(self):
        """Compare JAX and C++ ConjugateGradients"""
        (cpp_score, cpp_coords), (jax_score, jax_coords) = self.run_both(
            IMP.core.ConjugateGradients, 100)
        # CG should find the global minimum here
        self.assertAlmostEqual(cpp_score, 0., delta=1e-3)
        self.assertAlmostEqual(jax_score, 0., delta=1e-3)

    @IMP.test.skipIf(jax is None, "No JAX support")
    def test_conjugate_gradients_max_change(self):
        """Test JAX ConjugateGradients with max_change"""
        def make_opt(m):
            cg = IMP.core.ConjugateGradients(m)
            cg.set_max_change(0.05)
            return cg
        (cpp_score, cpp_coords), (jax_score, jax_coords) = self.run_both(
            make_opt, 10)
        self.assertAlmostEqual(cpp_score, jax_score, delta=1e-2)

    @IMP.test.skipIf(jax is None, "No JAX support")
    def test_conjugate_gradients_plateau(self):
        """Test JAX ConjugateGradients recovers from a step onto a plateau"""
        m = IMP.Model()
        k = IMP.FloatKey("foo")
        p = IMP.Particle(m)
        p.add_attribute(k, 0., True)
        r = PlateauRestraint(m, p, k)
        _ = r.do_get_inputs()
        cg = IMP.core.ConjugateGradients(m)
        cg.set_scoring_function([r])
        # The line search overshoots onto the plateau, where successive trial
        # points have equal scores and zero derivatives. This should not
        # result in NaN scores or coordinates.
        score = cg._optimize_jax(20)
        self.assertAlmostEqual(p.get_value(k), -4.0, delta=0.1)
        self.assertAlmostEqual(score, -3.488, delta=0.01)

    @IMP.test.skipIf(jax is None, "No JAX support")
    def test_fixed_particles(self):
        """Non-optimized particles should not move"""
        for cls in (IMP.core.SteepestDescent, IMP.core.ConjugateGradients):
            m, ps, sf = setup_chain()
            start = ps[0].get_coordinates()
            opt = cls(m)
            opt.set_scoring_function(sf)
            opt._optimize_jax(20)
            self.assertLess(IMP.algebra.get_distance(
                ps[0].get_coordinates(), start), 1e-6)
            self.assertLess(sf.evaluate(False), 5.0)

    @IMP.test.skipIf(jax is None, "No JAX support")
    def test_float_attribute(self):
        """Test optimization of a non-XYZ attribute"""
        for cls in (IMP.core.SteepestDescent, IMP.core.ConjugateGradients):
            m = IMP.Model()
            k = IMP.FloatKey("foo")
            p = IMP.Particle(m)
            p.add_attribute(k, 0., True)
            ss = IMP.core.AttributeSingletonScore(IMP.core.Harmonic(5., 1.),
                                                  k)
            r = IMP.core.SingletonRestraint(m, ss, p)
            opt = cls(m)
            opt.set_scoring_function([r])
            score = opt._optimize_jax(100)
            self.assertAlmostEqual(score, 0., delta=1e-3)
            self.assertAlmostEqual(p.get_value(k), 5., delta=1e-2)

    @IMP.test.skipIf(jax is None, "No JAX support")
    def test_optimizer_states(self):
        """Test that IMP OptimizerStates are called during JAX runs"""
        for cls in (IMP.core.SteepestDescent, IMP.core.ConjugateGradients):
            m, ps, sf = setup_chain()
            opt = cls(m)
            opt.set_scoring_function(sf)
            os1 = CountingOptimizerState(m, sf)
            os2 = CountingOptimizerState(m, sf, period=3)
            opt.add_optimizer_states([os1, os2])
            score = opt._optimize_jax(50)
            self.assertGreater(len(os1.scores), 3)
            self.assertEqual(len(os2.scores), len(os1.scores) // 3)
            # Scores seen by the OptimizerState should come from the
            # (synced) optimization trajectory, so should go down
            self.assertLess(os1.scores[-1], os1.scores[0])
            self.assertLessEqual(score, os1.scores[0])

    @IMP.test.skipIf(jax is None, "No JAX support")
    def test_cg_no_attributes(self):
        """JAX ConjugateGradients with nothing to optimize should fail"""
        m, ps, sf = setup_chain()
        for p in ps:
            p.set_coordinates_are_optimized(False)
        cg = IMP.core.ConjugateGradients(m)
        cg.set_scoring_function(sf)
        self.assertRaises(IMP.ModelException, cg._optimize_jax, 10)

    @IMP.test.skipIf(jax is None, "No JAX support")
    def test_zero_steps(self):
        """JAX SteepestDescent with zero steps should do nothing"""
        m, ps, sf = setup_chain()
        start = get_coords(ps)
        sd = IMP.core.SteepestDescent(m)
        sd.set_scoring_function(sf)
        self.assertAlmostEqual(sd._optimize_jax(0), 0., delta=1e-6)
        for a, b in zip(start, get_coords(ps)):
            self.assertLess(IMP.algebra.get_distance(a, b), 1e-6)

    @IMP.test.skipIf(jax is None, "No JAX support")
    def test_periodic_space(self):
        """JAX local optimizers should not accept periodic boundaries"""
        import IMP.jax
        m, ps, sf = setup_chain()
        space = IMP.jax.PeriodicSpace([10., 10., 10.])
        for cls in (IMP.core.SteepestDescent, IMP.core.ConjugateGradients):
            opt = cls(m)
            opt.set_scoring_function(sf)
            self.assertRaises(NotImplementedError, opt._optimize_jax, 10,
                              space=space)


if __name__ == '__main__':
    IMP.test.main()
