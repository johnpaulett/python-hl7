"""Constants and helpers for HL7 acknowledgments (ACK messages).

See :py:meth:`hl7.Message.create_ack` and :py:meth:`hl7.Message.ack_mode`.
"""

from dataclasses import dataclass
from enum import IntEnum, StrEnum
from typing import NamedTuple

from .accessor import Accessor


class AckCode(StrEnum):
    """HL7 Table 0008 - Acknowledgment Code, used in MSA-1.

    Original mode uses ``AA``/``AE``/``AR``; enhanced mode commit
    acknowledgments use ``CA``/``CE``/``CR``.
    """

    #: Original mode: Application Accept
    AA = "AA"
    #: Original mode: Application Error
    AE = "AE"
    #: Original mode: Application Reject
    AR = "AR"
    #: Enhanced mode: Commit Accept
    CA = "CA"
    #: Enhanced mode: Commit Error
    CE = "CE"
    #: Enhanced mode: Commit Reject
    CR = "CR"


class ErrorCode(IntEnum):
    """HL7 Table 0357 - Message Error Condition Codes, used in ERR-3 (v2.5+)
    and ERR-1.4 (v2.3/2.4).

    :py:attr:`text` is the table's description, e.g.
    ``ErrorCode.UNSUPPORTED_MESSAGE_TYPE.text == "Unsupported message type"``.
    """

    #: Success. Message accepted.
    MESSAGE_ACCEPTED = 0
    #: Error. Segment sequence error.
    SEGMENT_SEQUENCE_ERROR = 100
    #: Error. Required field missing.
    REQUIRED_FIELD_MISSING = 101
    #: Error. Data type error.
    DATA_TYPE_ERROR = 102
    #: Error. Table value not found.
    TABLE_VALUE_NOT_FOUND = 103
    #: Error. Value too long.
    VALUE_TOO_LONG = 104
    #: Rejection. Unsupported message type.
    UNSUPPORTED_MESSAGE_TYPE = 200
    #: Rejection. Unsupported event code.
    UNSUPPORTED_EVENT_CODE = 201
    #: Rejection. Unsupported processing id.
    UNSUPPORTED_PROCESSING_ID = 202
    #: Rejection. Unsupported version id.
    UNSUPPORTED_VERSION_ID = 203
    #: Rejection. Unknown key identifier.
    UNKNOWN_KEY_IDENTIFIER = 204
    #: Rejection. Duplicate key identifier.
    DUPLICATE_KEY_IDENTIFIER = 205
    #: Rejection. Application record locked.
    APPLICATION_RECORD_LOCKED = 206
    #: Rejection. Application internal error.
    APPLICATION_INTERNAL_ERROR = 207

    @property
    def text(self):
        """The description of this code in HL7 Table 0357."""
        return _ERROR_CODE_TEXT[self]


_ERROR_CODE_TEXT = {
    ErrorCode.MESSAGE_ACCEPTED: "Message accepted",
    ErrorCode.SEGMENT_SEQUENCE_ERROR: "Segment sequence error",
    ErrorCode.REQUIRED_FIELD_MISSING: "Required field missing",
    ErrorCode.DATA_TYPE_ERROR: "Data type error",
    ErrorCode.TABLE_VALUE_NOT_FOUND: "Table value not found",
    ErrorCode.VALUE_TOO_LONG: "Value too long",
    ErrorCode.UNSUPPORTED_MESSAGE_TYPE: "Unsupported message type",
    ErrorCode.UNSUPPORTED_EVENT_CODE: "Unsupported event code",
    ErrorCode.UNSUPPORTED_PROCESSING_ID: "Unsupported processing id",
    ErrorCode.UNSUPPORTED_VERSION_ID: "Unsupported version id",
    ErrorCode.UNKNOWN_KEY_IDENTIFIER: "Unknown key identifier",
    ErrorCode.DUPLICATE_KEY_IDENTIFIER: "Duplicate key identifier",
    ErrorCode.APPLICATION_RECORD_LOCKED: "Application record locked",
    ErrorCode.APPLICATION_INTERNAL_ERROR: "Application internal error",
}


class Severity(StrEnum):
    """HL7 Table 0516 - Error Severity, used in ERR-4 (v2.5+)."""

    #: Error. The message, or part of it, was not processed.
    ERROR = "E"
    #: Warning. The message was processed, with a problem worth reporting.
    WARNING = "W"
    #: Information.
    INFORMATION = "I"
    #: Fatal error (v2.7+).
    FATAL = "F"


