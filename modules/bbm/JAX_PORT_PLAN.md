# Handoff: making the BBM restraint JAX-compatible (tests first)

*Written 2026-10-08 for a Claude Code agent picking this work up on the lab machine.*
*Source state when written: `~/git/bbm` branch `jax_bbm` at `e0f958f` (clean tree apart from untracked `BBM_review.md`, `out`, and this file). IMP reference: `~/git/imp` branch `develop` at `bf4cc9f52d`.*

This file is self-contained. You do not need `BBM_review.md` (it may not exist on the lab machine). Where this file corrects that review, it says so (§4).

---

## 0. Instructions to the agent (read first)

### 0.1 Goal

Give `IMP::bbm::GaussianVMFMixturePairRestraint` a JAX implementation (`_get_jax`), so that a PMI scoring function containing BBM can run under `IMP.pmi.macros.ReplicaExchange(use_jax=True)` and so that `jax.grad` of the BBM score is available. **Before** writing any JAX, add tests that pin down exactly what the current C++ restraint computes, because the JAX version will be validated against it.

### 0.2 Rules

1. **The C++ restraint is the reference.** Do not change what any existing score computes. This work adds getters, a JAX implementation, and tests. Semantic changes (new ambiguity modes, antipodal density, σ floors, etc.) are listed in §13 as out of scope. Do not start them without the user's explicit OK.
2. **Do not modify `~/git/imp`.** Only read it. If something in IMP blocks you, stop and tell the user.
3. **Work in phases, in order** (§6–§12). Each phase ends with "all tests pass" and one local commit on branch `jax_bbm`. **Do not push.** Ask the user before pushing or opening a PR.
4. **Never loosen a tolerance to make a test pass without understanding why.** If a characterization test (Phase 1) shows two C++ paths disagree, or a JAX/C++ comparison disagrees beyond the expected float error, stop and report it to the user with numbers. Record every chosen tolerance next to the test, with the reason and the observed max error.
5. **Verify before you trust.** §3 lists IMP facts checked on `develop@bf4cc9f`. The IMP on the lab machine may be a different build. Run the checks in §5.3 first. If any fails, stop and tell the user.
6. **Match the repo's style.** Python: 4-space indent, flake8-clean (the repo had a flake8 cleanup commit, `737c4b7`). C++: the existing brace/indent style in `src/*.cpp`. Comment density like the surrounding code.
7. **Keep a progress log.** Update §15 of this file as you finish each item, so a later session can resume. Commit the updated file with each phase.
8. **When in doubt about something that is the user's decision** (scope, naming that's visible to users, adding dependencies to the conda env), ask.

### 0.3 Phase overview and rough effort

| Phase | What | Effort |
|---|---|---|
| 0 | Environment, Release build, run existing tests, record baseline | 0.5 day |
| 1 | Characterization tests of current C++ behaviour (no source change) | 1–1.5 days |
| 2 | C++ getters + SWIG + getter tests + NumPy reference implementation | 0.5–1 day |
| 3 | JAX implementation (`pyext/src/_jax_util.py` + `pyext/IMP_bbm.jax.i`) | 1 day |
| 4 | JAX tests (equality, precision, gradients, MC integration) | 1–1.5 days |
| 5 | PMI integration tests (`ReplicaExchange(use_jax=True)`) | 0.5 day |
| 6 | Benchmarks, reported to the user | 0.5 day |
| 7 | Docs (README) | 0.25 day |

---

## 1. Background: what BBM computes

### 1.1 Repository layout (relevant files)

```
CMakeLists.txt                     out-of-tree IMP module build (imp_build_module)
dependencies.py                    required_modules = 'algebra:atom:core:kernel'
include/RigidInterface.h           pose of body 1 relative to body 0
include/GaussianVMFMixturePairRestraint.h   the restraint + safe_log, safe_log_bessel_i
src/RigidInterface.cpp
src/GaussianVMFMixturePairRestraint.cpp
pyext/swig.i-in                    SWIG: IMP_SWIG_VALUE(RigidInterface), IMP_SWIG_OBJECT(restraint), %include headers
pyext/src/restraints.py            PMI wrapper (class GaussianVMFMixturePairRestraint) + GaussianVMFMixtureParameters
pyext/src/interface_cluster.py     parameterization (TensorFlow/TFP/sklearn imported at top!) + helpers
pyext/src/parameterize.py
test/test_GaussianVMFMixturePairRestraint.py   C++ density vs TFP; stored values; invariance
test/test_RigidInterface.py        C++ pose vs Python re-implementation
test/test_quaternion_convention.py IMP quaternion sign convention (q0 >= 0)
test/test_resolution.py, test/test_safe_log_bessel_i.py
test/expensive_test_optimizer_comparison.py
test/input/1gp2_alpha_beta_model_{ref,1,2}.pdb, test/input/mm_params.pkl
test/standards_exceptions          IMP standards-check exceptions
examples/modeling.py, examples/data/{topology.txt,sequences.fa,1gp2-alpha.pdb,1gp2-beta.pdb,...}
utility/build_wynton.sh            reference build script (uses -DCMAKE_BUILD_TYPE=Release)
```

`test/input/mm_params.pkl` is a plain dict with only `weights (4,)`, `mu_q (4,4)`, `kappa = 10.0`, `mu_t (4,3)`, `sigma (3,)`. It is a 4-component mixture, which is useful for testing the mixture reduction.

**Importing `IMP.bbm.restraints` or `IMP.bbm.interface_cluster` imports TensorFlow, TFP and sklearn** (`interface_cluster.py:28-37`). Any test that uses `ifc.get_particles_from_pdb`, `ifc.ReferencePoints` or the PMI wrapper needs TF. Tests that only need the C++ classes (`IMP.bbm.RigidInterface`, `IMP.bbm.GaussianVMFMixturePairRestraint`) can avoid TF by reading PDBs with `IMP.atom.read_pdb` directly. Prefer TF-free fixtures for the new C++ and JAX tests where practical (§6.1), so the JAX tests don't depend on TF and JAX being installable in the same env.

### 1.2 The pose (`src/RigidInterface.cpp`)

A `RigidInterface` holds particles of body 0 (`ps0_`) and body 1 (`ps1_`), reference coordinates for both (`ref_coords_0_/1_`), and "reference point" indices (`ref_indices_0_/1_`) choosing a subset used for alignment ("effective" coords `eff_*`).

`set_reference(...)` (lines 105–155) stores the references and calls `setup_cache()` (lines 39–87):

- `c_ref_` = centroid of **all** `ref_coords_1_`.
- If every particle in `ps0_` is a `RigidMember` of one rigid body `rb0_`, and likewise `ps1_` → `rb1_`, it sets `use_rb_ = true` and caches:
  - `A_` = Kabsch transform aligning body 0's **internal** (local) coords of the effective particles onto `eff_ref_coords_0_`.
  - `B_` = same for body 1 onto `eff_ref_coords_1_`.
  - `cen_local_1_` = centroid of **all** body-1 particles' internal coords.
- Otherwise `use_rb_ = false`.

**Important:** `setup_cache()` runs inside `set_reference`, so the rigid bodies must exist *before* `set_reference` is called, or the fast path is never enabled.

`get_pose_transform()` (lines 159–220):

**Rigid-body fast path** (lines 164–182), with `rf0`, `rf1` = local→global transforms of the two rigid bodies (`RigidBody::get_reference_frame().get_transformation_to()`):

```
tr_align = A_ * rf0^-1                       # global -> body-0 local -> reference frame
rot      = rotation of ( B_ * (tr_align * rf1)^-1 )
c_cur    = tr_align * (rf1 * cen_local_1_)
return Transformation3D(rot, c_cur - c_ref_)
```

**Fallback path** (lines 184–219, comment "Not sure when it might not be Rbs"): per evaluation, Kabsch-align current effective coords of body 0 onto reference, transform body 1, Kabsch for the rotation, centroid of all body-1 particles for the translation. Slow, and **the JAX port will not implement it** (it will raise `NotImplementedError`).

So the pose is `(q, t)`: `q` = residual rotation of body 1 after aligning body 0 to its reference (unit quaternion, IMP canonical sign `q0 >= 0`), `t` = displacement (Å) of body 1's centroid from its reference centroid, in the aligned frame.

### 1.3 The density (`src/GaussianVMFMixturePairRestraint.cpp`)

Constructor parameters: mixture weights `w_k` (K of them), mean quaternions `mu_q_k`, one shared `kappa`, mean translations `mu_t_k`, one shared diagonal `sigma` (3 values).

`init()` (lines 55–89):

```
logconst_ = safe_log(kappa) - 3.5*log(2*pi) - safe_log_bessel_i(kappa) - sum_j safe_log(sigma_j)
safe_log(x) = log(max(1e-9, x))           # EPS = 1e-9, header line 19
```

`safe_log_bessel_i(x)` (header): `x <= 0.1` → `safe_log(x) - log 2`; `0.1 < x < 750` → `safe_log(boost::cyl_bessel_i(1, x))`; else a 3-term Hankel expansion.

`get_distance_measure(tr, k)` (lines 178–194):

```
d_k = kappa * (q . mu_q_k) - 0.5 * sum_j (t_j - mu_t_kj)^2 / (sigma_j^2 + EPS)
```

Note EPS is added to σ² in the exponent but not in `logconst_`. Reproduce this exactly in JAX.

`get_log_likelihood(iface)` (lines 92–114), for one copy pair:

```
dmax = max_k d_k
L    = dmax + safe_log( sum_k w_k * exp(d_k - dmax) )      # note: safe_log clips at 1e-9
```

`get_weighted_log_terms()` (lines 117–132): for each interface `c`, `term_c = log_pi_c + beta * L_c` (the multiply is skipped when `beta == 1.0`, which is numerically identical).

`unprotected_evaluate()` (lines 134–154):

```
tmax    = max_c term_c
logprob = tmax + safe_log( sum_c exp(term_c - tmax) )      # sum >= 1, so the clip never fires here
if beta != 1: logprob /= beta
score   = -(logconst_ + logprob)
```

