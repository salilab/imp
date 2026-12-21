""" @namespace IMP.bbm.parameterize
Parametrize binary binding modes
"""

import os
import json
import numpy as np

# TODO: figure out GPU handling in general
# but for now, here's a fix for pesky missing error messages from tensorflow
os.environ["TF_CPP_MIN_LOG_LEVEL"] = "2"

import IMP.bbm.interface_cluster as ifc  # noqa: E402
from IMP.bbm.restraints import GaussianVMFMixtureParameters  # noqa: E402

# dbscan params
DBSCAN_EPS = 0.1
DBSCAN_MIN_SAMPLES = 5

# expectation maximixation params
LR = 1e-4
LRQ = 1e-4
N_STEPS = 10000
N_M_STEPS = 10
# stop when the summed log probability of all poses changes by less
# than this between iterations
CONV_TOL = 1e-3
CHECK_TOL = 1e-3

# default distribution spreads
DEFAULT_KAPPA = 1.0
DEFAULT_SIGMA = 4.0  # angstrom


def _as_sigma(sigma):
    """[sigma_x, sigma_y, sigma_z] from one number or three"""
    if isinstance(sigma, (bool, np.bool_)):
        raise ValueError(f"sigma must be a number or 3 numbers, got {sigma}")
    if np.ndim(sigma) == 0:
        return [float(sigma)] * 3
    values = np.asarray(sigma, dtype=float)
    if values.shape != (3,):
        raise ValueError(
            f"sigma must be a number or 3 numbers (x, y, z), got shape "
            f"{values.shape}")
    return [float(x) for x in values]


def params_from_given_binding_modes(
    pdb_files, out_prefix,
    selection1="A",
    selection2="B",
    resolution=1,
    weights=None,
    kappa=DEFAULT_KAPPA,
    sigma=DEFAULT_SIGMA,
    write_json=False,
    **kwargs
):

    """
    Generate BBM restraint parameters from a set of explicitly specified
    binding modes.

    Each input structure represents one discrete binding mode of the same
    dimeric interface. The first structure in `pdb_files` is used as the
    reference structure for storing reference coordinates, reference-point
    indices, and residue sequences. The pose of each structure is then
    extracted as a 7D interface vector, consisting of a unit quaternion and
    a translation vector, and used directly as one Gaussian-VMF mixture
    component.

    Args:
        pdb_files (list of str): Structure files, one per binding mode.
            Files may be PDB or mmCIF files. All structures must contain
            the same two selected rigid bodies with matching residue order.

        out_prefix (str): Prefix for output files. The parameter file is
            written as <out_prefix>_params.pkl.

        selection1, selection2: Selection specifiers for the two rigid bodies.
            These are passed to
            IMP.bbm.interface_cluster.InterfacePoseEnsemble.
            Defaults assume a two-chain structure with chains "A" and "B".
            For structures with different chain IDs, residue ranges, or
            multi-chain rigid bodies, pass selection1 and selection2
            explicitly.

            For PDB/mmCIF input, each selection may be:
                - str: a single chain ID, e.g. "A"
                - tuple: a residue range and chain ID,
                  e.g. (1, 100, "A")
                - list: any mixture of chain IDs and residue-range tuples,
                  e.g. ["A", "B"] or
                  [(1, 100, "A"), (200, 300, "B")]

            List items are selected in order and concatenated into one
            particle list for that rigid body.

        resolution (int, optional): Number of residues per bead. At the
             default of 1 each residue is its own bead. At coarser
             resolutions the residues of each selection are grouped into
             beads the same way IMP.pmi builds a coarse-grained
             representation, and the interface poses are computed from those
             beads. The resolution is stored with the parameters, and the
             restraint must be applied at the same resolution.

        weights (list of float, optional): Mixture weights, one per binding
            mode. The length must match len(pdb_files). If empty, all
            binding modes are assigned equal weight.

        kappa (float, optional): Isotropic concentration parameter for the
            VMF rotational components. Larger values produce a sharper
            rotational restraint around the mean quaternion. Defaults to
            DEFAULT_KAPPA.

        sigma (float or 3 floats, optional): Standard deviation for the
            Gaussian translational components, in angstroms. If a single
            number is provided, the same value is used for x, y, and z.
            Otherwise give three values (list, tuple or array),
            [sigma_x, sigma_y, sigma_z]. Defaults to DEFAULT_SIGMA.

        **kwargs: Additional keyword arguments passed to reference-point
            construction when extracting interface poses, such as
            sampling_density, probe_radius, and
            surface_thickness.

    Returns:
        None. Writes a GaussianVMFMixtureParameters pickle file to
        <out_prefix>_params.pkl.
    """

    n_components = len(pdb_files)
    if n_components == 0:
        raise ValueError("pdb_files is empty: give one file per binding mode")

    if weights is None:
        weights = np.ones(n_components) / n_components

    sigma = _as_sigma(sigma)

    posedata = ifc.InterfacePoseEnsemble(
        selection1=selection1,
        selection2=selection2,
        resolution=resolution)
    poses = posedata.get_pose(pdb_files, **kwargs)
    refdata = posedata.get_reference_info()

    mu_q, mu_t = posedata.get_pose_components(poses)

    gvmf = GaussianVMFMixtureParameters(
        weights=weights,
        mu_q=mu_q, kappa=kappa,
        mu_t=mu_t, sigma=sigma,
        ref_coords_0=refdata["ref_coords_0"],
        ref_coords_1=refdata["ref_coords_1"],
        ref_indices_0=refdata["ref_indices_0"],
        ref_indices_1=refdata["ref_indices_1"],
        seq_0=refdata["seq_0"],
        seq_1=refdata["seq_1"],
        resolution=refdata["resolution"],
        bead_layout_0=refdata["bead_layout_0"],
        bead_layout_1=refdata["bead_layout_1"],
        mle_pose=poses[0]
    )

    # never write a parameter file that the restraint would reject
    gvmf.validate()
    gvmf.write(out_prefix + "_params.pkl")

    if write_json:
        gvmf.to_json(
            out_prefix + "_params.json",
            selection1=selection1,
            selection2=selection2,
            resolution=resolution,
            parameterization_method="given_modes",
            source_files=pdb_files,
        )


