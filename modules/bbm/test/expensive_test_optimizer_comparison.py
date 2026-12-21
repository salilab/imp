"""
Compares the two optimizer backends in GeneralizedExpectationMaximization:
  - default (use_riemopt=False): built-in SphericalRiemannianAdam
  - legacy  (use_riemopt=True):  tensorflow_riemopt RiemannianAdam

Run directly:
    python test_optimizer_comparison.py

Both runs start from identical DBSCAN-derived initial parameters on the same
pose dataset. The test checks that final log probabilities and parameter
values agree within tolerance.
"""

import os
import glob
import copy
import numpy as np
try:
    import tensorflow as tf
except ImportError:
    tf = None
import IMP.test
try:
    import tensorflow_riemopt
except ImportError:
    tensorflow_riemopt = None


SEED = 42
np.random.seed(SEED)
if tf is not None:
    tf.random.set_seed(SEED)

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AF_DIR = os.path.join(REPO_DIR, "examples", "data",
                      "1gp2-alpha-beta_alphafold_structures")

N_FILES = 40
N_STEPS = 200
N_M_STEPS = 5
LR = 1e-3
LRQ = 1e-3
DBSCAN_EPS = 0.1
DBSCAN_MIN_SAMPLES = 5

LOGPROB_ATOL = 5.0
MU_Q_NORM_ATOL = 1e-5
PARAM_RTOL = 0.10


def _load_poses():
    import IMP.bbm.interface_cluster as ifc
    pdb_files = sorted(glob.glob(os.path.join(AF_DIR, "*.pdb")))[:N_FILES]
    assert len(pdb_files) > 0, f"No PDB files found in {AF_DIR}"
    posedata = ifc.InterfacePoseEnsemble(selection1="A", selection2="B")
    poses = posedata.get_pose(pdb_files)
    print(f"Loaded {len(poses)} poses from {len(pdb_files)} PDB files.")
    return poses


def _get_init_dict(poses):
    import IMP.bbm.interface_cluster as ifc
    mm = ifc.GaussianVMFMixtureModel()
    mm.init_dbscan(data=poses, eps=DBSCAN_EPS, min_samples=DBSCAN_MIN_SAMPLES)
    p = mm.get_params()
    return {k: np.array(v) if hasattr(v, '__len__') else float(v)
            for k, v in p.items()}


def _run_gem(poses, init_dict, use_riemopt, out_prefix):
    import IMP.bbm.interface_cluster as ifc
    mm = ifc.GaussianVMFMixtureModel(n_components=len(init_dict["weights"]))
    mm.init_dict(copy.deepcopy(init_dict))
    mm.build()
    gem = ifc.GeneralizedExpectationMaximization(
        model=mm, data=poses, out_prefix=out_prefix,
        lr=LR, lrq=LRQ, M_steps=N_M_STEPS,
        check=True, check_tol=1e-3,
        early_stop=True, conv_tol=1e-6,
        use_riemopt=use_riemopt,
    )
    gem.run(maxiter=N_STEPS)
    return mm, gem


def _check(label, condition, msg=""):
    status = "PASS" if condition else "FAIL"
    print(f"  [{status}] {label}" + (f": {msg}" if msg else ""))
    return condition


def main_comparison():
    OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "output_comparison")
    os.makedirs(OUT, exist_ok=True)

    print("\n" + "="*60)
    print("LOADING POSES")
    print("="*60)
    poses = _load_poses()
    poses_tf = tf.cast(poses, dtype=np.float32)

    print("\n" + "="*60)
    print("COMPUTING INITIAL PARAMETERS (DBSCAN)")
    print("="*60)
    init_dict = _get_init_dict(poses)
    print(f"Number of mixture components: {len(init_dict['weights'])}")

    print("\n" + "="*60)
    print("RUNNING: default (SphericalRiemannianAdam)")
    print("="*60)
    mm_default, gem_default = _run_gem(
        poses, init_dict,
        use_riemopt=False,
        out_prefix=os.path.join(OUT, "default"),
    )

    print("\n" + "="*60)
    print("RUNNING: legacy (tensorflow_riemopt)")
    print("="*60)
    mm_legacy, gem_legacy = _run_gem(
        poses, init_dict,
        use_riemopt=True,
        out_prefix=os.path.join(OUT, "legacy"),
    )

    print("\n" + "="*60)
    print("COMPARISON RESULTS")
    print("="*60)

    lp_default = mm_default.get_log_prob(poses_tf).numpy()
    lp_legacy = mm_legacy.get_log_prob(poses_tf).numpy()
    print("\nFinal total log probabilities:")
    print(f"  Default (SphericalRiemannianAdam) : {lp_default:.4f}")
    print(f"  Legacy  (tensorflow_riemopt)      : {lp_legacy:.4f}")

    results = []

    print("\n--- Log-probability agreement ---")
    diff = abs(lp_default - lp_legacy)
    results.append(_check(
        "log prob within tolerance",
        diff <= LOGPROB_ATOL,
        f"|{lp_default:.4f} - {lp_legacy:.4f}| = {diff:.4f} (atol={LOGPROB_ATOL})"
    ))

    print("\n--- mu_q unit-norm ---")
    for label, mm in [("Default", mm_default), ("Legacy", mm_legacy)]:
        norms = np.linalg.norm(mm.mu_q.numpy(), axis=-1)
        results.append(_check(
            f"{label} mu_q unit-norm",
            np.allclose(norms, 1.0, atol=MU_Q_NORM_ATOL),
            str(norms)
        ))

    print("\n--- Parameter agreement ---")
    p_default = mm_default.get_params()
    p_legacy = mm_legacy.get_params()
    for name in ("kappa", "sigma", "weights", "mu_t"):
        a = np.array(p_default[name]).ravel()
        b = np.array(p_legacy[name]).ravel()
        results.append(_check(
            f"{name} within tolerance",
            np.allclose(a, b, rtol=PARAM_RTOL, atol=1e-3),
            f"default={a}, legacy={b}"
        ))

    mq_default = p_default["mu_q"] / np.linalg.norm(
        p_default["mu_q"], axis=-1, keepdims=True)
    mq_legacy = p_legacy["mu_q"] / np.linalg.norm(
        p_legacy["mu_q"], axis=-1, keepdims=True)
    results.append(_check(
        "mu_q (normalized) within tolerance",
        np.allclose(mq_default, mq_legacy, rtol=PARAM_RTOL, atol=1e-3),
        f"default={mq_default.ravel()}, legacy={mq_legacy.ravel()}"
    ))

    print("\n--- Training curve summary ---")
    for label, gem in [("Default", gem_default), ("Legacy", gem_legacy)]:
        hist = [h.numpy() if hasattr(h, 'numpy') else float(h)
                for h in gem.log_prob_history]
        cfg = gem.get_config()
        print(f"  {label:8s}: start={hist[0]:.2f}, end={hist[-1]:.2f}, "
              f"converged={cfg.get('converged','?')}, "
              f"iters={cfg.get('iter','?')}")

    print("\n" + "="*60)
    n_pass = sum(results)
    verdict = "ALL PASS" if all(results) else f"{n_pass}/{len(results)} PASSED"
    print(f"OVERALL: {verdict}")
    print("="*60)

    return all(results)


class Tests(IMP.test.TestCase):
    @IMP.test.skipIf(tensorflow_riemopt is None, "No tensorflow_riemopt")
    def test_comparison(self):
        """Compare optimization with and without tensorflow_riemopt"""
        success = main_comparison()
        self.assertTrue(success)


if __name__ == "__main__":
    IMP.test.main()