Equivalent closed form, useful in tests because `logconst_` cancels: if `S_c` is the score of interface `c` alone (single-interface restraint), then

```
group score = -(1/beta) * logsumexp_c( log pi_c - beta * S_c )
```

(Derivation: `S_c = -(logconst + L_c)` ⇒ `L_c = -S_c - logconst`; substitute.) This holds exactly only when the inner `safe_log` clip in `get_log_likelihood` does not fire, which is always true unless the arg-max component has weight < 1e-9.

`get_copy_pair_probabilities()` (lines 157–175) = softmax over `term_c`.

`unprotected_evaluate` **ignores the `DerivativeAccumulator`**: C++ BBM has no derivatives.

`do_get_inputs()` (lines 197–221): all member particles of both sides of every interface plus the two rigid bodies, de-duplicated.

### 1.4 The PMI wrapper (`pyext/src/restraints.py`)

`class GaussianVMFMixturePairRestraint(IMP.pmi.restraints.RestraintBase)` (line 426):

- `params.validate()` (line 471; note `validate()` uses `assert` and reads `self._mle_pose`, so params **must** have `mle_pose` set or it raises `AttributeError`).
- Checks resolution, sequence (`seq_0/1`) and bead layout (`bead_layout_0/1`) against params (lines 476, 543–555). Params without `seq_*` or `bead_layout_*` raise `ValueError`.
- `ambiguity` ∈ `"explicit"` (default), `"single"`, `"all"` (lines 488–523). `"explicit"` with an unnamed multi-copy molecule raises `ValueError`.
- Filters selected particles to `RigidMember`s only (lines 534–539).
- Builds one `IMP.bbm.RigidInterface` per (copy_a, copy_b) pair, skipping self-pairs (lines 562–582), with `set_reference(params.ref_coords_0, params.ref_coords_1, params.ref_indices_0, params.ref_indices_1)`.
- `_group_pairs` (lines 683–723): `"explicit"`/`"single"` → one group with all pairs; `"all"` heterotypic → one group per copy of the species with fewer copies (tie → side 0); `"all"` homotypic → one group per copy, containing every pair where it appears in either role.
- One C++ restraint per group, uniform priors `1/len(members)`, shared `beta` (lines 598–612), all added to `self.rs` (a `RestraintSet` whose weight is the PMI weight).
- `get_output()` (lines 839–856) returns a **dict**, computing `self.evaluate()` and best copy pairs via C++.

### 1.5 Why JAX at all (the verdict, so you understand priorities)

- BBM is the only component of the user's scoring function without `_get_jax`, so it blocks `ReplicaExchange(use_jax=True)`.
- JAX gives exact gradients for free (C++ BBM has none), and makes `vmap` over replicas/copies and GPU execution possible.
- **It is probably not a CPU speed win for the user's current system.** The Release C++ build evaluates BBM in ~12 µs for 36 interfaces (measured earlier on the user's system), and under JAX the excluded-volume restraint loses its close-pair finder and scores *all* pairs (§3.8). Phase 6 measures this. Report the numbers honestly; don't oversell.

---

## 2. The target design (summary)

1. C++: add read-only getters to `RigidInterface` and `GaussianVMFMixturePairRestraint` exposing the cached constants and parameters (§8.1). No behaviour change.
2. Python: new module `pyext/src/_jax_util.py` (becomes `IMP.bbm._jax_util`) containing the pure JAX math and a function that builds the score function from a restraint. Same pattern as `IMP.core._jax_util` / `IMP.container._jax_util`.
3. SWIG: new `pyext/IMP_bbm.jax.i` with `%extend IMP::bbm::GaussianVMFMixturePairRestraint { def _get_jax(self, space): ... }` delegating to `_jax_util`; `%include "IMP_bbm.jax.i"` at the end of `pyext/swig.i-in`.
4. The PMI wrapper needs **no change** for scoring: `IMP.RestraintSet._get_jax` sums per-restraint JAX functions and applies the set's weight.
5. Only the rigid-body fast path is ported. Interfaces with `use_rb_ == false` make `_get_jax` raise `NotImplementedError`.

---

## 3. IMP JAX facts (verified on `~/git/imp` develop@`bf4cc9f`)

Re-verify these on the lab machine's IMP (§5.3).

### 3.1 Restraint interface (`modules/kernel/pyext/IMP_kernel.jax.i`)

- `IMP.Restraint._get_jax(self, space)` is the method to implement. **It takes `space`.** (The tutorial file `modules/example/pyext/IMP_example.jax.i` still shows `_get_jax(self)` for `ExampleRestraint`; that is stale. `Restraint._evaluate_jax`, `RestraintSet._get_jax`, and every restraint in core/container/isd use `_get_jax(self, space)`.)
- Return `self._wrap_jax(score_func, keys=[...])`. `_wrap_jax` builds `IMP._jax_util.JAXRestraintInfo(m, score_func, weight=self.get_weight(), keys)`, which multiplies by the restraint's own weight if it is not 1.
- `score_func(jm) -> scalar`, pure JAX, no Python control flow on traced values.
- `r._evaluate_jax(space=None)` = `jax.jit(r._get_jax(FreeSpace).score_func)(ji.get_jax_model())`. It is meant for tests: compiles every call, does **not** apply ScoreStates.
- `IMP.RestraintSet._get_jax(space)` calls `r.get_derived_object()._get_jax(space)` for each child, sums, wraps with the set's weight. `RestraintsScoringFunction._get_jax` (`GenericRestraintsScoringFunction`) does the same with weight 1.

### 3.2 The JAX model (`modules/kernel/pyext/src/_jax_util.py`, `_get_jax_model`)

