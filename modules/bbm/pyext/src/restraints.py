""" @namespace IMP.bbm.restraints
Restraint to handle binary binding modes
"""

import pickle
import numpy as np
import json
import itertools

import IMP
import IMP.atom
import IMP.core
import IMP.bbm
import IMP.bbm.interface_cluster
import IMP.pmi.restraints
import IMP.pmi.tools

# float data type required by tensorflow probability
TF_DTYPE = np.float32

# names of params required by this restraint
PARAM_NAMES = [
    "weights",
    "mu_q", "kappa",
    "mu_t", "sigma",
    "ref_coords_0", "ref_coords_1",
    "ref_indices_0", "ref_indices_1",
    "seq_0", "seq_1",
    "resolution",
    "bead_layout_0", "bead_layout_1",
    "mle_pose"
]

PARAM_FORMAT = "IMP.bbm.GaussianVMFMixtureParameters"


def _jsonify(value):
    """
    Convert numpy scalars/arrays and IMP algebra vectors into JSON-safe
    Python objects.
    """
    if value is None:
        return None

    if isinstance(value, np.ndarray):
        return value.tolist()

    if isinstance(value, np.generic):
        return value.item()

    if isinstance(value, dict):
        return {k: _jsonify(v) for k, v in value.items()}

    if isinstance(value, (list, tuple)):
        return [_jsonify(v) for v in value]

    if isinstance(value, (str, int, float, bool)):
        return value

    # Handles IMP.algebra.Vector3D / Vector4D-like objects.
    try:
        return [float(value[i]) for i in range(len(value))]
    except Exception:
        pass

    raise TypeError(f"Object of type {type(value)} is not JSON serializable")


def _get_imp_version():
    """
    Return the IMP version if available. IMP
    version attributes may vary across installations.
    """
    for attr in ("__version__", "VERSION"):
        version = getattr(IMP, attr, None)
        if version is not None:
            return str(version)

    try:
        return str(IMP.get_module_version())
    except Exception:
        return None


def _get_bbm_version():
    """
    Return the IMP.bbm version if available.
    """
    for attr in ("__version__", "VERSION"):
        version = getattr(IMP.bbm, attr, None)
        if version is not None:
            return str(version)

    return None


def _as_vectors(array, n, name):
    """
    IMP.algebra vectors (Vector4D for n = 4, Vector3D for n = 3) from the
    rows of a 2D array.
    """
    if array.ndim != 2 or array.shape[1] != n:
        raise ValueError(
            f"{name} must be a 2D array with {n} columns, got shape "
            f"{array.shape}")
    vector = IMP.algebra.Vector4D if n == 4 else IMP.algebra.Vector3D
    return [vector(*row) for row in array]


def _vectors_array(vectors, n):
    """
    A 2D float array from a list of IMP.algebra vectors or an array-like.
    """
    if isinstance(vectors, np.ndarray):
        return vectors.astype(float)
    return np.array([[float(v[i]) for i in range(len(v))] for v in vectors]
                    if len(vectors) else np.zeros((0, n)))


def _as_bead_layout(layout):
    """
    Normalize a bead layout to a list of integer bead sizes, so that layouts
    read back from JSON compare equal to freshly computed ones.
    """
    if layout is None:
        return None

    return [int(size) for size in layout]


