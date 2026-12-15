"""Failures understood by every driver, including the HTTP and job adapters."""


class Failure(Exception):
    def __init__(self, kind: str, message: str, *, retry_after: int | None = None):
        super().__init__(message)
        self.kind = kind
        self.retry_after = retry_after


class DeliveryFailed(Exception):
    pass


class LeaseLost(Exception):
    pass
