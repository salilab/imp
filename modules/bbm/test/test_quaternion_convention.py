"""Check quaternions sign convention that BBM inherits from IMP.

BBM doesn't do any quaternion sign handling as it it only reads
get_quaternion() out of transforms returned by IMP. The poses it clusters
and scores are therefore canonical (q0 >= 0) only because IMP's make
them canonical.

Keep this test in case future IMP drops the canonicalization.
"""

import contextlib
import os
import sys

import numpy as np

import IMP
import IMP.algebra
import IMP.atom
import IMP.core
import IMP.pmi.macros
import IMP.pmi.topology
import IMP.test
import IMP.bbm

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bbm_testutil as tu  # noqa: E402

_DATA = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "examples", "data")

# number of random draws used by the statistical tests. A single uncanonical
# sign would fail these. A large number ensures we cover S^3 broadly
N_TRIALS = 100


def _quat(rot):
    return np.array(list(rot.get_quaternion()))


def _random_unit_quaternion(rng):
    q = rng.normal(size=4)
    return q / np.linalg.norm(q)


class ConventionTests(IMP.test.TestCase):
    """The IMP required by BBM depends"""

    def test_constructor_canonicalizes_negative_scalar_part(self):
        """Rotation3D(a,b,c,d) must negate the quaternion when a < 0"""
        q = np.array([-0.5, 0.5, 0.5, 0.5])
        out = _quat(IMP.algebra.Rotation3D(*q))
        self.assertGreaterEqual(out[0], 0.0)
        # it must flip the WHOLE quaternion, not just the scalar part:
        # negating q0 alone would be a different rotation
        self.assertLess(np.abs(out - (-q)).max(), 1e-12)

    def test_constructor_keep_canonical_quaternion_unchanged(self):
        """A quaternion that is already canonical must pass through unchanged"""
        q = np.array([0.5, -0.5, 0.5, 0.5])
        out = _quat(IMP.algebra.Rotation3D(*q))
        self.assertLess(np.abs(out - q).max(), 1e-12)

    def test_constructor_canonicalizes_random_quaternions(self):
        """Every Rotation3D built from random coefficients has q0 >= 0"""
        rng = tu.get_rng(0)
        for _ in range(N_TRIALS):
            q = _random_unit_quaternion(rng)
            out = _quat(IMP.algebra.Rotation3D(*q))
            self.assertGreaterEqual(out[0], 0.0)
            # same rotation, up to sign
            self.assertAlmostEqual(abs(float(out @ q)), 1.0, delta=1e-9)

    def test_compose_returns_canonical_quaternions(self):
        """compose() is what the rigid-body fast path uses;
           it must canonicalize
        """
        # the explicit case that would be negative without canonicalization
        a = IMP.algebra.Rotation3D(0.1, np.sqrt(1 - 0.01), 0.0, 0.0)
        self.assertGreaterEqual(_quat(IMP.algebra.compose(a, a))[0], 0.0)

        rng = tu.get_rng(1)
        for _ in range(N_TRIALS):
            ra = IMP.algebra.Rotation3D(*_random_unit_quaternion(rng))
            rb = IMP.algebra.Rotation3D(*_random_unit_quaternion(rng))
            self.assertGreaterEqual(_quat(IMP.algebra.compose(ra, rb))[0], 0.0)

    def test_transformation_composition_returns_canonical_quaternions(self):
        """The fast path composes Transformation3Ds and inverts them"""
        rng = tu.get_rng(2)
        for _ in range(N_TRIALS):
            ta = IMP.algebra.Transformation3D(
                IMP.algebra.Rotation3D(*_random_unit_quaternion(rng)),
                IMP.algebra.Vector3D(*rng.normal(size=3)))
            tb = IMP.algebra.Transformation3D(
                IMP.algebra.Rotation3D(*_random_unit_quaternion(rng)),
                IMP.algebra.Vector3D(*rng.normal(size=3)))
            rot = (ta * tb.get_inverse()).get_rotation()
            self.assertGreaterEqual(_quat(rot)[0], 0.0)

    def test_kabsch_alignment_returns_canonical_quaternions(self):
        """get_transformation_aligning_first_to_second is the slow-path source"""
        rng = tu.get_rng(3)
        for _ in range(N_TRIALS):
            pts = IMP.algebra.Vector3Ds(
                [IMP.algebra.Vector3D(*x) for x in rng.normal(size=(8, 3)) * 10])
            tr = IMP.algebra.Transformation3D(
                IMP.algebra.Rotation3D(*_random_unit_quaternion(rng)),
                IMP.algebra.Vector3D(*rng.normal(size=3)))
            moved = IMP.algebra.Vector3Ds([tr * p for p in pts])
            rot = IMP.algebra.get_transformation_aligning_first_to_second(
                pts, moved).get_rotation()
            self.assertGreaterEqual(_quat(rot)[0], 0.0)


class PoseTests(IMP.test.TestCase):
    """ Quaternions sign convention through get_pose_transform()"""

    @classmethod
    def setUpClass(cls):
        cls.model = IMP.Model()
        with open(os.devnull, "w") as null:
            with contextlib.redirect_stdout(null):
                bs = IMP.pmi.macros.BuildSystem(cls.model, resolutions={1, 10})
                topo = IMP.pmi.topology.TopologyReader(
                    topology_file=os.path.join(_DATA, "topology.txt"),
                    pdb_dir=_DATA, fasta_dir=_DATA)
                bs.add_state(topo)
                cls.root_hier, cls.dof = bs.execute_macro(
                    max_rb_trans=1, max_rb_rot=0.05)

    def _select(self, molecule, resolution=1):
        sel = IMP.atom.Selection(self.root_hier, molecule=molecule,
                                 resolution=resolution)
        return [p for p in sel.get_selected_particles()
                if IMP.core.RigidMember.get_is_setup(p)]

    def _rigid_interface(self):
        """Interface on rigid members get_pose_transform takes the fast path"""
        ps0, ps1 = self._select("alpha"), self._select("beta")
        iface = IMP.bbm.RigidInterface(
            self.model, [p.get_index() for p in ps0],
            [p.get_index() for p in ps1])
        iface.set_reference(
            IMP.algebra.Vector3Ds(
                [IMP.core.XYZ(p).get_coordinates() for p in ps0]),
            IMP.algebra.Vector3Ds(
                [IMP.core.XYZ(p).get_coordinates() for p in ps1]))
        return iface, ps0, ps1

    def test_pose_quaternion_is_canonical(self):
        """BBM poses and scores must have q0 >= 0

           Covers rotations near 180 deg, where q0 -> 0 and an uncanonicalized
           product is most likely to come back negative. (Fixed later)
        """
        iface, _, ps1 = self._rigid_interface()
        rb1 = IMP.core.RigidMember(ps1[0]).get_rigid_body()
        start = rb1.get_reference_frame()
        rng = tu.get_rng(4)
        try:
            smallest = 1.0
            for _ in range(N_TRIALS):
                rot = IMP.algebra.Rotation3D(*_random_unit_quaternion(rng))
                t = IMP.algebra.Vector3D(*rng.normal(scale=20, size=3))
                rb1.set_reference_frame(IMP.algebra.ReferenceFrame3D(
                    IMP.algebra.Transformation3D(rot, t)))
                self.model.update()
                w = _quat(iface.get_pose_transform().get_rotation())[0]
                self.assertGreaterEqual(w, 0.0)
                smallest = min(smallest, w)
            self.assertLess(smallest, 0.05)
        finally:
            rb1.set_reference_frame(start)
            self.model.update()


if __name__ == "__main__":
    IMP.test.main()
