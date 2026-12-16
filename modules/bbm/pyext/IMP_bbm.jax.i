%pythoncode %{
def _check_jax_space(r, space):
    """Only free space is supported. IMP before October 2026 calls
       _get_jax() without a space (and has no IMP.jax): that is free space."""
    if space is None:
        return
    import IMP.jax
    if space is not IMP.jax.FreeSpace:
        raise NotImplementedError(
            f"{type(r).__name__} does not support periodic boundaries")
%}

%extend IMP::bbm::GaussianVMFMixturePairRestraint {
  %pythoncode %{
    def _get_jax(self, space=None):
        """JAX implementation of this restraint (rigid-body copy pairs
           only, with or without the plateaued well). Periodic boundaries
           are not supported."""
        import jax  # noqa: F401
        from IMP.bbm import _jax_util
        _check_jax_space(self, space)
        return self._wrap_jax(_jax_util.get_restraint_score_function(self),
                              keys=['rigid_bodies'])
  %}
}

%extend IMP::bbm::GaussianVMFMixtureGrooveRestraint {
  %pythoncode %{
    def _get_jax(self, space=None):
        """JAX implementation of this restraint (pair restraints with
           rigid-body copy pairs only). Periodic boundaries are not
           supported."""
        import jax  # noqa: F401
        from IMP.bbm import _jax_util
        _check_jax_space(self, space)
        return self._wrap_jax(_jax_util.get_groove_score_function(self),
                              keys=['rigid_bodies'])
  %}
}
