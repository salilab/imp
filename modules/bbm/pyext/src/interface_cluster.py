""" @namespace IMP.bbm.interface_cluster
This module uses tensorflow probability (tfp) to parameterize a product mixture
distribution P(t, q | mu_q, kappa, mu_t, sigma, w) that describes the
probability of a dimeric protein-protein interface between two monomers
(complete chains or domains) that are treated as rigid bodies.

The dimeric interface is characterized as a 7D vector, where the first 3
are translational degrees of freedom (dofs) while the rest 4 form a unit
quaternion that describes the directional dofs. Such a 7D vector is referred to
as a 'pose' in this module.

The mixture distribution in this case is a mixture model where each component
is a product of a 3D Gaussian (translational component) and a 4D von Mises
Fisher (VMF) distribution (rotational component). The mixture model is
parameterized using tensorflow_probability.
"""

import numpy as np
import os
import warnings

import IMP
import IMP.algebra
import IMP.atom
import IMP.core
import IMP.bbm

import tensorflow as tf
import tensorflow_probability as tfp

# Fall back to regular 'range' if tqdm smart progress meter is not available
try:
    from tqdm import trange
except ImportError:
    trange = range

from sklearn.cluster import KMeans, DBSCAN


def _patch_tfp_numpy():
    """tensorflow_probability 0.9 does not provide the .numpy() method
       which we rely on, so patch it in"""
    if not hasattr(tfp.python.util.TransformedVariable, 'numpy'):
        def patched_numpy(self):
            return np.asarray(self.__array__())
        tfp.python.util.TransformedVariable.numpy = patched_numpy


_patch_tfp_numpy()


tfd = tfp.distributions
tfb = tfp.bijectors

tf.get_logger().setLevel("FATAL")
tf.autograph.set_verbosity(1)

# tfp datatypes
TF_DTYPE = np.float32
TF_ITYPE = np.int32

# defaults for generalized expectation maximization
EPS = IMP.bbm.EPS
LR = 1e-3
LRQ = 1e-3
CONV_TOL = 1e-3
CHECK_TOL = 1e-5

# limits for kappa and sigma
KAPPA_MIN = IMP.bbm.BESSEL_I_XMIN
KAPPA_MAX = IMP.bbm.BESSEL_I_XMAX

SIGMA_MIN = 0.1
SIGMA_MAX = 100.0

# default number of residues per bead for parametrization
DEFAULT_RESOLUTION = 1

# Ridid bodies should have at least 7 bead for proper
# alignments
_MIN_BEADS = 7

# IMP doesn't statically define an atom type for CA atoms in modified residues
# (HETATM records), so add it here (same workaround as IMP.pmi)
_AT_HET_CA = IMP.atom.AtomType("HET: CA ")


def get_particles_from_spec(hier, spec, item_fn):
    """
    Dispatch a selection spec (str / tuple / list) to particles by calling
    item_fn(hier, item) for each item in the spec.

    Args:
        hier: IMP hierarchy passed through to item_fn.

        spec: Selection specifier. Accepts:
            - str:   single entity (chain ID or molecule name)
            - tuple: residue range, e.g. (start, end, name)
            - list:  any mix of the above

        item_fn (callable): item_fn(hier, item) -> iterable of IMP.Particle

    Returns:
        list of IMP.Particle
    """
    if isinstance(spec, (str, tuple)):
        return item_fn(hier, spec)

    elif isinstance(spec, list):
        ps = []
        for item in spec:
            if not isinstance(item, (str, tuple)):
                raise ValueError(
                    f"List items must be a str or tuple, got {type(item)}"
                )
            ps.extend(item_fn(hier, item))
        return ps

    else:
        raise ValueError(
            f"Selection must be a str, tuple, or list of those. "
            f"Got {type(spec)}")


def _select_residues(hier, **kwargs):
    """
    Select exactly one residue per amino acid or nucleotide, by picking the
    CA (protein) or P (nucleic acid).

    Same as IMP.pmi.topology.system_tools.get_structure, so that the
    residues coarse grained here are the same ones IMP.pmi would coarse
    grain when building a representation from the same file.

    @param hier IMP hierarchy to select from.
    @param kwargs (dict) Any other kwargs are passed on to IMP.atom.Selection,
        e.g. chain or residue_indexes.

    @return list of IMP.atom.Residue.
    """
    ps = IMP.atom.Selection(
        hier, atom_type=IMP.atom.AT_P, **kwargs).get_selected_particles()

    if not ps:
        # also select CA atoms in modified residues (such as MSE)
        sel = (
            IMP.atom.Selection(hier, atom_type=IMP.atom.AT_CA, **kwargs)
            | IMP.atom.Selection(hier, residue_type=IMP.atom.MSE,
                                 atom_type=_AT_HET_CA, **kwargs)
        )
        ps = sel.get_selected_particles()

    residues = [IMP.atom.Residue(IMP.atom.Atom(p).get_parent()) for p in ps]
    return sorted(residues, key=lambda r: r.get_index())


def _get_continuous_segments(residues):
    """Split residues into runs of consecutive residue indexes

       IMP.pmi coarse grains each continuous stretch of structured residues
       separately.

       @param residues List of IMP.atom.Residue
       @return list of list of IMP.atom.Residue
    """
    segments = []
    current = []
    prev_idx = None

    for res in residues:
        idx = res.get_index()
        if prev_idx is not None and idx != prev_idx + 1:
            segments.append(current)
            current = []
        current.append(res)
        prev_idx = idx

    if current:
        segments.append(current)

    return segments


def build_beads_from_residues(model, residues, resolution):
    """Coarse grain residues into beads of a given number of residues each

       Beads are built with IMP.atom.create_simplified_along_backbone,
       applied to each continuous segment of residues separately. This is
       exactly what IMP.pmi does when a representation is added at a bead
       resolution greater than 1, so the beads produced here match the ones
       the restraint will act on in a PMI system built from the same
       structure.

       @param model Model that owns the residues, and that will own the
              newly created bead particles
       @param residues List of IMP.atom.Residue to coarse grain, in
              ascending residue index order
       @param resolution Number of residues per bead. Must be > 1; one
              residue per bead is handled by the residue particles
              themselves
       @return list of IMP.atom.Hierarchy, one per bead, in residue index
               order. Each bead is an IMP.atom.Fragment carrying the residue
               indexes it spans, and is decorated with IMP.core.XYZR and
               IMP.atom.Mass. Beads stay parented to a Chain carrying the
               residue sequence they cover, so get_residue_sequence can
               resolve their residue types
    """
    beads = []

    for segment in _get_continuous_segments(residues):
        # create_simplified_along_backbone works on a Chain, so hand it
        # clones of the residues on a throwaway chain
        tempc = IMP.atom.Chain.setup_particle(IMP.Particle(model), "X")
        for res in segment:
            tempc.add_child(
                IMP.atom.create_clone(IMP.atom.Hierarchy(res.get_particle()))
            )

        simplified = IMP.atom.create_simplified_along_backbone(
            tempc, resolution)

        # a bead carries only the indexes of the residues it covers, so
        # record the sequence of this segment on the chain the beads hang
        # from. This is where IMP.pmi keeps it too, and it is what lets the
        # residue types behind a bead be recovered later.
        chain = IMP.atom.Chain(simplified.get_particle())
        chain.set_sequence(
            "".join(IMP.atom.get_one_letter_code(r.get_residue_type())
                    for r in segment)
        )
        chain.set_sequence_offset(segment[0].get_index() - 1)

        beads.extend(simplified.get_children())

        IMP.atom.destroy(tempc)

    return beads


def _get_pdb_selection_kwargs(item):
    """Translate one item of a PDB selection spec into Selection keywords
       @param item A chain ID string, or a (start, end, chain_id) tuple
       @return dict of keyword arguments for IMP.atom.Selection
    """
    if isinstance(item, str):
        return {"chain": item}

    if isinstance(item, tuple) and len(item) == 3:
        start, end, chain_id = item
        return {
            "chain": chain_id,
            "residue_indexes": range(start, end + 1),
        }

    raise ValueError(
        "PDB selection items must be either a chain ID string "
        "or a tuple of the form (start, end, chain_id). "
        f"Got: {item!r}"
    )


