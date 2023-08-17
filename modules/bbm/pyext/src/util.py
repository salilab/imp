#!/usr/bin/env python
import os
import numpy as np
import matplotlib ; matplotlib.use("Agg")
import matplotlib.pyplot as plt

import IMP
import IMP.algebra
import IMP.atom
import IMP.core
import IMP.bbm

from Bio.PDB import PDBParser, PDBIO, Structure

TF_DTYPE = np.float32

# check if two pose transformations are equal
def is_equal_pose_transform(tr1, tr2, atol=1e-5):
    q1 = tr1.get_rotation().get_quaternion()
    t1 = tr1.get_translation()
    pose1 = list(q1) + list(t1)

    q2 = tr2.get_rotation().get_quaternion()
    t2 = tr2.get_translation()
    pose2 = list(q2) + list(t2)

    return all([np.isclose(a, b, atol=atol)
                for (a, b) in zip(pose1, pose2)])
    

def get_particles_from_pdb(pdb_file, chains=["A", "B"]):
    m = IMP.Model()
    rh = IMP.atom.read_pdb(pdb_file, m, IMP.atom.CAlphaPDBSelector())
        
    sel_0 = IMP.atom.Selection(rh, chain=chains[0])
    ps_0 = [IMP.core.XYZR(p) for p in sel_0.get_selected_particles()]
        
    sel_1 = IMP.atom.Selection(rh, chain=chains[1])
    ps_1 = [IMP.core.XYZR(p) for p in sel_1.get_selected_particles()]

    return m, rh, (ps_0, ps_1)


def get_particles_from_hierarchy(root_hier, molnames=["chain_A", "chain_B"]):
    sel_0 = IMP.atom.Selection(root_hier, molecule=molnames[0])
    ps_0 = [IMP.core.XYZR(p) for p in sel_0.get_selected_particles()]

    sel_1 = IMP.atom.Selection(root_hier, molecule=molnames[1])
    ps_1 = [IMP.core.XYZR(p) for p in sel_1.get_selected_particles()]

    return (ps_0, ps_1)


class KabschPoints:
    def __init__(self, sampling_density=0.2,
                 probe_radius=2.0,
                 surface_thickness=4.0):
        
        self.sampling_density = sampling_density
        self.probe_radius = probe_radius
        self.surface_thickness = surface_thickness

    def get_indices(self, ps):
        indices = []
        
        coords = [p.get_coordinates() for p in ps]
        rf = IMP.bbm.get_principal_axes_reference_frame(coords)
        tr = rf.get_transformation_to() 
    
        center = tr.get_translation()
        idx = np.argmin([(c-center).get_squared_magnitude()
                        for c in coords])
        indices.append(idx)

        rot = tr.get_rotation()
        rotmat = np.array([rot.get_rotation_matrix_row(i) for i in range(3)])
        surf_indices = self._get_surface_point_indices(ps)
        surf_coords = [coords[i] for i in surf_indices]

        for k in range(3):
            axisvec = IMP.algebra.Vector3D(*rotmat[:, k])
            idx_p = self._get_diameter_indices(surf_coords, center, axisvec)
            idx_m = self._get_diameter_indices(surf_coords, center, -axisvec)
            indices.extend([idx_p, idx_m])
        
        # this keeps consistency between IMP versions <=2.16.0
        py_int_cast_indices = [i.item() for i in indices]
        return py_int_cast_indices

    def _get_diameter_indices(self, coords, center, axis_vector):
        dist = []
        for c in coords:
            v = (c-center).get_unit_vector()
            dist.append(axis_vector * v)
        return np.argmax(dist)


    def _get_surface_point_indices(self, ps):
        spheres, centers = [], []
        for p in ps:
            c, r = p.get_coordinates(), p.get_radius()
            centers.append(c)
            spheres.append(IMP.algebra.Sphere3D(c, r))

        csplist = IMP.algebra.get_connolly_surface(spheres, 
                                                   self.sampling_density,
                                                   self.probe_radius)
        
        connolly_points = [p.get_surface_point() for p in csplist]
    
        indices = set()
        nn = IMP.algebra.NearestNeighbor3D(connolly_points)
        for i, c in enumerate(centers):
            if len(nn.get_in_ball(c, self.surface_thickness)):
               indices |= {i}

        return sorted(indices)


def analyze_mixture_model_training(model, algo, figname="mm_training"):
    fig = plt.figure(figsize=(15, 5))
    
    # training
    ax = fig.add_subplot(1,3,1)
    ax.plot(algo.log_prob_history[1:])
    ax.set_xlabel("iteration #", fontsize=15)
    ax.set_ylabel("logp", fontsize=15)
    
    # scores
    ax = fig.add_subplot(1,3,2)
    score = -model.get_model().log_prob(algo.data).numpy()
    ax.plot(score, color="grey", lw=1.5, marker="o", markersize=6)
    ax.set_xlabel("pose #", fontsize=15)
    ax.set_ylabel("score", fontsize=15)
    
    # score distributions
    ax = fig.add_subplot(1,3,3)
    ax.hist(score, color="grey", histtype="step", lw=2)
    ax.set_xlabel("score", fontsize=15)
    ax.set_ylabel("distribution", fontsize=15)
    
    fig.tight_layout()
    fig.savefig(figname, dpi=200, bbox_inches="tight")

    return algo.log_prob_history[1:], score


