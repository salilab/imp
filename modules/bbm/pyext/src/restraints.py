import pickle
import numpy as np

import IMP
import IMP.atom
import IMP.core
import IMP.bbm
from IMP.pmi.restraints import RestraintBase

# float data type required by tensorflow probability
TF_DTYPE = np.float32

# names of params required by this restraint
PARAM_NAMES = [
    "weights",
    "mu_q", "kappa",
    "mu_t", "sigma",
    "ref_coords_0", "ref_coords_1",
    "ref_indices_0", "ref_indices_1",
    "mle_pose"
]


class GaussianVMFMixtureParameters:
    def __init__(
        self,
        weights=None,
        mu_q=None, kappa=None,
        mu_t=None, sigma=None,
        ref_coords_0=None, ref_coords_1=None,
        ref_indices_0=None, ref_indices_1=None,
        mle_pose=None
    ):
        """
        Object that holds distribution parameters for the mixture distibution
        of the product of Gaussian and VMF components. All arguments are
        optional as this class is mostly initialized from data previously
        saved into pickle files during parameterization.
        
        Args:
            weights (1D iterable, optional): Weights for each mixture component.
            
            mu_q (2D iterable, optional): 2D array describing the mean
            quaternions for the 4D VMF components.
            
            kappa (float, optional): Single isotropic concentration parameter
            for VMF distributions (same for all components).
            
            mu_t (2D iterable, optional): 2D array describing the mean
            translations for the 3D Gaussian components.
            
            sigma (1D iterable, optional): 1D array of isotropic std. devs
            for Gaussian components.
            
            ref_coords_0 (2D iterable, optional): 3D coordinates for particles
            corresponding to the 1st rigid body.
            
            ref_coords_1 (2D iterable, optional): 3D coordinates for particles
            corresponding to the 1st rigid body.
            
            ref_indices_0 (list, optional): List of indices of particle
            coords on rigid body 1 which will be used to calculate alignments.
            
            ref_indices_1 (list, optional): List of indices of particle
            coords on rigid body 2 which will be used to calculate alignments.
            
            mle_pose (1D, optional): 1x7 array corresponding to the
            max likelihood estimate (mle) pose (rotation + translation),
            obtained during mixture model parameterization.
        """
        
        # convert numpy vectors to IMP.algebra vectors
        # also cast all floats to float32 (required by tensorflow probability)
        
        if weights is not None:
            self._weights = weights
            self.weights = TF_DTYPE(self._weights)
        
        if mu_q is not None:
            self._mu_q = mu_q
            self.mu_q = [IMP.algebra.Vector4D(*x.astype(TF_DTYPE)) for x in mu_q]
        
        if kappa is not None:
            self._kappa = kappa
            self.kappa = TF_DTYPE(kappa)
        
        if mu_t is not None:
            self._mu_t = mu_t
            self.mu_t = [IMP.algebra.Vector3D(*x.astype(TF_DTYPE)) for x in mu_t]
        
        if sigma is not None:
            self._sigma = sigma
            self.sigma = [TF_DTYPE(x) for x in sigma]
        
        if ref_coords_0 is not None:
            self._ref_coords_0 = ref_coords_0
            ref_coords_0 = np.array(ref_coords_0)
            self.ref_coords_0 = [IMP.algebra.Vector3D(*x.astype(TF_DTYPE)) for x in ref_coords_0]
        
        if ref_coords_1 is not None:
            self._ref_coords_1 = ref_coords_1
            ref_coords_1 = np.array(ref_coords_1)
            self.ref_coords_1 = [IMP.algebra.Vector3D(*x.astype(TF_DTYPE)) for x in ref_coords_1]
        
        if ref_indices_0 is not None:
            self._ref_indices_0 = ref_indices_0
            self.ref_indices_0 = ref_indices_0
        
        if ref_indices_1 is not None:
            self._ref_indices_1 = ref_indices_1
            self.ref_indices_1 = ref_indices_1
        
        if mle_pose is not None:
            self._mle_pose = mle_pose
            rot = IMP.algebra.get_rotation_from_vector4d(mle_pose[:4])
            trans = IMP.algebra.Vector3D(mle_pose[4:])
            self.mle_pose = IMP.algebra.Transformation3D(rot, trans)
        
    def validate(self):
        n_components = len(self.weights)
        
        # weights
        assert self.weights.shape[0] == n_components
        assert np.isclose(sum(self.weights), 1.0)
        
        # rotation
        assert len(self.mu_q) == n_components
        assert all(len(x) == 4 for x in self.mu_q)
        assert all(
            np.isclose(np.linalg.norm(x), TF_DTYPE(1.0))
            for x in self.mu_q
        )
        assert self.kappa > 0.0

        # translation
        assert len(self.mu_t) == n_components
        assert all(len(x) == 3 for x in self.mu_t)
        assert len(self.sigma) == 3
        assert all(x > 0.0 for x in self.sigma)
        
        # mle pose
        if isinstance(self._mle_pose, np.ndarray):
            assert self._mle_pose.shape == (7,)
        
    @classmethod
    def from_file(cls, pkl_file):
        """
        Factory method to load parameters from previously saved pickle file.
        
        Args:
            pkl_file (str): Name of pickle file where data was stored.
        """
        
        with open(pkl_file, "rb") as of:
            data = pickle.load(of)
            
        # assert all([k in list(data.keys()) for k in PARAM_NAMES])
        return cls(**data)
    
    def write(self, pkl_file):
        """
        Write parameters to pickle file.
        
        Args:
            pkl_file (str): Name of pickle file.
        """
        
        data = {k: self.__getattribute__("_" + k) for k in PARAM_NAMES}
        with open(pkl_file, "wb") as of:
            pickle.dump(data, of)