def get_atoms_from_spec(hier, spec):
    """Return the atoms of a hierarchy matching a PDB selection spec

       Coarse grained beads are separate particles that stand for a group of
       residues, so moving a bead does not move the atoms it was built from.
       This gives access to those atoms, eg to write out a structure that
       has been posed at the bead level.

       @param hier IMP hierarchy to select from
       @param spec Selection specifier, in the same form accepted by
              get_particles_from_pdb
       @return list of IMP.Particle
    """
    def _item_fn(h, item):
        return IMP.atom.Selection(
            h, **_get_pdb_selection_kwargs(item)).get_selected_particles()

    return get_particles_from_spec(hier, spec, _item_fn)


def get_particles_from_pdb(pdb_file,
                           selection1,
                           selection2,
                           selector=None,
                           resolution=DEFAULT_RESOLUTION):
    """
    Helper function to extract particles from a PDB or mmCIF file.

    Args:
        pdb_file (str): Path to the structure file (.pdb or .cif).
        selection1, selection2: Specifies which atoms to select. Accepts:
            - str:   A single chain ID, e.g. 'A'
            - tuple: A residue range + chain, e.g. (1, 100, 'A')
            - list:  A list of chain IDs e.g. ['A', 'B'],
                     a list of residue-range tuples
                     e.g. [(1,100,'A'), (200,300,'B')], or a mix of both.
                     Items are selected in order and concatenated
                     into one particle list for that rigid body.
        selector (IMP.atom.PDBSelector, optional): Atom-level selector passed
            to read_pdb / read_mmcif. Defaults to CAlphaPDBSelector().

    Returns:
        tuple: (model, root_hierarchy, particles)
            - model (IMP.Model)
            - root_hierarchy (IMP.atom.Hierarchy)
            - particles: tuple of two lists, (ps0, ps1), where each list
              contains IMP.core.XYZR decorators.
    """
    resolution = check_resolution(resolution)

    if selector is None:
        if resolution == 1:
            selector = IMP.atom.CAlphaPDBSelector()
        else:
            # beads are placed from all atoms of their residues, as in IMP.pmi
            selector = IMP.atom.get_default_pdb_selector()

    m = IMP.Model()
    if pdb_file.endswith(('.cif', '.mmcif')):
        rh = IMP.atom.read_mmcif(pdb_file, m, selector)
    elif pdb_file.endswith('.pdb'):
        rh = IMP.atom.read_pdb(pdb_file, m, selector)
    else:
        raise ValueError(f'The format of {pdb_file} is not supported.')

    def _pdb_item_fn(rh, item):
        sel_kwargs = _get_pdb_selection_kwargs(item)

        if resolution == 1:
            return IMP.atom.Selection(
                rh, **sel_kwargs).get_selected_particles()

        # coarse grain each selection item on its own, so that beads never
        # span two chains or two disjoint residue ranges
        residues = _select_residues(rh, **sel_kwargs)
        return [b.get_particle()
                for b in build_beads_from_residues(m, residues, resolution)]

    ps0 = [IMP.core.XYZR(p)
           for p in get_particles_from_spec(rh, selection1, _pdb_item_fn)]
    ps1 = [IMP.core.XYZR(p)
           for p in get_particles_from_spec(rh, selection2, _pdb_item_fn)]

    if not ps0:
        raise ValueError(
            f"No particles selected for selection1={selection1!r}")

    if not ps1:
        raise ValueError(
            f"No particles selected for selection2={selection2!r}")

    return m, rh, (ps0, ps1)


def check_resolution(resolution):
    """Validate a resolution (number of residues per bead)
       @param resolution The requested number of residues per bead
       @return the resolution as an int
    """
    if (isinstance(resolution, bool)
            or not isinstance(resolution, (int, np.integer))):
        raise ValueError(
            f"resolution must be an integer number of residues per bead, "
            f"got {resolution!r}"
        )

    resolution = int(resolution)
    if resolution < 1:
        raise ValueError(
            f"resolution must be at least 1 residue per bead, got {resolution}"
        )

    return resolution


def get_bead_residue_indexes(particles):
    """Return the residue indexes spanned by each bead, one list per bead

       Accepts either raw IMP particles or decorators (eg IMP.core.XYZR).
       Each particle must be (or wrap) a Fragment (a coarse grained bead
       covering several residues), a Residue (one residue per bead), or a CA
       Atom (as read from a PDB at resolution 1).

       @param particles List of IMP particles or decorators, in order
       @return list of list of int, the residue indexes covered by each
               bead, in particle order
    """
    out = []
    for p in particles:
        pi = p.get_particle() if hasattr(p, "get_particle") else p
        if IMP.atom.Fragment.get_is_setup(pi):
            idx = [int(i)
                   for i in IMP.atom.Fragment(pi).get_residue_indexes()]
        elif IMP.atom.Residue.get_is_setup(pi):
            idx = [int(IMP.atom.Residue(pi).get_index())]
        elif IMP.atom.Atom.get_is_setup(pi):
            res = IMP.atom.Residue(IMP.atom.Atom(pi).get_parent())
            idx = [int(res.get_index())]
        else:
            raise ValueError(
                "Cannot determine the residues of a bead: particle is "
                "neither a Fragment, a Residue, nor an Atom."
            )

        if not idx:
            raise ValueError(
                f"Bead {pi.get_name()!r} covers no residues."
            )

        out.append(idx)

    return out


def get_bead_layout(particles):
    """Describe how residues are grouped into beads

       Returns the number of residues in each bead, in particle order.

       - 1 residue per bead:   [1, 1, 1, ..., 1]
       - 10 residues per bead: [10, 10, ..., 10, 3]

       Only the sizes are recorded, never the residue indexes themselves, so
       the layout does not depend on how the residues are numbered. This is
       required when PMI pdb_offset is used.

       Knowing the resolution is not enough on its own: a selection that
       starts partway into a bead, or one broken by a gap in the structure,
       groups the same residues into different beads at the same resolution.
       Since the reference point indices index into the bead list, that has
       to be caught.

       @param particles List of IMP particles or decorators, in order
       @return list of [int, int], the inclusive residue index range of each
               bead, relative to the first residue of the first bead
    """

    return [len(idx) for idx in get_bead_residue_indexes(particles)]


def format_bead_layout(layout, max_runs=6):
    """Render a bead layout as a short human readable string, for messages

       Ranges are shown as start-end, and long layouts are elided.

       @param layout Bead layout, as returned by get_bead_layout
       @param max_runs Number of runs to show before eliding. Defaults to 6
       @return str, eg "78x10, 1x2, 4x10, 1x9"
    """
    runs = []
    for size in layout:
        if runs and runs[-1][1] == size:
            runs[-1][0] += 1
        else:
            runs.append([1, size])

    parts = [f"{count}x{size}" for count, size in runs]
    if len(parts) > max_runs:
        parts = parts[:max_runs - 1] + ["..."] + parts[-1:]
    return ", ".join(parts)


def get_residue_sequence(particles):
    """
    Return the one-letter residue-type sequence for a list of particles.

    Accepts either raw IMP particles or decorators (e.g. IMP.core.XYZR).
    Each particle must be (or wrap) a Residue (PMI resolution-1 particle)
    or a CA Atom (as read from a PDB). Used to verify that the selection a
    restraint is applied to matches the selection used at parameterization.

    Args:
        particles (list): List of IMP particles or decorators, in order.

    Returns:
        str: Concatenated one-letter residue codes, in particle order.
    """
    seq = []
    for p in particles:
        pi = p.get_particle() if hasattr(p, "get_particle") else p
        if IMP.atom.Fragment.get_is_setup(pi):
            seq.append(_get_fragment_sequence(IMP.atom.Fragment(pi)))
            continue
        elif IMP.atom.Residue.get_is_setup(pi):
            res = IMP.atom.Residue(pi)
        elif IMP.atom.Atom.get_is_setup(pi):
            res = IMP.atom.Residue(IMP.atom.Atom(pi).get_parent())
        else:
            raise ValueError(
                "Cannot determine residue type: particle is neither a "
                "Fragment, Residue, nor an Atom."
            )
        seq.append(IMP.atom.get_one_letter_code(res.get_residue_type()))
    return "".join(seq)


