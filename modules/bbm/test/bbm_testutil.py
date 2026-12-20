"""Shared fixtures for the BBM tests.

Not a test module itself (no test_ prefix). Everything here is
TensorFlow-free, so tests that use it don't need TF installed: PDBs are
read with IMP.atom.read_pdb directly and the reference indices are
hard-coded (see REF_INDICES_0/1).
"""

import os
import pickle

import numpy as np

import IMP
import IMP.algebra
import IMP.atom
import IMP.core
import IMP.bbm

INPUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "input")
REF_PDB = os.path.join(INPUT, "1gp2_alpha_beta_model_ref.pdb")
MODEL_PDBS = [os.path.join(INPUT, "1gp2_alpha_beta_model_%d.pdb" % i)
              for i in (1, 2)]

# Output of IMP.bbm.interface_cluster.ReferencePoints()(ps) on chains A and B
# of REF_PDB, with ps from get_particles_from_pdb(REF_PDB, "A", "B").
# Computed once with TF installed; test_bbm_testutil.py checks they still
# match when TF is available.
REF_INDICES_0 = [43, 29, 133, 66, 303, 327, 202]
REF_INDICES_1 = [231, 19, 90, 159, 42, 193, 273]

# matches EPS in GaussianVMFMixturePairRestraint.h
EPS = 1e-9


# (pdb, chain) -> CA coordinates as tuples; parsing is slow in debug builds
_CA_COORDS = {}


def read_ca_coords(pdb, chain):
    """CA coordinates of one chain, as new Vector3Ds, in file order"""
    key = (os.path.abspath(pdb), chain)
    if key not in _CA_COORDS:
        m = IMP.Model()
        h = IMP.atom.read_pdb(pdb, m, IMP.atom.CAlphaPDBSelector())
        ps = IMP.atom.Selection(h, chain_id=chain).get_selected_particles()
        _CA_COORDS[key] = tuple(tuple(IMP.core.XYZ(p).get_coordinates())
                                for p in ps)
    return [IMP.algebra.Vector3D(*xyz) for xyz in _CA_COORDS[key]]


def get_reference(with_indices=True):
    """Arguments for RigidInterface.set_reference() from REF_PDB"""
    c0 = read_ca_coords(REF_PDB, "A")
    c1 = read_ca_coords(REF_PDB, "B")
    if with_indices:
        return c0, c1, REF_INDICES_0, REF_INDICES_1
    return c0, c1


def _make_particles(m, coords, name):
    pis = []
    for i, c in enumerate(coords):
        p = IMP.Particle(m, "%s_%d" % (name, i))
        IMP.core.XYZR.setup_particle(p, IMP.algebra.Sphere3D(c, 1.0))
        pis.append(p.get_index())
    return pis


def make_rigid_body(m, coords, name):
    """One XYZR particle per coordinate, all members of one rigid body.
       Returns (rb, member ParticleIndexes in the same order as coords)."""
    pis = _make_particles(m, coords, name)
    rb = IMP.core.RigidBody.setup_particle(
        IMP.Particle(m, name), IMP.core.XYZs([m.get_particle(pi)
                                              for pi in pis]))
    return rb, pis


def make_flexible_body(m, coords, name):
    """Same particles as make_rigid_body but no rigid body, so
       RigidInterface takes its fallback (non-rigid) path"""
    return _make_particles(m, coords, name)


def make_interface(m, pis0, pis1, with_indices=True):
    iface = IMP.bbm.RigidInterface(m, pis0, pis1)
    iface.set_reference(*get_reference(with_indices))
    return iface


def make_rigid_pair(pdb, with_indices=True):
    """Model with chains A and B of pdb as two rigid bodies, and their
       interface. Returns (m, iface, rb0, rb1, pis0, pis1)."""
    m = IMP.Model()
    rb0, pis0 = make_rigid_body(m, read_ca_coords(pdb, "A"), "A")
    rb1, pis1 = make_rigid_body(m, read_ca_coords(pdb, "B"), "B")
    iface = make_interface(m, pis0, pis1, with_indices)
    return m, iface, rb0, rb1, pis0, pis1


