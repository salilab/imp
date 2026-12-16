"""@namespace IMP.bbm._jax_util
   JAX implementation of GaussianVMFMixturePairRestraint (with or without
   the plateaued well) and of GaussianVMFMixtureGrooveRestraint.

   Only the rigid-body path of RigidInterface::get_pose_transform() is
   implemented. Each step mirrors a line of the C++ code; the constants
   (cached alignments, centroids, mixture parameters, normalization) are
   read once from the C++ objects through their getters.
"""

import numpy as np
import jax
import jax.numpy as jnp
from jax.scipy.special import logsumexp

import IMP.core._jax_rigid
try:
    from IMP.algebra.jax import (_quaternion_multiply,
                                 _quaternion_to_rotation_matrix)
except ImportError:
    # IMP before October 2026 named this module IMP.algebra._jax_util
    from IMP.algebra._jax_util import (_quaternion_multiply,
                                       _quaternion_to_rotation_matrix)

# matches EPS in GaussianVMFMixturePairRestraint.h
_EPS = 1e-9

# multiply a quaternion by this to get its conjugate (= inverse rotation)
_CONJ = np.array([1., -1., -1., -1.])


def _rotate(q, v):
    """Rotate v by unit quaternion q. IMP's matrix helper returns the
       transpose of the textbook matrix, so it is applied as v @ M."""
    return v @ _quaternion_to_rotation_matrix(q)


def get_pose(q0, x0, q1, x1, aq, at, bq, cen1, cref):
    """Pose (q, t) of body 1 relative to body 0; mirrors the rigid-body
       path of RigidInterface::get_pose_transform().
       (q0, x0) and (q1, x1) are the rigid-body frames (local -> global),
       (aq, at) is the cached alignment A, bq the rotation of B."""
    # Monte Carlo proposals can leave quaternions unnormalized
    q0 = q0 / jnp.linalg.norm(q0)
    q1 = q1 / jnp.linalg.norm(q1)
    # tr_align = A * rf0^-1, using (q, x)^-1 = (q*, -R(q*) x)
    qa = _quaternion_multiply(aq, q0 * _CONJ)
    ta = _rotate(aq, _rotate(q0 * _CONJ, -x0)) + at
    # rot = rotation of B * (tr_align * rf1)^-1
    q = _quaternion_multiply(bq, _quaternion_multiply(qa, q1) * _CONJ)
    # IMP keeps quaternions with q[0] >= 0 (see test_quaternion_convention)
    q = jnp.where(q[0] < 0, -q, q)
    # c_cur = tr_align * (rf1 * cen_local_1)
    c = _rotate(qa, _rotate(q1, cen1) + x1) + ta
    return q, c - cref


def _vec(v):
    return np.array(list(v), dtype=float)


def _log_cosh(x):
    """log(cosh(x)) without overflow, as log_cosh() in the C++ header"""
    ax = jnp.abs(x)
    return ax + jnp.log1p(jnp.exp(-2.0 * ax)) - jnp.log(2.0)


def _get_log_likelihood_function(r):
    """Return L(jm), the log mixture density of every copy pair of a
       GaussianVMFMixturePairRestraint (get_log_likelihood() in C++)"""
    m = r.get_model()
    ifaces = r.get_interfaces()
    for i, iface in enumerate(ifaces):
        if not iface.get_use_rigid_bodies():
            raise NotImplementedError(
                f"{r.get_name()}: copy pair {i} is not between two rigid "
                "bodies; only the rigid-body path has a JAX implementation")

    # position of each rigid body in jm['rigid_bodies'].quaternion
    rb_pis = [int(p) for p in IMP.core._jax_rigid._get_rigid_body_indexes(m)]
    rb_pos = {p: i for i, p in enumerate(rb_pis)}

    # per copy pair: particle index and rigid-body index of both bodies
    pis = np.array([[int(p) for p in f.get_rigid_bodies()] for f in ifaces])
    rbi = np.array([[rb_pos[p] for p in row] for row in pis])

    # per copy pair: constants cached by RigidInterface
    a = [f.get_cached_alignment(0) for f in ifaces]
    aq = np.array([_vec(t.get_rotation().get_quaternion()) for t in a])
    at = np.array([_vec(t.get_translation()) for t in a])
    bq = np.array([_vec(f.get_cached_alignment(1).get_rotation()
                        .get_quaternion()) for f in ifaces])
    cen1 = np.array([_vec(f.get_centroid_local_1()) for f in ifaces])
    cref = np.array([_vec(f.get_reference_centroid()) for f in ifaces])

    # mixture parameters
    w = np.array(r.get_component_weights(), dtype=float)       # (K,)
    mu_q = np.array([_vec(x) for x in r.get_mu_q()])            # (K, 4)
    mu_t = np.array([_vec(x) for x in r.get_mu_t()])            # (K, 3)
    sigma = np.array(r.get_sigma(), dtype=float)               # (3,)
    inv_var = 1.0 / (sigma * sigma + _EPS)
    kappa = r.get_kappa()

    # get_pose for all copy pairs at once
    pose = jax.vmap(get_pose)

    def log_likelihood(jm):
        rbs = jm['rigid_bodies']
        q, t = pose(rbs.quaternion[rbi[:, 0]], jm['xyz'][pis[:, 0]],
                    rbs.quaternion[rbi[:, 1]], jm['xyz'][pis[:, 1]],
                    aq, at, bq, cen1, cref)
        # get_distance_measure for every (copy pair, component)
        y = t[:, None, :] - mu_t[None, :, :]                    # (P, K, 3)
        # q . mu_q written out elementwise rather than as q @ mu_q.T: on
        # GPU, a float32 matrix product with 31 or more rows is rounded to
        # TF32 (salilab/imp#1129), an error of ~4e-4 that kappa amplifies
        qmu = jnp.sum(q[:, None, :] * mu_q[None, :, :], axis=-1)  # (P, K)
        # antipodally symmetric rotational term: 0.5 vMF(mu) + 0.5 vMF(-mu)
        # is cosh(kappa q.mu) up to the normalizer, so q and -q score alike
        d = _log_cosh(kappa * qmu) - 0.5 * jnp.sum(y * y * inv_var, axis=-1)
        # get_log_likelihood, including its safe_log clip
        dmax = jnp.max(d, axis=1)
        s = jnp.sum(w * jnp.exp(d - dmax[:, None]), axis=1)
        return dmax + jnp.log(jnp.maximum(_EPS, s))              # (P,)

    return log_likelihood