def _get_fragment_sequence(frag):
    """Return the one-letter residue codes a coarse grained bead covers

       A bead stores only the indexes of its residues, so the residue types
       are read off the sequence of the nearest enclosing chain. Both
       IMP.pmi and build_beads_from_residues put the sequence there.

       @param frag The bead, an IMP.atom.Fragment
       @return str, one-letter residue codes in residue index order
    """
    indexes = sorted(int(i) for i in frag.get_residue_indexes())
    if not indexes:
        raise ValueError(
            f"Bead {frag.get_particle().get_name()!r} covers no residues."
        )

    chain = _get_enclosing_chain(frag)
    if chain is None:
        raise ValueError(
            f"Bead {frag.get_particle().get_name()!r} does not belong to a "
            "chain, so the residues behind it cannot be identified."
        )

    sequence = chain.get_sequence()
    offset = chain.get_sequence_offset()
    if not sequence:
        raise ValueError(
            f"Chain {chain.get_id()!r} has no sequence, so the residues "
            f"behind bead {frag.get_particle().get_name()!r} cannot be "
            "identified."
        )

    codes = []
    for i in indexes:
        j = i - offset - 1
        if j < 0 or j >= len(sequence):
            raise ValueError(
                f"Residue {i} of bead "
                f"{frag.get_particle().get_name()!r} falls outside the "
                f"sequence of chain {chain.get_id()!r} "
                f"({len(sequence)} residues, offset {offset})."
            )
        codes.append(sequence[j])

    return "".join(codes)


def _get_enclosing_chain(dec):
    """Return the nearest IMP.atom.Chain above a particle in the hierarchy
       @param dec Decorator to walk up from
       @return the enclosing IMP.atom.Chain, or None if there is none
    """
    node = IMP.atom.Hierarchy(dec.get_particle())
    while node:
        pi = node.get_particle()
        if IMP.atom.Chain.get_is_setup(pi):
            return IMP.atom.Chain(pi)
        node = node.get_parent()
    return None


# helper function to get translational and rotational components
# of the distance between two poses
#  Indices of the upper triangle of a 4x4 matrix, and the multiplicities of
#  those entries in the full matrix: diagonal once, off-diagonal twice. Used
#  to flatten the symmetric outer product q q^T without losing the Frobenius
#  norm, so Euclidean distance in the flattened space is the real distance
#  between the two outer products.
_TRIU4 = np.triu_indices(4)
_TRIU4_WEIGHTS = np.where(_TRIU4[0] == _TRIU4[1], 1.0, np.sqrt(2.0))


def _quaternion_outer_lift(q):
    """Map unit quaternions to a representation in which q and -q coincide

       Returns the upper triangle of the outer product q q^T, with the
       off-diagonal entries scaled by sqrt(2) so that the Euclidean distance
       between two lifted quaternions equals the Frobenius distance between
       their outer products, sqrt(2 (1 - (q.p)^2)). That distance depends on
       q only through (q.p)^2, so it is blind to the sign of q -- which is
       the point: the quaternions BBM clusters are canonical only in the
       q0 >= 0 sense, and that convention does not separate (0, v) from
       (0, -v) on the equator, where a mode near a 180 deg relative rotation
       sits.

       @param q 2D array of unit quaternions, shape (n, 4)
       @return 2D array of shape (n, 10)
    """

    q = np.atleast_2d(q)
    outer = q[:, :, None] * q[:, None, :]
    return outer[:, _TRIU4[0], _TRIU4[1]] * _TRIU4_WEIGHTS


def _mean_quaternion_direction(q):
    """Antipodally invariant mean direction of a set of unit quaternions

       The dominant eigenvector of the mean outer product sum_i q_i q_i^T,
       which maximizes sum_i (q.q_i)^2. Unlike a plain arithmetic mean it
       does not cancel when the set contains both q and -q, and it is the
       natural point estimate for the symmetric +/-mu VMF component.

       The sign of an eigenvector is arbitrary, so the result is returned in
       the q0 >= 0 hemisphere to match the pose convention.

       @param q 2D array of unit quaternions, shape (n, 4)
       @return 1D unit quaternion, shape (4,)
    """

    q = np.atleast_2d(q)
    # eigh returns ascending eigenvalues, so the dominant one is last
    _, vecs = np.linalg.eigh(q.T @ q)
    mu = vecs[:, -1]
    if mu[0] < 0:
        mu = -mu
    return mu / np.linalg.norm(mu)


def _antipodal_vmf_estimate(q):
    """Mean direction and concentration of a cluster of unit quaternions

       The mean direction is _mean_quaternion_direction(q). kappa follows
       the usual approximation
       (https://en.wikipedia.org/wiki/Von_Mises%E2%80%93Fisher_distribution)
       applied to the members flipped into the mean's hemisphere, since the
       resultant length of an antipodally mixed cluster measures the sign
       split rather than the true concentration.

       @param q 2D array of unit quaternions, shape (n, 4)
       @return (mu_q, kappa)
    """

    mu = _mean_quaternion_direction(q)
    aligned = q * np.where(q @ mu < 0, -1.0, 1.0)[:, None]
    Rbar = np.linalg.norm(np.mean(aligned, axis=0))
    # sign alignment drives Rbar much closer to 1 than the unaligned mean
    # did, so the 1 - Rbar^2 denominator needs a floor
    return mu, Rbar * (4 - Rbar**2) / max(EPS, 1 - Rbar**2)


def _cluster_sigma(t):
    """Standard deviation of the translations of one cluster, per axis

       A cluster of fewer than 2 poses has no spread to estimate (np.std
       with ddof=1 gives NaN), so it reports SIGMA_MIN and the maximum
       over clusters is taken from the others.

       @param t 2D array of translations, shape (n, 3)
       @return 1D array of shape (3,)
    """

    if len(t) < 2:
        return np.full(3, SIGMA_MIN)
    return np.std(t, axis=0, ddof=1)


def _get_pose_distance_components_numpy(pose1, pose2):
    dq = max(EPS, 1 - abs(np.dot(pose1[:4], pose2[:4])))
    dt = np.linalg.norm(pose1[4:] - pose2[4:])
    return dq, dt


# get the pose nearest to the given component of the mean pose
# register as a tf.function for speedy inference
@tf.function
def _get_nearest_pose(poses, mu_q, mu_t, idx=0):
    dq = 1.0 - tf.math.abs(tf.tensordot(poses[:, :4], mu_q[idx], axes=1))
    dt = tf.norm(poses[:, 4:] - mu_t[idx], axis=1)
    i = tf.math.argmin(
        dq / tf.math.reduce_mean(dq) + dt / tf.math.reduce_mean(dt)
    )
    return poses[i]


