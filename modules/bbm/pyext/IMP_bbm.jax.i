%extend IMP::bbm::GaussianVMFMixturePairRestraint {
  %pythoncode %{
    def _get_jax(self, space):
        """JAX implementation of this restraint (rigid-body copy pairs
           only). The score does not depend on `space`; periodic
           boundaries are not supported, as in the C++ restraint."""
        from IMP.bbm import _jax_util
        return self._wrap_jax(_jax_util.get_restraint_score_function(self),
                              keys=['rigid_bodies'])
  %}
}
