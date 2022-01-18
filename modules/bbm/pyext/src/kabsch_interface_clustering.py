import os
import glob
import tqdm
import numpy as np
import matplotlib.pyplot as plt
from collections import OrderedDict
from sklearn.cluster import KMeans, DBSCAN

import IMP
import IMP.atom
import IMP.core
import IMP.bbm
import IMP.bbm.util as util

import tensorflow as tf
import tensorflow_riemopt as riemopt
import tensorflow_probability as tfp
tfd = tfp.distributions
tfb = tfp.bijectors

from Bio.PDB import PDBParser, PDBIO, Structure

tf.get_logger().setLevel("FATAL")
tf.autograph.set_verbosity(1)

DTYPE = np.float32
ITYPE = np.int32

EPS = IMP.bbm.EPS
LR = 1e-3
LRQ = 1e-3
TOL = 1e-3
CHECK_TOL = 1e-5

KAPPA_MIN = IMP.bbm.BESSEL_I_XMIN
KAPPA_MAX = IMP.bbm.BESSEL_I_XMAX

SIGMA_MIN = 0.1
SIGMA_MAX = 100.0


def _get_pose_distance_components_numpy(pose1, pose2):
    dq = max(EPS, 1 - abs(np.dot(pose1[:4], pose2[:4])))
    dt = np.linalg.norm(pose1[4:]-pose2[4:])
    return dq, dt

@tf.function
def _get_nearest_pose(poses, mu_q, mu_t, idx=0):
    dq = 1.0 - tf.math.abs(tf.tensordot(poses[:, :4], mu_q[idx], axes=1))
    dt = tf.norm(poses[:, 4:] - mu_t[idx], axis=1)
    i = tf.math.argmin(dq/tf.math.reduce_mean(dq) + dt/tf.math.reduce_mean(dt))
    return poses[i]


class Dataset:
    def __init__(self, chains=["A", "B"]):
        assert len(chains) == 2
        self.chains = chains
        self.pdb_files = []
        
        self._reference_pdb_file = None
        self._reference_coords = None
        self._reference_indices = None

    def make_from(self, pdb_dir):
        # get pdb files
        self.pdb_files = glob.glob(os.path.join(pdb_dir, "*.pdb"))

        # reference coords and indices
        self._set_reference()

        # run through the dataset and get poses
        poses = []
        for i in tqdm.trange(len(self.pdb_files)):
            fn = self.pdb_files[i]
            poses.append(self._get_pose(fn))
        
        return np.array(poses)

    def set_reference(self, ref_pdb_file=None):
        if ref_pdb_file is not None:
            self._reference_pdb_file = ref_pdb_file
    
    def get_reference(self):
        out = {"pdb_file": self._reference_pdb_file,
               "coords": self._reference_coords,
               "indices": self._reference_indices}        
        return out

    def _set_reference(self):
        if self._reference_pdb_file is None:
            self._reference_pdb_file = self.pdb_files[0]
        m, _, ps = util.get_particles_from_pdb(self._reference_pdb_file,
                                            self.chains)
        
        coords_0 = [p.get_coordinates() for p in ps[0]]
        coords_1 = [p.get_coordinates() for p in ps[1]]
        self._reference_coords = [coords_0, coords_1]
        
        kp = util.KabschPoints()
        indices_0 = kp.get_indices(ps[0])
        indices_1 = kp.get_indices(ps[1])
        
        self._reference_indices = [indices_0, indices_1]

    def _get_pose(self, pdb_file):
        m, _, ps = util.get_particles_from_pdb(pdb_file, self.chains)
        iface = IMP.bbm.KabschRigidInterface3D(m, *ps)
        iface.set_reference(*self._reference_coords, 
                            *self._reference_indices)    
        tr = iface.get_pose_transform()
        q = tr.get_rotation().get_quaternion()
        t = tr.get_translation()
        return [*q, *t]