def plateaued_well_energy(delta, depth, tail_fraction):
    """get_plateaued_well_energy() of the C++ header, for an excess delta
       over the best pose. Safe under jax.grad: the exponent of the unused
       tail branch is clamped, so it never overflows (0 * inf = NaN in the
       gradient of jnp.where)."""
    d = jnp.maximum(delta, 0.0)
    dt = tail_fraction * depth
    a = depth - dt
    excess = jnp.maximum(d - dt, 0.0)
    return jnp.where(d <= dt, -depth + d, -a * jnp.exp(-excess / a))


def _get_well_energy_function(r):
    """Return E(jm), the plateaued-well energy of every copy pair of a
       GaussianVMFMixturePairRestraint with a well (get_well_energies())"""
    if not r.get_has_well():
        raise ValueError(f"{r.get_name()} has no well")
    log_likelihood = _get_log_likelihood_function(r)
    log_peak = r.get_log_peak()
    depth = r.get_well_depth()
    tail_fraction = r.get_tail_fraction()

    def energies(jm):
        return plateaued_well_energy(log_peak - log_likelihood(jm), depth,
                                     tail_fraction)

    return energies


def get_restraint_score_function(r):
    """Return score(jm) for a GaussianVMFMixturePairRestraint"""
    beta = r.get_beta()
    log_pi = np.array(r.get_log_priors(), dtype=float)          # (P,)

    if r.get_has_well():
        # the well replaces log p_c by -E_c, and its energies are already
        # relative to the unbound state (no normalizing constant)
        energies = _get_well_energy_function(r)

        def well_score(jm):
            return -logsumexp(log_pi - beta * energies(jm)) / beta

        return well_score

    log_likelihood = _get_log_likelihood_function(r)
    logconst = r.get_log_constant()

    def score(jm):
        # unprotected_evaluate
        logprob = logsumexp(log_pi + beta * log_likelihood(jm)) / beta
        return -(logconst + logprob)

    return score


# matches BBM_GROOVE_DEEP in GaussianVMFMixtureGrooveRestraint.h
_GROOVE_DEEP = 30.0


def get_groove_score_function(r):
    """Return score(jm) for a GaussianVMFMixtureGrooveRestraint: minus the
       sum over grooves of log Z_g, Z_g = 1 + sum_c (e^u_c - 1), u_c = -E_c,
       with the two regimes of get_log_partitions() in C++"""
    pairs = list(r.get_pair_restraints())
    energy_fns = [_get_well_energy_function(p) for p in pairs]
    groove = np.array(r.get_groove_indices(), dtype=int)         # (C,)
    n = r.get_number_of_grooves()
    # candidates per groove
    count = np.bincount(groove, minlength=n).astype(float)

    def score(jm):
        e = jnp.concatenate([f(jm) for f in energy_fns])          # (C,)
        u = jnp.maximum(-e, 0.0)
        top = jnp.zeros(n).at[groove].max(-e)
        # shallow: log1p(sum expm1(u)); u is clamped where unused, so that
        # expm1 neither overflows nor gives an infinite gradient
        u_shallow = jnp.minimum(u, _GROOVE_DEEP)
        w_shallow = jnp.zeros(n).at[groove].add(jnp.expm1(u_shallow))
        log_z_shallow = jnp.log1p(w_shallow)
        # deep: top + log(sum e^(u - top) + (1 - m) e^-top)
        w_deep = jnp.zeros(n).at[groove].add(jnp.exp(u - top[groove]))
        log_z_deep = top + jnp.log(w_deep + (1.0 - count) * jnp.exp(-top))
        log_z = jnp.where(top < _GROOVE_DEEP, log_z_shallow, log_z_deep)
        return -jnp.sum(log_z)

    return score
