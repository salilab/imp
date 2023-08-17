#!/usr/bin/env python

import os
import json
import numpy as np

# TODO: figure out GPU handling in general
# but for now, here's a fix for pesky missing error messages from tensorflow
os.environ["TF_CPP_MIN_LOG_LEVEL"] = "2"

import IMP
import IMP.bbm.util
import IMP.bbm.kabsch_interface_clustering as kifc
from IMP import ArgumentParser

# tolerances
CONV_TOL = 1e-6
CHECK_TOL = 1e-3

# input parameter defaults
DBSCAN_EPS = 0.1
DBSCAN_MIN_SAMPLES = 5
LR = 1e-4
LR_Q = 1e-4
NUM_STEPS = 10000
NUM_M_STEPS = 10


__doc__ = "Parameterize Gaussian-von-Mises-Fisher mixture model from an ensemble of poses of a binary complex made of rigid subunits."


def parse_args():
    parser = ArgumentParser(description=__doc__)

    parser.add_argument(
        "pdb_dir", default="pdb",
        help="Directory with alternate PDB files for the binary complex.")

    parser.add_argument(
        "-r", "--reference_pdb_file",
        help="Reference binary complex PDB file for aligning interfaces.")

    parser.add_argument(
        "-o", "--outdir", default="params", help="Output directory.")

    parser.add_argument(
        "-ca", "--chain_A", default="A", help="Chain id of first subunit.")

    parser.add_argument(
        "-cb", "--chain_B", default="B", help="Chain id of second subunit.")

    parser.add_argument(
        "-i", "--init", default="dbscan",
        help="Clustering method for initial parameter estimates.")

    parser.add_argument(
        "-nc", "--num_components", type=int, default=1,
        help="Number of mixture components for kmeans init.")

    parser.add_argument(
        "-e", "--eps", type=float, default=DBSCAN_EPS,
        help="Cluster threshold for dbscan init.")

    parser.add_argument(
        "-s", "--min_samples", type=int,
        default=DBSCAN_MIN_SAMPLES,
        help="Min. number of samples for dbscan init.")

    parser.add_argument(
        "-lr", "--learning_rate", type=float, default=LR,
        help="Learning rate for all params other than von mises Fisher mean.")

    parser.add_argument(
        "-lrq", "--learning_rate_q", type=float, default=LR_Q,
        help="Learning rate for von mises Fisher mean distribution "
             "of quaternions.")

    parser.add_argument(
        "-ns", "--num_steps", type=int, default=NUM_STEPS,
        help="Max. number of EM steps.")

    parser.add_argument(
        "-ms", "--num_m_steps", type=int, default=NUM_M_STEPS,
        help="Number of M-steps per EM iteration.")

    parser.add_argument(
        "-es", "--early_stop", action="store_true",
        help="Stop as soon as convergence criteria is achieved.")

    return parser.parse_args()


def main():
    # get input
    args = parse_args()

    # output locations
    outdir = os.path.abspath(args.outdir)
    os.makedirs(outdir, exist_ok=True)

    # build dataset (with given reference pdb file)
    print("\nBuilding dataset...")
    ds = kifc.Dataset(chains=(args.chain_A, args.chain_B))
    if args.reference_pdb_file is not None:
        fn = os.path.abspath(args.reference_pdb_file)
        if os.path.isfile(fn):
            ds.set_reference(fn)
    poses = ds.make_from(os.path.abspath(args.pdb_dir))

    # build mixture model with requested initialization
    if args.init == "kmeans":
        mm = kifc.GaussianVonMisesFisherMixture(args.num_components)
        _ = mm.init_kmeans(data=poses)

    elif args.init == "dbscan":
        mm = kifc.GaussianVonMisesFisherMixture()
        _ = mm.init_dbscan(data=poses, eps=args.eps,
                           min_samples=args.min_samples)

    else:
        mm = kifc.GaussianVonMisesFisherMixture(args.num_components)

    mm.build()

    # run maximum likelihood parameter estimation
    gem = kifc.GeneralizedExpectationMaximization(
        model=mm, data=poses,
        lr=args.learning_rate,
        lrq=args.learning_rate_q,
        check=True, check_tol=CHECK_TOL)

    gem.run(maxiter=args.num_steps,
            M_steps=args.num_m_steps,
            tol=CONV_TOL,
            early_stop=args.early_stop)

    # config
    config_file = os.path.join(outdir, "config.json")
    config = gem.get_config()
    config["init_method"] = mm.get_init_method()
    with open(config_file, "w") as of:
        json.dump(config, of, indent=2)

    # training analysis
    train_out_file = os.path.join(outdir, "training.npz")
    train_out_fig = os.path.join(outdir, "training.png")
    logp, scores = IMP.bbm.util.analyze_mixture_model_training(
        mm, gem, figname=train_out_fig)
    train_results = {"log_prob_history": np.array(logp), "scores": scores}
    np.savez_compressed(train_out_file, **train_results)

    # get the pose that produces the highest log probability, i.e. the mode
    log_probs = mm.get_model().log_prob(poses).numpy()
    mode = poses[np.argmax(log_probs)]

    # save results
    results = mm.get_params()
    results["mode_pose"] = np.array(mode)
    results["data"] = poses

    ref = ds.get_reference()
    results["ref_coords_0"] = np.array(ref["coords"][0])
    results["ref_coords_1"] = np.array(ref["coords"][1])
    results["ref_indices_0"] = np.array(ref["indices"][0], int)
    results["ref_indices_1"] = np.array(ref["indices"][1], int)

    param_file = os.path.join(outdir, "params.npz")
    np.savez_compressed(param_file, **results)

    # save the poses for each mixture component
    ref_info = ds.get_reference()
    components_file = os.path.join(outdir, "components.pdb")

    IMP.bbm.util.render_mixture_model_modes(
        param_file=param_file,
        reference_pdb_file=ref_info["pdb_file"],
        chains=(args.chain_A, args.chain_B),
        outfile=components_file)


if __name__ == "__main__":
    main()