class ReferencePoints:
    def __init__(
        self, sampling_density=0.2, probe_radius=2.0, surface_thickness=2.0
    ):
        """
        Estimates reference coordinates from a point cloud, that are useful
        for aligning with oher point clouds. Point cloud is constructed
        from particle coordinates. Reference points correspond to points
        closest to the center and the points of intersection of the three
        'diameters' (principal axes) with the boundary points.

        Args:
            sampling_density (float, optional): Sampling density of points
            on the Conolly surface of a point cloud. Defaults to 0.2

            probe_radius (float, optional): Radius of the Conolly sampling
            probe. Defaults to 2.0 A

            surface_thickness(float, optional): Particles within this distance
            from a nearby Conolly point are considered to be on the surface
            of the point cloud. Defaults to 2.0 A
        """

        self.sampling_density = sampling_density
        self.probe_radius = probe_radius
        self.surface_thickness = surface_thickness

    def __call__(self, ps):
        indices = []

        # Coarse-grained RB need to have at least 7 beads
        if len(ps) < _MIN_BEADS:
            warnings.warn(
                f"Only {len(ps)} beads in this rigid body, fewer than the "
                f"{_MIN_BEADS} reference points used for alignment. Some "
                "reference points will coincide and the resulting pose may "
                "be poorly defined. Consider a finer resolution.",
                RuntimeWarning
            )

        # get coords of all points in the point cloud
        coords = [p.get_coordinates() for p in ps]
        # get principal axes (these form the diameter vectors)
        rf = IMP.bbm.get_principal_axes_reference_frame(coords)
        tr = rf.get_transformation_to()

        # get index of point closest to center
        center = tr.get_translation()
        idx = np.argmin([(c - center).get_squared_magnitude()
                        for c in coords])
        indices.append(idx)

        # get boundary of the point cloud (ie 'surface' points)
        surf_indices = self._get_surface_point_indices(ps)
        surf_coords = [coords[i] for i in surf_indices]

        rot = tr.get_rotation()
        rotmat = np.array([rot.get_rotation_matrix_row(i) for i in range(3)])
        for k in range(3):
            axisvec = IMP.algebra.Vector3D(*rotmat[:, k])

            local_idx_p = self._get_diameter_indices(
                surf_coords, center, axisvec)
            local_idx_m = self._get_diameter_indices(
                surf_coords, center, -axisvec)

            idx_p = surf_indices[local_idx_p]
            idx_m = surf_indices[local_idx_m]

            indices.extend([idx_p, idx_m])

        # py_int_cast_indices = [i.item() for i in indices]
        # return py_int_cast_indices
        return [int(i) for i in indices]

    def _get_diameter_indices(self, coords, center, axis_vector):
        dist = []
        for c in coords:
            v = (c - center).get_unit_vector()
            dist.append(axis_vector * v)
        return np.argmax(dist)

    def _get_surface_point_indices(self, ps):
        spheres, centers, radii = [], [], []
        for p in ps:
            c, r = p.get_coordinates(), p.get_radius()
            centers.append(c)
            radii.append(r)
            spheres.append(IMP.algebra.Sphere3D(c, r))

        csplist = IMP.algebra.get_connolly_surface(
            spheres, self.sampling_density, self.probe_radius
        )

        connolly_points = [p.get_surface_point() for p in csplist]

        indices = set()
        nn = IMP.algebra.NearestNeighbor3D(connolly_points)
        for i, (c, r) in enumerate(zip(centers, radii)):
            # an exposed particle carries Conolly points on its own surface,
            # so the search ball is measured out from there
            if len(nn.get_in_ball(c, r + self.surface_thickness)):
                indices |= {i}

        return sorted(indices)


class InterfacePoseEnsemble:
    def __init__(self, selection1="A", selection2="B",
                 resolution=DEFAULT_RESOLUTION):
        """
        Build 7D interface vectors from PDB files. Each 7D vector is called
        a 'pose' and the dataset of all poses can be used for clustering
        and restraint parameterization.

        Args:
            @param selection1 Chain ID or selection tuple to read
            @param selection2 Chain ID or selection tuple to read
                              tuple (residue1, residue2, chain_ID)

            Any other chains will be ignored. Defaults to ["A", "B"].
        """

        # assert len(selection) == 2
        self.selection1 = selection1
        self.selection2 = selection2
        self.resolution = check_resolution(resolution)

        self.pdb_files = []
        self._ref_pdb_file = None

        self._ref_coords_0 = None
        self._ref_coords_1 = None

        self._ref_indices_0 = None
        self._ref_indices_1 = None

        self._seq_0 = None
        self._seq_1 = None

        self._bead_layout_0 = None
        self._bead_layout_1 = None

    def get_pose(self, pdb_files, **kwargs):
        """
        Extract poses (7D vectors) from a given list of pdb files.

        Args:
            pdb_files (list): List of pdb files.

            kwargs (dict): Any additional kwargs are related to constructing
            reference points and will be passed to
            _set_reference private method.

        Returns:
            (numpy ndarray): 2D array of poses of size n_files X 7.
        """

        self.pdb_files = pdb_files

        # reference coords and indices
        self._set_reference(**kwargs)

        # run through all files
        poses = [self._get_pose(f) for f in self.pdb_files]
        return np.array(poses)

    def get_pose_components(self, poses, do_unit_quaternion=True):
        """
        Decompose a set of 7D poses into 3D translations and 4D quaternions.

        Args:
            poses (numpy ndarray): 2D array of poses.

            do_unit_quaternion (bool, optional): If true, output quaternions
            are normalized. Defaults to True.

        Returns:
            (tuple): (array of quaternions, array of translations)
        """

        t = poses[:, 4:]
        q = poses[:, :4]
        if do_unit_quaternion:
            q /= np.linalg.norm(q, axis=1).reshape(-1, 1)

        return q, t

    def set_reference(self, ref_pdb_file=None):
        """
        Set / update the reference pdb file used for alignments prior
        to mixuture model parameterization.

        Args:
            ref_pdb_file (str, optional): Reference pdb file. Must have at
            least two chains of the same name as in self.chains
        """

        if ref_pdb_file is not None:
            self._ref_pdb_file = ref_pdb_file

    def get_reference_info(self):
        """
        Get information about reference pdb file and coords.

        Returns:
            (dict): Dict containing reference pdb file, reference coords
            of both rigid bodies, and indices of reference points.
        """

        out = {
            "ref_pdb_file": self._ref_pdb_file,
            "ref_coords_0": self._ref_coords_0,
            "ref_coords_1": self._ref_coords_1,
            "ref_indices_0": self._ref_indices_0,
            "ref_indices_1": self._ref_indices_1,
            "seq_0": self._seq_0,
            "seq_1": self._seq_1,
            "resolution": self.resolution,
            "bead_layout_0": self._bead_layout_0,
            "bead_layout_1": self._bead_layout_1
        }
        return out

    def _set_reference(self, **kwargs):
        if self._ref_pdb_file is None:
            self._ref_pdb_file = self.pdb_files[0]

        m, _, ps = get_particles_from_pdb(
            self._ref_pdb_file, self.selection1,
            self.selection2, resolution=self.resolution
        )

        self._ref_coords_0 = [p.get_coordinates() for p in ps[0]]
        self._ref_coords_1 = [p.get_coordinates() for p in ps[1]]

        rp_kwargs = {
            k: v for k, v in kwargs.items() if k in
            ["sampling_density", "probe_radius", "surface_thickness"]
        }

        rp = ReferencePoints(**rp_kwargs)
        self._ref_indices_0 = rp(ps[0])
        self._ref_indices_1 = rp(ps[1])

        # Store the residue sequences used at parameterization so the
        # restraint can verify it is applied to the same selection
        self._seq_0 = get_residue_sequence(ps[0])
        self._seq_1 = get_residue_sequence(ps[1])

        # Store how residues are grouped into beads
        self._bead_layout_0 = get_bead_layout(ps[0])
        self._bead_layout_1 = get_bead_layout(ps[1])

    def _get_pose(self, pdb_file):
        m, _, ps = get_particles_from_pdb(
            pdb_file, self.selection1, self.selection2,
            resolution=self.resolution)
        iface = IMP.bbm.RigidInterface(m, ps[0], ps[1])
        iface.set_reference(
            self._ref_coords_0, self._ref_coords_1,
            self._ref_indices_0, self._ref_indices_1
        )

        tr = iface.get_pose_transform()
        q = tr.get_rotation().get_quaternion()
        t = tr.get_translation()
        return [*q, *t]


