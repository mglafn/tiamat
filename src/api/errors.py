"""
src/api/errors.py
-----------------
Domain API exceptions mapped centrally by FastAPI's ApiError exception handler.
"""


class ApiError(Exception):
    """Base application error carrying an HTTP status code and client detail."""

    status_code: int = 500

    def __init__(self, detail: str, status_code: int | None = None) -> None:
        super().__init__(detail)
        if status_code is not None:
            self.status_code = status_code
        self.detail = detail


class DatabaseUnavailableError(ApiError):
    status_code = 503


class ServiceUnavailableError(ApiError):
    status_code = 503


class AssetNotFoundError(ApiError):
    status_code = 404


class FeatureStoreError(ApiError):
    status_code = 500
