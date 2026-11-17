class MessagePersistenceError(RuntimeError):
    pass


class MessageAccessDeniedError(MessagePersistenceError):
    pass


class MessageSessionAccessDeniedError(MessageAccessDeniedError):
    """The existing Session is not owned by the current identity."""


class MessageAssetAccessDeniedError(MessageAccessDeniedError):
    """A canonical asset is not available to the current identity."""


class MessageNotFoundError(MessagePersistenceError):
    pass


class NonCanonicalAssetContentError(MessagePersistenceError):
    pass


class MessageAssetStateError(MessagePersistenceError):
    pass