class GaussianVMFMixtureModel(tf.Module):
    def __init__(self, n_components=1):
        """
        Tensorflow module describing a mixture model where each component
        is a product of 3D Gaussian with diagonal std dev. and a isotropic
        4D VonMisesFisher (VMF) distribution.

        sigma and kappa are shared by all modes. NOTE: this is deliberate.
        A small cluster fitted on its own collapses its spread; with one
        spread the depth of each mode's minimum differs only by
        -log(w_a / w_b); and the plateaued well anchors Z_site and
        Delta = u - u_min at the single best mode, which assumes the modes
        are equally wide.

        TODO: explore optional, regularized per-mode (sigma_k, kappa_k).
        That also means revisiting the u_min-anchored Z_site and Delta of
        the plateaued well (GaussianVMFMixturePairRestraint), so that a
        narrow minor mode cannot set u_min and flatten the broader ones.

        Args:
            n_components (int, optional): Number of components
            of the mixture model. Defaults to 1.
        """
        self.n_components = n_components
        self._init_method = ""
        self._initialized = False
        self._built = False

    def init_random(self):
        """
        Initialize the G-VMF parameters randomly.
        """

        print("\nRandom initialization")
        params = {}

        # weights
        params["weights"] = np.ones(self.n_components) / self.n_components

        # rotation
        params["mu_q"] = np.array([
            x / np.linalg.norm(x)
            for x in np.random.random((self.n_components, 4))])
        params["kappa"] = np.random.random()

        # translation
        params["mu_t"] = np.random.random((self.n_components, 3))
        params["sigma"] = np.random.random(3)

        self._init_method = "random"
        self.init_dict(params)

    def init_kmeans(self, data, **kwargs):
        """
        Initialize the parameters using kmeans clustering on the intitial data
        (as extracted from a InterfacePoseEnsemble object)

        Args:
            data (numpy ndarray): 2D array containing interface poses.

            kwargs (dict): Any other kwargs will be passed on to the KMeans
            API from sklearn.cluster
        """

        print("\nKMeans initialization")
        params = {}

        # weights
        params["weights"] = np.ones(self.n_components) / self.n_components

        # K-Means clustering of rotation.
        #
        # Clustered on the outer-product lift, not on the raw quaternions:
        # q and -q are the same rotation but sit at opposite ends of S^3, so
        # Euclidean KMeans on q splits any mode whose relative rotation is
        # near 180 deg (where q0 -> 0 and the q0 >= 0 convention inherited
        # from IMP stops separating them) into two antipodal clusters. The
        # lift sends q and -q to the same point, so a mode stays whole.
        q = data[:, :4]
        km_q = KMeans(n_clusters=self.n_components,
                      **kwargs).fit(_quaternion_outer_lift(q))

        km_q_sizes, _ = self._get_clustering_statistics(km_q)
        for i, s in enumerate(km_q_sizes):
            frac = 100 * s / len(data)
            msg = f"quaternion cluster {i}, size {s}, fraction {frac}"
            print(msg)

        kappas = np.zeros(self.n_components)
        mu_q = np.zeros([self.n_components, 4])
        km_q_clustered_data = {i: [] for i in range(self.n_components)}
        for ii, i in enumerate(km_q.labels_):
            km_q_clustered_data[i].append(q[ii])

        for i in range(self.n_components):
            x = np.array(km_q_clustered_data[i])
            if len(x) == 0:
                # empty cluster: nothing to estimate from, fall back to an
                # arbitrary unit quaternion and let the GEM move it
                mu_q[i] = np.array([1.0, 0.0, 0.0, 0.0])
                kappas[i] = 1.0
                continue
            mu_q[i], kappas[i] = _antipodal_vmf_estimate(x)

        params["mu_q"] = mu_q
        params["kappa"] = np.min(kappas)

        # K-Means clustering of translation
        t = data[:, 4:]
        km_t = KMeans(n_clusters=self.n_components, **kwargs).fit(t)

        km_t_sizes, _ = self._get_clustering_statistics(km_t)
        for i, s in enumerate(km_t_sizes):
            frac = 100 * s / len(data)
            msg = f"translation cluster {i}, size {s}, fraction {frac}"
            print(msg)

        params["mu_t"] = km_t.cluster_centers_

        sigmas = np.zeros([self.n_components, 3])
        km_t_clustered_data = {i: [] for i in range(self.n_components)}
        for ii, i in enumerate(km_t.labels_):
            km_t_clustered_data[i].append(t[ii])

        for i in range(self.n_components):
            sigmas[i] = _cluster_sigma(np.array(km_t_clustered_data[i]))
        params["sigma"] = np.max(sigmas, axis=0)

        self._init_method = "kmeans"
        self.init_dict(params)

    def init_dbscan(self, data, weight_policy="learn", **kwargs):
        """
        Initialize the parameters using dbscan clustering on the intitial data
        (as extracted from a InterfacePoseEnsemble object)

        Args:
            data (numpy ndarray): 2D array containing interface poses.

            weight_policy (str): Must be learn (Uniform weights; optimized), population (Proportional to DBSCAN populations; optimized), or fixed (Proportional to DBSCAN populations; fixed)

            kwargs (dict): Any other kwargs will be passed on to the DBScan
            API from sklearn.cluster
        """

        print("\nDBScan initialization")
        params = {}

        print("Computing inter-pose distance matrix...")
        # get distance matrix
        n = data.shape[0]
        dt_mat = np.zeros([n, n])
        dq_mat = np.zeros([n, n])

        for i in range(n - 1):
            for j in range(i + 1, n):
                dq, dt = _get_pose_distance_components_numpy(data[i], data[j])
                dt_mat[i, j] = dt
                dt_mat[j, i] = dt

                dq_mat[i, j] = dq
                dq_mat[j, i] = dq

        w_q = 1.0
        w_t = np.mean(dq_mat) / (np.mean(dt_mat) + EPS)
        # w_t = 1.0 / (np.max(dt_mat) + EPS)
        dmat = w_q * dq_mat + w_t * dt_mat

        # DBSCAN clustering
        db = DBSCAN(metric="precomputed", **kwargs).fit(dmat)
        sizes, n_outliers = self._get_clustering_statistics(db)

        frac = 100 * n_outliers / len(data)
        msg = (f"DBScan found {len(sizes)} clusters, "
               f"{n_outliers} outliers [{frac} percent of total data]")
        print(msg)

        for i, s in enumerate(sizes):
            frac = 100 * s / len(data)
            msg = f"cluster {i}, size {s}, fraction {frac}"
            print(msg)

        n_clusters = len(sizes)

        # weights
        # params["weights"] = np.array([s/sum(sizes) for s in sizes])
        if weight_policy not in ("learn", "population", "fixed"):
            raise ValueError("weight_policy must be learn, population, or fixed")
        if n_clusters == 0:
            raise ValueError("DBSCAN found no clusters; adjust eps/min_samples")
        # DBSCAN outliers are excluded from population normalization.
        self.dbscan_cluster_sizes = np.asarray(sizes, dtype=int)
        self.dbscan_population_weights = self.dbscan_cluster_sizes.astype(float)
        self.dbscan_population_weights /= self.dbscan_population_weights.sum()
        if weight_policy in ("population", "fixed"):
            params["weights"] = self.dbscan_population_weights.copy()
        else:
            params["weights"] = np.ones(n_clusters) / n_clusters

        # cluster centers and std. deviations
        mu_q, mu_t = [], []
        sigmas = np.zeros([n_clusters, 3])
        kappas = np.zeros(n_clusters)
        clustered_data = {i: [] for i in range(n_clusters)}

        for ii, i in enumerate(db.labels_):
            if i == -1:
                continue
            clustered_data[i].append(data[ii])

        for k, v in clustered_data.items():
            clustered_data[k] = np.array(v)

        # kappa_q approximation:
        # https://en.wikipedia.org/wiki/Von_Mises%E2%80%93Fisher_distribution
        for i in range(n_clusters):
            # rotation
            mq, kappas[i] = _antipodal_vmf_estimate(clustered_data[i][:, :4])
            mu_q.append(mq)

            # translation
            t = np.mean(clustered_data[i][:, 4:], axis=0)
            mu_t.append(t)
            sigmas[i] = _cluster_sigma(clustered_data[i][:, 4:])

        params["mu_q"] = np.array(mu_q)
        params["mu_t"] = np.array(mu_t)
        # one sigma and kappa for all modes, the broadest of the clusters
        # (see the NOTE in __init__ on why they are shared)
        params["sigma"] = np.max(sigmas, axis=0)
        params["kappa"] = np.min(kappas)

        self._init_method = "dbscan"
        self.init_dict(params)

    def init_dict(self, pdict):
        if "weights" in pdict:
            self.n_components = len(pdict["weights"])

        # clip sigma and kappa values
        pdict["kappa"] = np.clip(pdict["kappa"], KAPPA_MIN, KAPPA_MAX)
        pdict["sigma"] = np.clip(pdict["sigma"], SIGMA_MIN, SIGMA_MAX)

        # show initial values
        print("\nInitial values of parameters:")
        for k, v in pdict.items():
            print(k, ":")
            print(v)
            print("\n")

        self._to_tf(pdict)

    def get_init_method(self):
        return self._init_method

    def build(self):
        """Build the GVMF mixture model using tfp primitives"""

        self._validate()

        print("\nBuilding model...")
        print(f"{self.n_components} binding mode(s) -> "
              f"{self.n_mixture_components} VMF components "
              "(each mode is a +/-mu_q pair)")
        self._built = True

    @property
    def n_mixture_components(self):
        """Number of VMF components in the built mixture: two per mode"""
        return 2 * self.n_components

    def _make_model(self):
        """Build the tfp distribution from the CURRENT parameter values

           Deliberately rebuilt on every access instead of cached. The
           symmetrization below goes through tf.concat(), whose output is a
           plain tensor: a distribution cached at build() time would hold the
           parameter values as they were before training, so the M-step would
           optimize variables the model no longer reads. Rebuilding keeps the
           tf.Variables live. Inside the @tf.function methods this is traced
           once, so it costs nothing per iteration.
        """

        # A unit quaternion and its negative are the same rotation, but the
        # VMF density is not antipodally symmetric, so p(q) != p(-q). Each
        # binding mode is therefore represented by an equal-weight pair of VMF
        # components at +mu_q and -mu_q, i.e. the symmetric density
        #
        #     0.5*VMF(mu) + 0.5*VMF(-mu),
        #
        # which is what log_cosh() evaluates in the C++ restraint. Both halves
        # are proper VMF densities, so the mixture is still normalized and no
        # new normalizing constant is needed. kappa, sigma and mu_t are shared
        # by the two halves of a mode.
        mu_q = tf.concat([self.mu_q, -self.mu_q], axis=0)
        mu_t = tf.concat([self.mu_t, self.mu_t], axis=0)
        weights = tf.concat([0.5 * self.weights, 0.5 * self.weights], axis=0)

        # mixture distribution (categorical)
        cat = tfd.Categorical(probs=weights)

        # components distribution (product of gaussian and vmf)
        vmf = tfd.VonMisesFisher(
            mean_direction=mu_q,
            concentration=self.kappa,
            name="vmf"
        )

        mvn = tfd.MultivariateNormalDiag(
            loc=mu_t,
            scale_diag=self.sigma,
            name="mvn"
        )

        comps = tfd.Blockwise([vmf, mvn], name="comps")

        # final model
        return tfd.MixtureSameFamily(
            mixture_distribution=cat,
            components_distribution=comps,
            name="mixture_model"
        )

    def get_model(self):
        """Return the tfp distribution object for the current parameters"""
        if not self._built:
            raise TypeError("Model not built. Use build() first")
        return self._make_model()

    def get_params(self):
        out = {}
        out["weights"] = self.weights.numpy()
        out["mu_t"] = self.mu_t.numpy()
        out["sigma"] = self.sigma.numpy()
        out["mu_q"] = self.mu_q.numpy()
        out["kappa"] = self.kappa.numpy()
        return out

    def sample(self, n):
        return self.get_model().sample(n)

    @tf.function
    def get_log_prob(self, x):
        return tf.reduce_sum(self.get_model().log_prob(x))

    def _to_tf(self, pdict):
        # weights
        self.weights = tfp.util.TransformedVariable(
            tf.cast(pdict["weights"], TF_DTYPE),
            bijector=tfb.SoftmaxCentered(),
            name="weights"
        )

        # rotation
        self.mu_q = tf.Variable(tf.cast(pdict["mu_q"], TF_DTYPE), name="mu_q")

        self.kappa = tfp.util.TransformedVariable(tf.cast(
                        pdict["kappa"], TF_DTYPE),
                        name="kappa",
                        bijector=tfb.Softplus()
        )

        # translation
        self.mu_t = tf.Variable(tf.cast(pdict["mu_t"], TF_DTYPE), name="mu_t")

        self.sigma = tfp.util.TransformedVariable(
            tf.cast(pdict["sigma"], TF_DTYPE),
            name="sigma",
            bijector=tfb.Softplus()
        )

        self._initialized = True

    def _validate(self):
        if not self._initialized:
            raise TypeError(
                "Model parameters not initialized. Use one of init_random() "
                "or init_kmeans() or init_dbscan() or init from a dict "
                "using init_dict()")

        # weights
        assert self.weights.shape[0] == self.n_components
        assert np.isclose(sum(self.weights.numpy()), 1.0)

        # rotation
        assert self.mu_q.shape[0] == self.n_components
        assert self.mu_q.shape[1] == 4
        assert all(np.isclose(np.linalg.norm(self.mu_q.numpy(), axis=1),
                              np.ones(self.n_components, TF_DTYPE)))
        # the bounds hold to float32 precision
        tol = 1e-5
        assert len(self.kappa.shape) == 0
        assert (KAPPA_MIN * (1 - tol) <= self.kappa.numpy()
                <= KAPPA_MAX * (1 + tol))

        # translation
        assert self.mu_t.shape[0] == self.n_components
        assert self.mu_t.shape[1] == 3
        assert len(self.sigma.shape) == 1
        assert self.sigma.shape[0] == 3
        assert all(SIGMA_MIN * (1 - tol) <= self.sigma.numpy())
        assert all(self.sigma.numpy() <= SIGMA_MAX * (1 + tol))

    def _get_clustering_statistics(self, clustObj):
        labels = clustObj.labels_
        cluster_ids = sorted(set([i for i in labels if i != -1]))
        sizes = [0] * len(cluster_ids)
        n_outliers = 0
        for lb in labels:
            if lb != -1:
                sizes[lb] += 1
            else:
                n_outliers += 1
        return sizes, n_outliers