class AckType(StrEnum):
    """HL7 Table 0155 - Accept/Application Acknowledgment Conditions, used in
    MSH-15 and MSH-16.
    """

    #: Always send the acknowledgment.
    ALWAYS = "AL"
    #: Never send the acknowledgment.
    NEVER = "NE"
    #: Send the acknowledgment only on an error or rejection.
    ERROR = "ER"
    #: Send the acknowledgment only on successful completion.
    SUCCESS = "SU"


@dataclass(frozen=True)
class AckError:
    """One error to report in the ERR segment of an ACK, see
    :py:meth:`hl7.Message.create_ack`.

    ``code`` is an :py:class:`ErrorCode` (HL7 Table 0357), or another
    integer code. ``severity`` is a :py:class:`Severity`. ``location`` is where
    the error is, as an :py:class:`hl7.Accessor` or an accessor key string
    (e.g. ``"PID.3"``), or ``None``. ``text`` is an optional message for the
    sender.

    The text is sent back to the sender and usually ends up in its logs, so it
    should not echo message content such as patient data.
    """

    code: int = ErrorCode.APPLICATION_INTERNAL_ERROR
    severity: str = Severity.ERROR
    location: Accessor | str | None = None
    text: str | None = None

    @property
    def accessor(self):
        """``location`` as an :py:class:`hl7.Accessor`, or ``None``."""
        if self.location is None or isinstance(self.location, Accessor):
            return self.location
        return Accessor.parse_key(self.location)

    @property
    def code_text(self):
        """The HL7 Table 0357 description of ``code``, or ``""`` if unknown."""
        try:
            return ErrorCode(self.code).text
        except ValueError:
            return ""


class AckMode(NamedTuple):
    """The acknowledgments a message's sender asked for, from MSH-15 (accept
    acknowledgment type) and MSH-16 (application acknowledgment type).
    Returned by :py:meth:`hl7.Message.ack_mode`.

    If both fields are empty, the sender uses original mode and expects one
    ``AA``/``AE``/``AR`` acknowledgment. Otherwise it uses enhanced mode: an
    accept (commit) acknowledgment ``CA``/``CE``/``CR`` and an application
    acknowledgment, each sent according to its :py:class:`AckType`.
    """

    #: MSH-15, e.g. ``"AL"``, or ``""`` if empty
    accept_ack_type: str
    #: MSH-16, e.g. ``"NE"``, or ``""`` if empty
    application_ack_type: str

    @property
    def enhanced(self):
        """``True`` if the sender uses enhanced mode (MSH-15 or MSH-16 set)."""
        return bool(self.accept_ack_type or self.application_ack_type)

    @property
    def original(self):
        """``True`` if the sender uses original mode (MSH-15 and MSH-16 empty)."""
        return not self.enhanced

    def accept_ack_wanted(self, error=False):
        """Whether to send an accept (commit) acknowledgment
        (``CA``/``CE``/``CR``). ``error`` says whether the message failed.

        Always ``False`` in original mode. In enhanced mode, an empty MSH-15 is
        treated as ``AL``.
        """
        if self.original:
            return False
        return _wanted(self.accept_ack_type, error)

    def application_ack_wanted(self, error=False):
        """Whether to send an application acknowledgment. ``error`` says
        whether the message failed.

        Always ``True`` in original mode (the ``AA``/``AE``/``AR``
        acknowledgment). In enhanced mode, an empty MSH-16 is treated as
        ``AL``.
        """
        if self.original:
            return True
        return _wanted(self.application_ack_type, error)


def _wanted(ack_type, error):
    if ack_type == AckType.NEVER:
        return False
    if ack_type == AckType.ERROR:
        return error
    if ack_type == AckType.SUCCESS:
        return not error
    # AL, empty, or an unknown value
    return True


def _version_tuple(version):
    """Parse an MSH-12 version ID like ``"2.5.1"`` into ``(2, 5)``, or
    ``None`` if it can't be parsed.
    """
    parts = version.strip().split(".")
    try:
        return int(parts[0]), int(parts[1]) if len(parts) > 1 else 0
    except ValueError:
        return None


def _uses_legacy_err(version):
    """``True`` if MSH-12 `version` predates v2.5, where the ERR segment has a
    single ERR-1 field and the error text goes in MSA-3. Unknown or missing
    versions use the v2.5+ layout.
    """
    parsed = _version_tuple(version)
    return parsed is not None and parsed < (2, 5)


__all__ = [
    "AckCode",
    "AckError",
    "AckMode",
    "AckType",
    "ErrorCode",
    "Severity",
]
