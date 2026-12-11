class AegisError(Exception):
    status_code = 400


class NotFound(AegisError):
    status_code = 404


class Forbidden(AegisError):
    status_code = 403


class Conflict(AegisError):
    """Request is valid but violates a governance rule or current state."""

    status_code = 409


class IntegrityFailure(Conflict):
    """An artifact or manifest no longer matches its recorded digest."""


class ProviderError(AegisError):
    status_code = 502
