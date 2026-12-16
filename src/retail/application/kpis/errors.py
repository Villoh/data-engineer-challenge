class InvalidParams(ValueError):
    """The request is well formed but breaks a business rule (period order, maximum range)."""


class StoreNotFound(LookupError):
    pass


class ReadModelUnavailable(RuntimeError):
    """Nothing was ever loaded: the warehouse is unreachable or not deployed. Not the same as empty."""