class SphericalRiemannianAdam(tf.Module):
    """
    Riemannian Adam optimizer for variables constrained to the S^n unit sphere.

    Gradients are projected onto the tangent space at the current point and
    the variable is retracted back to the sphere after each step via L2
    normalization. State is stored in tf.Variables so the optimizer is
    compatible with tf.function.

    Args:
        learning_rate (float, optional): Step size. Defaults to 1e-3.
        beta1 (float, optional): First moment decay. Defaults to 0.9.
        beta2 (float, optional): Second moment decay. Defaults to 0.999.
        eps (float, optional): Numerical stabilizer. Defaults to 1e-8.
    """

    def __init__(self, learning_rate=1e-3, beta1=0.9, beta2=0.999, eps=1e-8,
                 name="SphericalRiemannianAdam"):
        super().__init__(name=name)
        self.lr = tf.constant(learning_rate, dtype=TF_DTYPE)
        self.b1 = tf.constant(beta1, dtype=TF_DTYPE)
        self.b2 = tf.constant(beta2, dtype=TF_DTYPE)
        self.eps = tf.constant(eps, dtype=TF_DTYPE)
        self._t = tf.Variable(0, dtype=tf.int32, trainable=False, name="step")
        self._m = None
        self._v = None

    def _init_state(self, x):
        self._m = tf.Variable(tf.zeros_like(x), trainable=False, name="m")
        self._v = tf.Variable(tf.zeros_like(x), trainable=False, name="v")

    def apply(self, variable, grad):
        """
        Apply one Riemannian Adam step to `variable` using Euclidean `grad`.
        `variable` is updated in-place.
        """
        if self._m is None:
            self._init_state(variable)

        # project Euclidean gradient onto tangent space of S^n at variable
        proj = tf.reduce_sum(grad * variable, axis=-1, keepdims=True)
        g_tan = grad - proj * variable

        self._t.assign_add(1)
        self._m.assign(self.b1 * self._m + (1.0 - self.b1) * g_tan)
        self._v.assign(self.b2 * self._v + (1.0 - self.b2) * g_tan * g_tan)

        t_float = tf.cast(self._t, TF_DTYPE)
        m_hat = self._m / (1.0 - tf.pow(self.b1, t_float))
        v_hat = self._v / (1.0 - tf.pow(self.b2, t_float))

        update = self.lr * m_hat / (tf.sqrt(v_hat) + self.eps)

        # retract back to sphere via L2 normalization
        variable.assign(tf.linalg.l2_normalize(variable - update, axis=-1))


