class AppError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


class NotFound(AppError):
    def __init__(self, message: str = "Объект не найден") -> None:
        super().__init__(404, message)


class Conflict(AppError):
    def __init__(self, message: str) -> None:
        super().__init__(409, message)


class BadRequest(AppError):
    def __init__(self, message: str) -> None:
        super().__init__(400, message)