def make_flexible_pair(pdb, with_indices=True):
    """As make_rigid_pair, without rigid bodies.
       Returns (m, iface, pis0, pis1)"""
    m = IMP.Model()
    pis0 = make_flexible_body(m, read_ca_coords(pdb, "A"), "A")
    pis1 = make_flexible_body(m, read_ca_coords(pdb, "B"), "B")
    iface = make_interface(m, pis0, pis1, with_indices)
    return m, iface, pis0, pis1


def set_frame(m, rb, tr):
    """Put rigid body rb at local->global transformation tr"""
    rb.set_reference_frame(IMP.algebra.ReferenceFrame3D(tr))
    m.update()


def get_frame(rb):
    return rb.get_reference_frame().get_transformation_to()


def get_rng(seed):
    """Seeded random number generator.

    NumPy older than 1.17 (e.g. on RHEL 8) has no default_rng(); RandomState
    provides the same methods (normal, uniform) but different numbers."""
    if hasattr(np.random, 'default_rng'):
        return np.random.default_rng(seed)
    else:
        return np.random.RandomState(seed)


def random_rotation(rng):
    q = rng.normal(size=4)
    return IMP.algebra.Rotation3D(*(q / np.linalg.norm(q)))


def random_transform(rng, max_t=20.0):
    return IMP.algebra.Transformation3D(
        random_rotation(rng),
        IMP.algebra.Vector3D(*rng.normal(scale=max_t, size=3)))


def get_centroid(m, pis):
    c = IMP.algebra.Vector3D(0, 0, 0)
    for pi in pis:
        c += IMP.core.XYZ(m, pi).get_coordinates()
    return c / len(pis)


def rotation_about_point(center, axis, angle):
    """Transformation3D rotating by angle (radians) about axis through
       center"""
    rot = IMP.algebra.get_rotation_about_axis(
        IMP.algebra.Vector3D(*axis).get_unit_vector(), angle)
    return IMP.algebra.Transformation3D(rot, center - rot * center)


def pose_array(tr):
    """Transformation3D -> np.array (q0, q1, q2, q3, t0, t1, t2)"""
    return np.array(list(tr.get_rotation().get_quaternion())
                    + list(tr.get_translation()))


def copy_coordinates(m_from, pis_from, m_to, pis_to):
    """Copy global coordinates particle by particle (e.g. from a rigid-body
       model into a flexible one)"""
    for a, b in zip(pis_from, pis_to):
        IMP.core.XYZ(m_to, b).set_coordinates(
            IMP.core.XYZ(m_from, a).get_coordinates())


# --- parameter sets ---------------------------------------------------------

def _normalize(q):
    q = np.asarray(q, dtype=float)
    return q / np.linalg.norm(q)


def _load_mm():
    with open(os.path.join(INPUT, "mm_params.pkl"), "rb") as fh:
        d = pickle.load(fh)
    return dict(weights=np.asarray(d["weights"], dtype=float),
                mu_q=np.asarray(d["mu_q"], dtype=float),
                kappa=float(d["kappa"]),
                mu_t=np.asarray(d["mu_t"], dtype=float),
                sigma=np.asarray(d["sigma"], dtype=float))


P_MM = _load_mm()

# mimics the production PDZ3/PBM parameters: sharp in both rotation and
# translation
P_TIGHT = dict(weights=np.array([1.0]),
               mu_q=np.array([_normalize([0.989, 0.148, 0.006, 0.017])]),
               kappa=427.0,
               mu_t=np.array([[-0.02, 0.04, 0.05]]),
               sigma=np.array([0.114, 0.114, 0.383]))

# one component with zero weight
P_ZEROW = dict(weights=np.array([0.7, 0.3, 0.0]),
               mu_q=np.array([_normalize([1, 0, 0, 0]),
                              _normalize([0.9, 0.3, 0.1, 0.0]),
                              _normalize([0.7, 0.0, 0.7, 0.1])]),
               kappa=20.0,
               mu_t=np.array([[0., 0., 0.], [1., -2., 3.], [-5., 0., 2.]]),
               sigma=np.array([1.0, 1.5, 2.0]))

# mean rotation ~180 degrees about x, so q0 ~ 0 near the mode; stresses the
# q0 >= 0 canonicalization
P_180 = dict(weights=np.array([1.0]),
             mu_q=np.array([_normalize([0.01, 1, 0, 0])]),
             kappa=50.0,
             mu_t=np.array([[0., 0., 0.]]),
             sigma=np.array([1.0, 1.0, 1.0]))