class GaussianVonMisesFisherMixture(tf.Module):
    def __init__(self, num_components=1):
        self.num_components = num_components
        self._initialized = False
        
    def init_random(self):
        params = {}
        # weights
        params["weights"] = np.ones(self.num_components) / self.num_components
        
        # rotation
        params["mu_q"] = np.array([x / np.linalg.norm(x)
                                  for x in np.random.random((self.num_components, 4))])
        params["kappa"] = np.random.random()
        
        # translation
        params["mu_t"] = np.random.random((self.num_components, 3))
        params["sigma"] = np.random.random(3)
        
        self._init_method = "random"
        self.init_dict(params)
    

    def init_kmeans(self, data, **kwargs):
        print("\nInitialization using K-Means clustering with %d clusters" % \
            self.num_components)
        
        params = {}
        
        # weights
        params["weights"] = np.ones(self.num_components) / self.num_components
        
        # K-Means clustering of rotation
        q = data[:, :4]
        km_q = KMeans(n_clusters=self.num_components, **kwargs).fit(q)
        
        print("Quaternions:")
        km_q_sizes, _ = self._get_clustering_statistics(km_q)
        for i, s in enumerate(km_q_sizes):
            print("cluster %d, cluster size %d, fraction : %2.2f %%" % \
                (i, s, 100.0 * s / len(data)))
        
        params["mu_q"] = np.array([x/np.linalg.norm(x) 
                                for x in km_q.cluster_centers_])

        kappas = np.zeros(self.num_components)
        km_q_clustered_data = {i: [] for i in range(self.num_components)}
        for ii, i in enumerate(km_q.labels_):
            km_q_clustered_data[i].append(q[ii])

        for i in range(self.num_components):
            x = np.array(km_q_clustered_data[i])
            # kappa_q approximation: https://en.wikipedia.org/wiki/Von_Mises%E2%80%93Fisher_distribution
            Rbar = np.linalg.norm(np.mean(x, axis=0))
            kappas[i] = Rbar * (4.0-Rbar**2) / (1-Rbar**2)
        params["kappa"] = np.min(kappas)

        # K-Means clustering of translation
        t = data[:, 4:]
        km_t = KMeans(n_clusters=self.num_components, **kwargs).fit(t)

        print("\nTranslation vectors:")
        km_t_sizes, _ = self._get_clustering_statistics(km_t)
        for i, s in enumerate(km_t_sizes):
            print("cluster %d, size %d [%2.2f %%]" % \
                (i, s, 100.0 * s / len(data)))

        params["mu_t"] = km_t.cluster_centers_

        sigmas = np.zeros([self.num_components, 3])
        km_t_clustered_data = {i: [] for i in range(self.num_components)}
        for ii, i in enumerate(km_t.labels_):
            km_t_clustered_data[i].append(t[ii])

        for i in range(self.num_components):
            x = np.array(km_t_clustered_data[i])
            sigmas[i] = np.std(x, axis=0, ddof=1)
        params["sigma"] = np.max(sigmas, axis=0)
        
        self._init_method = "kmeans"
        self.init_dict(params)
    

    def init_dbscan(self, data, **kwargs):
        print("\nInitialization using DBCAN clustering")
        data = data
        params = {}

        print("Computing inter-pose distance matrix...")
        # get distance matrix
        n = data.shape[0]
        dt_mat = np.zeros([n, n])
        dq_mat = np.zeros([n, n])
        
        for i in range(n-1):
            for j in range(i+1, n):
                dq, dt = _get_pose_distance_components_numpy(data[i], data[j])
                dt_mat[i,j] = dt ; dt_mat[j,i] = dt
                dq_mat[i,j] = dq ; dq_mat[j,i] = dq

        w_r = 1.0
        w_t = np.mean(dq_mat) / (np.mean(dt_mat) + EPS)
        #w_t = 1.0 / (np.max(dt_mat) + EPS)
        dmat = w_r * dq_mat + w_t * dt_mat
    
        # DBSCAN clustering
        db = DBSCAN(metric="precomputed", **kwargs).fit(dmat)
        sizes, outlier = self._get_clustering_statistics(db)
        
        print("Found %d clusters, %d outliers [%2.2f %%]" % \
            (len(sizes), outlier, 100.0 * outlier / len(data)))
        for i, s in enumerate(sizes):
            print("cluster %d, size: %d [%2.2f %%]" % \
                (i, s, 100.0 * s / len(data)))

        num_clusters = len(sizes)

        # weights
        #params["weights"] = np.array([s/sum(sizes) for s in sizes])
        params["weights"] = np.ones(num_clusters) / float(num_clusters)

        # cluster centers and std. deviations
        mu_q, mu_t = [], []
        sigmas = np.zeros([num_clusters, 3])
        kappas = np.zeros(num_clusters)
        clustered_data = {i: [] for i in range(num_clusters)}
        
        for ii, i in enumerate(db.labels_):
            if i == -1: continue
            clustered_data[i].append(data[ii])

        for k, v in clustered_data.items():
            clustered_data[k] = np.array(v)

        for i in range(num_clusters):
            # rotation
            x = np.mean(clustered_data[i][:, :4], axis=0)
            mu_q.append(x / np.linalg.norm(x))
            Rbar = np.linalg.norm(x)
            # kappa_q approximation: https://en.wikipedia.org/wiki/Von_Mises%E2%80%93Fisher_distribution
            kappas[i] = Rbar * (4.0-Rbar**2) / (1-Rbar**2)

            # translation
            t = np.mean(clustered_data[i][:, 4:], axis=0)
            mu_t.append(t)
            sigmas[i] = np.std(clustered_data[i][:, 4:], axis=0, ddof=1)

        params["mu_q"] = np.array(mu_q)
        params["mu_t"] = np.array(mu_t)
        params["sigma"] = np.max(sigmas, axis=0)
        params["kappa"] = np.min(kappas)

        self._init_method = "dbscan"
        self.init_dict(params)

        # get all the clustered data (without the outliers)
        all_clustered_data =  np.vstack(list(clustered_data.values()))
        return all_clustered_data

    def get_init_method(self):
        return self._init_method

    def init_dict(self, pdict):
        if "weights" in pdict:
            self.num_components = len(pdict["weights"])
        
        # clip sigma and kappa values
        pdict["kappa"] = np.clip(pdict["kappa"], KAPPA_MIN, KAPPA_MAX)
        pdict["sigma"] = np.clip(pdict["sigma"], SIGMA_MIN, SIGMA_MAX)

         # show initial values
        print("\nInitial values of parameters:")
        for k, v in pdict.items():
            print(k, ":")
            print(v)
            print("\n")

        self._to_tf(pdict)

    def build(self):
        self._validate()

        print("\nBuilding model...")
        # mixture distribution (categorical)
        cat = tfd.Categorical(probs=self.weights)
        
        # components distribution (product of gaussian and vmf)
        vmf = tfd.VonMisesFisher(mean_direction=self.mu_q,
                                concentration=self.kappa,
                                name="vmf")
        
        mvn = tfd.MultivariateNormalDiag(loc=self.mu_t,
                                        scale_diag=self.sigma,
                                        name="mvn")
        
        comps = tfd.Blockwise([vmf, mvn], name="comps") 
        
        # final model
        self._model = tfd.MixtureSameFamily(mixture_distribution=cat,
                                           components_distribution=comps,
                                           name="mixture_model")

    def get_model(self):
        return self._model
    
    def get_params(self):
        out = {}
        out["weights"] = self.weights.numpy()
        out["mu_t"] = self.mu_t.numpy()
        out["sigma"] = self.sigma.numpy()
        out["mu_q"] = self.mu_q.numpy()
        out["kappa"] = self.kappa.numpy()
        return out
    
    def sample(self, n):
        return self.get_model().sample(n)
    
    @tf.function
    def get_log_prob(self, x):
        return tf.reduce_sum(self.get_model().log_prob(x))
    
    
    def _to_tf(self, pdict):
        # weights
        self.weights = tfp.util.TransformedVariable(
                            tf.cast(pdict["weights"], DTYPE),
                            bijector=tfb.SoftmaxCentered(),
                            name="weights")

        # rotation
        self.mu_q = tf.Variable(tf.cast(pdict["mu_q"], DTYPE), name="mu_q")
        
        self.kappa = tfp.util.TransformedVariable(tf.cast(
                            pdict["kappa"], DTYPE),
                            name="kappa",
                            bijector=tfb.Softplus())

        # translation
        self.mu_t =  tf.Variable(tf.cast(pdict["mu_t"], DTYPE), name="mu_t")

        self.sigma = tfp.util.TransformedVariable(
                            tf.cast(pdict["sigma"], DTYPE),
                            name="sigma",
                            bijector=tfb.Softplus())
        
        self._initialized = True
    
    def _validate(self):
        if not self._initialized:
            raise TypeError("Model parameters not initialized. Use one of init_random() or init_kmeans() or init_dbscan() or init_dict")
        
        # weights
        assert self.weights.shape[0] == self.num_components
        assert np.isclose(sum(self.weights.numpy()), 1.0)
        
        # rotation
        assert self.mu_q.shape[0] == self.num_components
        assert self.mu_q.shape[1] == 4
        assert all(np.isclose(np.linalg.norm(self.mu_q.numpy(), axis=1),
                              np.ones(self.num_components, DTYPE)))
        assert len(self.kappa.shape) == 0
        assert self.kappa.numpy() > 0.0


        # translation
        assert self.mu_t.shape[0] == self.num_components
        assert self.mu_t.shape[1] == 3
        assert len(self.sigma.shape) == 1
        assert self.sigma.shape[0] == 3
        assert all(self.sigma.numpy() > 0.0)
    
    def _get_clustering_statistics(self, clustObj):
        labels = clustObj.labels_
        n = len(labels)
        cluster_ids = sorted(set([i for i in labels if i != -1]))
        sizes = [0] * len(cluster_ids)
        outlier = 0
        for l in labels:
            if l != -1:
                sizes[l] += 1
            else:
                outlier += 1
        return sizes, outlier


