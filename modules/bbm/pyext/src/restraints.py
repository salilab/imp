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
            resolution=IMP.bbm.interface_cluster.DEFAULT_RESOLUTION,
            ambiguity="explicit", beta=1.0):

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
            and "all" when the restraint is applied once per copy

        @param beta Inverse temperature of the soft-OR over copy pairs: 1
            gives the mixture marginal; large values approach a hard max.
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

        if ambiguity not in ("explicit", "single", "all"):
            raise ValueError(
                f"Unknown ambiguity {ambiguity!r}; expected \"explicit\", "
                f"\"single\" or \"all\""
            )
        self.ambiguity = ambiguity
        self.beta = float(beta)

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
        raw_all_0 = [IMP.bbm.interface_cluster.get_particles_from_spec(
                         root_hier, sel, self._pmi_item_fn)
                     for sel in selections_0]
        raw_all_1 = [IMP.bbm.interface_cluster.get_particles_from_spec(
                         root_hier, sel, self._pmi_item_fn)
                     for sel in selections_1]

        # Prefer rigid-body members when present, but do not silently drop a
        # copy to an empty selection if it currently has no rigid members.
        # This keeps ambiguity="all" usable across all copies and yields
        # sequence/layout checks against the intended residues.
        raw_0 = []
        for c, ps in zip(copies_0, raw_all_0):
            rigid = [p for p in ps if IMP.core.RigidMember.get_is_setup(p)]
            chosen = rigid if rigid else ps
            if not chosen:
                tag = "selection1" if c is None else f"selection1 copy {c}"
                raise ValueError(
                    f"No particles selected for {tag} ({selection1}) at "
                    f"resolution {self.resolution}."
                )
            raw_0.append(chosen)

        raw_1 = []
        for c, ps in zip(copies_1, raw_all_1):
            rigid = [p for p in ps if IMP.core.RigidMember.get_is_setup(p)]
            chosen = rigid if rigid else ps
            if not chosen:
                tag = "selection2" if c is None else f"selection2 copy {c}"
                raise ValueError(
                    f"No particles selected for {tag} ({selection2}) at "
                    f"resolution {self.resolution}."
                )
            raw_1.append(chosen)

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
        for (a, psa), (b, psb) in itertools.product(zip(copies_0, ps_0),
                                                    zip(copies_1, ps_1)):
            # skip itself
            if [p.get_particle_index() for p in psa] == \
                    [p.get_particle_index() for p in psb]:
                continue
            self.copy_pairs.append((a, b))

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

            self._restraints.append(r)
            self.rs.add_restraint(r)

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
        if self.ambiguity in ("explicit", "single"):
            return [(None, list(range(len(self.copy_pairs))))]

        names_0 = self._get_molecule_names(selection1)
        names_1 = self._get_molecule_names(selection2)

        if sorted(names_0) == sorted(names_1):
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
            # Saturate the species with fewer copies: it is the one that can
            # be fully engaged. Saturating the more abundant side instead
            # would demand more interfaces than there are partners to go
            # round. Ties resolve to side 0, which is arbitrary but gives
            # the same number of groups either way.
            side = 0 if len(cidx_0) <= len(cidx_1) else 1
            keys = cidx_0 if side == 0 else cidx_1
            groups = [
                (k, [i for i, pair in enumerate(self.copy_pairs)
                     if pair[side] == k])
                for k in keys
            ]

        return [(k, m) for k, m in groups if m]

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
        per copy of the saturating species, each summing to 1 on its own,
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

        One under "explicit" and "single". Under "all" it is the number of
        copies of the saturating species, i.e. the count set by whichever
        species has fewer copies.
        """
        return len(self.pair_groups)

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
