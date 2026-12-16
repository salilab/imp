"""The BBM PMI wrapper under JAX: its RestraintSet scored with JAX, and
IMP.pmi.macros.ReplicaExchange(use_jax=True) with BBM and excluded volume.
Needs TensorFlow (for the wrapper), PMI and JAX.
"""

import os
import sys
import warnings

# see expensive_test_jax.py
os.environ.setdefault("XLA_PYTHON_CLIENT_PREALLOCATE", "false")

import IMP  # noqa: E402
import IMP.core  # noqa: E402
import IMP.test  # noqa: E402

try:
    import jax  # noqa: F401
    import IMP.pmi.macros
    import IMP.pmi.restraints.stereochemistry
except ImportError:
    jax = None

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import medium_test_pmi_wrapper as pw  # noqa: E402
import bbm_jaxtests as jt  # noqa: E402

# float32 JAX vs float64 C++; see expensive_test_jax.py for the measured
# errors (relative 4.4e-6 on random poses, 4.2e-4 absolute near the mode)
RTOL = 2e-5
ATOL = 2e-3


def jax_score(rs):
    ji = jt.get_jax(rs)
    return float(ji.score_func(ji.get_jax_model()))


@IMP.test.skipIf(jax is None or pw.ifc is None,
                 "No JAX, TensorFlow or PMI")
class Tests(IMP.test.TestCase):

    def assertScore(self, cpp, jx):
        self.assertLessEqual(abs(cpp - jx), ATOL + RTOL * abs(cpp),
                             msg="C++ %r JAX %r" % (cpp, jx))

    def test_wrapper_rs_jax_equals_cpp(self):
        """The wrapper's RestraintSet scores the same with JAX, for every
           ambiguity mode and PMI weight"""
        m, hier, rbs = pw.build_system(2, 2)
        params = pw.make_params(hier)
        a0, a1 = pw.residue_range(hier, "alpha")
        b0, b1 = pw.residue_range(hier, "beta")
        specs = ((((a0, a1, "alpha", 0), (b0, b1, "beta", 0)), "explicit"),
                 (("alpha", "beta"), "single"),
                 (("alpha", "beta"), "all"))
        for (s1, s2), amb in specs:
            for weight in (1.0, 10.0):
                w = pw.make_wrapper(hier, s1, s2, params, ambiguity=amb,
                                    weight=weight)
                self.assertScore(w.evaluate(), jax_score(w.rs))

    def test_well_and_groove_jax(self):
        """The wrapper with well=True, and the PMI groove restraint over two
           such wrappers, score the same with JAX"""
        m, hier, rbs = pw.build_system(2, 2)
        params = pw.make_params(hier)
        for amb in ("single", "all"):
            for weight in (1.0, 3.0):
                w = pw.make_wrapper(hier, "alpha", "beta", params,
                                    ambiguity=amb, weight=weight,
                                    well=True, depth=8.0,
                                    label="w%s%g" % (amb, weight))
                self.assertScore(w.evaluate(), jax_score(w.rs))
        for depth in (8.0, 800.0):
            pairs = [pw.make_wrapper(hier, "alpha", "beta", params,
                                     ambiguity="single", well=True,
                                     depth=depth, label="g%s%g" % (k, depth))
                     for k in "ab"]
            with pw._quiet():
                g = IMP.bbm.restraints.GaussianVMFMixtureGrooveRestraint(
                    pairs, weight=2.0)
            self.assertScore(g.evaluate(), jax_score(g.rs))

    def test_replica_exchange_use_jax(self):
        """ReplicaExchange(use_jax=True) with BBM and excluded volume runs,
           writes the BBM score, and leaves an IMP model on which C++ and
           JAX agree"""
        if not jt.HAS_IMP_JAX:
            self.skipTest("IMP before IMP.jax cannot move rigid bodies "
                          "in JAX Monte Carlo")
        m, hier, rbs = pw.build_system(1, 1)
        params = pw.make_params(hier)
        # start away from the reference pose, so MC has something to do
        rb = rbs[("beta", 0)]
        pw.tu.set_frame(m, rb, IMP.algebra.Transformation3D(
            IMP.algebra.Vector3D(1.5, -1.0, 0.5)) * pw.tu.get_frame(rb))
        with pw._quiet():
            ev = IMP.pmi.restraints.stereochemistry.ExcludedVolumeSphere(
                included_objects=[hier], resolution=1)
            ev.add_to_model()
        bbm = pw.make_wrapper(hier, "alpha", "beta", params, label="ab")
        bbm.add_to_model()
        start = bbm.evaluate()
        movers = [IMP.core.RigidBodyMover(m, rb.get_particle_index(),
                                          1.0, 0.05) for rb in rbs.values()]
        with IMP.test.temporary_working_directory():
            with warnings.catch_warnings():
                # excluded volume scores all pairs under JAX
                warnings.simplefilter("ignore", IMP.JAXWarning)
                with pw._quiet():
                    rex = IMP.pmi.macros.ReplicaExchange(
                        m, root_hier=hier, monte_carlo_sample_objects=movers,
                        output_objects=[ev, bbm], monte_carlo_steps=50,
                        number_of_frames=2, number_of_best_scoring_models=0,
                        monte_carlo_temperature=1.0,
                        global_output_directory="out/", use_jax=True)
                    rex.execute_macro()
            with open(os.path.join("out", "stat.0.out")) as fh:
                stat = fh.read()
        self.assertIn("GaussianVMFMixturePairScore_ab", stat)
        end = bbm.evaluate()
        self.assertNotEqual(start, end)
        self.assertScore(end, jax_score(bbm.rs))


if __name__ == '__main__':
    IMP.test.main()