class GeneralizedExpectationMaximization:
    def __init__(self, model, data, lr=LR, lrq=LRQ, 
                check=False, check_tol=CHECK_TOL):

        self._config = {"check_tol": check_tol,"check": check, 
                        "lr": lr, "lrq": lrq}

        self.model = model
        self.data = tf.cast(data, dtype=DTYPE)
        self.vardict = {v.name.split(":0")[0] : v 
                        for v in self.model.trainable_variables}
        self._other_vars = [v for vname, v in self.vardict.items()
                            if vname != "mu_q"]

        # optimizer on the S3 manifold
        S3 = riemopt.manifolds.Sphere()
        riemopt.variable.assign_to_manifold(self.vardict["mu_q"], S3)
        self.opt_S3 =  riemopt.optimizers.RiemannianAdam(learning_rate=lrq)
        
        # optimizer for all other variables
        self.opt_other =  tf.keras.optimizers.Adam(learning_rate=lr)
        
        # trainig history recorder
        self.log_prob_history = [self.model.get_log_prob(self.data)]
        
    def run(self, maxiter=100, M_steps=1, tol=TOL, early_stop=True):
        self._config.update(
            {"maxiter": maxiter, "M_steps": M_steps, 
            "tol": tol, "early_stop": early_stop}
        )
        
        is_converged = False
        
        for i in tqdm.trange(maxiter):
            # E step
            resp = self.do_one_E_step(self.data)
            
            # M-step(s)
            for _ in range(M_steps):
                self.do_one_M_step(self.data, resp)
            
            # online update with nearest pose
            #self.update_with_nearest_pose()

            # compute logp and check logp condition
            logp = self.model.get_log_prob(self.data)
            prev_logp = self.log_prob_history[-1]
            if self._config["check"]:
                if not (logp - prev_logp >= -self._config["check_tol"]):
                    print("log_prob decreasing: curr=%3.3f, prev=%3.3f" % \
                    (logp.numpy(), prev_logp.numpy()))
            
            # check convergence
            dlogp = logp - self.log_prob_history[-1]
            if -self._config["check_tol"] <=  dlogp <= tol:
                is_converged = True
                if early_stop: break
            self.log_prob_history.append(logp)
        
        if is_converged:
            print("Converged in %d iterations" % i)
        else:
            print("Warning: Not converged after %d iterations" % i)
        self._config["iter"] = i
        self._config["converged"] = is_converged

        print("\nFinal parameters")
        for k, v in self.model.get_params().items():
            print(k, ":")
            print(v)
            print("\n")
    
    def get_config(self):
        return self._config

    def update_with_nearest_pose(self):
        nearest_poses = [_get_nearest_pose(
                                self.data,
                                self.vardict["mu_q"],
                                self.vardict["mu_t"], idx=i)
                        for i in range(self.model.num_components)]
        
        self.model.mu_q.assign([p[:4] for p in nearest_poses])
        self.model.mu_t.assign([p[4:] for p in nearest_poses])

    @tf.function
    def do_one_E_step(self, x):
        resp = tf.nn.softmax(self._get_weighted_logp_of_components(x))
        return tf.stop_gradient(resp)
    
    @tf.function
    def do_one_M_step(self, x, resp):
        with tf.GradientTape(persistent=True) as tape:
            loss = -resp * self.model.get_log_prob(x)
        
        grad_S3 = tape.gradient(loss, [self.vardict["mu_q"]])
        grad_other = tape.gradient(loss, self._other_vars)    
        
        self.opt_S3.apply_gradients(zip(grad_S3, [self.vardict["mu_q"]]))
        self.opt_other.apply_gradients(zip(grad_other, self._other_vars))

    @tf.function
    def _get_weighted_logp_of_components(self, x):
        indices = np.arange(self.model.num_components).astype(ITYPE)
        a = self.model.get_model().mixture_distribution.log_prob(indices)
        b = self.model.get_model().components_distribution.log_prob(
            tf.reshape(x, (-1,1,7))
            )
        return a + b
