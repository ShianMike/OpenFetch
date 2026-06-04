class OpenFetchError(Exception):
    """Base exception for all OpenFetch errors."""

    def __init__(self, message: str, details: str = None):
        super().__init__(message)
        self.message = message
        self.details = details

    def __str__(self):
        if self.details:
            return f"{self.message}\nDetails: {self.details}"
        return self.message


class ConnectionError(OpenFetchError):
    """Error raised when communication with a remote dataset source fails."""

    pass


class DatasetNotFoundError(OpenFetchError):
    """Error raised when a specific dataset, cycle, or station does not exist."""

    pass


class CacheError(OpenFetchError):
    """Error raised when cache metadata database operations fail."""

    pass


class ValidationError(OpenFetchError):
    """Error raised when query builder inputs fail validation checks."""

    pass


class ConfigurationError(OpenFetchError):
    """Error raised when local path setup or app settings are malformed."""

    pass
