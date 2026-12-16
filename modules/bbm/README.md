# ```IMP.bbm``` #

[![](https://img.shields.io/badge/IMP-2.24-blue?labelColor=dimgrey)](https://integrativemodeling.org/download.html)
[![](https://img.shields.io/badge/TensorFlow-2.18-blue?labelColor=dimgrey)](https://github.com/tensorflow/tensorflow/releases/tag/v2.18.0)
[![](https://img.shields.io/badge/TensorFlow_Probability-0.25.0-blue?labelColor=dimgrey)](https://github.com/tensorflow/probability/releases/tag/v0.25.0)


# Background
The (B)inary (B)inding (M)ode (BBM) module implements a Bayesian restraint that incorporate uncertain binding mode predictions into Bayesian integrative modeling. A set of binary binding modes can be computed using AI-based cofolding tools such as AlphaFold, rigid-body docking, or experimentally characterized conformers. The restraint operates directly on the six rigid-body degrees of freedom of protein-protein interfaces, factorizing each transformation into translational and rotational components. We represent multiple discrete binding modes with a mixture model that uses a Gaussian for the translational component and a von Mises–Fisher distribution for the rotational component, with parameters estimated from the input structural set. The restraint propagates the uncertainty in this set through modeling and accommodates multiple binding configurations. 

The restraint score is the negative log of a mixture model that accounts for the multiple binding modes of a pair of rigid bodies. Each mixture component is the product of:

- a translational component, a 3D Gaussian $\mathcal{N}(\mathbf{t} \mid \boldsymbol{\mu}_k^t, \boldsymbol{\sigma})$
- a rotational component, a 4D von Mises–Fisher (vMF) distribution $\mathrm{vMF}(\mathbf{q} \mid \boldsymbol{\mu}_k^q, \kappa)$

For a pair of rigid bodies, the six degrees of freedom are written as a 7D pose vector $\mathbf{u} = [\mathbf{q}, \mathbf{t}]$: the (3D) center-to-center translation $\mathbf{t}$ and the (4D) unit quaternion $\mathbf{q}$ that aligns the principal axes of one rigid body to those of the other. The count is still six, since $\mathbf{q}$ is constrained by $\|\mathbf{q}\| = 1$. The mode-$k$ means $\boldsymbol{\mu}_k^t$ and $\boldsymbol{\mu}_k^q$ define the reference interface of the $k$-th binding mode. The Gaussian is anisotropic, $\boldsymbol{\sigma} = [\sigma_x, \sigma_y, \sigma_z]$, and $\kappa$ is the vMF concentration (analogous to an inverse variance); both $\boldsymbol{\sigma}$ and $\kappa$ are shared across all modes.

A unit quaternion and its negative describe the same rotation, so each vMF component is used in its antipodally symmetric form, $\frac{1}{2}\mathrm{vMF}(\mathbf{q} \mid \boldsymbol{\mu}_k^q, \kappa) + \frac{1}{2}\mathrm{vMF}(\mathbf{q} \mid -\boldsymbol{\mu}_k^q, \kappa) \propto \cosh(\kappa\, \mathbf{q} \cdot \boldsymbol{\mu}_k^q)$, which scores $\mathbf{q}$ and $-\mathbf{q}$ equally and keeps the same normalizing constant; below, $\mathrm{vMF}$ denotes this symmetric form. The full score is:

$$
\mathrm{score} = -\lambda \log \Big[\sum_k w_k\, \mathcal{N}(\mathbf{t} \mid \boldsymbol{\mu}_k^t, \boldsymbol{\sigma})\; \mathrm{vMF}(\mathbf{q} \mid \boldsymbol{\mu}_k^q, \kappa) \Big]
$$

where $w_k$ are the mixture weights and $\lambda$ is the restraint weight, used when combining multiple BBM restraints.

By construction, BBM is a *pairwise* restraint: it applies to one pair of rigid bodies at a time. Larger, multi-body assemblies are modeled by summing several `IMP.bbm` restraints, one per interacting pair.


# Parameterization of mixture model

Before the restraint can be used, its parameters $\boldsymbol{\mu}_k^t$, $\boldsymbol{\mu}_k^q$, $\boldsymbol{\sigma}$, $\kappa$, and the mixture weights $w_k$ must be estimated.

If the number of binding modes and their conformations are known in advance, the parameters are computed directly from them:
 
```python
from IMP.bbm import parameterize

parameterize.params_from_given_binding_modes(
    pdb_files, out_prefix,
    selection1="A",
    selection2="B",
    weights=[0.5, 0.5],
    sigma=[4, 4, 4], 
    kappa=1.0, 
    resolution=1
)
```
Here the number of binding modes is `len(pdb_files)`, and each PDB file is assumed to hold an alternative conformation of the pair, with the component chains named consistently (`"A"` and `"B"` by default). The mixture weights, $\boldsymbol{\sigma}$, and $\kappa$ are supplied by the user and usually need some trial and error to tune. $\boldsymbol{\sigma}$ is given in angstroms, where larger values mean more translational noise; $\kappa$ is dimensionless and behaves like an inverse variance, so larger values mean less rotational noise.

`selection1` and `selection2` define the two rigid bodies used to extract interface poses. By default, BBM assumes a two-chain PDB/mmCIF file with chains `"A"` and `"B"`. Each selection may be a chain ID, a residue-range tuple such as `(1, 100, "A")`, or a list combining chains and residue ranges, such as `["A", "B"]` or `[(1, 100, "A"), (200, 300, "B")]`. List items are concatenated into a single rigid-body selection.

`resolution` sets the number of residues per bead. The default of `1` represents each residue by a single bead. To use the restraint with a coarse-grained model, pass the same resolution (residues per bead) as that representation:

At resolutions coarser than `1`, the residues of each selection are grouped into beads with `IMP.atom.create_simplified_along_backbone`, applied to each continuous stretch of residues separately, exactly as `IMP.pmi` builds coarse-grained representations. The resolution is stored in the parameter file, and the restraint must be applied at the same one. Applying it at a different resolution raises an error, as does a selection whose residues get grouped into beads differently (for instance a residue range that starts partway into a bead), in the same way a mismatched residue sequence already does.


If the number of binding modes is unknown and a set of conformations is instead provided across separate `pdb_files`, the parameters and mixture weights are estimated from them using:

```python
from IMP.bbm import parameterize

parameterize.params_from_inferred_binding_modes(
    pdb_files, out_prefix,
    selection1="A",
    selection2="B",
    dbscan_eps=0.1,
    dbscan_min_samples=5,
    lr=0.0001, lrq=0.0001, 
    check_tol=0.001, conv_tol=0.001,
    n_m_steps=1, n_steps=100,
    **kwargs
)
```
`dbscan_eps, dbscan_min_samples` are passed to the DBSCAN algorithm (scikit-learn) to cluster the pose vectors $(\mathbf{q}, \mathbf{t})$ from the given `pdb_files` and generate initial estimates of the $\boldsymbol{\mu}$, $\boldsymbol{\sigma}$, and $\kappa$ parameters. These estimates are then refined by maximum-likelihood estimation (MLE), with the distribution built in `tensorflow-probability`. `lr, lrq` are the learning rates for the translational and rotational components, `check_tol, conv_tol` are convergence tolerances, and `n_m_steps, n_steps` set the number of iterations of the generalized expectation-maximization (GEM) algorithm used to obtain the MLE (further details in `doc/bbm_theory.pdf`).

In both cases, the parameters are written to a Python `pickle` file, `<out_prefix>_params.pkl`; pickle remains the primary format for backward compatibility. Optionally, passing `write_json=True` also writes a human-readable JSON sidecar, `<out_prefix>_params.json`, with the same parameters plus provenance metadata such as the selections, source files, and parameterization method. When the parameters are estimated from a set of conformations, the log-likelihood is also plotted across iterations to record the optimization.


<img align="right" width="200" height="220" src="doc/reference_points.png"/>

Other than the usual parameters, we also record *reference coordinates* from the first structure in the list of `pdb_files`. 
This reference structure is used to first align a candidate interface with the reference, by superposing on the first chain (i.e., the one given by `selection1`) and then calculating the $[\mathbf{q}, \mathbf{t}]$ vector. Since alignments using all the atoms of a monomer can be inefficient while calculating the restraint, 7 reference particles nearest to where the principal axes of the point cloud representing the protein intersect the protein surface and each other, are pre-computed prior to parameterization (see figure on the right). All atom coordinates of the reference dimer are recorded in `numpy` arrays and the indices of atoms corresponding to the reference points are recorded and used to locate these atoms.  

All model parameters and reference information can be compactly passed along using the `IMP.bbm.restraints.GaussianVMFMixtureParameters` class, which can also load these from saved `pickle` files.

## Visualizing mixture components

After parameterization, the structure of each mixture component (binding mode) can be written out for inspection or for making figures:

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

This writes one PDB file per mixture component, ordered by mixture weight, together with a summary file `components.csv`.

# Restraints
This module provides both a (SWIG-wrapped) C++ restraint, `IMP.bbm.GaussianVMFMixturePairRestraint`, and a PMI version, `IMP.bbm.restraints.GaussianVMFMixturePairRestraint`. First run the parameterization and store the parameters in a `pickle` file; then load them and create the restraint as:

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
where `selection1` and `selection2` name the two rigid bodies in the pair and must match the names used in the PMI topology file. For higher-order complexes, the restraint weights $\lambda$ (not the mixture weights $w_k$) of the different pairwise BBM restraints must be set on a case-by-case basis. For example, when the pairwise predictions come from AlphaFold, the weights can be chosen to reflect the relative uncertainties (PAE values) of the interfaces. 

## Multiple copies and ambiguity

When a protein is present in several indistinguishable copies, the interacting copy pair is not known in advance. Rather than assigning a fixed pair, the restraint can marginalize over the set $C$ of compatible copy pairs:

$$
S = -\frac{1}{\beta} \log \sum_{c \in C} \pi_c \exp(\beta \ell_c)
$$

where $\ell_c = \log p(\mathbf{u}_c)$ is the log-density of copy pair $c$ (or $-E_c$ when `well=True`) and $\pi_c = 1/|C|$. With $\beta = 1$ (default) this is the Bayesian marginal, while larger $\beta$ approaches the score of the best single pair. The `ambiguity` argument controls how copy pairs are grouped:

- `"explicit"` (default): Copies are named in the selection, such as `(1, 100, "A", 0)`, restraining a single defined interface.
- `"single"`: Restrains one interface across all compatible copy pairs, and is satisfied as soon as any one pair sits at a binding mode.
- `"all"`: Restrains as many interfaces as the copy counts allow by applying the marginal once per copy of the scarcer species, so every copy of that species finds a partner while surplus copies of the more abundant species remain free (for example, 4 copies of `A` and 6 of `B` form 4 interfaces). With equal copy counts, or when a species is restrained with itself (where every copy binds in either role), each formed interface satisfies two copy groups, so each group is weighted by $1/2$ and every interface counts once.

Use `"single"` when one contact of this type is expected, and `"all"` when every copy of the limiting species is expected to engage:

```python
r = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
    root_hier=root_hier,
    selection1="A",
    selection2="B",
    params=params,
    ambiguity="all",
    beta=1.0,
    label="gvmf"
)
```

When multiple copy pairs are evaluated, the output also records the most probable copy pair and its posterior probability for each restrained group.

## Optional: plateaued well

By default, the BBM score $u = -\log p(\mathbf{u})$ keeps rising with distance from the binding modes, pulling a pair together regardless of separation. Passing `well=True` converts each candidate interface into a finite-depth well of depth $\epsilon$ (in $k_{\mathrm{B}}T$) that plateaus smoothly to $0$ far from the modes, leaving distant unbound pairs unrestrained:

$$
E = \begin{cases}
-\epsilon + \Delta & \Delta \le \Delta_t \\
-(\epsilon - \Delta_t)\, e^{-(\Delta - \Delta_t)/(\epsilon - \Delta_t)} & \Delta > \Delta_t
\end{cases}
$$

where $\Delta = \max(0, u - u_{\min})$ is the excess score above the best binding-mode center and $\Delta_t = f\epsilon$ (`tail_fraction`, default `0.75`). Inside the well ($\Delta \le \Delta_t$), the score retains the exact shape and forces of the original BBM restraint shifted by a constant; beyond $\Delta_t$, it decays smoothly to $0$.

The well depth can be set in three ways:

- **From mode geometry (default):** $\epsilon_{\mathrm{geo}} = \ln(V_0 / Z_{\mathrm{site}})$, comparing the bound-state pose volume $Z_{\mathrm{site}} = e^{u_{\min}} / (2\pi^2)$ against the $1\,\mathrm{M}$ standard-state volume $V_0 = 1660.5$ Å$^3$. Narrow, consistent predictions give a deeper well, and inside the well every BBM restraint shifts by the same constant, preserving relative restraint weights.
- **From a dissociation constant (`kd`, in $\mathrm{M}$):** $\epsilon(K_d) = \epsilon_{\mathrm{geo}} - \ln(K_d / 1\,\mathrm{M})$.
- **Directly (`depth`, in $k_{\mathrm{B}}T$):** required if the modes are too broad for $\epsilon_{\mathrm{geo}} > 0$.

```python
r = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
    root_hier=root_hier,
    selection1="A",
    selection2="B",
    params=params,
    well=True,
    kd=1e-6,
    label="gvmf"
)
```

## Optional: one motif per groove

When several motifs compete for the same binding site, separate pair restraints allow multiple motifs to dock into a single groove at once. `IMP.bbm.restraints.GaussianVMFMixtureGrooveRestraint` combines one or more pair restraints built with `well=True` so that each groove (each copy of `selection2`, shared automatically whenever restraints select the same particles) holds at most one motif:

$$
S = -\sum_g \log\Big[1 + \sum_{c \in g} \big(e^{-E_c} - 1\big)\Big]
$$

With one candidate per groove, this reduces to $\sum_c E_c$. Two motifs of depth $\epsilon$ placed in the same groove score approximately $-\epsilon - \ln 2$ rather than $-2\epsilon$, removing the reward for double occupancy, while distant candidates ($E_c \to 0$) contribute nothing. Add only the groove restraint to the model:

```python
motif_a = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
    root_hier=root_hier,
    selection1="ligandA",
    selection2=(10, 95, "scaffold"),
    params=params_a,
    ambiguity="single",
    well=True,
    label="A_PDZ1"
)
motif_b = IMP.bbm.restraints.GaussianVMFMixturePairRestraint(
    root_hier=root_hier,
    selection1="ligandB",
    selection2=(10, 95, "scaffold"),
    params=params_b,
    ambiguity="single",
    well=True,
    kd=5e-6,
    label="B_PDZ1"
)

groove = IMP.bbm.restraints.GaussianVMFMixtureGrooveRestraint(
    [motif_a, motif_b],
    label="PDZ1"
)
groove.add_to_model()
```

Each pair restraint must have a distinct `label`; the output reports the groove score, the expected number of occupied grooves, and the expected number of bound motifs for each pair restraint. (Excluded volume between receptor domains is still required to prevent two mobile grooves from co-localizing onto the same motif.)

## JAX support
The C++ restraint has a [JAX](https://docs.jax.dev/) implementation, so a scoring function that contains it can be run by IMP's JAX machinery, for example `IMP.pmi.macros.ReplicaExchange(..., use_jax=True)`, and differentiated with `jax.grad` (the C++ restraint has no derivatives). It needs a recent IMP with JAX support and the `jax` package; `import IMP.bbm` works without JAX.

- **Supported:** copy pairs between two rigid bodies (what PMI builds when each molecule is a rigid body), all `ambiguity` modes, any `beta`, the restraint and PMI weights, the plateaued well (`set_well_depth`, PMI `well=True`) and `GaussianVMFMixtureGrooveRestraint` (C++ and PMI). The PMI wrappers need no change. The well and groove scores stay finite and differentiable with `jax.grad` for any depth (tested to 800 kT, where $e^{u}$ itself overflows).
- **Not supported:** a copy pair whose selection is not exactly one rigid body on each side (e.g. flexible beads, or a selection spanning two rigid bodies), alone or inside a groove restraint. Asking for the JAX version raises `NotImplementedError`.
- **IMP versions:** works with IMP 2.24 (which needs `jax >= 0.4.36`) and with IMP releases that have `IMP.jax` (October 2026 on). On IMP 2.24 the JAX scores and gradients are available, but JAX Monte Carlo (`mc._optimize_jax`, `ReplicaExchange(use_jax=True)`) cannot move rigid bodies; use a later IMP for that.
- **Precision:** JAX uses float32 unless told otherwise. Against the C++ restraint, on a two-site complex ($\kappa = 750$, $\sigma \approx 0.2$ Å, weight 10), the relative error in float32 was at most $8 \times 10^{-4}$ over poses near and far from the modes and along a Monte Carlo run; in float64 the two agree to $\sim 10^{-11}$. To use float64, call `jax.config.update("jax_enable_x64", True)` before anything else uses JAX. The JAX version normalizes the rigid-body quaternions and the C++ restraint uses them as stored, so the two agree only while the quaternions are unit length (IMP's movers keep them so).
- **Speed:** under JAX, excluded volume (`IMP.container.ClosePairContainer`) scores *all* pairs of beads, so its cost grows with the square of the number of beads. In one test (Xeon w7-3455, RTX A4000) a Monte Carlo step with excluded volume and BBM took 0.77 / 0.38 / 0.23 ms (C++ / JAX on CPU / JAX on GPU) with 1386 beads, but 4.2 / 14.5 / 2.9 ms with 8316 beads. Measure on your own system before switching.

```python
r = IMP.bbm.GaussianVMFMixturePairRestraint(m, iface, weights, mu_q, kappa, mu_t, sigma)
print(r.evaluate(False), r._evaluate_jax())   # C++ and JAX scores
r.set_well_depth(10.0)                         # the well is supported too
groove = IMP.bbm.GaussianVMFMixtureGrooveRestraint(m, [r], [[0]])
print(groove.evaluate(False), groove._evaluate_jax())

rex = IMP.pmi.macros.ReplicaExchange(m, root_hier=root_hier, ..., use_jax=True)
```

# Examples
The two types of parameterization (from given binding modes, or by inferring them) are demonstrated in the `examples/modeling.py` script, which applies the restraint (plus an excluded-volume restraint) to the $\alpha$–$\beta$ interface of a G-protein trimer (PDB ID: [1GP2](https://www.rcsb.org/structure/1GP2)). 100 conformations were generated with AlphaFold-Multimer. Run without arguments, the script uses two binding modes that differ mainly in the placement of subunit $\beta$; run with `python modeling.py -i`, it uses all 100 conformations, clustering them into two modes with DBSCAN and then obtaining MLE estimates of a two-component Gaussian–vMF mixture model.

# Numerical stability
To ensure numerical stability across parameter regimes, the BBM restraint includes four safeguards. First, to avoid evaluating $\log(0)$, we use:

$$
\mathrm{safelog}(x) = \log[\max(x, \epsilon)],
$$

where $\epsilon = 10^{-9}$. Second, because direct evaluation of $\cosh(x)$ overflows in double precision for $|x| \gtrsim 710$, we evaluate the antipodal rotational log-term as:

$$
\log\cosh(x) = |x| + \log\!\left(1 + e^{-2|x|}\right) - \log 2,
$$

which is exact at $x = 0$ and approaches $|x| - \log 2$ smoothly for large $|x|$. Third, to prevent underflow at small $\kappa$ and overflow at large $\kappa$ when evaluating $\log I_1(\kappa)$, we use the small-argument limit for $\kappa \le 0.1$, direct evaluation for $0.1 < \kappa < 750$, and the Hankel asymptotic expansion (Abramowitz & Stegun, 1964) for $\kappa \ge 750$:

$$
I_1(\kappa) \approx \frac{\kappa}{2}, \qquad \kappa \le 0.1,
$$

$$
\log I_1(\kappa) \approx \kappa - \frac{1}{2}\log(2\pi\kappa) + \log\!\left(1 + \frac{3}{8\kappa} - \frac{15}{128\kappa^2}\right), \qquad \kappa \ge 750.
$$

Fourth, mixture and copy-pair log-sum-exp reductions factor out the maximum exponent $d_{\max} = \max_k d_k$:

$$
\log \sum_{k=1}^{K} w_k \exp(d_k) = d_{\max} + \mathrm{safelog}\!\left[\sum_{k=1}^{K} w_k \exp(d_k - d_{\max})\right].
$$

# Dependencies
This module requires the [tensorflow_probability](https://www.tensorflow.org/probability)
package, version 0.9 or later, which in turn requires
[tensorflow](https://www.tensorflow.org/) version 2.1 or later.

# Info
_Author(s)_: Tanmoy Sanyal, Ignacia Echeverria, Neelesh Soni, Sree Ganesh Balasubramani

_Maintainer_: ```iecheverria```

_License_: [LGPL](http://www.gnu.org/licenses/old-licenses/lgpl-2.1.html)
This library is free software; you can redistribute it and/or
modify it under the terms of the GNU Lesser General Public
License as published by the Free Software Foundation; either
version 2 of the License, or (at your option) any later version.

_Publications_: Integrative modeling of multi-component protein complex structures using uncertain binary binding modes. 