class GeneralizedExpectationMaximization:
    def __init__(
        self,
        model, data, out_prefix,
        lr=LR, lrq=LRQ, M_steps=1,
        check=False, check_tol=CHECK_TOL,
        early_stop=True, conv_tol=CONV_TOL,
        use_riemopt=False, weight_policy="learn"
    ):

        """
        Generalized expectation maximization for the G-VMF mixture model. See
        here: https://stephens999.github.io/fiveMinuteStats/intro_to_em.html

        Args:
            model (IMP.bbm.interface_cluster.GaussianVMFMixture) Mixture
            model object created in tfp.

            data (numpy ndarray): 2D Array of poses.

            out_prefix (str): Prefix for output files.

            lr (float, optional): Learning rate for translational components
            and mixture weights.

            lrq (float, optional): Learning rate for rotational components
            (optimization on a S3 manifold)

            M_steps (int, optional): Number of M_steps per training iteration.

            check (bool, optional): True to flag cases where model log prob
            decreases. Since this is a gradient ascent process, model log prob
            should always increase.

            check_tol (float, optional): If new model log prob becomes less
            than previous log prob by this much tolerance, record this
            if check == True

            early_stop (bool, optional): True to break training iteration
            loop if target tolerance is reached.

            conv_tol (float, optional): Target tolerance for convergence,
            ie difference between current and previous log prob of model.

            use_riemopt (bool, optional): If True, use tensorflow_riemopt for
            Riemannian optimization of mu_q instead of the built-in
            SphericalRiemannianAdam. Requires tensorflow_riemopt to be
            installed. Defaults to False.
        """

        # config
        self._config = {
            "lr": lr, "lrq": lrq, "M_steps": M_steps,
            "check": check, "check_tol": check_tol,
            "early_stop": early_stop, "conv_tol": conv_tol
        }
        self._config["weight_policy"] = weight_policy

        self.model = model
        self.data = tf.cast(data, dtype=TF_DTYPE)
        self.out_prefix = out_prefix

        self.vardict = {v.name.split(":0")[0]: v
                        for v in self.model.trainable_variables}
        if weight_policy not in ("learn", "population", "fixed"):
            raise ValueError("weight_policy must be learn, population, or fixed")
        if weight_policy == "fixed":
            # Exclude the transformed categorical-weight variables from Adam updates.
            frozen_ids = {id(v) for v in self.model.weights.trainable_variables}
            model_ids = {id(v) for v in self.vardict.values()}
            if not frozen_ids or not (frozen_ids & model_ids):
                raise RuntimeError("Could not locate mixture-weight variables to freeze")
        else:
            frozen_ids = set()
        self._other_vars = [v for vname, v in self.vardict.items()
                            if vname != "mu_q" and id(v) not in frozen_ids]

        # kappa and sigma are kept in [KAPPA_MIN, KAPPA_MAX] and
        # [SIGMA_MIN, SIGMA_MAX] by clipping their unconstrained variables
        # after each step: inside the bounds the softplus trajectory is
        # unchanged, and a clipped variable can move back inside
        other_ids = {id(v) for v in self._other_vars}
        self._bounded = []
        for tv, lo, hi in ((self.model.kappa, KAPPA_MIN, KAPPA_MAX),
                           (self.model.sigma, SIGMA_MIN, SIGMA_MAX)):
            v = tv.trainable_variables[0]
            if id(v) in other_ids:
                bounds = tv.bijector.inverse(
                    tf.constant([lo, hi], dtype=TF_DTYPE))
                self._bounded.append((v, bounds[0], bounds[1]))

        self._use_riemopt = use_riemopt

        if use_riemopt:
            import tensorflow_riemopt as riemopt
            S3 = riemopt.manifolds.Sphere()
            riemopt.variable.assign_to_manifold(self.vardict["mu_q"], S3)
            self.opt_S3 = riemopt.optimizers.RiemannianAdam(learning_rate=lrq)
        else:
            self.opt_S3 = SphericalRiemannianAdam(learning_rate=lrq)

        # optimizer for all other variables
        self.opt_other = tf.keras.optimizers.Adam(learning_rate=lr)

        # training history recorder
        self.log_prob_history = [self.model.get_log_prob(self.data)]

    def run(self, maxiter=100):
        """
        Run the optimizer.

        Args:
            maxiter (int, optional): Number of training iterations.
            Defaults to 100.
        """

        is_converged = False

        conv_tol = self.get_config()["conv_tol"]
        check_tol = self.get_config()["check_tol"]

        for i in trange(maxiter):
            # E step
            resp = self.do_one_E_step(self.data)

            # M-step(s)
            for _ in range(self.get_config()["M_steps"]):
                self.do_one_M_step(self.data, resp)

            # online update with nearest pose
            # self.update_with_nearest_pose()

            # compute logp and check logp condition
            # mark cases where it is decreases
            logp = self.model.get_log_prob(self.data)
            prev_logp = self.log_prob_history[-1]
            if self.get_config()["check"]:
                if logp - prev_logp < -check_tol:
                    msg = f"curr={logp.numpy()}, prev={prev_logp.numpy()}"
                    print("log_prob decreasing: " + msg)

            # check convergence: the change in log prob, either way, is
            # within conv_tol (a decrease larger than that is an overshoot
            # and training goes on)
            dlogp = logp - self.log_prob_history[-1]
            if abs(float(dlogp)) <= conv_tol:
                is_converged = True
                if self.get_config()["early_stop"]:
                    break
            self.log_prob_history.append(logp)

        if is_converged:
            print(f"Converged in {i} iterations")
        else:
            print(f"Warning: Not converged after {i} iterations")

        self._config["iter"] = i
        self._config["converged"] = is_converged

        print("\nFinal parameters")
        for k, v in self.model.get_params().items():
            print(k, ":")
            print(v)
            print("\n")

    def get_config(self):
        return self._config

    def update_with_nearest_pose(self):
        nearest_poses = [
            _get_nearest_pose(
                self.data,
                self.vardict["mu_q"],
                self.vardict["mu_t"], idx=i
            )
            for i in range(self.model.n_components)
        ]

        self.model.mu_q.assign([p[:4] for p in nearest_poses])
        self.model.mu_t.assign([p[4:] for p in nearest_poses])

    def plot_training(self):
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        fig = plt.figure(figsize=(15, 5))

        # training
        ax = fig.add_subplot(1, 3, 1)
        ax.plot(self.log_prob_history[1:])
        ax.set_xlabel("iteration #", fontsize=15)
        ax.set_ylabel("logp", fontsize=15)

        # scores
        ax = fig.add_subplot(1, 3, 2)
        score = -self.model.get_model().log_prob(self.data).numpy()
        ax.plot(score, color="grey", lw=1.5, marker="o", markersize=6)
        ax.set_xlabel("pose #", fontsize=15)
        ax.set_ylabel("score", fontsize=15)

        # score distributions
        ax = fig.add_subplot(1, 3, 3)
        ax.hist(score, color="grey", histtype="step", lw=2)
        ax.set_xlabel("score", fontsize=15)
        ax.set_ylabel("distribution", fontsize=15)

        fig.tight_layout()
        fig.savefig(self.out_prefix + "_train.png",
                    dpi=200, bbox_inches="tight")

    @tf.function
    def do_one_E_step(self, x):
        resp = tf.nn.softmax(self._get_weighted_logp_of_components(x))
        return tf.stop_gradient(resp)

    @tf.function
    def do_one_M_step(self, x, resp):
        # the EM objective: the expected complete-data log likelihood under
        # the responsibilities of the E step, over all 2K +/-mu_q components
        with tf.GradientTape() as tape:
            loss = -tf.reduce_sum(
                resp * self._get_weighted_logp_of_components(x))

        grad_mu_q, grad_other = tape.gradient(
            loss, [[self.vardict["mu_q"]], self._other_vars])

        if self._use_riemopt:
            self.opt_S3.apply_gradients(zip(grad_mu_q, [self.vardict["mu_q"]]))
        else:
            self.opt_S3.apply(self.vardict["mu_q"], grad_mu_q[0])

        self.opt_other.apply_gradients(zip(grad_other, self._other_vars))
        for v, lo, hi in self._bounded:
            v.assign(tf.clip_by_value(v, lo, hi))

    @tf.function
    def _get_weighted_logp_of_components(self, x):
        # one index per VMF component, i.e. two per binding mode: the
        # mixture is over the +/-mu_q pairs, not over the modes
        indices = np.arange(self.model.n_mixture_components).astype(TF_ITYPE)
        a = self.model.get_model().mixture_distribution.log_prob(indices)
        b = self.model.get_model().components_distribution.log_prob(
            tf.reshape(x, (-1, 1, 7))
        )
        return a + b


