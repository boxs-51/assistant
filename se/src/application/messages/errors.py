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


class MessageTurnConflictError(MessagePersistenceError):
    """A committed turn/slot exists with different canonical input."""


class MessageStaleExecutionError(MessageTurnConflictError):
    """Server execution generation is no longer the active output owner."""


class MessageTurnNotReadyError(MessagePersistenceError):
    """The durable turn authority or request receipt is not available."""


class MessageTurnResultExpiredError(MessagePersistenceError):
    """The output receipt remains but its original Message was deleted."""


class MessageTurnLegacyCollisionError(MessagePersistenceError):
    """A historical Message already uses this turn without a durable receipt."""