class GaussianVMFMixturePairRestraint(RestraintBase):
    def __init__(self, root_hier, subunits, params,
                 weight=1.0, label=None):
        
        """
        PMI restraint that implements a Gaussian-VMF product mixture model
        for the degrees of freedom between two rigid bodies.
        
        Args:
            root_hier: Root hierarchy for the IMP model.
            
            subunits (tuple): Subunit names or sububnits selection of the two rigid bodies to which
            this restraint is applied. Selection format (residue start, residue end, protein name, chain)
            
            params (IMP.bbm.restraints.GaussianVMFMixtureParameters): Object
            that stores parameters for all components of the mixture model
            underlying this restraint. Note that these parameters should have
            been obtained before using either 
            - the protocol in IMP.bbm.interface_cluster
            - the script parameterize.py
            
            weight (float, optional): Weight for this restraint. Defaults to 1.
            
            label (str): Restraint label that is used in RMF and stat files.
        """
        
        self._include_in_rmf = True
        
        # validate all params
        params.validate()
       
        print(len(subunits))
        # process subunit names
        assert len(subunits) == 2

        # set label
        if label is None:
            label = f"{subunits[0]}_{subunits[1]}"

        # init parent class
        self.model = root_hier.get_model()
        name = "GaussianVMFMixturePairRestraint_%s" % label
        super().__init__(self.model, name=name, label=label, weight=weight)

        # get particles from hierarchy
        if type(subunits[0]) is tuple:
            if len(subunits[0]) == 3:
                copy_num =  0
            elif len(subunits[0]) == 4:
                copy_num = subunits[0][3]
            sel_0 = IMP.atom.Selection(root_hier, 
                                        molecule=subunits[0][2],
                                        residue_indexes=range(subunits[0][0],subunits[0][1]+1),
                                        copy_index=copy_num)
            ps_0 = [IMP.core.XYZR(p) for p in sel_0.get_selected_particles()]
        elif type(subunits[0]) is str:
            sel_0 = IMP.atom.Selection(root_hier, molecule=subunits[0])
            ps_0 = [IMP.core.XYZR(p) for p in sel_0.get_selected_particles()]

        if type(subunits[1]) is tuple:
            if len(subunits[1]) == 3:
                copy_num =  0
            elif len(subunits[1]) == 4:
                copy_num = subunits[1][3]
            sel_1 = IMP.atom.Selection(root_hier,
                                       molecule=subunits[1][2],
                                       residue_indexes=range(subunits[1][0],subunits[1][1]+1),
                                       copy_index=copy_num)
            ps_1 = [IMP.core.XYZR(p) for p in sel_1.get_selected_particles()]
        elif type(subunits[1]) is str:
            sel_1 = IMP.atom.Selection(root_hier, molecule=subunits[1])
            ps_1 = [IMP.core.XYZR(p) for p in sel_1.get_selected_particles()]

        print('------', len(params.ref_coords_0),len(params.ref_coords_1),len(ps_0), len(ps_1))
        
        # create interface object
        iface = IMP.bbm.RigidInterface(self.model, ps_0, ps_1)

        # set reference for interface object
        iface.set_reference(
            params.ref_coords_0, params.ref_coords_1,
            params.ref_indices_0, params.ref_indices_1
        )
            
        # mixture model parameters
        mm_args = (
            params.weights,
            params.mu_q, params.kappa,
            params.mu_t, params.sigma
        )

        # create the restraint
        r = IMP.bbm.GaussianVMFMixturePairRestraint(
            self.model,
            iface,
            params.weights,
            params.mu_q, params.kappa,
            params.mu_t, params.sigma,
            name
        )
        
        self.rs.add_restraint(r)
    
    def get_output(self):
        output = {}
        score = self.evaluate()
        output["_TotalScore"] = str(score)
        output["GaussianVMFMixturePairScore_" + self.label] = str(score)
        return output

    def __repr__(self):
        return "GaussianVMFMixturePairRestraint_%s" % self.label

    
