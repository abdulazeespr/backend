class DomainError(Exception):
    pass


class InvalidPhone(DomainError):
    pass


class InvalidCredentials(DomainError):
    pass


class PhoneTaken(DomainError):
    pass


class NotFound(DomainError):
    pass


class Conflict(DomainError):
    pass


class InvalidInput(DomainError):
    pass
