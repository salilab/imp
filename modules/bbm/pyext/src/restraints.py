""" @namespace IMP.bbm.restraints
Restraint to handle binary binding modes
"""

import pickle
import numpy as np
import json

import IMP
import IMP.atom
import IMP.core
import IMP.bbm
import IMP.bbm.interface_cluster
import IMP.pmi.restraints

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
    Return the IMP version if available. Keep this defensive because IMP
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

        if weights is not None:
            self._weights = weights
            self.weights = TF_DTYPE(self._weights)

        if mu_q is not None:
            self._mu_q = mu_q
            self.mu_q = [IMP.algebra.Vector4D(*x.astype(TF_DTYPE))
                         for x in mu_q]

        if kappa is not None:
            self._kappa = kappa
            self.kappa = TF_DTYPE(kappa)

        if mu_t is not None:
            self._mu_t = mu_t
            self.mu_t = [IMP.algebra.Vector3D(*x.astype(TF_DTYPE))
                         for x in mu_t]

        if sigma is not None:
            self._sigma = sigma
            self.sigma = [TF_DTYPE(x) for x in sigma]

        if ref_coords_0 is not None:
            self._ref_coords_0 = ref_coords_0
            ref_coords_0 = np.array(ref_coords_0)
            self.ref_coords_0 = [IMP.algebra.Vector3D(*x.astype(TF_DTYPE))
                                 for x in ref_coords_0]

        if ref_coords_1 is not None:
            self._ref_coords_1 = ref_coords_1
            ref_coords_1 = np.array(ref_coords_1)
            self.ref_coords_1 = [IMP.algebra.Vector3D(*x.astype(TF_DTYPE))
                                 for x in ref_coords_1]

        if ref_indices_0 is not None:
            self._ref_indices_0 = ref_indices_0
            self.ref_indices_0 = ref_indices_0

        if ref_indices_1 is not None:
            self._ref_indices_1 = ref_indices_1
            self.ref_indices_1 = ref_indices_1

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

        if mle_pose is not None:
            self._mle_pose = mle_pose
            rot = IMP.algebra.get_rotation_from_vector4d(mle_pose[:4])
            trans = IMP.algebra.Vector3D(mle_pose[4:])
            self.mle_pose = IMP.algebra.Transformation3D(rot, trans)

    def validate(self):
        n_components = len(self.weights)

        # weights
        assert self.weights.shape[0] == n_components
        assert np.isclose(sum(self.weights), 1.0)

        # rotation
        assert len(self.mu_q) == n_components
        assert all(len(x) == 4 for x in self.mu_q)
        assert all(
            np.isclose(np.linalg.norm(x), TF_DTYPE(1.0))
            for x in self.mu_q
        )
        assert self.kappa > 0.0

        # translation
        assert len(self.mu_t) == n_components
        assert all(len(x) == 3 for x in self.mu_t)
        assert len(self.sigma) == 3
        assert all(x > 0.0 for x in self.sigma)

        # resolution
        assert self.resolution >= 1

        # bead layouts, one entry per bead of the corresponding rigid body
        for layout, coords in (
            (self.bead_layout_0, self.ref_coords_0),
            (self.bead_layout_1, self.ref_coords_1),
        ):
            if layout is not None:
                assert len(layout) == len(coords)
                assert all(x >= 1 for x in layout)

        # mle pose
        if isinstance(self._mle_pose, np.ndarray):
            assert self._mle_pose.shape == (7,)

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
            resolution=IMP.bbm.interface_cluster.DEFAULT_RESOLUTION):

        """
        PMI restraint that implements a Gaussian-VMF product mixture model
        for the degrees of freedom between two rigid bodies.

        Args:
            root_hier: Root hierarchy for the IMP model.

            selection1, selection2: Specifies particles for each rigid body.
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

            weight (float, optional): Weight for this restraint. Defaults to 1.

            label (str): Restraint label that is used in RMF and stat files.

            resolution (int, optional): Number of residues per bead the
            restraint acts on. Must match the resolution the parameters were
            derived at, and the representation must have been built at that
            resolution. Defaults to 1 residue per bead.
        """

        self._include_in_rmf = True

        # validate all params
        params.validate()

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

        # get particles from hierarchy
        def _pmi_item_fn(hier, item):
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

        raw_0 = IMP.bbm.interface_cluster.get_particles_from_spec(
            root_hier, selection1, _pmi_item_fn)
        raw_1 = IMP.bbm.interface_cluster.get_particles_from_spec(
            root_hier, selection2, _pmi_item_fn)

        # the restraint acts only on rigid-body particles; flexible beads
        # (e.g. residues missing from the PDB) are excluded
        raw_0 = [p for p in raw_0 if IMP.core.RigidMember.get_is_setup(p)]
        raw_1 = [p for p in raw_1 if IMP.core.RigidMember.get_is_setup(p)]

        # verify the selection matches the one used at parameterization;
        # the positional reference indices are only valid if the residue
        # sequences are identical
        self._check_sequence(
            selection1, raw_0, getattr(params, "seq_0", None), "selection1")
        self._check_sequence(
            selection2, raw_1, getattr(params, "seq_1", None), "selection2")

        # and that those residues are grouped into beads the same way, which
        # a matching resolution alone does not guarantee: a selection that
        # starts partway into a bead is coarse grained differently
        self._check_bead_layout(
            selection1, raw_0, params.bead_layout_0, "selection1")
        self._check_bead_layout(
            selection2, raw_1, params.bead_layout_1, "selection2")

        ps_0 = [IMP.core.XYZR(p) for p in raw_0]
        ps_1 = [IMP.core.XYZR(p) for p in raw_1]
        
        # create interface object
        iface = IMP.bbm.RigidInterface(self.model, ps_0, ps_1)

        # set reference for interface object
        iface.set_reference(
            params.ref_coords_0, params.ref_coords_1,
            params.ref_indices_0, params.ref_indices_1
        )

        # create the restraint
        r = IMP.bbm.GaussianVMFMixturePairRestraint(
            self.model,
            iface,
            params.weights,
            params.mu_q, params.kappa,
            params.mu_t, params.sigma,
            name
        )

        self.rs.add_restraint(r)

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
        """
        Verify that the residue sequence of the selected rigid-body particles
        matches the sequence stored at parameterization. Raises ValueError
        on mismatch or if the parameter file predates sequence storage.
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

    def get_output(self):
        output = {}
        score = self.evaluate()
        output["_TotalScore"] = str(score)
        output["GaussianVMFMixturePairScore_" + self.label] = str(score)
        return output

    def __repr__(self):
        return "GaussianVMFMixturePairRestraint_%s" % self.label

