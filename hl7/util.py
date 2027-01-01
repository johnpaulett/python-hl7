import datetime
import logging
import random
import string

logger = logging.getLogger(__name__)


def ishl7(line):
    """Determines whether a *line* looks like an HL7 message.
    This method only does a cursory check and does not fully
    validate the message.

    :rtype: bool
    """
    # Prevent issues if the line is empty
    if not line:
        return False
    msh = line.strip()[:4]
    if len(msh) != 4:
        return False
    return msh[:3] == "MSH" and line.count("\rMSH" + msh[3]) == 0


def isbatch(line):
    """
    Batches are wrapped in BHS / BTS or have more than one
    message
    BHS = batch header segment
    BTS = batch trailer segment
    """
    return line and (
        line.strip()[:3] == "BHS"
        or (line.count("MSH") > 1 and line.strip()[:3] != "FHS")
    )


def isfile(line):
    """
    Files are wrapped in FHS / FTS, or may be a batch
    FHS = file header segment
    FTS = file trailer segment
    """
    return line and (line.strip()[:3] == "FHS" or isbatch(line))


def split_file(hl7file):
    """
    Given a file, split out the messages.
    Does not do any validation on the message.
    Throws away batch and file segments.
    """
    rv = []
    for line in hl7file.split("\r"):
        line = line.strip()
        if line[:3] in ["FHS", "BHS", "FTS", "BTS"]:
            continue
        if line[:3] == "MSH":
            newmsg = [line]
            rv.append(newmsg)
        else:
            if len(rv) == 0:
                logger.error("Segment received before message header [%s]", line)
                continue
            rv[-1].append(line)
    rv = ["\r".join(msg) for msg in rv]
    for i, msg in enumerate(rv):
        if msg[-1] != "\r":
            rv[i] = msg + "\r"
    return rv


alphanumerics = string.ascii_uppercase + string.digits


def generate_message_control_id():
    """Generate a unique 20 character message id.

    See http://www.hl7resources.com/Public/index.html?a55433.htm
    """
    d = datetime.datetime.now(datetime.UTC)
    # Strip off the decade, ID only has to be unique for 3 years.
    # So now we have a 16 char timestamp.
    timestamp = d.strftime("%y%j%H%M%S%f")[1:]
    # Add 4 chars of uniqueness
    unique = "".join(random.sample(alphanumerics, 4))
    return timestamp + unique


def escape(container, field, app_map=None):
    """
    See: http://www.hl7standards.com/blog/2006/11/02/hl7-escape-sequences/

    To process this correctly, the full set of separators (MSH.1/MSH.2) needs to be known.

    Pass through the message. Replace recognised characters with their escaped
    version. Return an ascii encoded string, unless the field has characters
    above U+00FF.

    Functionality:

    *   Replace separator characters (2.10.4)
    *   replace application defined characters (2.10.7)
    *   Replace non-ascii values up to U+00FF with hex versions using HL7
        conventions (2.10.5). A hex escape holds one byte per pair of digits,
        so characters above U+00FF are kept as they are.

    Incomplete:

    *   replace highlight characters (2.10.3)
    *   How to handle the rich text substitutions.
    *   Merge contiguous hex values

    .. versionchanged:: 0.6.2
       Characters above U+00FF are kept instead of written as their code
       point in hex, which ``unescape()`` read back as other characters.
    """
    if not field:
        return field

    esc = str(container.esc)

    DEFAULT_MAP = {
        container.separators[1]: "F",  # 2.10.4
        container.separators[2]: "R",
        container.separators[3]: "S",
        container.separators[4]: "T",
        container.esc: "E",
        "\r": ".br",  # 2.10.6
    }

    rv = []
    for offset, c in enumerate(field):
        if app_map and c in app_map:
            rv.append(esc + app_map[c] + esc)
        elif c in DEFAULT_MAP:
            rv.append(esc + DEFAULT_MAP[c] + esc)
        elif 0x20 <= ord(c) <= 0x7E or ord(c) > 0xFF:
            # A hex escape holds one byte per pair of digits (2.10.5), so a
            # character above U+00FF has none. It is kept as it is.
            rv.append(c)
        else:
            # hex escape, always at least two digits (\X0a\, not \X a\)
            rv.append(f"{esc}X{ord(c):02x}{esc}")

    return "".join(rv)


# Most characters that the repeat counts of formatting commands (\.in5\, \.sp3\)
# can add to one value. The counts come from the message, so without a limit a few
# bytes could ask for gigabytes. A long value can add more, up to a multiple of its
# length, so that a long report keeps all its line breaks and indents.
_MAX_REPEATED_CHARS = 64 * 1024
_MAX_REPEATED_RATIO = 16