# kappa <= 0.1: small-x branch of safe_log_bessel_i
P_SMALLK = dict(weights=np.array([0.5, 0.5]),
                mu_q=np.array([_normalize([1, 0, 0, 0]),
                               _normalize([0.5, 0.5, 0.5, 0.5])]),
                kappa=0.05,
                mu_t=np.array([[0., 0., 0.], [3., 3., 3.]]),
                sigma=np.array([2.0, 2.0, 2.0]))

# kappa >= 700: Hankel-expansion branch of safe_log_bessel_i
P_BIGK = dict(weights=np.array([1.0]),
              mu_q=np.array([_normalize([1, 0, 0, 0])]),
              kappa=1000.0,
              mu_t=np.array([[0., 0., 0.]]),
              sigma=np.array([0.5, 0.5, 0.5]))

PARAMETER_SETS = dict(P_MM=P_MM, P_TIGHT=P_TIGHT, P_ZEROW=P_ZEROW,
                      P_180=P_180, P_SMALLK=P_SMALLK, P_BIGK=P_BIGK)


def _cpp_args(P):
    return ([float(x) for x in P["weights"]],
            [IMP.algebra.Vector4D(*x) for x in P["mu_q"]],
            float(P["kappa"]),
            [IMP.algebra.Vector3D(*x) for x in P["mu_t"]],
            [float(x) for x in P["sigma"]])


def make_restraint(m, ifaces, P, priors=None, beta=None):
    """C++ restraint on one RigidInterface (single-interface constructor) or
       on a list of them (ambiguous constructor; uniform priors and beta=1
       unless given)"""
    if isinstance(ifaces, IMP.bbm.RigidInterface):
        assert priors is None and beta is None
        return IMP.bbm.GaussianVMFMixturePairRestraint(
            m, ifaces, *_cpp_args(P))
    ifaces = list(ifaces)
    if priors is None:
        priors = [1.0 / len(ifaces)] * len(ifaces)
    if beta is None:
        beta = 1.0
    return IMP.bbm.GaussianVMFMixturePairRestraint(
        m, ifaces, [float(p) for p in priors], *_cpp_args(P), float(beta))


# --- NumPy re-computation of the C++ score ----------------------------------

def safe_log(x):
    return np.log(np.maximum(EPS, x))


def log_constant(P):
    """logconst_ as computed in GaussianVMFMixturePairRestraint::init()

       log I_1 comes from IMP.bbm.safe_log_bessel_i itself, so this does
       not check that function (test_safe_log_bessel_i.py does).
    """
    return (safe_log(P["kappa"]) - 3.5 * np.log(2 * np.pi)
            - IMP.bbm.safe_log_bessel_i(float(P["kappa"]))
            - np.sum(safe_log(P["sigma"])))


def log_cosh(x):
    """log(cosh(x)) without overflow, as log_cosh() in the C++ header"""
    ax = np.abs(x)
    return ax + np.log1p(np.exp(-2.0 * ax)) - np.log(2.0)


def log_likelihood(pose, P):
    """get_log_likelihood() for one pose (7-vector), including the EPS in
       the variance and the safe_log clip of the mixture sum. The rotational
       term is antipodally symmetric: 0.5 vMF(mu) + 0.5 vMF(-mu) is
       cosh(kappa q.mu) up to the shared normalizer"""
    q, t = pose[:4], pose[4:]
    y = t[None, :] - P["mu_t"]
    d = (log_cosh(P["kappa"] * (P["mu_q"] @ q))
         - 0.5 * np.sum(y * y / (P["sigma"] ** 2 + EPS), axis=1))
    dmax = np.max(d)
    return dmax + safe_log(np.sum(P["weights"] * np.exp(d - dmax)))


def logsumexp(x):
    x = np.asarray(x, dtype=float)
    xmax = np.max(x)
    return xmax + np.log(np.sum(np.exp(x - xmax)))


def numpy_score(poses, P, priors=None, beta=1.0):
    """unprotected_evaluate() from the poses (one per copy pair)"""
    poses = [np.asarray(p, dtype=float) for p in poses]
    if priors is None:
        priors = [1.0 / len(poses)] * len(poses)
    terms = np.log(priors) + beta * np.array(
        [log_likelihood(p, P) for p in poses])
    return -(log_constant(P) + logsumexp(terms) / beta)
