# ```IMP.bbm``` #

[![](https://img.shields.io/badge/IMP-2.24-blue?labelColor=dimgrey)](https://integrativemodeling.org/download.html)
[![](https://img.shields.io/badge/TensorFlow-2.18-blue?labelColor=dimgrey)](https://github.com/tensorflow/tensorflow/releases/tag/v2.18.0)
[![](https://img.shields.io/badge/TensorFlow_Probability-0.25.0-blue?labelColor=dimgrey)](https://github.com/tensorflow/probability/releases/tag/v0.25.0)


# Background
The (B)inary (B)inding (M)ode (bbm) module implements a Bayesian restraint directly on the 6 degrees of freedom (dofs) between two rigid bodies. So, it can be used to restrain the relative orientation between two rigid bodies to one or more selected conformations. By construction, this is a *pairwise* restraint, ie it can only be applied to a pair of rigid bodies at a time, and higher order assembly of multimers may be achieved through a sum of multiple `bbm` restraints.

The restraint score is written as (negative log of) a mixture model that accounts for multiple potential binding modes of a dimer. Each component of this model is formulated as the product of:
- a translational component, given by a 3D Gaussian distribution $\mathcal{N}(\mathbf{t}^k \mid \mathbf{\mu_t}^k, \mathbf{\sigma})$
- a directional component, given by a 4D Von Mises Fisher (VMF) distribution $\mathrm{vMF}(\mathbf{q}^k \mid \mathbf{\mu_q}^k, \kappa)$

For a pair of rigid bodies forming the dimer, the 6 dofs are written as a 7D vector $\mathbf{u} = [\mathbf{q, t}]$ where the (3D) center-to-center translation vector $\mathbf{t}$ followed by rotation using the (4D) unit quaternion $\mathbf{q}$ aligns the principal axes of one rigid body to those of the other. Note that number of degrees if still 6, since $\mathbf{q}$ is constrained by $||q|| = 1$. $\mathbf{\mu_t}^k$ and $\mathbf{\mu_q}^k$ represent the 6D reference interface in the $k^\mathrm{th}$ binding mode, while $\mathbf{\sigma}$ and $\kappa$ are measures of standard deviation for the Gaussian and VMF components respectively. The 3D Gaussian is anisotropic, ie $\mathbf{\sigma} = [\sigma_x, \sigma_y, \sigma_z ]$, but both $\mathbf{\sigma}, \kappa$ are invariant across mixture modes. The entire model can be written as:

$$
\mathrm{score} = -w \log \Big[\sum_k \quad \omega^k \mathcal{N}(\mathbf{t} \mid \mathbf{\mu_t}^k, \mathbf{\sigma}) \hspace{5pt} \mathrm{vMF}(\mathbf{q} \mid \mathbf{\mu_q}^k, \kappa) \Big]
$$

where $\omega^k$ are mixture weights and $w$ is the restraint weight that is useful when adding multiple bbm restraints. Further details can be found in the `doc/bbm_theory.pdf` document.


## BBM workflow overview

BBM converts an ensemble of AI-based binary interface predictions into a probabilistic restraint for integrative modeling. Predicted pairwise binding poses are clustered into one or more binding modes, parameterized as a Gaussian-VMF mixture model, and then used as a pairwise restraint together with other experimental restraints during sampling.

<p align="center">
  <img src="doc/bbm_workflow.png" width="850" alt="BBM workflow for integrative modeling of uncertain binary interfaces">
</p>

<p align="center">
  <b>Figure 1.</b> Binary Binding Mode (BBM) restraint for integrative modeling of uncertain binary interfaces. AI-based structure predictions generate alternative binding configurations between two proteins. These poses are converted into pose representations, clustered into discrete binding modes, and modeled with a probabilistic mixture model that estimates mode weights and uncertainty. During integrative modeling, the BBM restraint is combined with additional experimental restraints such as crosslinking or cryo-ET to sample and reweight alternative interfaces.
</p>



# Parameterization of mixture model
Prior to using the restraint, the parameters $\mathbf{\mu_t}^k, \mathbf{\mu_q}^k, \mathbf{\sigma}, \kappa$, and the mixture weights $\omega^k$ should be determined:

If the number of binding modes and their conformations are known a-priori then the parameters can be determined by: 
```python
from IMP.bbm import parameterize

parameterize.params_from_given_binding_modes(
    pdb_files, out_prefix,
    selection1="A",
    selection2="B",
    weights=[0.5, 0.5],
    sigma=[4, 4, 4], 
    kappa=1.0
)
```
Where the number of binding modes would be `len(pdb_files)` and it is assumed that each pdb file has an alternate conformation of the dimer with component chains named the same way ("A" and "B" by default). The mixture weights, $\mathbf{\sigma}$  and $\kappa$ need to be provided by the user and will usually require some trial and error to tune. Note that $\mathbf{\sigma}$ are measured in angstroms and a higher value means high noise, while $\kappa$ is dimensionless and is technically inverse of a standard deviation since a higher value indicates lower noise. 


`selection1` and `selection2` define the two rigid bodies used to extract interface poses. By default, BBM assumes a two-chain PDB/mmCIF file with chains `"A"` and `"B"`. Each selection may be a chain ID, a residue-range tuple such as `(1, 100, "A")`, or a list combining chains and residue ranges, such as `["A", "B"]` or `[(1, 100, "A"), (200, 300, "B")]`. List items are concatenated into one rigid body selection.


`resolution` defines the number of residues per bead. The default of `1` means that each residue is represented by a single bead. To restraint a coarse-grained represetation, pass the same bead size representation:

```python
parameterize.params_from_given_binding_modes(
    pdb_files, out_prefix,
    selection1="A",
    selection2="B",
    resolution=10,
    weights=[0.5, 0.5],
    sigma=[4, 4, 4],
    kappa=1.0
)
```

At resolutions coarser than `1`, the residues of each selection are grouped into beads with `IMP.atom.create_simplified_along_backbone`, applied to each continuous stretch of residues separately, exactly as `IMP.pmi` builds coarse-grained representations. The resolution is stored in the parameter file, and the restraint must be applied at the same one. Applying it at a different resolution raises an error, as does a selection whose residues get grouped into beads differently (for instance a residue range that starts partway into a bead), in the same way a mismatched residue sequence already does.

If the number of binding modes are unknown and instead an ensemble of conformations are provided in separate `pdb_files`, the model parameters and mixture weights can be determined using:
```python
from IMP.bbm import parameterize

parameterize.params_from_inferred_binding_modes(
    pdb_files, out_prefix,
    selection1="A",
    selection2="B",
    dbscan_eps=0.1,
    dbscan_min_samples=5,
    lr=0.0001, lrq=0.0001, 
    check_tol=0.001, conv_tol=0.000001,
    n_m_steps=1, n_steps=100,
    **kwargs
)
```
`dbscan_eps, dbscan_min_samples` are passed on to the DBSCAN algorithm (from scikit-learn) to cluster the $(\mathbf{q}, \mathbf{t})$ dofs from the given `pdb_files` and generate initial estimates for the $\mathbf{\mu}, \mathbf{\sigma}, \kappa$ parameters. These initial estimates are then used to construct the distribution using `tensorflow-probability` followed by a max log likelihood (MLE) estimation of the parameters. `lr, lrq` refer to the learning rates for the translational and rotational components, `check_tol, conv_tol` are tolerance values to monitor the convergence process and `n_m_steps, n_steps` control the number of iterations for a generalized expectation maximization algorithm to obtain the MLE estimates (further details in `doc/bbm_theory.pdf`). 


In both cases, parameters are written to a Python `pickle` file named `<out_prefix>_params.pkl`. Pickle remains the primary parameter format for backward compatibility. Optionally, a human-readable JSON sidecar can also be written by passing `write_json=True`, producing `<out_prefix>_params.json` with the same parameters plus provenance metadata such as selections, source files, and parameterization method. For a continuous ensemble of binding modes, the log prob is also plotted across iterations thus recording the optimization process.

```python
parameterize.params_from_given_binding_modes(
    pdb_files=pdb_files,
    out_prefix="1gp2_gvmf",
    selection1="A",
    selection2="B",
    weights=[0.5, 0.5],
    sigma=1.0,
    kappa=10.0,
    write_json=True,
)
```

<img align="right" width="200" height="220" src="doc/reference_points.png"/>

Other than the usual parameters, we also record *reference coordinates* from the first structure in the list of `pdb_files`. 
This reference structure is used to first align a candidate interface with the reference, by superposing on the first chain (ie the one given by `selection1`) and then calculating the $[\mathbf{q}, \mathbf{t}]$ vector. Since alignments using all the atoms of a monomer can be inefficient while calculating the restraint, 7 reference particles nearest to where the principal axes of the point cloud representing the protein intersect the protein surface and each other, are pre-computed prior to parameterization (see figure on the right). All atom coordinates of the reference dimer are recorded in `numpy` arrays and the indices of atoms corresponding to the reference points are recorded and used to locate these atoms.  

All model parameters and reference information can be compactly passed along using the `IMP.bbm.restraints.GaussianVMFMixtureParameters` class, which can also load these from saved `pickle` files.


## Visualizing mixture components

After parameterization, individual mixture-component structures can be written for inspection or figure generation:

```python
params = IMP.bbm.restraints.GaussianVMFMixtureParameters.from_file(
    "1gp2_gvmf_params.pkl"
)

IMP.bbm.interface_cluster.write_component_pdbs(
    params=params,
    ref_pdb_file="data/1gp2-alpha-beta_alphafold_structures/model_0.pdb",
    out_dir="component_pdbs",
    selection1="A",
    selection2="B",
    order_by="weight",
)
```

This writes one PDB per mixture component, ordered by mixture weight by default, along with a `components.csv` manifest.


# Restraints
This module provides both a (swig-wrapped) C++ restraint `IMP.bbm.GaussianVMFMixturePairRestraint` and its more user-friendly PMI version `IMP.bbm.restraints.GaussianVMFMixturePairRestraint`. For PMI based modeling, it is of course better to use the PMI style restraint. Ideally, one should first run model parameterization and have all parameters stored in a `pickle` file. Then first load the parameters from the file and then create the restraint as:

```python
import IMP.bbm

params = IMP.bbm.restraints.GaussianVMFMixtureParameters.from_file("params.pkl")

r = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
    root_hier=root_hier,
    selection1="A",
    selection2="B",
    resolution=1,
    params=params,
    label="gvmf",
    weight=1.0
)
```
where `selection1` and `selection2` are names of the monomers in the dimer and should use the same names as the PMI topology file. Note that for higher order complexes, the weights $w$ (not the mixture weights $\omega^k$) of different pairwise bbm restraints have to be determined on a case-by-case basis. For instance, if the dimers are derived from AlphaFold, then the weights might be designed so as to reflect the relative uncertainties (PAE values) of the interfaces. 

## JAX support
The C++ restraint has a [JAX](https://docs.jax.dev/) implementation, so a scoring function that contains it can be run by IMP's JAX machinery, for example `IMP.pmi.macros.ReplicaExchange(..., use_jax=True)`, and differentiated with `jax.grad` (the C++ restraint has no derivatives). It needs a recent IMP with JAX support and the `jax` package; `import IMP.bbm` works without JAX.

- **Supported:** copy pairs between two rigid bodies (what PMI builds when each molecule is a rigid body), all `ambiguity` modes, any `beta`, and the restraint and PMI weights. The PMI wrapper needs no change.
- **Not supported:** a copy pair whose selection is not exactly one rigid body on each side (e.g. flexible beads, or a selection spanning two rigid bodies); a restraint with a plateaued well (`set_well_depth`); and `GaussianVMFMixtureGrooveRestraint`. Asking for the JAX version of any of these raises `NotImplementedError`.
- **Precision:** JAX uses float32 unless told otherwise. Against the C++ restraint, on a two-site complex ($\kappa = 750$, $\sigma \approx 0.2$ Å, weight 10), the relative error in float32 was at most $8 \times 10^{-4}$ over poses near and far from the modes and along a Monte Carlo run; in float64 the two agree to $\sim 10^{-11}$. To use float64, call `jax.config.update("jax_enable_x64", True)` before anything else uses JAX. The JAX version normalizes the rigid-body quaternions and the C++ restraint uses them as stored, so the two agree only while the quaternions are unit length (IMP's movers keep them so).
- **Speed:** under JAX, excluded volume (`IMP.container.ClosePairContainer`) scores *all* pairs of beads, so its cost grows with the square of the number of beads. In one test (Xeon w7-3455, RTX A4000) a Monte Carlo step with excluded volume and BBM took 0.77 / 0.38 / 0.23 ms (C++ / JAX on CPU / JAX on GPU) with 1386 beads, but 4.2 / 14.5 / 2.9 ms with 8316 beads. Measure on your own system before switching.

```python
r = IMP.bbm.GaussianVMFMixturePairRestraint(m, iface, weights, mu_q, kappa, mu_t, sigma)
print(r.evaluate(False), r._evaluate_jax())   # C++ and JAX scores

rex = IMP.pmi.macros.ReplicaExchange(m, root_hier=root_hier, ..., use_jax=True)
```

# Examples
The two types of parameterization (from given binding modes, or inferring binding modes) are covered in the `examples/modeling.py` script which applies the restraint (+ an excluded volume restraint) to the interface of the $\alpha-\beta$ interface of a G-protein trimer (pdb id: [1GP2](https://www.rcsb.org/structure/1GP2)). 100 dummy binding modes were generated using AlphaFold multimer. Running the script without any arguments uses two binding modes that look sufficiently different from each other in the placement of subunit $\beta$, while running with `python modeling.py -i` will use all 100 conformations to first cluster the data into a total of 2 significant clusters (using DBSCAN) and then obtain MLE estimates of a 2 component Gaussian-VMF mixture model. 

# Dependencies
This module requires the [tensorflow_probability](https://www.tensorflow.org/probability)
package, version 0.9 or later, which in turn requires
[tensorflow](https://www.tensorflow.org/) version 2.1 or later.

# Info
_Author(s)_: Tanmoy Sanyal, Ignacia Echeverria, Neelesh Soni

_Maintainer_: ```iecheverria```

_License_: None

_Publications_: None yet
