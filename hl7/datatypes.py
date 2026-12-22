import datetime
import re

# YYYY[MM[DD[HH[MM[SS[.S...]]]]]][+/-HHMM]
DTM_TZ_RE = re.compile(r"(\d{4}(?:\d{2}){0,4}|\d{14}(?:\.\d+)?)(?:([+-]\d{2})(\d{2}))?")


class _UTCOffset(datetime.tzinfo):
    """Fixed offset timezone from UTC."""

    def __init__(self, minutes):
        """``minutes`` is an offset from UTC, negative for west of UTC."""
        # ``minutes`` may be passed in as a float when constructed via
        # :func:`parse_datetime`.  ``datetime.timedelta`` and formatting of the
        # timezone name expect an ``int``.  Store the offset as an ``int`` to
        # avoid producing values like ``-5.00.0`` from ``tzname`` when floats are
        # used.
        self.minutes = int(minutes)

    def __eq__(self, other):
        if isinstance(other, _UTCOffset):
            return self.minutes == other.minutes
        return NotImplemented

    def __hash__(self):
        return hash(self.minutes)

    def utcoffset(self, dt):
        return datetime.timedelta(minutes=self.minutes)

    def tzname(self, dt):
        minutes = abs(self.minutes)
        sign = "-" if self.minutes < 0 else "+"
        return f"{sign}{minutes // 60:02}{minutes % 60:02}"

    def dst(self, dt):
        return datetime.timedelta(0)


def parse_datetime(value):
    """Parse hl7 DTM string ``value`` :py:class:`datetime.datetime`.

    ``value`` is of the format YYYY[MM[DD[HH[MM[SS[.S[S[S[S]]]]]]]]][+/-HHMM]
    or a ValueError will be raised.

    .. versionchanged:: 0.6.2
       A value that only starts like a DTM (``2010-06-15``) or has half a
       component (``2010115``) raises ValueError instead of returning another
       date.

    :rtype: :py:;class:`datetime.datetime`
    """
    if not value:
        return None

    # Split off optional timezone. The whole value has to match, or the rest of
    # e.g. "2010-06-15" would be dropped.
    dt_match = DTM_TZ_RE.fullmatch(value.rstrip())
    if not dt_match:
        raise ValueError(f"Malformed HL7 datetime {value}")
    dtm = dt_match.group(1)
    tzh = dt_match.group(2)
    tzm = dt_match.group(3)
    if tzh and tzm:
        sign = -1 if tzh.startswith("-") else 1
        minutes = int(tzh) * 60
        minutes += sign * int(tzm)
        tzinfo = _UTCOffset(minutes)
    else:
        tzinfo = None

    precision = len(dtm)

    year = int(dtm[0:4])

    if precision >= 6:
        month = int(dtm[4:6])
    else:
        month = 1

    if precision >= 8:
        day = int(dtm[6:8])
    else:
        day = 1

    if precision >= 10:
        hour = int(dtm[8:10])
    else:
        hour = 0

    if precision >= 12:
        minute = int(dtm[10:12])
    else:
        minute = 0

    if precision >= 14:
        delta = datetime.timedelta(seconds=float(dtm[12:]))
        second = delta.seconds
        microsecond = delta.microseconds
    else:
        second = 0
        microsecond = 0

    return datetime.datetime(
        year, month, day, hour, minute, second, microsecond, tzinfo=tzinfo
    )
