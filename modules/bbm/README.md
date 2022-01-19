
![](icon.png)

# ```IMP.bbm```
This module contains restraints based on binary binding modes between two subunits (single protein chains, treated as rigid bodies). The binding modes are characterized in terms of 7D interface vectors describing relative translational and rotational degrees of freedom. The bayesian version of the restraint is parameterized using an ensemble of binding modes which can be extracted from *de novo* complex prediction tools such as AlphaFold (multimer) or protein-protein docking tools such as PatchDock. These restraints can serve as subunit-based pair potentials for modeling of higher order complexes.

<br>

# Dependencies
This module requires the [tensorflow_probability](https://www.tensorflow.org/probability) and [tensorflow_riemopt](https://github.com/master/tensorflow-riemopt) libraries for parameterizing 7D interface descriptors. <br>

# imp_bbm: Binary binding mode distribution parameterization {#imp_bbm}

<br>

# Info
_Author(s)_: Tanmoy Sanyal

_Maintainer_: ```tanmoy7989```

_License_: None

_Publications_: None yet
