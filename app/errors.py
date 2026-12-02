"""Domain errors translated into safe API responses."""


class PassportError(Exception):
    def __init__(self, message: str, status_code: int = 400, code: str = "INVALID_REQUEST"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
