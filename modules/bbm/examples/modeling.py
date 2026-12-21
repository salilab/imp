## \example bbm/modeling.py
"""
Protein complex structure modeling from binary interface based statistical
potentials.
"""

import os
import sys
import glob

import IMP
import IMP.pmi.topology
import IMP.pmi.dof
import IMP.pmi.restraints.stereochemistry
import IMP.pmi.macros

try:
    import tensorflow
except ImportError:
    print("This example requires tensorflow, which is not available on your "
          "system. Please install it before trying to run this example.")
    sys.exit(0)

import IMP.bbm
import IMP.bbm.parameterize

IMP.setup_from_argv(sys.argv, "Protein complex structure modeling")
if IMP.get_check_level() >= IMP.USAGE_AND_INTERNAL:
    print("This example is too slow to test in debug mode - run without")
    print("internal tests enabled")
    sys.exit(0)

INFER_BINDING_MODES = "-i" in sys.argv
DATA_DIR = IMP.bbm.get_example_path("data")
AF_PDB_DIR = os.path.join(DATA_DIR, "1gp2-alpha-beta_alphafold_structures")

# --------------
# REPRESENTATION
# --------------
model = IMP.Model()
bs = IMP.pmi.macros.BuildSystem(model, resolutions={1, 10})
t = IMP.pmi.topology.TopologyReader(
    topology_file=os.path.join(DATA_DIR, "topology.txt"),
    pdb_dir=DATA_DIR,
    fasta_dir=DATA_DIR
)
bs.add_state(t)
root_hier, dof = bs.execute_macro(max_rb_trans=1, max_rb_rot=0.05)

# -------------------------
# EXCLUDED VOLUME RESTRAINT
# -------------------------
evr = IMP.pmi.restraints.stereochemistry.ExcludedVolumeSphere(
    included_objects=root_hier,
    resolution=10
)
evr.set_weight(1.0)

# ---------------------------------
# 6D RESTRAINT BETWEEN RIGID BODIES
# ---------------------------------
# get parameters
if not INFER_BINDING_MODES:
    print("Parameterizing restraint from 2 binding modes...")
    pdb_files = [
        os.path.join(AF_PDB_DIR, "model_0.pdb"),
        os.path.join(AF_PDB_DIR, "model_1.pdb")
    ]
    IMP.bbm.parameterize.params_from_given_binding_modes(
        pdb_files=pdb_files,
        selection1="A",
        selection2="B",
        out_prefix="1gp2_gvmf",
        weights=[0.5, 0.5],
        kappa=10.0, sigma=1.0
    )
else:
    print("Parameterizing restraint from ensemble of binding modes...")
    pdb_files = sorted(glob.glob(os.path.join(AF_PDB_DIR, "*.pdb")))
    IMP.bbm.parameterize.params_from_inferred_binding_modes(
        pdb_files=pdb_files,
        out_prefix="1gp2_gvmf",
        dbscan_eps=0.1,
        dbscan_min_samples=5,
        n_m_steps=10, n_steps=100
    )

# create the restraint
params = IMP.bbm.restraints.GaussianVMFMixtureParameters.from_file("1gp2_gvmf_params.pkl")

# SON Serialization for BBM parameters (Optional)
# params.to_json("1gp2_gvmf_params.json",selection1="A",selection2="B",parameterization_method="given_modes")

# params_json = IMP.bbm.restraints.GaussianVMFMixtureParameters.from_json("1gp2_gvmf_params.json")

# params_json.validate()
#---------------------------------------------------

records = IMP.bbm.interface_cluster.write_component_pdbs(
    params=params,
    ref_pdb_file=os.path.join(AF_PDB_DIR, "model_0.pdb"),
    out_dir="component_pdbs",
    selection1="A",
    selection2="B",
    order_by="weight",
)

gvmfr = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
    root_hier=root_hier,
    selection1="alpha",
    selection2="beta",
    params=params,
    label="gvmf",
    weight=10.0
)


# --------
# SAMPLING
# --------
# turn off movers for the chain beta (larger rigid body)
dof.disable_movers(bs.get_molecule("beta"))

alphamol = bs.get_molecule("alpha")
# shuffle all particles of chain alpha
IMP.pmi.tools.shuffle_configuration(
    alphamol,
    max_translation=100,
    niterations=100,
)

# add all restraints to the model
all_restraints = [evr, gvmfr]
for r in all_restraints:
    r.add_to_model()

# run replica exchange Monte-Carlo
rex = IMP.pmi.macros.ReplicaExchange(
    model, root_hier,
    monte_carlo_sample_objects=dof.get_movers(),
    global_output_directory="outputs",
    output_objects=all_restraints,
    write_initial_rmf=True,

    monte_carlo_steps=50,
    number_of_frames=2000,
    number_of_best_scoring_models=1,

    monte_carlo_temperature=1,
    replica_exchange_minimum_temperature=1,
    replica_exchange_maximum_temperature=2.5,
    score_moved=True
)
rex.execute_macro()
