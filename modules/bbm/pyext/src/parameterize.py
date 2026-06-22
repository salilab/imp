#!/usr/bin/env python

import os
import json
import numpy as np

# TODO: figure out GPU handling in general
# but for now, here's a fix for pesky missing error messages from tensorflow
os.environ["TF_CPP_MIN_LOG_LEVEL"] = "2"

import IMP.bbm.interface_cluster as ifc
from IMP.bbm.restraints import GaussianVMFMixtureParameters

# dbscan params
DBSCAN_EPS = 0.1
DBSCAN_MIN_SAMPLES = 5

# expectation maximixation params
LR = 1e-4
LRQ = 1e-4
N_STEPS = 10000
N_M_STEPS = 10
CONV_TOL = 1e-6
CHECK_TOL = 1e-3

# default distribution spreads
DEFAULT_KAPPA = 1.0
DEFAULT_SIGMA = 4.0  # angstrom


def params_from_given_binding_modes(
    pdb_files, out_prefix,
    selection1="A",
    selection2="B",
    
    weights=[],
    
    kappa=DEFAULT_KAPPA,
    sigma=DEFAULT_SIGMA,
    **kwargs
):
    """
    Get parameters for the restraint when discrete binding modes are
    described by individual pdb files, one pdb file per mode.
    
    Args:
        pdb_files (list): List of pdb files, one for each binding mode. The
        first pdb file is always chosen for generating reference coords
        and reference points.
        
        out_prefix_file (str): Prefix for output files.
        
        chains (tuple, optional): List of chains in each PDB file. These names
        must be same across all supplied pdb files. Defaults to ("A", "B")
        
        weights (list, optional): Weights for each mixture component. Defaults
        to empty list, in which case each component is given equal weight.
        
        kappa (float, optional): Isotropic concentration for all the VMF
        components. Larger value indicates more drift from the mean
        direction. Defaults to 1.0.
        
        sigma (float or list, optional): Std. dev for the Gaussian components.
        If a single value is provided, then all mixture components will
        have this same std. dev.
        
        kwargs (dict): Any other kwargs are used in constructing reference
        points when extracting 7D poses.
    """
    
    n_components = len(pdb_files)
    
    if not weights:
        weights = np.ones(n_components) / n_components
    
    if not isinstance(sigma, list):
        sigma = [sigma] * 3

    posedata = ifc.InterfacePoseEnsemble(selection1 = selection1,
            selection2 = selection2)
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
        mle_pose=poses[0]
    )
    
    gvmf.write(out_prefix + "_params.pkl")
    
    
def params_from_inferred_binding_modes(
    pdb_files, out_prefix,
    selection1 = "A",
    selection2 = "B",
    dbscan_eps=DBSCAN_EPS,
    dbscan_min_samples=DBSCAN_MIN_SAMPLES,
    
    lr=LR, lrq=LRQ, check_tol=CHECK_TOL, conv_tol=CONV_TOL,
    n_m_steps=N_M_STEPS, n_steps=N_STEPS,
    
    **kwargs
):
    """
    Get parameters for the restraint by fitting a Gaussian VMF mixture model
    of interface poses to a given ensemble of dimeric interfaces.
    
    Args:
        pdb_files (list): List of pdb files, one for each binding mode. The
        first pdb file is always chosen for generating reference coords
        and reference points.
        
        out_prefix (str): Prefix of output files.
        
        dbscan_eps (float, optional): Reachability cutoff for the dbscan
        algoritm.
        
        dbscan_min_samples (int, optional): Min # of samples to be included
        in a dbscan cluster.
        
        lr (float, optional): Learning rate for translational components
        and mixture weights.
        
        lrq (float, optional): Learning rate for rotational components.
        
        check_tol (float, optional): If new model log prob becomes less
        than previous log prob by this much tolerance, record it.
        
        conv_tol (float, optional): Target tolerance for convergence,
        ie difference between current and previous log prob of model.
        
        n_m_steps (int, optional): Number of M_steps per training iteration.
        
        n_steps (int, optional): Number of training iterations.
        
        kwargs (dict): Any other kwargs are used in constructing reference
        points when extracting 7D poses.
    """
    
    # build pose dataset
    posedata = ifc.InterfacePoseEnsemble(selection1 = selection1, 
            selection2 = selection2)
    poses = posedata.get_pose(pdb_files, **kwargs)
    refdata = posedata.get_reference_info()

    # build mixture model with dbscan init
    mm = ifc.GaussianVMFMixtureModel()
    mm.init_dbscan(
        data=poses, eps=dbscan_eps, min_samples=dbscan_min_samples
    )
    mm.build()

    # max likelihood estimation of gvmf mixture model params
    gem = ifc.GeneralizedExpectationMaximization(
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
        mle_pose=mle_pose
    )
    
    gvmf.write(out_prefix + "_params.pkl")

    # # save the poses for each mixture component
    # ref_info = ds.get_reference()
    # components_file = os.path.join(outdir, "components.pdb")

    # IMP.bbm.util.render_mixture_model_modes(
    # param_file=param_file,
    # reference_pdb_file = ref_info["pdb_file"],
    # chains=(args.chain_A, args.chain_B),
    # outfile=components_file)










