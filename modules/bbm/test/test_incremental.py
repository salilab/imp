"""Incremental (score_moved) Monte Carlo must agree with full scoring.

Protects do_get_inputs(): with set_score_moved(True), IMP only re-scores
restraints whose inputs moved, so the rigid bodies must be listed as inputs.
"""

import os
import sys

import numpy as np

import IMP
import IMP.algebra
import IMP.core
import IMP.test
import IMP.bbm

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bbm_testutil as tu  # noqa: E402


class Tests(IMP.test.TestCase):

    def _check(self, m, restraints, rbs, nsteps=200):
        sf = IMP.core.RestraintsScoringFunction(restraints)
        mc = IMP.core.MonteCarlo(m)
        mc.set_scoring_function(sf)
        mc.set_score_moved(True)
        mc.set_kt(1.0)
        mc.set_return_best(False)
        for rb in rbs:
            rb.set_coordinates_are_optimized(True)
        mc.add_movers([IMP.core.RigidBodyMover(m, rb.get_particle_index(),
                                               1.0, 0.05) for rb in rbs])
        n_moved = 0
        last = sf.evaluate(False)
        for _ in range(nsteps):
            mc.optimize(1)
            # the energy MC tracks incrementally must equal a full re-score
            e = sf.evaluate(False)
            self.assertAlmostEqual(mc.get_last_accepted_energy(), e,
                                   delta=1e-9 * max(1.0, abs(e)))
            if e != last:
                n_moved += 1
            last = e
        # the test is meaningless if nothing was accepted
        self.assertGreater(n_moved, 10)

    def test_single_pair(self):
        """One copy pair"""
        m, iface, rb0, rb1, _, _ = tu.make_rigid_pair(tu.MODEL_PDBS[0])
        r = tu.make_restraint(m, iface, tu.P_MM)
        self._check(m, [r], [rb0, rb1])

    def test_ambiguous_with_second_restraint(self):
        """Three copy pairs sharing body A, plus an unrelated restraint so
           that not every restraint is re-scored at every step"""
        rng = np.random.default_rng(30)
        m = IMP.Model()
        pdb = tu.MODEL_PDBS[0]
        rba, pisa = tu.make_rigid_body(m, tu.read_ca_coords(pdb, "A"), "A")
        rbs, ifaces = [rba], []
        for i in range(3):
            rb, pisb = tu.make_rigid_body(m, tu.read_ca_coords(pdb, "B"),
                                          "B%d" % i)
            if i > 0:
                tu.set_frame(m, rb, IMP.algebra.Transformation3D(
                    IMP.algebra.Vector3D(*rng.normal(scale=3, size=3)))
                    * tu.get_frame(rb))
            rbs.append(rb)
            ifaces.append(tu.make_interface(m, pisa, pisb))
        r = tu.make_restraint(m, ifaces, tu.P_MM, beta=2.0)
        # harmonic tether on one copy only
        other = IMP.core.SingletonRestraint(
            m, IMP.core.DistanceToSingletonScore(
                IMP.core.Harmonic(0, 1), IMP.algebra.Vector3D(0, 0, 0)),
            rbs[2].get_particle_index())
        self._check(m, [r, other], rbs)


if __name__ == '__main__':
    IMP.test.main()