- A dict. Always has `jm['xyz']` (N×3, indexed by particle index) and `jm['r']`.
- If `'rigid_bodies'` is in the keys, `jm['rigid_bodies']` is an `IMP.core._jax_rigid._AllRigidBodies` with:
  - `.quaternion` (n_rb × 4), indexed by **rigid-body index** (position in the model's rigid-body list), not particle index;
  - `.intcoord`, `.lquaternion`, `.bodies` (list of `_RigidBody`), etc.
- A rigid body's translation is `jm['xyz'][rb_particle_index]`. `_RigidBody.get_transformation(jm)` = `Transformation3D(rotation=quaternion[rb_index], translation=jm['xyz'][particle_index])`, the local→global transform (same meaning as C++ `get_reference_frame().get_transformation_to()`).

### 3.3 Rigid-body index lookup (`modules/core/pyext/src/_jax_rigid.py`)

- `_get_rigid_body_indexes(m)` returns the particle indexes of all rigid bodies (contents of the model's rigid-body list container), in rigid-body-index order.
- `_get_rigid_body_index(m, particle_index)` builds `{pi: rbi}` from that list and looks up. `RigidBodyMover._get_jax` passes `self.get_index()` (a `ParticleIndex`).
- **Recommendation:** build your own map once with explicit `int()` conversion so you don't depend on how `ParticleIndex` hashes against whatever `get_contents()` returns:
  ```python
  rb_pis = [int(p) for p in IMP.core._jax_rigid._get_rigid_body_indexes(m)]
  rb_pos = {p: i for i, p in enumerate(rb_pis)}
  ```
  Check in a Python shell that `int(pi)` works on both `ParticleIndex` and the elements of `iface.get_rigid_bodies()` (§5.3).

### 3.4 Quaternion helpers (`modules/algebra/pyext/src/_jax_util.py`)

- `_quaternion_multiply(q1, q2)`: Hamilton product, identical formula to C++ `IMP::algebra::compose` (`Rotation3D.h:491`), **without** canonicalization.
- `_quaternion_to_rotation_matrix(q)` returns the **transpose** of the textbook rotation matrix. Its `[0][1]` entry is `2(q1q2 + q0q3)`, while the textbook (and C++ `Rotation3D::get_rotated_no_cache`) uses `2(q1q2 - q0q3)`. IMP applies it as `v @ M` (`Transformation3DWithMatrix.get_transformed` uses `jnp.vecmat(v, M)`). **So rotating vector `v` by `q` is `v @ _quaternion_to_rotation_matrix(q)`, never `M @ v`.**
- `Transformation3D` (dataclass `rotation`, `translation`) has `get_with_matrix()` and composition via `*` on the `WithMatrix` form, but **no inverse**. Write the inverse yourself.
- `_quaternion_normalize(q)` exists (maps |q| < 1e-3 to identity via `lax.cond`).

### 3.5 C++ quaternion conventions

- `Rotation3D(a,b,c,d)` constructor: if `a < 0`, negates the whole quaternion (`Rotation3D.h:137`). `a == 0` is left as is.
- `compose(a, b)` (`Rotation3D.h:491`) constructs via that constructor, so every composed rotation is canonical.
- `Rotation3D::get_inverse()` = `(v0, -v1, -v2, -v3)` → canonical.
- Hence the C++ pose rotation is canonical (`q0 >= 0`) and the sign of intermediate products does not matter; only the final canonicalization does. In JAX: compute the product chain without caring about signs, then apply `q = where(q[0] < 0, -q, q)` once at the end. This matches C++ exactly, including `q0 == 0` (left unchanged in both).
- Existing test `test/test_quaternion_convention.py` guards this IMP behaviour.

### 3.6 Monte Carlo under JAX (`modules/core/pyext/IMP_core.jax.i`, `modules/core/pyext/src/_jax_util.py`)

- `RigidBodyMover._get_jax` proposes by changing `jm['rigid_bodies'].quaternion[body]` (`_quaternion_multiply(rotation, old)`, not normalized, not canonical) and `jm['xyz'][rb particle]` via `set_transformation_lazy`. Its keys are `['rigid_bodies']`.
- Before scoring, `_get_score_constrained` applies every ScoreState's JAX function in order. That includes `_RigidBodyNormalizeConstraint` (normalizes all RB quaternions) and `_RigidBodyPositionConstraint` (updates member xyz). So inside MC, the quaternion the score sees is normalized but may have either sign.
- After each `optimize()` call (and every `inner_steps` for IMP-side OptimizerStates), `_SyncIMPModel` copies `xyz` and RB quaternions back into the IMP Model. So C++ code that runs between optimize calls (e.g. PMI `get_output`) sees current coordinates.
- `mc._optimize_jax(n)` and `mc._get_jax_optimizer(n)` exist (see `modules/core/test/test_monte_carlo.py:393-425` for usage).

### 3.7 PMI under JAX (`modules/pmi/pyext/src/`)

- `ReplicaExchange(use_jax=True)` (`macros.py:205,366-372,451`) → `MonteCarlo.set_use_jax(steps)` (`samplers.py:121-128`) → `mc._get_jax_optimizer`. JAX is supported only for MC (`samplers.py:289-293` raises for MD).
- Stat output (`output.py:830-850, 929-950`): `get_output()` may return a **dict** (called each time with the synced IMP model) or a **callable** taking `jax_data` (then it can score with JAX). The BBM wrapper's dict form keeps working. `RestraintBase.get_output` returns the callable form using `IMP.pmi.tools.RestraintStatScorer`.
- `modules/pmi/test/test_replica_exchange.py:395-443` is a working example of `ReplicaExchange(use_jax=True)` in a test.

### 3.8 Excluded volume under JAX

PMI `ExcludedVolumeSphere` = `container.PairsRestraint` + `container.ClosePairContainer` + `core.SoftSpherePairScore`. All have JAX support, **but** `ClosePairContainer._get_static_contents` warns `"No JAX support for close pairs, so using all possible pairs; this may be slow."` (`IMP.JAXWarning`) and returns `get_range_indexes()` = all pairs (with pair filters applied). Cost is O(N²) per step. This decides the performance verdict (Phase 6). Tests that build EV under JAX should filter or expect that warning.

### 3.9 Precision

Nothing in IMP sets `jax_enable_x64`, so **JAX runs in float32 by default**. Production BBM parameters are extreme: κ ≈ 427, σ ≈ (0.114, 0.114, 0.383) Å, weight 10. Tests must cover both float64 (tight equality) and float32 (looser, measured tolerance), see §10.

### 3.10 SWIG `.i` file pickup for an out-of-tree module

`tools/build/setup.py:71-83` (`link_swig`) links every `pyext/*.i` file of a module into the build's `swig/` dir and `pyext/swig.i-in` as `IMP_<module>.impl.i`. So creating `pyext/IMP_bbm.jax.i` and adding `%include "IMP_bbm.jax.i"` to `swig.i-in` is enough (same as `modules/example/pyext/swig.i-in:56`). Python files in `pyext/src/` become `IMP.bbm.<name>`. If you add a new `pyext/src/*.py`, CMake may need to be re-run so `Files.cmake` picks it up (`Files.cmake` is gitignored and generated).

---

## 4. Errata for `BBM_review.md` §8 (if you or the user read it)

1. Its `_get_jax` sketch uses `rot = lambda q, v: qmat(q) @ v`. **Wrong:** that applies the inverse rotation (§3.4). Use `v @ qmat(q)`.
2. Its sketch's signature `_get_jax(self, space)` is correct; ignore the stale example module.
3. It says the existing tests cover "the pose math (C++ vs Python)". True, but **only for the fallback (non-rigid-body) path**: `ifc.get_particles_from_pdb` creates no rigid bodies, so `test_RigidInterface.py` and `test_GaussianVMFMixturePairRestraint.py` never set `use_rb_`. The fast path that production uses (and that JAX will copy) has no test of pose or score *values*; `test_quaternion_convention.py::PoseTests` only checks the sign of q0. Phase 1 fixes this.
4. It says EV "already has `_get_jax`". True, but it degrades to all-pairs (§3.8).
5. It says `restraints.py` "silently falls back to non-rigid particles". The current code filters to rigid members (lines 534–539). The fallback path can still be hit if a selection spans **two** rigid bodies (e.g. a molecule split into two RBs). The JAX port must raise in that case (§9.2).
6. It suggests `rbp = int(p)` for particle indexes and `jr._get_rigid_body_index`; prefer the explicit map in §3.3.
7. It doesn't mention float32 (§3.9) or that `_evaluate_jax` doesn't apply ScoreStates (§3.1).

---

## 5. Phase 0: environment, build, baseline

### 5.1 Environment

On the lab machine the user runs modeling as:

```bash
conda activate bbm
module load imp            # a Salilab nightly IMP build, e.g. /salilab/diva1/home/imp/main/<date>/...
~/git/bbm/build/setup_environment.sh python <script>
```

Ask the user which IMP build to use if it isn't obvious. It **must** be a recent `develop` nightly with JAX support (§5.3).

JAX: check `python -c "import jax; print(jax.__version__)"` inside the env. If it's missing, **ask the user before installing** (`pip install jax` for CPU). TensorFlow and JAX in one env can conflict on `numpy`/`ml_dtypes` versions; if `pip` wants to change either, stop and ask.

### 5.2 Release build

The user's existing `~/git/bbm/build` was configured with an **empty `CMAKE_BUILD_TYPE`** (effectively `-O0`, ~30× slower BBM). Make a separate Release build dir; don't touch the old one unless the user says so:

```bash
cmake -S ~/git/bbm -B ~/git/bbm/build-release \
  -DCMAKE_BUILD_TYPE=Release \
  -DIMP_DIR=<IMP cmake dir, e.g. .../lib/release8/cmake/IMP or $CONDA_PREFIX/lib/cmake/IMP> \
  -DPython3_EXECUTABLE=$CONDA_PREFIX/bin/python
make -C ~/git/bbm/build-release -j8
```

(See `utility/build_wynton.sh` for the flags the repo uses on Wynton.) Check that `build-release/` is ignored by git or not accidentally committed. The `.gitignore` doesn't list it; ask the user whether to add `build*/`.

Re-run CMake (not just make) after adding new files under `pyext/src/` or `pyext/*.i`.

### 5.3 Verification checklist (run, paste results into §15)

```bash
cd ~/git/bbm/build-release
./setup_environment.sh python - <<'EOF'
import IMP, IMP.core, IMP.algebra
print("IMP", IMP.get_module_version())
import jax; print("jax", jax.__version__, "x64:", jax.config.jax_enable_x64)
import IMP.jax, IMP._jax_util, IMP.core._jax_rigid, IMP.algebra._jax_util
print("Restraint._get_jax sig:", IMP.Restraint._get_jax.__code__.co_varnames[:2])   # expect ('self', 'space')
print("has _evaluate_jax:", hasattr(IMP.Restraint, "_evaluate_jax"))
print("RestraintSet._get_jax:", hasattr(IMP.RestraintSet, "_get_jax"))
print("RigidBodyMover._get_jax:", hasattr(IMP.core.RigidBodyMover, "_get_jax"))
import inspect, IMP.algebra._jax_util as aj
print(inspect.getsource(aj._quaternion_to_rotation_matrix))   # expect [0][1] = 2.*(v12 + v03)
import IMP.pmi.macros
print("REX use_jax:", "use_jax" in inspect.signature(IMP.pmi.macros.ReplicaExchange.__init__).parameters)
m = IMP.Model(); pi = m.add_particle("p"); print("int(ParticleIndex):", int(pi))
EOF
```

If any import fails or the outputs differ from the expectations in comments, **stop and tell the user**.

### 5.4 Baseline

```bash
cd ~/git/bbm/build-release
ctest --output-on-failure            # or: ctest -R bbm --output-on-failure
```

If ctest isn't wired up, run each test file directly: `./setup_environment.sh python ../test/test_X.py -v`. Find out which works and write the exact command into §15. Record which tests pass, fail or skip *before* any change. Pre-existing failures are not yours to fix; report them.

Check how the IMP test runner runs files (one process per file is expected). This matters because `jax_enable_x64` is process-global (§10.1).

**Commit:** nothing to commit in Phase 0 except updates to §15 of this file (commit it if the user wants this file tracked; ask once).

---

## 6. Phase 1: characterization tests (NO source changes)

Purpose: freeze the current C++ behaviour, especially the rigid-body fast path, so later phases have a trustworthy reference. All tests here must pass against the **unmodified** C++. If one doesn't, that's a finding: stop and report.

### 6.1 Shared fixtures

Put helpers in `test/bbm_testutil.py` (not named `test_*`, so the runner doesn't collect it) and import it with:

```python
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bbm_testutil as tu
```

If the IMP test harness or the standards check objects to a helper module in `test/`, inline the helpers instead and note it in §15.

Helpers to write (TF-free, use `IMP.atom.read_pdb` directly):

```python
def read_ca_coords(pdb, chain):
    """CA coordinates of one chain, as a list of IMP.algebra.Vector3D, in file order."""
    m = IMP.Model()
    h = IMP.atom.read_pdb(pdb, m, IMP.atom.CAlphaPDBSelector())
    ps = IMP.atom.Selection(h, chain_id=chain).get_selected_particles()
    return [IMP.core.XYZ(p).get_coordinates() for p in ps]
```

Confirm that this gives the same particle order and coordinates as `ifc.get_particles_from_pdb(pdb, "A", "B")` at resolution 1 (that function uses `CAlphaPDBSelector` at resolution 1; read its body, `interface_cluster.py:281-353`, to make sure). Write one test asserting they match (this one needs TF; skip it if TF is missing).

```python
def make_rigid_body(m, coords, name):
    """Create one XYZR particle per coordinate, make them one rigid body.
       Returns (rb, member ParticleIndexes in the same order as coords)."""
    pis = []
    for i, c in enumerate(coords):
        p = IMP.Particle(m, f"{name}_{i}")
        IMP.core.XYZR.setup_particle(p, IMP.algebra.Sphere3D(c, 1.0))
        pis.append(p.get_index())
    rb = IMP.core.RigidBody.setup_particle(IMP.Particle(m, name), IMP.core.XYZs([m.get_particle(pi) for pi in pis]))
    return rb, pis

def make_flexible_body(m, coords, name):
    """Same particles but no rigid body (forces the fallback path)."""

def set_frame(m, rb, tr):
    rb.set_reference_frame(IMP.algebra.ReferenceFrame3D(tr)); m.update()

def random_transform(rng, max_t=20.0):
    q = rng.normal(size=4); q /= np.linalg.norm(q)
    return IMP.algebra.Transformation3D(IMP.algebra.Rotation3D(*q),
                                        IMP.algebra.Vector3D(*rng.normal(scale=max_t, size=3)))

def rotation_about_centroid(rb, axis, angle): ...   # returns Transformation3D to compose with rb's frame
```

Reference points: `ifc.ReferencePoints()(ps)` needs TF via the import. For TF-free fixtures, either (a) hard-code the indices it returns for the reference PDB (compute them once with TF, paste them into `bbm_testutil.py` with a comment saying how they were produced, and have one TF-dependent test check that the hard-coded values still match), or (b) use all indices (`set_reference(c0, c1)` without indices). Test both (a) and (b) where noted.

Parameter sets (put them in `bbm_testutil.py`), all as plain Python/NumPy, converted to IMP types when constructing the C++ restraint (`[IMP.algebra.Vector4D(*x) for x in mu_q]` etc.):

| name | K | weights | κ | σ | notes |
|---|---|---|---|---|---|
| `P_MM` | 4 | from `test/input/mm_params.pkl` | 10 | from file | load with `pickle`; **no TF needed** because it's a plain dict |
| `P_TIGHT` | 1 | `[1.0]` | 427 | `[0.114, 0.114, 0.383]` | `mu_q = normalize([0.989, 0.148, 0.006, 0.017])`, `mu_t = [[-0.02, 0.04, 0.05]]`; mimics the user's production PDZ3/PBM params |
| `P_ZEROW` | 3 | `[0.7, 0.3, 0.0]` | 20 | `[1.0, 1.5, 2.0]` | one zero-weight component; means of your choosing |
| `P_180` | 1 | `[1.0]` | 50 | `[1.0, 1.0, 1.0]` | `mu_q = normalize([0.01, 1, 0, 0])` (≈180° about x): stresses the canonicalization discontinuity |
| `P_SMALLK` | 2 | `[0.5, 0.5]` | 0.05 | `[2, 2, 2]` | κ ≤ 0.1 exercises the small-x branch of `safe_log_bessel_i` |
| `P_BIGK` | 1 | `[1.0]` | 1000 | `[0.5, 0.5, 0.5]` | κ ≥ 750 exercises the Hankel branch |

`make_restraint(m, iface_or_ifaces, P, priors=None, beta=None)` builds the C++ restraint with the right constructor (single-interface ctor when given one interface and no priors; ambiguous ctor otherwise).

### 6.2 `test/test_rigid_body_path.py`

All with the 1gp2 PDBs in `test/input/`; references from `1gp2_alpha_beta_model_ref.pdb`.

1. **`test_fast_path_enabled`**: interface on `make_rigid_body` bodies, after `set_reference(...)`: `len(iface.get_rigid_bodies()) == 2`. On `make_flexible_body`: `== 0`. Also: create the RBs *after* `set_reference` and assert `get_rigid_bodies()` is empty (documents the ordering requirement in §1.2).
2. **`test_reference_is_identity`**: bodies built from the reference PDB itself, both with and without reference indices: pose `q ≈ (1,0,0,0)`, `t ≈ 0` (atol 1e-6).
3. **`test_fast_equals_fallback_static`**: for `model_1`, `model_2`, with indices (a) and without (b): fast-path pose == fallback-path pose (two separate models with identical coordinates), atol 1e-9 on all 7 components.
4. **`test_fast_equals_fallback_moving`**: one RB model and one flexible model. 50 random iterations (seeded `np.random.default_rng`): apply a random transform to each RB (`set_frame`), copy the resulting **member** global coordinates into the flexible model's particles, compare poses (atol 1e-8). Include ~10 iterations where body 1's rotation relative to body 0 is within 0.1° of 180°. Skip comparison of `q` (but still compare `t`) when `|q0| < 1e-9` and explain why in a comment (sign ambiguity).
5. **`test_fast_path_matches_stored_scores`**: `P_MM`, RB bodies from `model_1` / `model_2` with reference indices: `-score == TF_LOG_PROBS[i]` from `test_GaussianVMFMixturePairRestraint.py` (`[-18.570402145385742, -18.564451217651367]`, atol 1e-4). This ties the fast path to the TFP-validated numbers.
6. **`test_global_invariance`**: 50 random global transforms `T`, applied to **both** RBs (`new = T * old`): pose and score (`P_MM`, `P_TIGHT`) unchanged (pose atol 1e-8, score rel 1e-9).
7. **`test_known_relative_motions`**: bodies from the reference PDB (pose = identity):
   - translate body 1 by `d` (global) while body 0 is untouched ⇒ `q ≈ identity`; and `t ≈ R_align · d` where `R_align` is the rotation of `A_ * rf0^-1`. Since the body-0 RB frame isn't the identity, just assert `|t| ≈ |d|` (atol 1e-8) and `q ≈ identity`.
   - rotate body 1 by angle θ about its own centroid (axis random) ⇒ `t ≈ 0` and `2*acos(|q0|) ≈ θ` (atol 1e-8), for θ in {0.1, 1.0, 2.5, 3.1} rad.
   These are convention-free checks that catch transposes and inverses.
8. **`test_pose_is_canonical`**: over 100 random relative poses, `q0 >= 0`. (Overlaps with `test_quaternion_convention.py`; keep it short.)

### 6.3 `test/test_restraint_ambiguity.py` (C++ level, no PMI)

Fixture: one body A (chain A of model_1), three copies B1, B2, B3 of chain B, each its own RB, in one model. Place B1 at the model_1 pose (bound), B2 and B3 displaced by random transforms. Interfaces A–B1, A–B2, A–B3.

1. **`test_single_ctor_equals_ambiguous_ctor_with_one_pair`**: single-interface ctor vs ambiguous ctor with `[iface]`, priors `[1.0]`, beta 1 ⇒ identical scores (`assertEqual` or delta 1e-12). For every parameter set.
2. **`test_group_score_formula`**: with single-pair scores `S_c` (from three single-interface restraints) and priors π (try uniform and `[0.5, 0.3, 0.2]`), for β ∈ {0.25, 0.5, 1, 2, 10, 100}: group score == `-(1/β) * logsumexp(log π - β S)` (use `scipy.special.logsumexp` or a NumPy version; rel 1e-10).
3. **`test_beta_limits`**: as β grows, group score → `min_c S_c` (within `(1/β)·log(1/π_min)` bound); group score is monotone in β for fixed poses (check on a sorted β grid). Document the direction you observe.
4. **`test_copy_pair_probabilities`**: `get_copy_pair_probabilities()` sums to 1 (1e-12) and equals `softmax(log π - β S)`; the bound pair (A–B1) has the highest probability.
5. **`test_order_invariance`**: permuting the interface list together with the priors leaves the score unchanged (1e-12).
6. **`test_usage_checks`** (guard with `if IMP.get_check_level() >= IMP.USAGE:`; usage checks are compiled out in "fast" IMP builds): empty interface list, priors length mismatch, non-positive prior, priors not summing to 1, β ≤ 0 each raise `IMP.UsageException` (verify the exception type IMP raises).
7. **`test_far_pose_is_finite`**: body 1 at 1000 Å: score finite, very large, no NaN/inf; for `P_TIGHT` too.
8. **`test_zero_weight_component`**: `P_ZEROW`: score finite; equals a NumPy re-computation of §1.3 formulas (this is the first NumPy reference; full one in Phase 2).
9. **`test_bessel_branches`**: `P_SMALLK` and `P_BIGK` scores finite and match NumPy re-computation using `IMP.bbm.safe_log_bessel_i` for the constant.

For the NumPy recomputations here you need `logconst`. Before Phase 2 there is no getter, so compute it in the test with the §1.3 formula using `IMP.bbm.safe_log_bessel_i(kappa)` (exposed to Python, see `test_safe_log_bessel_i.py`) and `np.log(np.maximum(1e-9, x))` for `safe_log`, and the pose from `iface.get_pose_transform()`.

### 6.4 `test/test_pmi_wrapper.py` (needs TF + PMI)

Build a PMI system with copies. Sketch (verify the PMI API on the installed version; `examples/data/` has `sequences.fa`, `1gp2-alpha.pdb` chain A, `1gp2-beta.pdb` chain B):

```python
m = IMP.Model()
s = IMP.pmi.topology.System(m)
st = s.create_state()
seqs = IMP.pmi.topology.Sequences(os.path.join(DATA, "sequences.fa"))
alpha = st.create_molecule("alpha", seqs["alpha"], chain_id="A")
alpha.add_structure(os.path.join(DATA, "1gp2-alpha.pdb"), chain_id="A")
alpha.add_representation(alpha.get_atomic_residues(), resolutions=[1])
beta = st.create_molecule("beta", seqs["beta"], chain_id="B")
beta.add_structure(os.path.join(DATA, "1gp2-beta.pdb"), chain_id="B")
beta.add_representation(beta.get_atomic_residues(), resolutions=[1])
alpha2 = alpha.create_clone("C"); beta2 = beta.create_clone("D")   # copy index 1
hier = s.build()
dof = IMP.pmi.dof.DegreesOfFreedom(m)
for mol in (alpha, beta, alpha2, beta2):
    dof.create_rigid_body(mol, max_trans=1.0, max_rot=0.05)
```

Only add representation for atomic residues so every bead is a rigid member. Then build a `GaussianVMFMixtureParameters` by hand **from the built copy-0 particles** (no parameterization run):

```python
sel0 = rigid members of alpha copy 0 at resolution 1   (IMP.atom.Selection(hier, molecule="alpha", copy_index=0, resolution=1))
sel1 = same for beta copy 0
params = IMP.bbm.restraints.GaussianVMFMixtureParameters(
    weights=np.array([1.0]), mu_q=np.array([[1., 0, 0, 0]]), kappa=50.0,
    mu_t=np.zeros((1, 3)), sigma=np.array([1.0, 1.0, 1.0]),
    ref_coords_0=np.array([list(IMP.core.XYZ(p).get_coordinates()) for p in sel0]),
    ref_coords_1=...,
    ref_indices_0=ifc.ReferencePoints()(sel0 as XYZR), ref_indices_1=...,
    seq_0=ifc.get_residue_sequence(sel0), seq_1=ifc.get_residue_sequence(sel1),
    resolution=1,
    bead_layout_0=ifc.get_bead_layout(sel0), bead_layout_1=ifc.get_bead_layout(sel1),
    mle_pose=np.array([1., 0, 0, 0, 0, 0, 0]))
```

Check the exact argument types the helpers want by reading `interface_cluster.py` (`ReferencePoints.__call__` line 605, `get_bead_layout` 415, `get_residue_sequence` 463). Note the constructor casts to float32.

Since clones are built on top of the originals, move copy-1 bodies away with `set_frame` before scoring, then place them as each test requires.

Tests:

1. **`test_explicit_unnamed_copies_raises`**: `ambiguity="explicit"` with selection `"alpha"` when there are 2 copies ⇒ `ValueError`.
2. **`test_explicit_named_copies`**: `(1, N, "alpha", 0)` / `(1, M, "beta", 0)` ⇒ 1 restraint, 1 pair; its score equals a hand-built C++ single-interface restraint on the same particles.
3. **`test_group_pairs_single`**: `"single"` ⇒ 1 group with 4 pairs (2×2).
4. **`test_group_pairs_all_hetero_equal`**: `"all"`, 2 alpha × 2 beta ⇒ 2 groups keyed by alpha copies 0, 1 (tie → side 0); each group has the 2 pairs of that alpha copy.
5. **`test_group_pairs_all_hetero_unequal`**: add a third beta copy ⇒ groups keyed by the side with fewer copies (alpha). Then 3 alpha vs 2 beta ⇒ keyed by beta.
6. **`test_group_pairs_homotypic`**: alpha–alpha with 3 copies ⇒ 3 groups; no self-pairs; each copy's group contains all pairs it appears in, in either role.
7. **`test_rs_score_is_weighted_sum`**: for each mode, `wrapper.evaluate()` == `weight * sum(r.unprotected_evaluate(None) for r in wrapper._restraints)` (rel 1e-12), weight ∈ {1, 10}.
8. **`test_get_output_keys`**: single copy ⇒ no `BestCopy` keys; multi-copy ⇒ one `GaussianVMFMixturePairBestCopy_<label>[_key]` per group and probabilities in [0, 1].
9. **`test_missing_mle_pose_raises`**: params without `mle_pose` ⇒ `AttributeError` from `validate()` (documents current behaviour; it's a known wart, don't fix it in this work).

### 6.5 `test/test_incremental.py` (lower priority, but cheap)

With an `IMP.core.MonteCarlo`, `mc.set_score_moved(True)`, `RigidBodyMover`s on 2–4 RBs, scoring function = one BBM restraint (and optionally a trivial second restraint). For 200 steps: `mc.optimize(1)`, then `assertAlmostEqual(mc.get_last_accepted_energy(), sf.evaluate(False), delta=1e-9)`. Check the IMP API names on the installed version (`get_last_accepted_energy`, `set_score_moved`). This protects `do_get_inputs` (rigid bodies listed as inputs for incremental scoring).

### 6.6 Phase 1 exit

- All new tests pass on the unmodified C++. Full suite still passes.
- §15 lists every tolerance chosen and the observed max error.
- Commit: `Add characterization tests for BBM rigid-body path, ambiguity and PMI wrapper` (with the attribution trailer the user's setup requires).

---

## 7. Phase 2 design note: why getters instead of recomputing in Python

The JAX function needs `A_`, `B_`, `cen_local_1_`, `c_ref_`, the rigid-body particle indexes, and all density parameters. These could be recomputed in Python from `get_particles` / `get_reference_*` (Kabsch on internal coordinates), but that duplicates logic and risks subtle mismatches (which particles count, centroid over all vs effective particles). Reading them from the C++ object gives one source of truth, and the same getters let bare C++ users (not just PMI) use JAX.

---

## 8. Phase 2: C++ getters, SWIG, getter tests, NumPy reference

### 8.1 `include/RigidInterface.h` (add to the public section)

```cpp
    //! True if each side is a single rigid body, so the cached path is used
    bool get_use_rigid_bodies() const { return use_rb_; }

    //! Cached Kabsch alignment of body i's internal coordinates onto its
    //! reference coordinates (A for i == 0, B for i == 1)
    /** Only meaningful when get_use_rigid_bodies() is true. */
    algebra::Transformation3D get_cached_alignment(unsigned int i) const {
      IMP_USAGE_CHECK(use_rb_, "No cached alignment: not a rigid-body interface");
      IMP_USAGE_CHECK(i < 2, "Body index must be 0 or 1");
      return i == 0 ? A_ : B_;
    }

    //! Centroid of body 1 particles in body 1's internal coordinates
    algebra::Vector3D get_centroid_local_1() const {
      IMP_USAGE_CHECK(use_rb_, "No cached centroid: not a rigid-body interface");
      return cen_local_1_;
    }

    //! Centroid of the body 1 reference coordinates
    algebra::Vector3D get_reference_centroid() const { return c_ref_; }
```

Return by value (simplest for SWIG). Keep the existing `get_rigid_bodies()`.

### 8.2 `include/GaussianVMFMixturePairRestraint.h` (public section)

```cpp
        //! Copy-pair interfaces scored by this restraint
        bbm::RigidInterfaces get_interfaces() const { return ifaces_; }

        //! Log of the prior of each copy pair
        Floats get_log_priors() const { return log_pi_; }

        //! Inverse temperature of the reduction over copy pairs
        double get_beta() const { return beta_; }

        //! Mixture component weights
        Floats get_component_weights() const { return w_; }

        //! Mean quaternion of each component
        algebra::Vector4Ds get_mu_q() const { return mu_q_; }

        //! Concentration shared by all components
        double get_kappa() const { return kappa_; }

        //! Mean translation of each component
        algebra::Vector3Ds get_mu_t() const { return mu_t_; }

        //! Standard deviations of the translation (one per axis)
        Floats get_sigma() const { return sigma_; }

        //! Log of the normalization constant of the density
        double get_log_constant() const { return logconst_; }
```

Use `get_component_weights`, **not** `get_weights`, to avoid confusion with `Restraint::get_weight()`. If the user prefers other names, ask once before Phase 2 code is written; these names become public API.

No `.cpp` changes are needed. `IMP_SWIG_VALUE(IMP::bbm, RigidInterface, RigidInterfaces)` already exists in `swig.i-in`, so `get_interfaces()` returns a Python list of `RigidInterface`. Run the IMP standards test after this phase; add to `test/standards_exceptions` only if it complains and only with a reason.

### 8.3 `test/test_getters.py`

1. **Parameter round trip**: for each parameter set, every getter returns what was passed (weights, mu_q, kappa, mu_t, sigma at 1e-12 or float32-exact if inputs were float32), `get_beta()` == β, `get_log_priors()` == `log(priors)`.
2. **`get_log_constant`**: equals `safe_log(κ) - 3.5·log 2π - IMP.bbm.safe_log_bessel_i(κ) - Σ safe_log(σ_j)` (1e-12), for every parameter set (covers all 3 Bessel branches). Also equals `log κ - 3.5 log 2π - (log scipy.special.ive(1, κ) + κ) - Σ log σ` to 1e-6 for κ in (0.1, 750) (skip if scipy missing).
3. **Interfaces**: `len(get_interfaces()) == get_number_of_copy_pairs()`, and each returned copy's `get_pose_transform()` equals the original's.
4. **Fast-path flags**: `get_use_rigid_bodies()` True for RB fixture, False for flexible fixture; under usage checks, `get_cached_alignment(0)` on a flexible interface raises.
5. **`test_numpy_pose_reference`**: write a NumPy-only implementation of the fast path from the getters and the RB frames (this becomes the oracle for JAX):

   ```python
   def qmul(a, b):   # Hamilton product, same formula as IMP compose
       ...
   def qconj(q): return q * np.array([1, -1, -1, -1])
   def qrot(q, v):   # textbook: R(q) @ v
       w, x, y, z = q
       R = np.array([[w*w+x*x-y*y-z*z, 2*(x*y-w*z),     2*(x*z+w*y)],
                     [2*(x*y+w*z),     w*w-x*x+y*y-z*z, 2*(y*z-w*x)],
                     [2*(x*z-w*y),     2*(y*z+w*x),     w*w-x*x-y*y+z*z]])
       return R @ v
   def numpy_pose(m, iface):
       rb0, rb1 = iface.get_rigid_bodies()
       f0 = IMP.core.RigidBody(m, rb0).get_reference_frame().get_transformation_to()
       f1 = IMP.core.RigidBody(m, rb1).get_reference_frame().get_transformation_to()
       q0, x0 = np.array(f0.get_rotation().get_quaternion()), np.array(f0.get_translation())
       q1, x1 = ...
       A, B = iface.get_cached_alignment(0), iface.get_cached_alignment(1)
       qA, tA = ...; qB = ...
       cen1 = np.array(iface.get_centroid_local_1()); cref = np.array(iface.get_reference_centroid())
       qa = qmul(qA, qconj(q0)); ta = qrot(qA, qrot(qconj(q0), -x0)) + tA     # A * rf0^-1
       q  = qmul(qB, qconj(qmul(qa, q1)))                                     # rot(B * (tr_align*rf1)^-1)
       if q[0] < 0: q = -q
       c  = qrot(qa, qrot(q1, cen1) + x1) + ta                                # tr_align * (rf1 * cen1)
       return q, c - cref
   ```
   On 100 random relative poses: equals `iface.get_pose_transform()` (atol 1e-10; skip q when |q0| < 1e-9).

   Derivations, so you can check them: the inverse of `(q, x)` is `(q*, -R(q*)x)`; composition `(qa, ta)·(qb, tb) = (qa⊗qb, R(qa)tb + ta)`; the rotation of `B·M⁻¹` is `qB ⊗ qM*`.
6. **`test_numpy_score_reference`**: NumPy implementation of §1.3 (including `+EPS` in the variance, the `safe_log` clip inside `get_log_likelihood`, and `get_log_constant()` from the getter) equals `r.unprotected_evaluate(None)` (rel 1e-12) for every parameter set, single and multi-interface, several β.

Commit: `Add read-only getters to RigidInterface and GaussianVMFMixturePairRestraint`.

---

## 9. Phase 3: JAX implementation

### 9.1 `pyext/src/_jax_util.py` (draft; verify every line against §3 and the NumPy oracle)

```python
"""JAX implementation of the BBM restraint (rigid-body path only)."""

import numpy as np
import jax
import jax.numpy as jnp
from jax.scipy.special import logsumexp

import IMP.core._jax_rigid
from IMP.algebra._jax_util import (_quaternion_multiply,
                                   _quaternion_to_rotation_matrix)

# matches EPS in GaussianVMFMixturePairRestraint.h
_EPS = 1e-9
_CONJ = np.array([1., -1., -1., -1.])


def _rotate(q, v):
    """Rotate v by unit quaternion q. IMP's matrix helper returns the
       transpose of the textbook matrix and is applied as v @ M."""
    return v @ _quaternion_to_rotation_matrix(q)


def get_pose(q0, x0, q1, x1, aq, at, bq, cen1, cref):
    """Pose (q, t) of body 1 relative to body 0; mirrors the rigid-body
       path of RigidInterface::get_pose_transform()"""
    # MC proposals leave quaternions unnormalized until the normalize
    # constraint runs; normalizing here is cheap and keeps us safe
    q0 = q0 / jnp.linalg.norm(q0)
    q1 = q1 / jnp.linalg.norm(q1)
    # tr_align = A * rf0^-1
    qa = _quaternion_multiply(aq, q0 * _CONJ)
    ta = _rotate(aq, _rotate(q0 * _CONJ, -x0)) + at
    # rot = rotation of B * (tr_align * rf1)^-1
    q = _quaternion_multiply(bq, _quaternion_multiply(qa, q1) * _CONJ)
    q = jnp.where(q[0] < 0, -q, q)
    # c_cur = tr_align * (rf1 * cen_local_1)
    c = _rotate(qa, _rotate(q1, cen1) + x1) + ta
    return q, c - cref


def _vec(v):
    return np.array([v[i] for i in range(len(v))], dtype=float)


def get_restraint_score_function(r):
    """Return score(jm) for a GaussianVMFMixturePairRestraint"""
    m = r.get_model()
    ifaces = r.get_interfaces()
    for i, iface in enumerate(ifaces):
        if not iface.get_use_rigid_bodies():
            raise NotImplementedError(
                f"{r.get_name()}: interface {i} is not between two rigid "
                "bodies; only the rigid-body path has a JAX implementation")

    rb_pis = [int(p) for p in IMP.core._jax_rigid._get_rigid_body_indexes(m)]
    rb_pos = {p: i for i, p in enumerate(rb_pis)}

    pis = np.array([[int(p) for p in iface.get_rigid_bodies()]
                    for iface in ifaces])                         # (P, 2)
    rbi = np.array([[rb_pos[p] for p in row] for row in pis])     # (P, 2)

    def tr(iface, i):
        t = iface.get_cached_alignment(i)
        return _vec(t.get_rotation().get_quaternion()), _vec(t.get_translation())

    aq, at = map(np.array, zip(*[tr(f, 0) for f in ifaces]))
    bq, _ = map(np.array, zip(*[tr(f, 1) for f in ifaces]))
    cen1 = np.array([_vec(f.get_centroid_local_1()) for f in ifaces])
    cref = np.array([_vec(f.get_reference_centroid()) for f in ifaces])

    w = np.array(r.get_component_weights(), dtype=float)          # (K,)
    mu_q = np.array([_vec(x) for x in r.get_mu_q()])              # (K, 4)
    mu_t = np.array([_vec(x) for x in r.get_mu_t()])              # (K, 3)
    sigma = np.array(r.get_sigma(), dtype=float)                  # (3,)
    inv_var = 1.0 / (sigma * sigma + _EPS)
    kappa = float(r.get_kappa())
    beta = float(r.get_beta())
    log_pi = np.array(r.get_log_priors(), dtype=float)            # (P,)
    logconst = float(r.get_log_constant())

    pose = jax.vmap(get_pose)

    def score(jm):
        rbs = jm['rigid_bodies']
        q, t = pose(rbs.quaternion[rbi[:, 0]], jm['xyz'][pis[:, 0]],
                    rbs.quaternion[rbi[:, 1]], jm['xyz'][pis[:, 1]],
                    aq, at, bq, cen1, cref)
        y = t[:, None, :] - mu_t[None, :, :]                       # (P, K, 3)
        d = kappa * (q @ mu_q.T) - 0.5 * jnp.sum(y * y * inv_var, axis=-1)
        # same reduction as get_log_likelihood, including its safe_log clip
        dmax = jnp.max(d, axis=1, keepdims=True)
        s = jnp.sum(w * jnp.exp(d - dmax), axis=1)
        L = dmax[:, 0] + jnp.log(jnp.maximum(_EPS, s))             # (P,)
        logprob = logsumexp(log_pi + beta * L) / beta
        return -(logconst + logprob)

    return score
```

Notes:
- `jm['xyz'][rb particle]` is the rigid body's translation (§3.2). Do **not** read member coordinates; BBM's fast path doesn't need them.
- All constants are NumPy float64; JAX downcasts them to float32 unless x64 is enabled. That's expected (§10).
- `jnp.max` inside `score` has a subgradient, fine for `jax.grad`. `jnp.where` for canonicalization has zero-measure nondifferentiability at `q0 = 0`.
- If any interface list is empty, the C++ ctor already refused it.

### 9.2 `pyext/IMP_bbm.jax.i`

```
%extend IMP::bbm::GaussianVMFMixturePairRestraint {
  %pythoncode %{
    def _get_jax(self, space):
        """JAX implementation of this restraint (rigid-body interfaces only).
           The score does not depend on `space`; periodic boundaries are
           not supported."""
        from IMP.bbm import _jax_util
        return self._wrap_jax(_jax_util.get_restraint_score_function(self),
                              keys=['rigid_bodies'])
  %}
}
```

Decide what to do about non-free `space` (e.g. `IMP.jax.PeriodicSpace`): BBM's pose doesn't use minimum-image distances, so in a periodic space the C++ and JAX scores already agree with each other but aren't periodic-aware. Simplest: document it in the docstring (as above). Don't raise, because PMI passes a FreeSpace by default anyway. Mention this to the user in the Phase 3 report.

### 9.3 `pyext/swig.i-in`

Append, after the existing `%include "IMP/bbm/GaussianVMFMixturePairRestraint.h"`:

```
%include "IMP_bbm.jax.i"
```

Re-run CMake and rebuild. Check that `import IMP.bbm` still works **without JAX installed** (the `.jax.i` code imports JAX only inside `_get_jax`; `_jax_util.py` imports JAX at top but is only imported lazily). Test this by running `python -c "import IMP.bbm"` in an env without JAX if one is available, or by temporarily making `import jax` fail (e.g. `python -c "import sys; sys.modules['jax']=None; import IMP.bbm; print('ok')"`).

Commit: `Add JAX implementation of GaussianVMFMixturePairRestraint`.

---

## 10. Phase 4: JAX tests

### 10.1 File split and precision

- `test/test_jax.py`: default float32. Every test decorated `@IMP.test.skipIf(jax is None, "No JAX support")` with the usual `try: import jax except ImportError: jax = None` header (copy the pattern from `~/git/imp/modules/core/test/test_rigid_body_mover.py:1-12`).
- `test/test_jax_x64.py`: at module import, `jax.config.update("jax_enable_x64", True)` **before** creating any JAX array. Same tests, tight tolerances. Keep it a separate file because the flag is process-global (confirm in Phase 0 that the runner uses one process per file).

Tolerances (starting points; measure, then set and document):

| comparison | x64 | float32 |
|---|---|---|
| near-mode poses, score | abs 1e-8 + rel 1e-10 | abs 2e-3, and report observed max |
| far poses (|score| ≫ 1) | rel 1e-10 | rel 1e-5 |
| gradient vs finite difference | rel 1e-5 | not tested |

For float32 near the `P_TIGHT` mode: estimate the error from first principles and compare with what you observe (coordinates ~100 Å carry ~6e-6 Å float32 error; `κ·q·μ` ≈ 427 carries ~3e-5 absolute; `logconst` is ~O(400) and is rounded to float32 once). If the observed float32 error near the mode is above ~1e-2, stop and tell the user: it would mean float32 JAX isn't good enough for production BBM parameters, and it's the user's call whether to require x64.

### 10.2 Sign-ambiguous poses

Near q0 = 0 the canonicalization can flip in one implementation and not the other (float rounding), producing a score difference of ~2κ|q·μ|. In equality tests, skip (and count) poses with `|q0| < 1e-6` (x64) / `< 1e-3` (float32), computed from the NumPy oracle. Assert that the number skipped is small, and that you still have poses within 1° of 180° on both sides of the threshold.

### 10.3 Tests (each in both files unless noted)

1. **`test_single_pair_random_frames`**: RB fixture (model_1 bodies, reference from ref PDB, with indices), 50 random relative poses; `r.evaluate(False)` vs `r._evaluate_jax()`; for `P_MM`, `P_TIGHT`, `P_ZEROW`, `P_SMALLK`, `P_BIGK`.
2. **`test_single_pair_near_mode`**: poses = reference pose + small perturbation (rotation ≤ 0.1 rad, translation N(0, 0.2 Å)); same parameter sets. This is the test that matters for float32: random frames give huge scores where relative tolerance hides errors.
3. **`test_near_180`**: `P_180`, poses at 179.0°–181.0° relative rotation (respecting §10.2).
4. **`test_ambiguous_restraint`**: 1 A × 3 B fixture from §6.3, priors uniform and non-uniform, β ∈ {0.5, 1, 2, 10}.
5. **`test_against_numpy_oracle`**: JAX pose (`jax.vmap(_jax_util.get_pose)` on arrays built from the getters) vs the Phase 2 NumPy `numpy_pose`, component-wise. Catches errors that a score comparison could hide.
6. **`test_global_invariance_jax`**: transform both bodies of the JAX model directly (modify `jm['rigid_bodies'].quaternion` and `jm['xyz']` for the RB particles; quaternion product on the left, translation rotated and shifted), score unchanged. Independent of C++.
7. **`test_restraint_weight`**: `r.set_weight(3.0)`: `_evaluate_jax` == 3 × unweighted (`_wrap_jax` applies it once). And via a `RestraintSet` with weight 2 containing r with weight 3: JAX `rs._get_jax(IMP.jax.FreeSpace).score_func(jm)` == C++ `rs.evaluate(False)`.
8. **`test_scoring_function`**: `IMP.core.RestraintsScoringFunction([r1, r2])._evaluate_jax()` == `sf.evaluate(False)`.
9. **`test_non_rigid_raises`**: flexible fixture ⇒ `_get_jax(IMP.jax.FreeSpace)` raises `NotImplementedError`. Also a fixture where body 0's particles belong to **two** different rigid bodies ⇒ raises.
10. **`test_jit_and_repeat`**: `f = jax.jit(ji.score_func)`; two calls give identical results; changing the IMP model and rebuilding `jm` with `ji.get_jax_model()` gives the new C++ score (no stale constants baked in apart from the static ones).
11. **`test_unnormalized_quaternion_input`**: scale `jm['rigid_bodies'].quaternion` rows by 1.7 and flip the sign of one: score unchanged (the JAX code normalizes; sign doesn't matter after canonicalization).
12. **`test_gradient_finite`** (both files): `jax.grad(score_func)(jm)` has no NaN/inf in `jm['xyz']` and `jm['rigid_bodies'].quaternion` gradients, at near-mode, far, and near-180° poses.
13. **`test_gradient_vs_finite_difference`** (x64 only): for 10 poses, derivative w.r.t. body 1's translation along each axis: JAX `grad` wrt `jm['xyz'][rb1_particle]` vs C++ central difference `(S(x+h) - S(x-h)) / 2h` with `h = 1e-5` Å, moving the RB with `set_frame`. Rotation: directional derivative along a fixed axis via `jax.jvp` of `θ ↦ score(with q1 ← q(θ,axis) ⊗ q1)` vs the C++ central difference. Rel 1e-5. This is the only check of gradients, which C++ can't provide.
14. **`test_monte_carlo_jax`**: model with 2–4 RBs and one or more BBM restraints, `IMP.core.MonteCarlo` with one `RigidBodyMover` per RB (small steps), kT low, start from a perturbed pose. `mc._optimize_jax(2000)` (see `test_monte_carlo.py:393-425`). After it returns (IMP model synced): `r.evaluate(False) ≈ r._evaluate_jax()`, the score decreased versus the start, and the RBs actually moved. This catches reading the wrong arrays (e.g. stale member coords instead of RB state).
15. **`test_monte_carlo_with_ev`** (float32 only): as 14 plus a PMI-free excluded-volume restraint (`IMP.container.ClosePairContainer` + `IMP.core.SoftSpherePairScore` + `IMP.container.PairsRestraint` over all members), expecting/silencing `IMP.JAXWarning`. Smoke test only: it runs and final C++ score == JAX score.
16. **`test_import_without_jax`**: in a subprocess with `sys.modules['jax'] = None`, `import IMP.bbm` succeeds and `_get_jax` raises `ImportError` (not something obscure).

Commit: `Add tests for the JAX implementation of the BBM restraint`.

---

## 11. Phase 5: PMI integration

### 11.1 `test/test_pmi_jax.py` (needs TF, PMI, JAX)

1. **`test_wrapper_rs_jax_equals_cpp`**: PMI 2+2 fixture from §6.4; for `"explicit"` (named copies), `"single"`, `"all"`; weight ∈ {1, 10}: `wrapper.rs._get_jax(IMP.jax.FreeSpace)` score vs `wrapper.evaluate()`.
2. **`test_replica_exchange_use_jax`**: single-copy alpha/beta system built like `examples/modeling.py` but small (resolution 1 only), EV (`IMP.pmi.restraints.stereochemistry.ExcludedVolumeSphere`, resolution 10) + BBM wrapper with the hand-built params. Run
   ```python
   rex = IMP.pmi.macros.ReplicaExchange(
       m, root_hier=hier, monte_carlo_sample_objects=dof.get_movers(),
       output_objects=[ev, bbm], monte_carlo_steps=50, number_of_frames=2,
       number_of_best_scoring_models=0, monte_carlo_temperature=1.0,
       global_output_directory=<tempdir>/, use_jax=True)
   rex.execute_macro()
   ```
   inside `IMP.test.temporary_working_directory()` (or the equivalent helper; check `IMP.test`). Assert: it completes; the stat file contains `GaussianVMFMixturePairScore_<label>`; after the run, BBM C++ score == JAX score on the synced model. Model this on `~/git/imp/modules/pmi/test/test_replica_exchange.py:395-443`.
3. **(Optional, ask the user first)** convert the wrapper's `get_output` to the callable form so stat scores are computed with JAX under `use_jax=True`. It works without this change (§3.7), so only do it if the user wants it. If done, keep `BestCopy` outputs computed from C++ (`get_copy_pair_probabilities`), and keep the non-JAX output byte-identical.

Commit: `Add PMI ReplicaExchange(use_jax=True) test for BBM`.

---

## 12. Phase 6: benchmarks (report to the user; don't commit results as tests)

Write `utility/bench_jax.py` (the repo's `.gitignore` ignores a top-level `benchmark/` directory, so don't put it there). Measure, on the lab machine, CPU (and GPU if available):

1. C++ `r.evaluate(False)` vs `jax.jit(score_func)(jm)` with `.block_until_ready()` (exclude compile time; report it separately), for P = 1, 6, 36 interfaces.
2. Same for `jax.jit(jax.grad(score_func))`.
3. Per-MC-step cost of the user's real system (or `examples/modeling.py` scaled up with copies), three variants:
   a. C++ Release, EV + BBM;
   b. JAX, EV only (doable even before this port);
   c. JAX, EV + BBM.
   Use `ReplicaExchange` with a fixed number of frames and time per frame, or `mc.optimize` vs `mc._optimize_jax` with the same step count.

Report a table to the user with hardware, IMP build, JAX version, x64 flag. State plainly whether `use_jax=True` is faster or slower than the C++ Release build for their system, and why (expected cause if slower: EV all-pairs, §3.8).

---

## 13. Out of scope (do not do without asking)

These were identified earlier. Listed so you don't wander into them, and so you can mention them to the user if relevant:

- Ambiguity semantics: `"all"` lets copies share partners and leaves unused copies unrestrained. Proposed fixes: a "both sides saturated" grouping, or an exact assignment marginal (log-permanent DP, O(n·2ⁿ)) with an optional "unbound" state. If ever done, implement in C++ **and** JAX together, with equality tests.
- Antipodally symmetric density (`log cosh(κ q·μ)` or `logaddexp(κq·μ, -κq·μ)` with matching normalization) to remove the 2κ discontinuity near 180°.
- C++ derivatives, or an `IMP_USAGE_CHECK(!accum, ...)` / warning when derivatives are requested.
- Splitting `interface_cluster.py` so the restraint path doesn't import TensorFlow.
- Keeping parameters in float64 instead of float32 (`TF_DTYPE`) on the restraint path.
- σ/κ floors in parameterization; `CMakeLists.txt` defaulting to Release; `validate()` using `assert` and failing on `mle_pose=None`; the "GEM" M-step that's actually plain gradient ascent; sorted globbing of reference structures; README docs of `ambiguity` and `beta` beyond what Phase 7 adds.
- Replacing TensorFlow parameterization with JAX (the JAX density from this work could be reused).

---

## 14. Phase 7: documentation

Add a short "JAX support" section to `README.md`:

- what's supported (rigid-body interfaces; all ambiguity modes, since they're built from the same C++ restraint); what raises (`NotImplementedError` for non-rigid interfaces);
- that JAX defaults to float32 and what the measured float32 error was for production-like parameters; how to enable x64;
- that under `use_jax=True`, excluded volume scores all pairs, with the Phase 6 numbers;
- a minimal example: `r._evaluate_jax()` and `ReplicaExchange(..., use_jax=True)`.

Also fill in the empty `@param beta` docstring in `restraints.py` (line 465) with one sentence: "Inverse temperature of the soft-OR over copy pairs: 1 gives the mixture marginal; large values approach a hard max." That's documentation only, not a semantic change.

Commit: `Document JAX support for BBM`.

---

## 15. Progress log (agent: keep this updated)

Environment and commands:

- **Current env (from 2026-10-08, user's request): `bbm_jax`** = clone of `impjax` (same 189 pip packages) + tensorflow 2.21.0, tensorflow-probability 0.25.0, tf_keras 2.21.0 (`pip check` clean; only change vs impjax: h5py 3.16 -> 3.14, required by TF). IMP `bf4cc9f52d` rebuilt from a fresh clone in `~/git/imp_bbm_jax/{src,build}` and installed into the env (`conda activate bbm_jax` first, so conda's compiler flags apply; `-DCMAKE_INSTALL_LIBDIR=lib`; `-DIMP_DISABLED_MODULES=npctransport:spatiotemporal`). Same module set as impjax. BBM build: `build-release/` (`conda activate bbm_jax; cmake -S . -B build-release -DCMAKE_BUILD_TYPE=Release -DIMP_DIR=$CONDA_PREFIX/lib/cmake/IMP -DCMAKE_PREFIX_PATH=$CONDA_PREFIX -DPython3_EXECUTABLE=$CONDA_PREFIX/bin/python`). Run tests: `conda activate bbm_jax; cd build-release && ctest` or `./setup_environment.sh python ../test/X.py`. Baseline in bbm_jax: all pass except `test_GaussianVMFMixturePairRestraint.py` (pre-existing: passes, ~9 s, over the 5 s CHEAP ctest timeout) and the stray `best.scores.rex.py`.
- Earlier (Phase 0) notes below refer to `impjax`.

- IMP build used: the `impjax` conda env's own IMP, version `develop-bf4cc9f52d` (same commit this plan was written against), usage checks on (`IMP.get_check_level() == IMP.USAGE`). The user's old `build/` uses `imp/2.25.0` (= `/salilab/diva1/home/imp/main/20260731-300a00b2a5`) with the `bbm` env; `imp/last_ok_build` points to `develop/20261008-ef7183ce54` (not used).
- JAX version / x64 default: jax 0.6.0 in `impjax`, `jax_enable_x64 = False`. `impjax` has **no TensorFlow**; `bbm` env has TF 2.21 but **no JAX**.
- Build dir and configure command: `build-release/` (untracked), configured with
  `PATH=$E/bin:$PATH cmake -S . -B build-release -DCMAKE_BUILD_TYPE=Release -DIMP_DIR=$E/lib/cmake/IMP -DCMAKE_PREFIX_PATH=$E -DCMAKE_INCLUDE_PATH=$E/include -DCMAKE_LIBRARY_PATH=$E/lib -DPython3_EXECUTABLE=$E/bin/python -DCMAKE_CXX_COMPILER=$E/bin/x86_64-conda-linux-gnu-g++` with `E=~/miniforge3/envs/impjax`; then `make -C build-release -j8`.
- How to run one test file: `cd build-release && PATH=$E/bin:$PATH ./setup_environment.sh python ../test/test_X.py` (TF tests: `module load imp/2.25.0; cd build && ./setup_environment.sh ~/miniforge3/envs/bbm/bin/python ../test/test_X.py`).
- How to run the full suite: `cd build-release && PATH=$E/bin:$PATH ctest`. One process per file (good for x64).
- Phase 0 baseline:
  - `bbm` env + `build/` (IMP 2.25.0): 7/9 pass. Fails: `test_GaussianVMFMixturePairRestraint.py` (passes when run directly in 5.7 s; ctest CHEAP timeout is 5 s and the TF import alone is slow), `best.scores.rex.py` (a stray output file in git-ignored `examples/outputs/` that the example glob picks up; `NameError`).
  - `impjax` + `build-release/`: 4/9 pass; the 5 failures are all `ModuleNotFoundError: tensorflow`.

Checklist:

- [x] Phase 0: verification checklist (§5.3) passes; baseline recorded
- [x] Phase 1: `bbm_testutil.py` fixtures (+ CA-reading equivalence test, in `test_pmi_wrapper.py::ReferenceIndexTests`, needs TF)
- [x] Phase 1: `test_rigid_body_path.py` (8 tests)
- [x] Phase 1: `test_restraint_ambiguity.py` (10 tests)
- [x] Phase 1: `medium_test_pmi_wrapper.py` (10 tests; renamed from test_ because with TF it takes ~9 s, over the 5 s CHEAP timeout)
- [x] Phase 1: `test_incremental.py` (2 tests)
- [x] Phase 1 committed (c16d5bf, branch jax_bbm)
- [x] Phase 2: getter names confirmed with user (defaults kept)
- [x] Phase 2: getters + SWIG; standards test passes
- [x] Phase 2: `test_getters.py` incl. NumPy pose and score oracles
- [x] Phase 2 committed (7bc044f)
- [x] Phase 3: `_jax_util.py`, `IMP_bbm.jax.i`, `swig.i-in` include; `import IMP.bbm` works without JAX (checked with sys.modules["jax"]=None)
- [x] Phase 3 committed
- [x] Phase 4: `expensive_test_jax.py` (float32, 15 tests), `expensive_test_jax_x64.py` (14 tests); shared bodies in `bbm_jaxtests.py`. Named expensive_ because each takes 16-18 s on CPU, ~30-40 s on GPU (JIT compiles), over the 15 s MEDIUM timeout
- [x] Phase 4: float32 error near the mode measured: max 4.2e-4 absolute (GPU), 2.9e-4 (CPU), over P_MM/P_TIGHT/P_ZEROW/P_SMALLK/P_BIGK centred on the model_1 pose (well under the 1e-2 stop threshold)
- [x] Phase 4 committed
- [x] Phase 5: `expensive_test_pmi_jax.py` (wrapper RestraintSet JAX == C++ for explicit/single/all x weight 1/10; ReplicaExchange(use_jax=True) with EV + BBM runs, stat file has the BBM score, C++ == JAX afterwards). Optional callable get_output (§11.1 item 3) not done: needs the user's OK
- [x] Phase 5 committed
- [x] Phase 6: benchmark table reported to user (2026-10-08). Script NOT committed (user's decision); kept at `~/git/bbm_jax_bench/bench_jax.py` (modes eval|mc|scale; run from build-release with setup_environment.sh in bbm_jax). Hardware: Intel Xeon w7-3455 (48 CPUs), NVIDIA RTX A4000 16 GB; JAX 0.6.0 float32; IMP develop-bf4cc9f52d; BBM Release build.
  - One evaluation (C++ `r.evaluate(False)` vs `jax.jit(score)`; excludes compile 0.2-0.7 s): 1 / 6 / 36 copy pairs: C++ 4.8 / 14 / 67 us; JAX CPU 7.5 / 22 / 54 us; JAX GPU 42 / 54 / 81 us. jit(grad) CPU 74-87 us, GPU 91-98 us (C++ has no gradient).
  - Per MC step, 2 copies each of 1gp2 alpha/beta at CA level (1386 beads, 4 rigid bodies, 4 BBM copy pairs), excluded volume via ClosePairContainer + SoftSphere (C++) / all pairs (JAX): C++ EV+BBM 0.83 ms (score_moved does not help: 0.85 ms); JAX CPU 0.38 ms; JAX GPU 0.22 ms. BBM alone: C++ 0.009 ms, JAX CPU 0.067 ms, GPU 0.14 ms (JAX per-step overhead).
  - Scaling (EV + BBM, ms/step, C++ / JAX CPU / JAX GPU): 1386 beads 0.77 / 0.38 / 0.23; 2772: 1.70 / 1.00 / 0.53; 5544: 3.10 / 6.29 / 1.50; 8316: 4.25 / 14.5 / 2.90. JAX-CPU loses above ~3-4k beads (all-pairs EV, O(N^2)); JAX-GPU still ahead at 8.3k beads but the gap closes.
- [x] Phase 7: README "JAX support" section + `@param beta` docstring (only that hunk staged; the user's uncommitted restraints.py edits left unstaged)
- [x] Phase 7 committed
- [x] Asked user about pushing / PR: not requested as of 2026-10-08. Do NOT push or open a PR unless the user asks.
- [x] LaTeX explainer (user's request, last step): `~/git/bbm_jax_docs/bbm_jax_port.pdf` (+ `.tex`, template `.tex.in`, `make_tex.py` inserts code verbatim from the jax_bbm branch; rebuild with `python3 make_tex.py && pdflatex bbm_jax_port.tex` twice). Outside the repo, not committed.

State at hand-off (2026-10-08): all phases 0-7 done and committed on `jax_bbm` (c16d5bf..f29847f + this log update). Full ctest in bbm_jax: everything passes except the two pre-existing failures (test_GaussianVMFMixturePairRestraint.py 5 s CHEAP timeout; stray examples/outputs/best.scores.rex.py). Skipped by decision: optional callable `get_output` (§11.1 item 3). User's uncommitted `pyext/src/restraints.py` edit is still unstaged — never stage it.

Tolerances chosen (test → tolerance → observed max error → reason):

- `test_rigid_body_path` static fast vs fallback → 1e-9 abs → 2.8e-13 → same pose, different op order.
- `test_rigid_body_path` moving fast vs fallback → 1e-8 abs → q 6.0e-14, t 5.7e-12 → as above, coordinates up to ~100 Å.
- `test_rigid_body_path` global invariance → pose 1e-8 abs, score 1e-9 rel → pose 4.4e-13, score 1.7e-13 rel.
- `test_rigid_body_path` stored TFP scores → 1e-4 abs → (same as the existing test; float32 TFP reference).
- `test_restraint_ambiguity` group-score closed form → 1e-10 rel; NumPy re-computation → 1e-12 rel → 0 observed for single pairs.
- `test_incremental` MC energy vs re-score → 1e-9 rel.
- JAX float32: random poses 2e-5 rel (obs 4.4e-6); near mode 2e-3 abs (obs 4.2e-4; estimate from coordinate rounding x Gaussian slope ~2e-4); pose q 2e-6 (obs 2.2e-7), t 2e-4 A (obs 2.6e-5). Sign-ambiguous poses skipped for |q0| < 1e-3.
- JAX float64: random 1e-10 rel (obs 1e-14); near mode 1e-8 abs (obs 6.8e-13); pose q 1e-10 (obs 4.4e-16), t 1e-8 A (obs 4.3e-14); gradient vs C++ central difference (h = 1e-5) 1e-5 rel. |q0| < 1e-6 skipped.

Findings / surprises to report to the user:

- The working tree has an uncommitted change to `pyext/src/restraints.py` (user's): a copy with no rigid members now falls back to *all* its particles instead of being filtered to rigid members. Such an interface takes the C++ fallback path, so the JAX port will raise `NotImplementedError` for it.
- `RigidInterface::set_reference` appends to `eff_*` and `ref_indices_*` without clearing them, so calling it twice on one interface accumulates. Not hit by current code; not fixed (out of scope).
- No conda env has both TF and JAX (see above).
- JAX on this machine defaults to the GPU. Two JAX processes at once (ctest -j) fail with "Failed to initialize BLAS support" because each preallocates GPU memory; the JAX test files set XLA_PYTHON_CLIENT_PREALLOCATE=false (setdefault). XLA's GPU autotuner also prints "Results do not match the reference" warnings for some matrix kernels during MC; results still match C++.
- The IMP test runner collects every `.py` in `test/`, so `bbm_testutil.py` shows up as a (trivially passing) test.