class GaussianVMFMixtureParameters:
    def __init__(
        self,
        weights=None,
        mu_q=None, kappa=None,
        mu_t=None, sigma=None,
        ref_coords_0=None, ref_coords_1=None,
        ref_indices_0=None, ref_indices_1=None,
        seq_0=None, seq_1=None,
        resolution=IMP.bbm.interface_cluster.DEFAULT_RESOLUTION,
        bead_layout_0=None, bead_layout_1=None,
        mle_pose=None,
        provenance=None,
    ):
        """
        Object that holds distribution parameters for the mixture distibution
        of the product of Gaussian and VMF components. All arguments are
        optional as this class is mostly initialized from data previously
        saved into pickle files during parameterization.

        Args:
            weights (1D iterable, optional): Weights for each mixture
            component.

            mu_q (2D iterable, optional): 2D array describing the mean
            quaternions for the 4D VMF components.

            kappa (float, optional): Single isotropic concentration parameter
            for VMF distributions (same for all components).

            mu_t (2D iterable, optional): 2D array describing the mean
            translations for the 3D Gaussian components.

            sigma (1D iterable, optional): 1D array of isotropic std. devs
            for Gaussian components.

            ref_coords_0 (2D iterable, optional): 3D coordinates for particles
            corresponding to the 1st rigid body.

            ref_coords_1 (2D iterable, optional): 3D coordinates for particles
            corresponding to the 1st rigid body.

            ref_indices_0 (list, optional): List of indices of particle
            coords on rigid body 1 which will be used to calculate alignments.

            ref_indices_1 (list, optional): List of indices of particle
            coords on rigid body 2 which will be used to calculate alignments.

            seq_0 (str, optional): One-letter residue sequence of the
            selection used for the 1st rigid body at parameterization. Used
            to verify the restraint is applied to the same selection.

            seq_1 (str, optional): One-letter residue sequence of the
            selection used for the 2nd rigid body at parameterization.

            resolution (int, optional): Number of residues per bead used at
            parameterization. All coordinates and indices above refer to
            beads at this resolution, so the restraint must be applied at
            the same one. Defaults to 1 residue per bead.

            bead_layout_0 (list, optional): How the residues of the 1st
            rigid body were grouped into beads, as the number of residues in
            each bead. Used together with seq_0 to verify the restraint acts
            on the same beads. Sizes rather than residue indexes are stored
            so the check does not depend on residue numbering, which the
            pdb_offset column of a PMI topology file changes per molecule.

            bead_layout_1 (list, optional): Same, for the 2nd rigid body.

            mle_pose (1D, optional): 1x7 array corresponding to the
            max likelihood estimate (mle) pose (rotation + translation),
            obtained during mixture model parameterization.
        """

        # convert numpy vectors to IMP.algebra vectors
        # also cast all floats to float32 (required by tensorflow probability)
        # array-likes (lists, tuples) are accepted as well as numpy arrays

        if weights is not None:
            self._weights = np.asarray(weights, dtype=TF_DTYPE)
            self.weights = self._weights

        if mu_q is not None:
            self._mu_q = np.asarray(mu_q, dtype=TF_DTYPE)
            self.mu_q = _as_vectors(self._mu_q, 4, "mu_q")

        if kappa is not None:
            self._kappa = kappa
            self.kappa = TF_DTYPE(kappa)

        if mu_t is not None:
            self._mu_t = np.asarray(mu_t, dtype=TF_DTYPE)
            self.mu_t = _as_vectors(self._mu_t, 3, "mu_t")

        if sigma is not None:
            self._sigma = np.asarray(sigma, dtype=TF_DTYPE)
            self.sigma = [TF_DTYPE(x) for x in np.atleast_1d(self._sigma)]

        if ref_coords_0 is not None:
            self._ref_coords_0 = np.asarray(ref_coords_0, dtype=TF_DTYPE)
            self.ref_coords_0 = _as_vectors(
                self._ref_coords_0, 3, "ref_coords_0")

        if ref_coords_1 is not None:
            self._ref_coords_1 = np.asarray(ref_coords_1, dtype=TF_DTYPE)
            self.ref_coords_1 = _as_vectors(
                self._ref_coords_1, 3, "ref_coords_1")

        if ref_indices_0 is not None:
            self._ref_indices_0 = [int(i) for i in ref_indices_0]
            self.ref_indices_0 = self._ref_indices_0

        if ref_indices_1 is not None:
            self._ref_indices_1 = [int(i) for i in ref_indices_1]
            self.ref_indices_1 = self._ref_indices_1

        if seq_0 is not None:
            self._seq_0 = seq_0
            self.seq_0 = seq_0

        if seq_1 is not None:
            self._seq_1 = seq_1
            self.seq_1 = seq_1

        # always set, unlike the fields above, so that a parameter object
        # is always able to say what resolution it describes
        self._resolution = int(resolution)
        self.resolution = self._resolution

        self._bead_layout_0 = _as_bead_layout(bead_layout_0)
        self.bead_layout_0 = self._bead_layout_0

        self._bead_layout_1 = _as_bead_layout(bead_layout_1)
        self.bead_layout_1 = self._bead_layout_1

        # optional; validate() checks its shape
        if mle_pose is not None:
            self._mle_pose = np.asarray(mle_pose, dtype=TF_DTYPE)
            if self._mle_pose.shape == (7,):
                rot = IMP.algebra.get_rotation_from_vector4d(
                    IMP.algebra.Vector4D(*self._mle_pose[:4]))
                trans = IMP.algebra.Vector3D(*self._mle_pose[4:])
                self.mle_pose = IMP.algebra.Transformation3D(rot, trans)

    def validate(self):
        """
        Check the parameters, raising ValueError on the first problem.

        weights, mu_q, kappa, mu_t and sigma are required. The reference
        coordinates and indices, sequences, bead layouts and mle_pose are
        optional (minimal parameter files hold only the mixture) and are
        checked when present.
        """
        def need(name):
            value = getattr(self, name, None)
            if value is None:
                raise ValueError(f"Missing required parameter {name!r}")
            return value

        weights = np.asarray(need("weights"), dtype=float)
        if weights.ndim != 1 or len(weights) == 0:
            raise ValueError(
                f"weights must be a non-empty 1D array, got shape "
                f"{weights.shape}")
        if not np.all(np.isfinite(weights)) or np.any(weights < 0):
            raise ValueError(
                f"weights must be finite and non-negative, got {weights}")
        if abs(weights.sum() - 1.0) > 1e-5:
            raise ValueError(
                f"weights must sum to 1, got {weights.sum()}")
        n = len(weights)

        mu_q = _vectors_array(need("mu_q"), 4)
        if mu_q.shape != (n, 4):
            raise ValueError(
                f"mu_q must have shape ({n}, 4), got {mu_q.shape}")
        norms = np.linalg.norm(mu_q, axis=1)
        if not np.allclose(norms, 1.0, atol=1e-4):
            raise ValueError(
                f"mu_q must be unit quaternions, got norms {norms}")

        kappa = np.asarray(need("kappa"), dtype=float)
        if kappa.size != 1 or not np.isfinite(kappa) or kappa <= 0:
            raise ValueError(
                f"kappa must be a single positive number, got {kappa}")

        mu_t = _vectors_array(need("mu_t"), 3)
        if mu_t.shape != (n, 3) or not np.all(np.isfinite(mu_t)):
            raise ValueError(
                f"mu_t must be finite with shape ({n}, 3), got "
                f"{mu_t.shape}")

        sigma = np.asarray(need("sigma"), dtype=float)
        if sigma.shape != (3,) or not np.all(sigma > 0) \
                or not np.all(np.isfinite(sigma)):
            raise ValueError(
                f"sigma must be 3 positive numbers (x, y, z), got {sigma}")

        if self.resolution < 1:
            raise ValueError(
                f"resolution must be >= 1, got {self.resolution}")

        for side in (0, 1):
            coords = getattr(self, f"ref_coords_{side}", None)
            n_beads = None
            if coords is not None:
                coords = _vectors_array(coords, 3)
                if coords.ndim != 2 or coords.shape[1:] != (3,) \
                        or len(coords) == 0:
                    raise ValueError(
                        f"ref_coords_{side} must be a non-empty list of "
                        f"3D coordinates, got shape {coords.shape}")
                n_beads = len(coords)

            indices = getattr(self, f"ref_indices_{side}", None)
            if indices is not None:
                if len(indices) == 0:
                    raise ValueError(f"ref_indices_{side} is empty")
                if n_beads is not None and any(
                        not 0 <= i < n_beads for i in indices):
                    raise ValueError(
                        f"ref_indices_{side} must lie in [0, {n_beads}), "
                        f"got {list(indices)}")

            layout = getattr(self, f"bead_layout_{side}", None)
            if layout is not None:
                if any(x < 1 for x in layout):
                    raise ValueError(
                        f"bead_layout_{side} sizes must be >= 1")
                if n_beads is not None and len(layout) != n_beads:
                    raise ValueError(
                        f"bead_layout_{side} has {len(layout)} beads, "
                        f"ref_coords_{side} {n_beads}")
                seq = getattr(self, f"seq_{side}", None)
                if seq is not None and sum(layout) != len(seq):
                    raise ValueError(
                        f"bead_layout_{side} covers {sum(layout)} "
                        f"residues, seq_{side} has {len(seq)}")

        mle_pose = getattr(self, "_mle_pose", None)
        if mle_pose is not None:
            mle_pose = np.asarray(mle_pose, dtype=float)
            if mle_pose.shape != (7,):
                raise ValueError(
                    f"mle_pose must have shape (7,), got {mle_pose.shape}")
            if abs(np.linalg.norm(mle_pose[:4]) - 1.0) > 1e-4:
                raise ValueError(
                    "mle_pose must start with a unit quaternion")

    @classmethod
    def from_file(cls, pkl_file):
        """
        Factory method to load parameters from previously saved pickle file.

        Args:
            pkl_file (str): Name of pickle file where data was stored.
        """

        with open(pkl_file, "rb") as of:
            data = pickle.load(of)

        # assert all([k in list(data.keys()) for k in PARAM_NAMES])
        return cls(**data)

    def write(self, pkl_file):
        """
        Write parameters to pickle file.

        Args:
            pkl_file (str): Name of pickle file.
        """

        data = {k: self.__getattribute__("_" + k) for k in PARAM_NAMES}
        with open(pkl_file, "wb") as of:
            pickle.dump(data, of)

    def to_dict(self, **metadata):
        """
        Return a JSON-serializable dictionary representation of the parameter
        object.

        Keyword arguments are stored as provenance metadata. Examples include
        selection1, selection2, parameterization_method, and source_files.
        """
        missing = [k for k in PARAM_NAMES if not hasattr(self, "_" + k)]
        if missing:
            raise ValueError(
                "Cannot serialize incomplete GaussianVMFMixtureParameters; "
                f"missing fields: {missing}"
            )

        data = {
            "format": PARAM_FORMAT,
            "bbm_version": _get_bbm_version(),
            "imp_version": _get_imp_version(),
        }

        for key, value in metadata.items():
            data[key] = _jsonify(value)

        for key in PARAM_NAMES:
            data[key] = _jsonify(getattr(self, "_" + key))

        return data

    @classmethod
    def from_dict(cls, data):
        """
        Create a GaussianVMFMixtureParameters object from a dictionary.

        The dictionary may contain provenance metadata, but must contain all
        required parameter fields listed in PARAM_NAMES.
        """
        fmt = data.get("format", PARAM_FORMAT)
        if fmt != PARAM_FORMAT:
            raise ValueError(
                f"Unsupported parameter format {fmt!r}; expected "
                f"{PARAM_FORMAT!r}"
            )

        missing = [k for k in PARAM_NAMES if k not in data]
        if missing:
            raise ValueError(
                "Parameter dictionary is missing required fields: "
                f"{missing}"
            )

        kwargs = {k: data[k] for k in PARAM_NAMES}
        kwargs["resolution"] = int(kwargs["resolution"])

        # Convert JSON lists back to numpy arrays where the constructor expects
        # array-like objects with astype().
        kwargs["weights"] = np.asarray(kwargs["weights"], dtype=TF_DTYPE)
        kwargs["mu_q"] = np.asarray(kwargs["mu_q"], dtype=TF_DTYPE)
        kwargs["kappa"] = float(kwargs["kappa"])
        kwargs["mu_t"] = np.asarray(kwargs["mu_t"], dtype=TF_DTYPE)
        kwargs["sigma"] = np.asarray(kwargs["sigma"], dtype=TF_DTYPE)

        kwargs["ref_coords_0"] = np.asarray(
            kwargs["ref_coords_0"], dtype=TF_DTYPE
        )
        kwargs["ref_coords_1"] = np.asarray(
            kwargs["ref_coords_1"], dtype=TF_DTYPE
        )

        kwargs["ref_indices_0"] = [
            int(i) for i in kwargs["ref_indices_0"]
        ]
        kwargs["ref_indices_1"] = [
            int(i) for i in kwargs["ref_indices_1"]
        ]

        kwargs["mle_pose"] = np.asarray(kwargs["mle_pose"], dtype=TF_DTYPE)

        obj = cls(**kwargs)

        # Preserve provenance without changing the core parameter schema.
        obj.metadata = {
            k: v for k, v in data.items()
            if k not in PARAM_NAMES
        }

        return obj

    def to_json(self, json_file, **metadata):
        """
        Write parameters to a human-readable JSON file.

        This is intended as a reproducible, inspectable companion format to
        the pickle file. Pickle remains the primary compatibility format.
        """
        with open(json_file, "w") as of:
            json.dump(self.to_dict(**metadata), of, indent=2, sort_keys=True)

    @classmethod
    def from_json(cls, json_file):
        """
        Load parameters from a JSON file written by to_json().
        """
        with open(json_file, "r") as of:
            data = json.load(of)

        return cls.from_dict(data)


