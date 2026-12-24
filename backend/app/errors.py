class DomainError(Exception):
    def __init__(self, message: str, status_code: int = 400, code: str = "invalid_request"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


class NotFoundError(DomainError):
    def __init__(self, message: str):
        super().__init__(message, status_code=404, code="not_found")


class ConflictError(DomainError):
    def __init__(self, message: str, code: str = "conflict"):
        super().__init__(message, status_code=409, code=code)