def load_parameters(param_file, IMP_compatible=True):
    results = np.load(param_file)
    
    # make sure that these keys are present
    required_keys = ["weights", "mu_q", "kappa", "mu_t", "sigma",
                    "mode_pose", "ref_coords_0", "ref_coords_1"]
    
    keys = list(results.keys())
    assert all([rk in keys for rk in required_keys])

    # report the params
    out = {k: results[k] for k in required_keys}

    # transform params into a form usable by the C++ restraints
    if IMP_compatible:
        out["weights"] = [TF_DTYPE(w) for w in results["weights"]]
    
        out["mu_q"] = [IMP.algebra.Vector4D(*x.astype(TF_DTYPE))
                      for x in results["mu_q"]]

        out["mu_t"] = [IMP.algebra.Vector3D(*x.astype(TF_DTYPE))
                       for x in results["mu_t"]]
    
        out["sigma"] = [TF_DTYPE(x) for x in results["sigma"]]

        out["reference"] = {"coords": [], "indices": []}
        for i in range(2):
            this_ref_coords = [IMP.algebra.Vector3D(*x)
                               for x in results["ref_coords_%d" % i]]
            
            if "ref_indices_%d" % i in results:
                this_ref_indices = results["ref_indices_%d" % i]
            else:
                this_ref_indices = list(range(len(this_ref_coords)))

            out["reference"]["coords"].append(this_ref_coords)
            out["reference"]["indices"].append(this_ref_indices)
    
        # construct a transform for the mode
        if "mode_pose" in results:
            tr_mode = results["mode_pose"]
            rot = IMP.algebra.get_rotation_from_vector4d(tr_mode[:4])
            trans = IMP.algebra.Vector3D(tr_mode[4:])
        else:
            rot = IMP.algebra.get_random_rotation_3d()
            transvec = -10.0 + 20.0 * np.random.random(3)
            trans = IMP.algebra.Vector3D(*transvec)
        
        out["tr0"] = IMP.algebra.Transformation3D(rot, trans)

    return out


def render_mixture_model_modes(param_file, reference_pdb_file,
                               chains=["A", "B"],
                               outfile="mixture_poses.pdb"):
    
    
    def _write_pose_component(tr, ref_model_info, ref_coords, 
                              ref_indices, component_index):
        
        # unpack
        model, hier, particles = ref_model_info
        ps0, ps1 = particles
    
        # align with reference
        coords_0 = [ps0[i].get_coordinates() for i in ref_indices[0]]
        ref_coords_0 = [ref_coords[0][i] for i in ref_indices[0]]
        tr_align = IMP.algebra.get_transformation_aligning_first_to_second(
            coords_0, ref_coords_0)
        IMP.atom.transform(hier, tr_align)
        
        # apply inverse pose transform to the second chain
        [IMP.core.transform(p, tr.get_inverse()) for p in ps1]
        
        # save to file
        outfilename = "tmp_%d.pdb" % component_index
        IMP.atom.write_pdb(hier, outfilename)
        return outfilename        
    
    
    # load param file
    params = load_parameters(param_file)

    # get sortorder of weights
    component_indices = np.argsort(params["weights"])
    
    # read reference file
    m, rh, ps = get_particles_from_pdb(reference_pdb_file, chains=chains)
    
    tmp_pdb_files = []
    for ii, i in enumerate(reversed(component_indices)):
        # get pose transform
        q, t = params["mu_q"][i], params["mu_t"][i]
        tr_pose = IMP.algebra.Transformation3D(
                    IMP.algebra.get_rotation_from_vector4d(q), t)
        
        # pack arglist
        args = (tr_pose, (m, rh, ps),
                params["reference"]["coords"], 
                params["reference"]["indices"],
                ii)
        
        # write tmp pdb file
        this_tmp_pdb_file = _write_pose_component(*args)
        tmp_pdb_files.append(this_tmp_pdb_file)

    # combine all "tmp" files into a single model file
    struct = Structure.Structure("x")
    for i, fn in enumerate(tmp_pdb_files):
        m = PDBParser(QUIET=True).get_structure("x", fn)[0]
        m.id = i
        m.serial_num = i+1
        struct.add(m)
        os.remove(fn)
    
    # save master pdb file
    io = PDBIO()
    io.set_structure(struct)
    io.save(outfile)