class GaussianVMFMixturePairRestraint(IMP.pmi.restraints.RestraintBase):
    def __init__(
            self, root_hier, selection1, selection2, params,
            weight=1.0, label=None,
            resolution=IMP.bbm.interface_cluster.DEFAULT_RESOLUTION,
            ambiguity="explicit", beta=1.0,
            well=False, kd=None, depth=None, tail_fraction=0.75):

        """ PMI restraint that implements a Gaussian-VMF product mixture model
        for the degrees of freedom between two rigid bodies.

        @param root_hier Root hierarchy for the IMP model.

        @param selection1, selection2 Specifies particles for each rigid body.
            Accepts:
                - str:   molecule name, e.g. 'alpha'
                - tuple: residue range + molecule, e.g. (1, 100, 'alpha') or
                         (1, 100, 'alpha', copy_index)
                - list:  any mix of the above

            params (IMP.bbm.restraints.GaussianVMFMixtureParameters): Object
            that stores parameters for all components of the mixture model
            underlying this restraint. Note that these parameters should have
            been obtained before using either
            - the protocol in IMP.bbm.interface_cluster
            - the script parameterize.py

        @param weight Weight for this restraint.

        @param label Restraint label that is used in RMF and stat files.

        @param resolution Number of residues per bead the
            restraint is applied. Must match the resolution the parameters were
            derived at, and the representation must have been built at that
            resolution. Defaults to 1 residue per bead.

        @param ambiguity "explicit" (default) when copies are in the
            selection, "single" when one copy of each species is restrainted,
            and "all" when every copy of the scarcer species must find a
            partner of its own (both species with equal counts); the
            surplus of the other species stays free. When both species
            are saturated, or a species is paired with itself, every
            interface satisfies two groups, so each group weighs 1/2 and
            an interface counts once.

        @param beta Inverse temperature of the soft-OR over copy pairs: 1
            gives the mixture marginal; large values approach a hard max.

        @param well False (default) for the original score, -log p(pose).
            True for a plateaued well: the original score shifted by a
            constant near the binding modes, decaying smoothly to 0 beyond
            (see GaussianVMFMixturePairRestraint.set_well_depth()), so
            that a pair far from its binding modes is not restrained.

        @param kd Dissociation constant (M) that sets the well depth,
            ln(V0 / Z_site) - ln(kd / 1 M). Only with well=True.

        @param depth Well depth (kT), given directly. Only with well=True.
            With neither kd nor depth, the depth comes from the geometry
            of the binding modes alone, ln(V0 / Z_site): the narrower the
            predictions, the deeper the well. It is the depth for kd = 1 M.

        @param tail_fraction Fraction of the depth over which the well
            follows the original score before turning into the tail.
        """

        self._include_in_rmf = True

        # validate all params
        params.validate()
        missing = [k for k in ("ref_coords_0", "ref_coords_1",
                               "ref_indices_0", "ref_indices_1")
                   if getattr(params, k, None) is None]
        if missing:
            raise ValueError(
                f"params has no {', '.join(missing)}: the restraint needs "
                f"the reference coordinates and reference-point indices "
                f"(as written by IMP.bbm.parameterize)")

        # the reference coordinates and reference-point indices in params
        # describe beads, so they only mean anything at the resolution they
        # were derived at
        self._check_resolution(resolution, params)
        self.resolution = int(resolution)

        # set label
        if label is None:
            label = f"{selection1}_{selection2}"

        # init parent class
        self.model = root_hier.get_model()
        name = "GaussianVMFMixturePairRestraint_%s" % label
        super().__init__(self.model, name=name, label=label, weight=weight)

        if ambiguity not in ("explicit", "single", "all"):
            raise ValueError(
                f"Unknown ambiguity {ambiguity!r}; expected \"explicit\", "
                f"\"single\" or \"all\""
            )
        self.ambiguity = ambiguity
        self.beta = float(beta)

        if not well and (kd is not None or depth is not None):
            raise ValueError("kd and depth set the well depth; pass "
                             "well=True to use them")
        if kd is not None and depth is not None:
            raise ValueError("Give either kd or depth, not both")
        self.params = params

        # number of copies of each molecule
        n_copies = {name: len(mols) for name, mols in
                    IMP.pmi.tools.get_molecules_dictionary(
                        root_hier).items()}

        if ambiguity == "explicit":
            for spec, label in ((selection1, "selection1"),
                                (selection2, "selection2")):
                for item in (spec if isinstance(spec, list) else [spec]):
                    name = item if isinstance(item, str) else item[2]
                    named = not isinstance(item, str) and len(item) == 4
                    if n_copies.get(name, 1) > 1 and not named:
                        raise ValueError(
                            f"Molecule '{name}' has {n_copies[name]} copies "
                            f"but {label} especify one. Name the copy as "
                            f"(start, end, '{name}', copy_index), or pass "
                            f"ambiguity=\"single\" or \"all\" to treat the "
                            f"copies as indistinguishable."
                        )

            copies_0, selections_0 = [None], [selection1]
            copies_1, selections_1 = [None], [selection2]

        else:
            copies_0, selections_0 = self._expand_copies(
                root_hier, selection1, n_copies, "selection1")
            copies_1, selections_1 = self._expand_copies(
                root_hier, selection2, n_copies, "selection2")

        # get particles from hierarchy
        raw_0 = [IMP.bbm.interface_cluster.get_particles_from_spec(
                     root_hier, sel, self._pmi_item_fn)
                 for sel in selections_0]
        raw_1 = [IMP.bbm.interface_cluster.get_particles_from_spec(
                     root_hier, sel, self._pmi_item_fn)
                 for sel in selections_1]

        # The restraint acts only on rigid-body particles. Flexible beads
        # (e.g. residues missing from the PDB) are excluded
        raw_0 = [[p for p in ps if IMP.core.RigidMember.get_is_setup(p)]
                 for ps in raw_0]
        raw_1 = [[p for p in ps if IMP.core.RigidMember.get_is_setup(p)]
                 for ps in raw_1]
        for sel, copies, raw in ((selection1, copies_0, raw_0),
                                 (selection2, copies_1, raw_1)):
            for c, ps in zip(copies, raw):
                if not ps:
                    tag = sel if c is None else f"{sel} copy {c}"
                    raise ValueError(
                        f"Selection {tag} has no rigid-body particles. The "
                        f"restraint needs the selection to be in a rigid "
                        f"body; flexible beads are ignored.")

        # verify the selection matches the one used at parameterization.
        # The sequences and beads layout need to be identical
        for c, ps in zip(copies_0, raw_0):
            tag = "selection1" if c is None else f"selection1 copy {c}"
            self._check_sequence(
                selection1, ps, getattr(params, "seq_0", None), tag)
            self._check_bead_layout(
                selection1, ps, params.bead_layout_0, tag)

        for c, ps in zip(copies_1, raw_1):
            tag = "selection2" if c is None else f"selection2 copy {c}"
            self._check_sequence(
                selection2, ps, getattr(params, "seq_1", None), tag)
            self._check_bead_layout(
                selection2, ps, params.bead_layout_1, tag)

        ps_0 = [[IMP.core.XYZR(p) for p in ps] for ps in raw_0]
        ps_1 = [[IMP.core.XYZR(p) for p in ps] for ps in raw_1]

        # Get pairs. Important: the restraint is not symmetric
        # since it aligns onto ref_coords_0.
        self.copy_pairs = []
        ifaces = []
        # the groove of a pair is its selection2 copy, identified by its
        # particles (see GaussianVMFMixtureGrooveRestraint)
        self._groove_keys = []
        for (a, psa), (b, psb) in itertools.product(zip(copies_0, ps_0),
                                                    zip(copies_1, ps_1)):
            # skip itself
            if [p.get_particle_index() for p in psa] == \
                    [p.get_particle_index() for p in psb]:
                continue
            self.copy_pairs.append((a, b))
            self._groove_keys.append(
                tuple(sorted(int(p.get_particle_index())
                             for p in psb)))

            # create interface object
            iface = IMP.bbm.RigidInterface(self.model, psa, psb)

            # set reference for interface object. The same reference
            # serves every copy: they are identical, only the particle
            # lists differ
            iface.set_reference(
                params.ref_coords_0, params.ref_coords_1,
                params.ref_indices_0, params.ref_indices_1
            )
            ifaces.append(iface)

        if len(ifaces) == 0:
            raise ValueError(
                f"No candidate copy pairs for {selection1} / {selection2}. "
                f"A restraint of a species with itself needs at least two "
                f"copies."
            )

        # a species with itself: both sides select the same particles in
        # every copy (molecule names alone would also match two different
        # domains of one molecule)
        keys_0 = {tuple(sorted(int(p.get_particle_index()) for p in ps))
                  for ps in ps_0}
        keys_1 = {tuple(sorted(int(p.get_particle_index()) for p in ps))
                  for ps in ps_1}
        self._self_pair = keys_0 == keys_1

        # how the pairs are grouped decides how many interfaces are driven:
        # one group is satisfied by whichever pair fits best, one group per
        # copy makes each of those copies find a partner of its own
        self.pair_groups = self._group_pairs(selection1, selection2,
                                             copies_0, copies_1)

        # create the restraint, one per group
        self._restraints = []
        for key, members in self.pair_groups:
            r = IMP.bbm.GaussianVMFMixturePairRestraint(
                self.model,
                [ifaces[i] for i in members],
                [1.0 / len(members)] * len(members),
                params.weights,
                params.mu_q, params.kappa,
                params.mu_t, params.sigma,
                self.beta,
                name if key is None else f"{name}_copy{key}"
            )
            r.set_weight(self.group_weight)

            self._restraints.append(r)
            self.rs.add_restraint(r)
        self._ifaces = ifaces

        # the depth depends only on the binding modes, the same for every
        # group
        self.well_depth = None
        self.tail_fraction = float(tail_fraction)
        if well:
            r0 = self._restraints[0]
            if depth is not None:
                self.well_depth = float(depth)
            elif kd is not None:
                self.well_depth = r0.get_depth_from_kd(float(kd))
            else:
                self.well_depth = r0.get_geometric_depth()
            if self.well_depth <= 0.0:
                raise ValueError(
                    f"Well depth {self.well_depth:.2f} for {self.label} is "
                    f"not positive: the binding modes are too broad to "
                    f"define a well from their geometry. Give kd or depth.")
            for r in self._restraints:
                r.set_well_depth(self.well_depth, self.tail_fraction)

    def _pmi_item_fn(self, hier, item):
        """
        Select the particles of one item of a selection specification.
        """
        if isinstance(item, str):
            sel = IMP.atom.Selection(hier, molecule=item,
                                     resolution=self.resolution)
        else:
            # tuple: (start, end, mol_name) or
            # (start, end, mol_name, copy_index)
            copy_num = item[3] if len(item) == 4 else 0
            sel = IMP.atom.Selection(
                hier, molecule=item[2],
                residue_indexes=range(item[0], item[1] + 1),
                copy_index=copy_num,
                resolution=self.resolution
            )
        return sel.get_selected_particles()

    def _expand_copies(self, root_hier, spec, n_copies, label):
        """One selection per copy when applying ambiguity

        Returns (copy indexes, selections). Each selection is the original
        one with the copy index written into it. Molecules selected by name
        only are converted into selections with a residue range
        """
        items = spec if isinstance(spec, list) else [spec]
        for item in items:
            if not isinstance(item, str) and len(item) == 4:
                raise ValueError(
                    f"{label} names copy {item[3]} of '{item[2]}', but "
                    f"ambiguity={self.ambiguity!r} enumerates every copy. "
                    f"Drop the copy index, or use ambiguity=\"explicit\"."
                )

        counts = {n_copies.get(item if isinstance(item, str) else item[2], 1)
                  for item in items}
        if len(counts) > 1:
            raise ValueError(
                f"{label} spans molecules with different numbers of copies "
                f"{sorted(counts)}, so they cannot be enumerated as one "
                f"type. Name the copies in the selection and use "
                f"ambiguity=\"explicit\"."
            )

        copies = list(range(counts.pop()))
        selections = []
        for c in copies:
            expanded = []
            for item in items:
                if isinstance(item, str):
                    lo, hi = self._get_residue_range(root_hier, item)
                    expanded.append((lo, hi, item, c))
                else:
                    expanded.append((item[0], item[1], item[2], c))
            selections.append(
                expanded if isinstance(spec, list) else expanded[0])

        return copies, selections

    @staticmethod
    def _get_residue_range(root_hier, molecule):
        """First and last residue index of a molecule"""
        idxs = []
        for p in IMP.atom.Selection(
                root_hier, molecule=molecule,
                resolution=1).get_selected_particles():
            if IMP.atom.Residue.get_is_setup(p):
                idxs.append(IMP.atom.Residue(p).get_index())
            elif IMP.atom.Fragment.get_is_setup(p):
                idxs.extend(IMP.atom.Fragment(p).get_residue_indexes())

        if not idxs:
            raise ValueError(f"No residues found for molecule {molecule}")
        return min(idxs), max(idxs)

    def _group_pairs(self, selection1, selection2, cidx_0, cidx_1):
        """Split the enumerated pairs into independently scored groups

        Returns a list of (key, [pair indexes]). A single group with key
        None is the plain marginal: any one pair satisfies the restraint.
        One group per copy makes that copy find a partner of its own, so
        the restraint is driven once for each.
        """
        names_0 = self._get_molecule_names(selection1)
        names_1 = self._get_molecule_names(selection2)
        self.group_weight = 1.0

        if self.ambiguity in ("explicit", "single"):
            return [(None, list(range(len(self.copy_pairs))))]

        both_sides = False
        if self._self_pair:
            # A species with itself. Saturating a role rather than a copy
            # would be wrong: with ordered pairs a chain leaves its last
            # member without a side-0 partner, so requiring one closes the
            # chain into a ring. The requirement is that each copy appears
            # somewhere, in either role.
            keys = sorted(set(cidx_0) | set(cidx_1))
            groups = [
                (k, [i for i, (a, b) in enumerate(self.copy_pairs)
                     if a == k or b == k])
                for k in keys
            ]
        else:
            # Saturate a species only if every one of its copies can have a
            # partner of its own, i.e. if it has no more copies than the
            # other. With 4 of A and 6 of B, every A binds and two B stay
            # free; requiring every B to bind would force two of them onto
            # an A that is already taken. With equal counts both species
            # are saturated, so an unbound copy on either side is pulled
            # towards a partner.
            groups = []
            both_sides = len(cidx_0) == len(cidx_1)
            for side, cidx, names in ((0, cidx_0, names_0),
                                      (1, cidx_1, names_1)):
                other = cidx_1 if side == 0 else cidx_0
                if len(cidx) > len(other):
                    continue
                # the two species can have the same copy indexes, so the
                # keys carry the molecule name to tell their groups apart,
                # and the side when both are domains of one molecule
                label = "+".join(dict.fromkeys(names))
                if dict.fromkeys(names_0) == dict.fromkeys(names_1):
                    label += f".s{side + 1}"
                groups += [
                    (f"{label}.{k}",
                     [i for i, pair in enumerate(self.copy_pairs)
                      if pair[side] == k])
                    for k in cidx
                ]

        # identical groups score the same interface twice: one copy of
        # each species (A.0 and B.0), or two copies of a species with
        # itself. Keep the first
        seen, unique = set(), []
        for k, m in groups:
            if m and tuple(m) not in seen:
                seen.add(tuple(m))
                unique.append((k, m))

        # Each bound interface satisfies two groups when both species are
        # saturated, or both copies of a species with itself: each group
        # then weighs 1/2, so an interface counts once, as with unequal
        # counts. Not when deduplication left a single group (1:1, or two
        # copies of a species with itself)
        if (self._self_pair or both_sides) and len(unique) > 1:
            self.group_weight = 0.5
        return unique

    @staticmethod
    def _get_molecule_names(spec):
        """Molecule names referred to by a selection specification"""
        items = spec if isinstance(spec, list) else [spec]
        names = []
        for item in items:
            names.append(item if isinstance(item, str) else item[2])
        return names

    def get_copy_pair_probabilities(self):
        """Posterior probability of each copy pair being the contacting one

        Shows which pair the restraint applied to.

        Returns a list of (group_key, [(copy_pair, probability), ...]).
        There is one group under ambiguity "explicit" and "single",
        whose probabilities sum to 1. Under "all" there is one group
        per copy of each saturated species, each summing to 1 on its own,
        because each is scored independently.
        """
        out = []
        for (key, members), r in zip(self.pair_groups, self._restraints):
            probs = list(r.get_copy_pair_probabilities())
            out.append((key, [(self.copy_pairs[i], p)
                              for i, p in zip(members, probs)]))
        return out

    def get_best_copy_pairs(self):
        """The most probable copy pair of each group, with its probability

        Returns a list of (group_key, copy_pair, probability).
        """
        return [(key, *max(pairs, key=lambda x: x[1]))
                for key, pairs in self.get_copy_pair_probabilities()]

    def get_number_of_interfaces(self):
        """How many interfaces of this type the restraint drives

        One under "explicit" and "single". Under "all" it is the smaller copy
        count for two species, since every copy of the scarcer species gets
        a partner, and half the copies, rounded up, for a species with
        itself. This is not the number of groups: with equal counts both
        species are grouped, and one interface satisfies two groups.
        """
        if self.ambiguity != "all":
            return 1
        if self._self_pair:
            n = len({c for pair in self.copy_pairs for c in pair})
            return (n + 1) // 2
        return min(len({a for a, b in self.copy_pairs}),
                   len({b for a, b in self.copy_pairs}))

    def _check_resolution(self, resolution, params):
        """
        Verify that the restraint is applied at the resolution the
        parameters were derived at. Raises ValueError on mismatch.
        """
        resolution = IMP.bbm.interface_cluster.check_resolution(resolution)

        if resolution != params.resolution:
            raise ValueError(
                f"The restraint is being applied at {resolution} residue(s) "
                f"per bead, but its parameters were derived at "
                f"{params.resolution} residue(s) per bead. The reference "
                "coordinates and reference-point indices describe beads, so "
                "they only apply at the resolution they were derived at. "
                f"Either pass resolution={params.resolution} to the "
                f"restraint, or re-parameterize at {resolution} "
                "residue(s) per bead."
            )

    def _check_bead_layout(self, selection, particles, ref_layout, label):
        """
        Verify that the selected particles group residues into beads the
        same way as at parameterization. Raises ValueError on mismatch, or
        if the parameter file predates bead-layout storage.
        """
        if ref_layout is None:
            raise ValueError(
                f"Parameter file has no stored bead layout for {label}. "
                f"Re-parameterize with the current version of IMP.bbm to "
                f"enable bead-layout validation."
            )

        sel_layout = IMP.bbm.interface_cluster.get_bead_layout(particles)
        if sel_layout != ref_layout:
            raise ValueError(
                f"Bead layout mismatch for {label} ({selection}) at "
                f"{self.resolution} residue(s) per bead. The restraint must "
                f"act on the same beads used during parameterization.\n"
                f"  selection ({len(sel_layout)} beads, residues per "
                f"bead "
                f"{IMP.bbm.interface_cluster.format_bead_layout(sel_layout)}"
                f")\n"
                f"  parameters ({len(ref_layout)} beads, residues per "
                f"bead "
                f"{IMP.bbm.interface_cluster.format_bead_layout(ref_layout)}"
                f")"
            )

    def _check_sequence(self, selection, particles, ref_seq, label):
        """ Verify that the residue sequence of the selected rigid-body
        particles matches the sequence stored at parameterization file.
        Raises ValueError on mismatch or if the parameter is missing
        """
        if ref_seq is None:
            raise ValueError(
                f"Parameter file has no stored reference sequence for "
                f"{label}. Re-parameterize with the current version of "
                f"IMP.bbm to enable sequence validation."
            )

        sel_seq = IMP.bbm.interface_cluster.get_residue_sequence(particles)
        if sel_seq != ref_seq:
            raise ValueError(
                f"Sequence mismatch for {label} ({selection}). The restraint "
                f"must be applied to the same residues used during "
                f"parameterization.\n"
                f"  selection ({len(sel_seq)} residues): {sel_seq}\n"
                f"  parameters ({len(ref_seq)} residues): {ref_seq}"
            )

    def evaluate(self):
        """Evaluate the score of the restraint, with the group weights.

        RestraintSet.unprotected_evaluate(), which RestraintBase uses,
        ignores the weights of its members; scoring functions (and so
        sampling) apply them.
        """
        self._label_is_set = True
        return self.weight * sum(r.get_weight() * r.unprotected_evaluate(None)
                                 for r in self._restraints)

    def get_output(self):
        output = {}
        score = self.evaluate()
        output["_TotalScore"] = str(score)
        output["GaussianVMFMixturePairScore_" + self.label] = str(score)

        # With exchangeable copies the score does not say which pair it
        # came from, so record the most probable one per driven interface.
        # Nothing is added when there is only one candidate, which keeps
        # the stat file of a non-ambiguous run exactly as it was.
        if len(self.copy_pairs) > 1:
            for key, pair, prob in self.get_best_copy_pairs():
                tag = self.label if key is None else f"{self.label}_{key}"
                output["GaussianVMFMixturePairBestCopy_" + tag] = str(pair)
                output["GaussianVMFMixturePairBestCopyProb_" + tag] = \
                    str(prob)

        return output

    def __repr__(self):
        return "GaussianVMFMixturePairRestraint_%s" % self.label


