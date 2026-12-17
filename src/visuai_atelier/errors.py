"""Errors the user can fix, with a translation key for the interface."""


class UserError(ValueError):
    """str() is the English message for logs; key and params translate it for the page."""

    def __init__(self, message: str, key: str, **params: object) -> None:
        super().__init__(message)
        self.key = key
        self.params = params