def unescape(container, field, app_map=None):
    """
    See: http://www.hl7standards.com/blog/2006/11/02/hl7-escape-sequences/

    To process this correctly, the full set of separators (MSH.1/MSH.2) needs to be known.

    This will convert the identifiable sequences.
    If the application provides mapping, these are also used.
    Items which cannot be mapped are removed

    For example, the App Map count provide N, H, Zxxx values

    Chapter 2: Section 2.10

    At the moment, this functionality can:

    *   replace the parsing characters (2.10.4)
    *   replace highlight characters (2.10.3)
    *   replace hex characters. (2.10.5)
    *   replace rich text characters (2.10.6)
    *   replace application defined characters (2.10.7)

    It cannot:

    *   switch code pages / ISO IR character sets

    A formatting command whose repeat count is not a number, or would bring the text
    added by repeat counts above 64 KiB (or 16 times the length of the value, if that
    is more), is removed.

    An escape character without a closing escape character is kept as text,
    together with the characters after it.

    .. versionchanged:: 0.6.1
       An unterminated escape sequence is kept instead of removed.

    .. versionchanged:: 0.6.2
       Limited the text that repeat counts can add, and a count that is not a
       number no longer raises ValueError. Sequences that can't be decoded are
       logged once per value, without the value.
    """
    if not field or field.find(container.esc) == -1:
        return field

    DEFAULT_MAP = {
        "H": "_",  # Override using the APP MAP: 2.10.3
        "N": "_",  # Override using the APP MAP
        "F": container.separators[1],  # 2.10.4
        "R": container.separators[2],
        "S": container.separators[3],
        "T": container.separators[4],
        "E": container.esc,
        ".br": "\r",  # 2.10.6
        ".sp": "\r",
        ".fi": "",
        ".nf": "",
        ".in": "    ",
        ".ti": "    ",
        ".sk": " ",
        ".ce": "\r",
    }

    rv = []
    collecting = []
    in_seq = False
    max_repeated = max(_MAX_REPEATED_CHARS, _MAX_REPEATED_RATIO * len(field))
    repeated = 0
    over_limit = 0
    ignored = 0
    for offset, c in enumerate(field):
        if in_seq:
            if c == container.esc:
                in_seq = False
                value = "".join(collecting)
                collecting = []
                if not value:
                    ignored += 1
                    continue
                if app_map and value in app_map:
                    rv.append(app_map[value])
                elif value in DEFAULT_MAP:
                    rv.append(DEFAULT_MAP[value])
                elif value.startswith(".") and (
                    (app_map and value[:3] in app_map) or value[:3] in DEFAULT_MAP
                ):
                    # Substitution with a number of repetitions defined (2.10.6)
                    if app_map and value[:3] in app_map:
                        ch = app_map[value[:3]]
                    else:
                        ch = DEFAULT_MAP[value[:3]]
                    try:
                        # negative counts are valid for .in and .ti, and add nothing
                        count = max(int(value[3:]), 0)
                    except ValueError:
                        ignored += 1
                        continue
                    # the count is checked by itself for a ch that is empty
                    if max(count, repeated + len(ch) * count) > max_repeated:
                        over_limit += 1
                        continue
                    repeated += len(ch) * count
                    rv.append(ch * count)

                elif value[0] in ("C", "M"):
                    # Switch to another single byte (C) or multi byte (M)
                    # character set (2.10.2), not implemented
                    ignored += 1
                elif value[0] == "X":  # Hex encoded Bytes: 2.10.5
                    value = value[1:]
                    try:
                        # a list, so that nothing is added if any pair is invalid
                        rv += [
                            chr(int(value[off : off + 2], 16))
                            for off in range(0, len(value), 2)
                        ]
                    except ValueError:
                        ignored += 1
                else:
                    ignored += 1
            else:
                collecting.append(c)
        elif c == container.esc:
            in_seq = True
        else:
            rv.append(str(c))

    if in_seq:
        # No closing escape character (HL7 v2.5.1 section 2.7.1 requires one).
        # Keep the escape character and what follows it, rather than drop it.
        logger.warning(
            "Unterminated escape sequence at %d", len(field) - len(collecting) - 1
        )
        rv.append(container.esc)
        rv.extend(collecting)

    # One record for the whole value, without its text: it can hold patient data, and
    # a message can have any number of these sequences.
    if over_limit:
        logger.warning(
            "Removed %d formatting commands, their repeat counts add more than %d"
            " characters",
            over_limit,
            max_repeated,
        )
    if ignored:
        logger.warning("Ignored %d escape sequences that can't be decoded", ignored)

    return "".join(rv)