def render_mixture_model_modes(
    ref_pdb_file, out_prefix, params,
    selection1="A", selection2="B"
):
    """
    Produce pdb files corresponding to different modes from a
    parameterized G-VMF mixture model.

    Args:
        @param ref_pdb_file (str): A reference pdb file which will be
               transformed according to the 7D dofs from the mixture model.

        @param out_prefix (str): Prefix of output pdb files.

        params (IMP.bbm.restraints.GaussianVMFMixtureParameters): Object
        containing parameters for the restraint.

        @param selection1 Chain ID or selection tuple to read
        @param selection2 Chain ID or selection tuple to read
                              tuple (residue1, residue2, chain_ID)
    """

    # get decreasing sort order of weights
    idx = np.argsort(-params.weights)

    # read reference file
    m, rh, ps = get_particles_from_pdb(
        ref_pdb_file, selection1=selection1, selection2=selection2)

    # record reference coords of the 7 points
    ref_coords_0_7p = [params.ref_coords_0[i] for i in params.ref_indices_0]

    for ii, i in enumerate(idx):
        # align one monomer to the reference
        coords_0_7p = [ps[0][i].get_coordinates()
                       for i in params.ref_indices_0]
        tr_align = IMP.algebra.get_transformation_aligning_first_to_second(
            coords_0_7p, ref_coords_0_7p
        )
        IMP.atom.transform(rh, tr_align)

        # get Transformation3D from pose
        q, t = params.mu_q[i], params.mu_t[i]
        tr_pose = IMP.algebra.Transformation3D(
            IMP.algebra.get_rotation_from_vector4d(q), t
        )

        # apply inverse pose transform to the second chain
        [IMP.core.transform(p, tr_pose.get_inverse()) for p in ps[1]]

        # write pdb file
        pdb_file = f"{out_prefix}_w={params.weights[i]}.pdb"
        IMP.atom.write_pdb(rh, pdb_file)


def write_component_pdbs(
    params,
    ref_pdb_file,
    out_dir,
    selection1="A",
    selection2="B",
    order_by="weight",
    resolution=DEFAULT_RESOLUTION,
):
    """
    Write one PDB file per Gaussian-VMF mixture component.

    The output structures show the reference rigid body from `selection1`
    fixed in the parameterization reference frame, with the rigid body from
    `selection2` transformed to each mixture-component mean pose.

    Args:
        params: GaussianVMFMixtureParameters object containing mixture weights,
            mean quaternions, mean translations, and reference coordinates.

        ref_pdb_file (str): Reference PDB/mmCIF file used as the structural
            template for writing component models.

        out_dir (str): Directory where component PDB files and components.csv
            will be written.

        selection1, selection2: Selection specifiers for the two rigid bodies.
            These follow the same format as get_particles_from_pdb:
                - str: chain ID, e.g. "A"
                - tuple: residue range and chain ID, e.g. (1, 100, "A")
                - list: any mix of chain IDs and residue-range tuples

        resolution: Number of residues per bead. Must match the
              resolution used during parametrization.

        order_by (str, optional): Ordering for output components.
            Accepted values:
                - "weight": write components in decreasing mixture weight
                - "index": write components in original mixture index order

            Defaults to "weight".

    Returns:
        list of dict: One record per written component. The same information
        is also written to components.csv.
    """
    import csv

    resolution = check_resolution(resolution)

    if resolution != params.resolution:
        raise ValueError(
            f"Requested resolution ({resolution} residues per bead) does not "
            f"match the resolution the parameters were derived at "
            f"({params.resolution} residues per bead). The stored "
            "reference-point indices index into the bead list, so they are "
            "only meaningful at the resolution they were derived at."
        )

    os.makedirs(out_dir, exist_ok=True)

    weights = np.asarray(params.weights, dtype=float)
    n_components = len(weights)

    if len(params.mu_q) != n_components:
        raise ValueError(
            "Number of mean quaternions does not match number of weights."
        )

    if len(params.mu_t) != n_components:
        raise ValueError(
            "Number of mean translations does not match number of weights."
        )

    if order_by == "weight":
        component_order = np.argsort(-weights)
    elif order_by == "index":
        component_order = np.arange(n_components)
    else:
        raise ValueError(
            f"Unsupported order_by={order_by!r}. "
            "Expected 'weight' or 'index'."
        )

    def _centroid(coords):
        c = IMP.algebra.Vector3D(0.0, 0.0, 0.0)
        for x in coords:
            c += x
        c /= float(len(coords))
        return c

    def _vector_to_list(v, n):
        return [float(v[i]) for i in range(n)]

    ref_coords_0 = params.ref_coords_0
    ref_coords_1 = params.ref_coords_1
    ref_indices_0 = params.ref_indices_0

    ref_coords_0_points = [ref_coords_0[i] for i in ref_indices_0]
    ref_centroid_1 = _centroid(ref_coords_1)

    records = []

    for out_component_index, mixture_index in enumerate(component_order):
        weight = float(weights[mixture_index])

        # Reload the reference hierarchy for every component so transforms
        # from previous components do not accumulate.
        m, rh, ps = get_particles_from_pdb(
            ref_pdb_file,
            selection1,
            selection2,
            resolution=resolution,
        )
        ps0, ps1 = ps

        # Align rigid body 0 to the parameterization reference frame using
        # the same reference-point indices used by the BBM restraint.
        coords_0_points = [
            ps0[i].get_coordinates()
            for i in ref_indices_0
        ]

        tr_align = IMP.algebra.get_transformation_aligning_first_to_second(
            coords_0_points,
            ref_coords_0_points,
        )
        IMP.atom.transform(rh, tr_align)

        # Transform coarse-grained beads
        if resolution > 1:
            for p in ps0 + ps1:
                IMP.core.transform(IMP.core.XYZ(p), tr_align)

        # After alignment, ps1 coordinates are in the reference frame.
        # Construct the component mean pose explicitly.
        #
        # Important: BBM stores translation as the centroid displacement
        # c_current - c_reference, not as the affine translation part of the
        # quaternion alignment transform. Therefore we should not simply apply
        # Transformation3D(mu_q, mu_t).get_inverse().
        q = params.mu_q[mixture_index]
        t = params.mu_t[mixture_index]

        rot_current_to_ref = IMP.algebra.get_rotation_from_vector4d(q)
        rot_ref_to_current = rot_current_to_ref.get_inverse()

        template_centroid_1 = _centroid(
            [p.get_coordinates() for p in ps1]
        )
        target_centroid_1 = ref_centroid_1 + t

        # x_new = R * (x - c_template) + c_target, as a rigid transform so it
        # can be applied to the beads and to the atoms behind them alike
        tr_pose = IMP.algebra.Transformation3D(
             rot_ref_to_current,
             target_centroid_1 - rot_ref_to_current * template_centroid_1)

        posed = [p.get_particle() for p in ps1]
        if resolution > 1:
            # the beads are what carries the pose, but the atoms are what
            # gets written out, so move both
            posed += get_atoms_from_spec(rh, selection2)

        for p in posed:
            IMP.core.transform(IMP.core.XYZ(p), tr_pose)

        pdb_name = (
            f"component_{out_component_index:02d}_"
            f"weight_{weight:.2f}.pdb"
        )
        pdb_path = os.path.join(out_dir, pdb_name)
        IMP.atom.write_pdb(rh, pdb_path)

        mu_q = _vector_to_list(params.mu_q[mixture_index], 4)
        mu_t = _vector_to_list(params.mu_t[mixture_index], 3)
        sigma = [float(x) for x in params.sigma]

        record = {
            "component": out_component_index,
            "mixture_index": int(mixture_index),
            "weight": weight,
            "pdb_file": pdb_name,
            "mu_q_0": mu_q[0],
            "mu_q_1": mu_q[1],
            "mu_q_2": mu_q[2],
            "mu_q_3": mu_q[3],
            "mu_t_x": mu_t[0],
            "mu_t_y": mu_t[1],
            "mu_t_z": mu_t[2],
            "kappa": float(params.kappa),
            "sigma_x": sigma[0],
            "sigma_y": sigma[1],
            "sigma_z": sigma[2],
        }
        records.append(record)

    csv_path = os.path.join(out_dir, "components.csv")
    fieldnames = [
        "component",
        "mixture_index",
        "weight",
        "pdb_file",
        "mu_q_0",
        "mu_q_1",
        "mu_q_2",
        "mu_q_3",
        "mu_t_x",
        "mu_t_y",
        "mu_t_z",
        "kappa",
        "sigma_x",
        "sigma_y",
        "sigma_z",
    ]

    with open(csv_path, "w", newline="") as of:
        writer = csv.DictWriter(of, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(records)

    return records
