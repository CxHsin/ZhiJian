"""Safe errors used at the process and public health boundaries."""


class DependencyUnavailable(RuntimeError):
    """A required runtime dependency is unavailable or incompatible."""


class StartupDependencyError(DependencyUnavailable):
    """A fatal dependency problem found during application startup."""
