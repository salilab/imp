"""write_component_pdbs and render_mixture_model_modes write all the atoms
of the template, with selection2 at the component mean pose.

The check reads each written file back and measures its pose with
RigidInterface, as the restraint does. Templates are the reference itself,
the reference with chain B moved (a template need not be in the reference
pose) and another model of the complex (nor in the same conformation).
"""

import contextlib
import math
import os
import tempfile
from types import SimpleNamespace

import IMP
import IMP.algebra
import IMP.atom
import IMP.core
import IMP.test
try:
    import tensorflow as tf
except ImportError:
    tf = None
import IMP.bbm
if tf:
    import IMP.bbm.interface_cluster as ifc


# all-atom models (the PDB files in test/input have only CA atoms)
_AF = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "examples", "data", "1gp2-alpha-beta_alphafold_structures")


@contextlib.contextmanager
def _quiet():
    with open(os.devnull, "w") as null:
        with contextlib.redirect_stdout(null):
            yield


def _quaternion(axis, angle):
    axis = IMP.algebra.Vector3D(*axis).get_unit_vector()
    return IMP.algebra.get_rotation_about_axis(
        axis, angle).get_quaternion()


def _n_atoms(pdb_file):
    m = IMP.Model()
    rh = IMP.atom.read_pdb(pdb_file, m, IMP.atom.get_default_pdb_selector())
    return len(IMP.atom.get_leaves(rh))


@IMP.test.skipIf(tf is None, "No tensorflow")
class Tests(IMP.test.TestCase):

    def setUp(self):
        IMP.test.TestCase.setUp(self)
        self.tmp = tempfile.TemporaryDirectory()
        self.ref_pdb = os.path.join(_AF, "model_0.pdb")

    def tearDown(self):
        self.tmp.cleanup()
        IMP.test.TestCase.tearDown(self)

    def _params(self, resolution):
        """Two components, with the reference from the reference PDB"""
        m, _, (ps0, ps1) = ifc.get_particles_from_pdb(
            self.ref_pdb, "A", "B", resolution=resolution)
        assert m  # keep the model alive while ps0 and ps1 are read
        rp = ifc.ReferencePoints()
        return SimpleNamespace(
            resolution=resolution,
            weights=[0.7, 0.3],
            mu_q=[_quaternion((0, 0, 1), 0.3),
                  _quaternion((1, 1, 0), 1.0)],
            mu_t=[IMP.algebra.Vector3D(1.0, 2.0, 3.0),
                  IMP.algebra.Vector3D(-5.0, 0.0, 4.0)],
            kappa=10.0, sigma=[1.0, 1.0, 1.0],
            ref_coords_0=[p.get_coordinates() for p in ps0],
            ref_coords_1=[p.get_coordinates() for p in ps1],
            ref_indices_0=rp(ps0), ref_indices_1=rp(ps1))

    def _moved_template(self):
        """The reference with chain B rotated and translated"""
        m = IMP.Model()
        rh = IMP.atom.read_pdb(self.ref_pdb, m,
                               IMP.atom.get_default_pdb_selector())
        tr = IMP.algebra.Transformation3D(
            IMP.algebra.get_rotation_about_axis(
                IMP.algebra.Vector3D(0.2, 1, 0.5).get_unit_vector(), 0.8),
            IMP.algebra.Vector3D(7.0, -3.0, 12.0))
        for p in IMP.atom.Selection(rh, chain="B").get_selected_particles():
            IMP.core.transform(IMP.core.XYZ(p), tr)
        path = os.path.join(self.tmp.name, "moved.pdb")
        IMP.atom.write_pdb(rh, path)
        return path

    def _templates(self):
        return {"reference": self.ref_pdb,
                "moved": self._moved_template(),
                "other model": os.path.join(_AF, "model_1.pdb")}

    def _assert_pose(self, pdb_file, params, k):
        m, _, ps = ifc.get_particles_from_pdb(
            pdb_file, "A", "B", resolution=params.resolution)
        iface = IMP.bbm.RigidInterface(m, *ps)
        iface.set_reference(params.ref_coords_0, params.ref_coords_1,
                            params.ref_indices_0, params.ref_indices_1)
        tr = iface.get_pose_transform()
        q = tr.get_rotation().get_quaternion()
        # angle between the rotations; the PDB format rounds to 1e-3 A
        dot = abs(sum(q[i] * params.mu_q[k][i] for i in range(4)))
        self.assertLess(2 * math.acos(min(dot, 1.0)), 1e-3)
        d = tr.get_translation() - params.mu_t[k]
        self.assertLess(d.get_magnitude(), 5e-3)

    def test_write_component_pdbs(self):
        for resolution in (1, 10):
            params = self._params(resolution)
            for name, template in self._templates().items():
                with self.subTest(resolution=resolution, template=name):
                    out = os.path.join(self.tmp.name,
                                       f"{resolution}_{name}")
                    with _quiet():
                        records = ifc.write_component_pdbs(
                            params, template, out, "A", "B",
                            resolution=resolution)
                    self.assertEqual([r["mixture_index"] for r in records],
                                     [0, 1])
                    for r in records:
                        path = os.path.join(out, r["pdb_file"])
                        # every heavy atom, not only the CA
                        self.assertEqual(_n_atoms(path), _n_atoms(template))
                        self._assert_pose(path, params, r["mixture_index"])

    def test_render_mixture_model_modes(self):
        params = self._params(1)
        prefix = os.path.join(self.tmp.name, "mode")
        template = self._moved_template()
        with _quiet():
            ifc.render_mixture_model_modes(template, prefix, params)
        for k, w in enumerate(params.weights):
            path = f"{prefix}_w={w}.pdb"
            self.assertEqual(_n_atoms(path), _n_atoms(template))
            self._assert_pose(path, params, k)


if __name__ == "__main__":
    IMP.test.main()