def params_from_inferred_binding_modes(
    pdb_files, out_prefix,
    selection1="A",
    selection2="B",
    resolution=1,
    dbscan_eps=DBSCAN_EPS,
    dbscan_min_samples=DBSCAN_MIN_SAMPLES,
    lr=LR, lrq=LRQ, check_tol=CHECK_TOL, conv_tol=CONV_TOL,
    n_m_steps=N_M_STEPS, n_steps=N_STEPS,
    write_json=False,
    weight_policy="learn", **kwargs
):

    """
    Infer BBM restraint parameters from an ensemble of dimeric interface
    structures.

    This function extracts 7D interface poses from an ensemble of structures,
    clusters the poses with DBSCAN to initialize a Gaussian-VMF mixture model,
    and then refines the model parameters by generalized expectation
    maximization. The first structure in `pdb_files` is used as the reference
    structure for storing reference coordinates, reference-point indices, and
    residue sequences.

    Args:
        pdb_files (list of str): Structure files representing an ensemble of
            candidate dimeric interfaces. Files may be PDB or mmCIF files.
            All structures must contain the same two selected rigid bodies
            with matching residue order.

        out_prefix (str): Prefix for output files. This function writes:
                - <out_prefix>_params.pkl with the final restraint
                  parameters
                - <out_prefix>_train_config.json with the training
                  configuration
                - <out_prefix>_train.png with the training diagnostics

        selection1, selection2: Selection specifiers for the two rigid bodies.
            These are passed to
            IMP.bbm.interface_cluster.InterfacePoseEnsemble.
            Defaults assume a two-chain structure with chains "A" and "B".
            For structures with different chain IDs, residue ranges, or
            multi-chain rigid bodies, pass selection1 and selection2
            explicitly.

            For PDB/mmCIF input, each selection may be:
                - str: a single chain ID, e.g. "A"
                - tuple: a residue range and chain ID,
                  e.g. (1, 100, "A")
                - list: any mixture of chain IDs and residue-range tuples,
                  e.g. ["A", "B"] or
                  [(1, 100, "A"), (200, 300, "B")]

            List items are selected in order and concatenated into one
            particle list for that rigid body.

        resolution (int, optional): Number of residues per bead. At the
            default of 1 each residue is its own bead. At coarser
            resolutions the residues of each selection are grouped into
            beads the same way IMP.pmi builds a coarse-grained
            representation, and the interface poses are computed from those
            beads. The resolution is stored with the parameters, and the
            restraint must be applied at the same resolution.

        dbscan_eps (float, optional): Neighborhood distance cutoff passed to
            DBSCAN during mixture-component initialization. Defaults to
            DBSCAN_EPS.

        dbscan_min_samples (int, optional): Minimum number of samples required
            to form a DBSCAN core point. Defaults to DBSCAN_MIN_SAMPLES.

        lr (float, optional): Learning rate for translational parameters,
            mixture weights, and other unconstrained variables during
            generalized expectation maximization. Defaults to LR.

        lrq (float, optional): Learning rate for rotational mean quaternions.
            Quaternion means are optimized on the unit sphere. Defaults to
            LRQ.

        check_tol (float, optional): Tolerance used to report decreases in
            model log probability during training. Defaults to CHECK_TOL.

        conv_tol (float, optional): Convergence tolerance for the change in
            model log probability between training iterations. Defaults to
            CONV_TOL.

        n_m_steps (int, optional): Number of M-step updates performed per
            E-step during generalized expectation maximization. Defaults to
            N_M_STEPS.

        n_steps (int, optional): Maximum number of training iterations.
            Defaults to N_STEPS.

        **kwargs: Additional keyword arguments passed to reference-point
            construction when extracting interface poses, such as
            sampling_density, probe_radius, and
            surface_thickness.

    Returns:
        None. Writes the fitted GaussianVMFMixtureParameters pickle file
        and training diagnostics using out_prefix.
    """

    # build pose dataset
    posedata = ifc.InterfacePoseEnsemble(
        selection1=selection1,
        selection2=selection2,
        resolution=resolution)
    poses = posedata.get_pose(pdb_files, **kwargs)
    refdata = posedata.get_reference_info()

    # build mixture model with dbscan init
    mm = ifc.GaussianVMFMixtureModel()
    mm.init_dbscan(
        weight_policy=weight_policy,
        data=poses, eps=dbscan_eps, min_samples=dbscan_min_samples
    )
    mm.build()

    # max likelihood estimation of gvmf mixture model params
    gem = ifc.GeneralizedExpectationMaximization(
        weight_policy=weight_policy,
        model=mm, data=poses, out_prefix=out_prefix,
        lr=lr, lrq=lrq, M_steps=n_m_steps,
        check=True, check_tol=check_tol,
        early_stop=True, conv_tol=conv_tol
    )

    # record the config
    config_file = out_prefix + "_train_config.json"
    config = gem.get_config()
    config["init_method"] = mm.get_init_method()
    with open(config_file, "w") as of:
        json.dump(config, of, indent=2)

    # train!
    gem.run(maxiter=n_steps)

    # record the training history
    gem.plot_training()

    # get pose the produces highest log probability
    log_probs = mm.get_model().log_prob(poses).numpy()
    mle_pose = poses[np.argmax(log_probs)]

    # record the parameters
    params = mm.get_params()
    gvmf = GaussianVMFMixtureParameters(
        weights=params["weights"],
        mu_q=params["mu_q"], kappa=params["kappa"],
        mu_t=params["mu_t"], sigma=params["sigma"],
        ref_coords_0=refdata["ref_coords_0"],
        ref_coords_1=refdata["ref_coords_1"],
        ref_indices_0=refdata["ref_indices_0"],
        ref_indices_1=refdata["ref_indices_1"],
        seq_0=refdata["seq_0"],
        seq_1=refdata["seq_1"],
        resolution=refdata["resolution"],
        bead_layout_0=refdata["bead_layout_0"],
        bead_layout_1=refdata["bead_layout_1"],
        mle_pose=mle_pose
    )

    gvmf.validate()
    gvmf.write(out_prefix + "_params.pkl")

    if write_json:
        gvmf.to_json(
            out_prefix + "_params.json",
            selection1=selection1,
            selection2=selection2,
            parameterization_method="inferred_modes",
            source_files=pdb_files,
            weight_policy=weight_policy,
            dbscan_eps=dbscan_eps,
            dbscan_min_samples=dbscan_min_samples,
            lr=lr,
            lrq=lrq,
            check_tol=check_tol,
            conv_tol=conv_tol,
            n_m_steps=n_m_steps,
            n_steps=n_steps,
            converged=gem.get_config().get("converged"),
            training_iterations=gem.get_config().get("iter"),
        )

    # # save the poses for each mixture component
    # ref_info = ds.get_reference()
    # components_file = os.path.join(outdir, "components.pdb")

    # IMP.bbm.util.render_mixture_model_modes(
    # param_file=param_file,
    # reference_pdb_file = ref_info["pdb_file"],
    # chains=(args.chain_A, args.chain_B),
    # outfile=components_file)