class GaussianVMFMixtureGrooveRestraint(IMP.pmi.restraints.RestraintBase):
    def __init__(self, pair_restraints, weight=1.0, label=None):
        """ One motif per groove over several BBM pair restraints.

        Each pair restraint (built with well=True) describes a motif
        (selection1) binding a groove (selection2). Every copy pair is a
        candidate motif in one groove; a groove holds at most one motif, so
        candidates for the same groove compete instead of adding up:

            score = sum_g -log(1 + sum_{c in g} (exp(-E_c) - 1))

        A groove is one copy of a selection2, identified by its particles:
        restraints whose selection2 select the same particles (e.g. two
        motif types binding the same PDZ domain) share its grooves. Copy
        pairs are all scored once each, whatever the ambiguity of the pair
        restraint, and its copy-pair priors and beta are not used.

        Add only this restraint to the model, not the pair restraints.

        A groove holds one motif, but nothing here stops two grooves from
        sitting on the same motif: that is left to excluded volume between
        the groove domains (or to fixed grooves). Without it, e.g. in a
        first sampling stage with no excluded volume, mobile grooves can
        pile onto one motif.

        @param pair_restraints GaussianVMFMixturePairRestraint objects, all
            with well=True.
        @param weight Weight for this restraint.
        @param label Restraint label that is used in RMF and stat files.
        """
        self._include_in_rmf = True
        if not pair_restraints:
            raise ValueError("At least one pair restraint is required")
        for pr in pair_restraints:
            if pr.well_depth is None:
                raise ValueError(f"{pr} has no well; build it with "
                                 f"well=True")
        labels = [pr.label for pr in pair_restraints]
        if len(set(labels)) < len(labels):
            raise ValueError(f"Pair restraint labels {labels} repeat; give "
                             f"each a label of its own, they name its "
                             f"output")
        self.model = pair_restraints[0].model
        if any(pr.model is not self.model for pr in pair_restraints):
            raise ValueError("The pair restraints belong to different "
                             "models")
        if label is None:
            label = "+".join(labels)
        name = "GaussianVMFMixtureGrooveRestraint_%s" % label
        super().__init__(self.model, name=name, label=label, weight=weight)

        # one C++ pair restraint per definition, over all its copy pairs
        groove_of = {}
        self.pair_restraints = list(pair_restraints)
        self._pairs, grooves = [], []
        for pr in pair_restraints:
            n = len(pr._ifaces)
            p = pr.params
            r = IMP.bbm.GaussianVMFMixturePairRestraint(
                self.model, pr._ifaces, [1.0 / n] * n, p.weights,
                p.mu_q, p.kappa, p.mu_t, p.sigma, 1.0,
                f"{name}_{pr.label}")
            r.set_well_depth(pr.well_depth, pr.tail_fraction)
            self._pairs.append(r)
            grooves.append([groove_of.setdefault(k, len(groove_of))
                            for k in pr._groove_keys])
        self._grooves = grooves

        self.restraint = IMP.bbm.GaussianVMFMixtureGrooveRestraint(
            self.model, self._pairs, grooves, name)
        self.rs.add_restraint(self.restraint)

    def get_number_of_grooves(self):
        return self.restraint.get_number_of_grooves()

    def get_groove_occupancies(self):
        """Probability that each groove holds a motif"""
        return list(self.restraint.get_groove_occupancies())

    def get_bound_motifs(self):
        """Expected number of bound motifs of each pair restraint

        Returns a list of (label, number), in the order given.
        """
        occ = list(self.restraint.get_candidate_occupancies())
        out, i = [], 0
        for pr in self.pair_restraints:
            n = len(pr._ifaces)
            out.append((pr.label, sum(occ[i:i + n])))
            i += n
        return out

    def get_output(self):
        output = {}
        score = self.evaluate()
        output["_TotalScore"] = str(score)
        output["GaussianVMFMixtureGrooveScore_" + self.label] = str(score)
        output["GaussianVMFMixtureGrooveOccupied_" + self.label] = \
            "%.3f" % sum(self.get_groove_occupancies())
        for lab, n in self.get_bound_motifs():
            output["GaussianVMFMixtureGrooveBound_" + lab] = "%.3f" % n
        return output

    def __repr__(self):
        return "GaussianVMFMixtureGrooveRestraint_%s" % self.label
