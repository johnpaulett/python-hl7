class InvalidBlockError(Exception):
    """An MLLP Block was received that violates MLLP protocol"""


class MessageTooLargeError(InvalidBlockError, ValueError):
    """An MLLP Block was received that is larger than the stream `limit`.

    It is also a ``ValueError``, which earlier versions raised in this case.

    .. versionadded:: 0.6.0
    """
