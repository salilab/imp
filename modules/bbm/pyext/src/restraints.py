import IMP
import IMP.atom
import IMP.core
from IMP.pmi.restraints import RestraintBase

import IMP.bbm
import IMP.bbm.util as util

class RigidBodyPairRestraint(RestraintBase):
    def __init__(self, root_hier, subunits, param_file,
                 kappa_r=1.0, kappa_t=1.0, weight=1.0, label=None):

        self._include_in_rmf = True

        # load param file
        params = util.load_parameters(param_file)
        
        # process subunit names
        assert len(subunits) == 2

        # set label
        if label is None:
            label = "%s_%s" % subunits

        # init parent class
        self.model = root_hier.get_model()
        name = "RigidBodyPairRestraint_%s" % label
        super().__init__(self.model, name=name, label=label, weight=weight)

        # create interface object
        ps = util.get_particles_from_hierarchy(root_hier, subunits)
        iface = IMP.bbm.KabschRigidInterface3D(self.model, *ps)
        
        # set reference for interface object
        iface.set_reference(*params["reference"]["coords"],
                            *params["reference"]["indices"])
            
        # target pose transform
        tr0 = params["tr0"]
        
        # create the restraint
        r = IMP.bbm.RigidBodyPairRestraint(self.model, iface, tr0,
                                            kappa_r, kappa_t, name)
        
        self.rs.add_restraint(r)
    
    def get_output(self):
        output = {}
        score = self.evaluate()
        output["_TotalScore"] = str(score)
        output["RigidBodyPairScore_" + self.label] = str(score)
        return output

    def __repr__(self):
        return "RigidBodyPairRestraint_%s" % self.label


class BayesianRigidBodyPairRestraint(RestraintBase):
    def __init__(self, root_hier, subunits, param_file,
                weight=1.0, label=None):
        
        self._include_in_rmf = True

        # load param file
        params = util.load_parameters(param_file)
        
        # process subunit names
        assert len(subunits) == 2

        # set label
        if label is None:
            label = "%s_%s" % subunits

        # init parent class
        self.model = root_hier.get_model()
        name = "BayesianRigidBodyPairRestraint_%s" % label
        super().__init__(self.model, name=name, label=label, weight=weight)

        # create interface object
        ps = util.get_particles_from_hierarchy(root_hier, subunits)
        iface = IMP.bbm.KabschRigidInterface3D(self.model, *ps)

        # set reference for interface object
        iface.set_reference(*params["reference"]["coords"],
                            *params["reference"]["indices"])
            
        # mixture model parameters
        mm_args = (params["weights"], params["mu_q"], params["kappa"],
                params["mu_t"], params["sigma"])

        # create the restraint
        r = IMP.bbm.BayesianRigidBodyPairRestraint(self.model, iface,
                                                    *mm_args, name)
        
        self.rs.add_restraint(r)
    
    def get_output(self):
        output = {}
        score = self.evaluate()
        output["_TotalScore"] = str(score)
        output["BayesianRigidBodyPairScore_" + self.label] = str(score)
        return output

    def __repr__(self):
        return "BayesianRigidBodyPairRestraint_%s" % self.label

    
