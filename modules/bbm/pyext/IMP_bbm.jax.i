%extend IMP::bbm::GaussianVMFMixturePairRestraint {
  %pythoncode %{
    def _get_jax(self, space):
        """JAX implementation of this restraint (rigid-body copy pairs
           only). Periodic boundaries are not supported."""
        import IMP.jax
        from IMP.bbm import _jax_util
        if space is not IMP.jax.FreeSpace:
            raise NotImplementedError(
                "GaussianVMFMixturePairRestraint does not support "
                "periodic boundaries")
        return self._wrap_jax(_jax_util.get_restraint_score_function(self),
                              keys=['rigid_bodies'])
  %}
}
