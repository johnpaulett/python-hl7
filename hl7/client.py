import argparse
import io
import math
import os.path
import socket
import sys

import hl7

SB = b"\x0b"  # <SB>, vertical tab
EB = b"\x1c"  # <EB>, file separator
CR = b"\x0d"  # <CR>, \r

FF = b"\x0c"  # <FF>, new page form feed

RECV_BUFFER = 4096


class MLLPException(Exception):
    pass


class MLLPClient:
    """
    A basic, blocking, HL7 MLLP client based upon :py:mod:`socket`.

    MLLPClient implements two methods for sending data to the server.

    * :py:meth:`MLLPClient.send` for raw data that already is wrapped in the
      appropriate MLLP container (e.g. *<SB>message<EB><CR>*).
    * :py:meth:`MLLPClient.send_message` will wrap the message in the MLLP
      container

    Can be used by the ``with`` statement to ensure :py:meth:`MLLPClient.close`
    is called::

        with MLLPClient(host, port) as client:
            client.send_message('MSH|...')

    MLLPClient takes an optional ``encoding`` parameter, defaults to UTF-8,
    for encoding unicode messages [#]_.

    MLLPClient also takes an optional ``timeout`` parameter, a positive number
    of seconds. The default, ``None``, leaves the socket's timeout unchanged
    (blocking, unless a global default was set with
    :py:func:`socket.setdefaulttimeout`), so a server that never replies makes
    :py:meth:`MLLPClient.send_message` wait forever. A ``timeout`` applies to
    each socket operation (connect, send and receive) separately; the hostname
    lookup is not covered. :py:exc:`TimeoutError` is raised when it expires.
    After a timeout the reply may still arrive later, so close the client
    rather than reuse it::

        with MLLPClient(host, port, timeout=10) as client:
            client.send_message('MSH|...')

    .. [#] http://wiki.hl7.org/index.php?title=Character_Set_used_in_v2_messages
    """

    def __init__(self, host, port, encoding="utf-8", timeout=None):
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if timeout is not None:
                self.socket.settimeout(timeout)
            self.socket.connect((host, port))
        except BaseException:
            # no client object is returned, so nobody else can close it
            self.socket.close()
            raise
        self.encoding = encoding

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, trackeback):
        self.close()

    def close(self):
        """Release the socket connection"""
        self.socket.close()

    def send_message(self, message):
        """Wraps a byte string, unicode string, or :py:class:`hl7.Message`
        in a MLLP container and send the message to the server

        If message is a byte string, we assume it is already encoded properly.
        If message is unicode or  :py:class:`hl7.Message`, it will be encoded
        according to  :py:attr:`hl7.client.MLLPClient.encoding`

        """
        if isinstance(message, bytes):
            # Assume we have the correct encoding
            binary = message
        else:
            # Encode the unicode message into a bytestring
            if isinstance(message, hl7.Message):
                message = str(message)
            binary = message.encode(self.encoding)

        # wrap in MLLP message container
        data = SB + binary + EB + CR
        return self.send(data)

    def send(self, data):
        """Low-level, direct access to the socket.send (data must be already
        wrapped in an MLLP container).  Blocks until the server returns the
        full response, ending in *<EB><CR>*, which is returned as is, still
        wrapped in its MLLP container.

        Raises :py:exc:`MLLPException` if the server closes the connection
        before the full response arrives, or :py:exc:`TimeoutError` if a
        ``timeout`` was given and expires.
        """
        # upload the data
        self.socket.sendall(data)
        # wait for the ACK/NACK. The server may send it in several pieces, so
        # keep reading until the MLLP end of message.
        response = b""
        while not response.endswith(EB + CR):
            chunk = self.socket.recv(RECV_BUFFER)
            if not chunk:
                # report only the length, the response may hold patient data
                raise MLLPException(
                    "connection closed before the full response was received "
                    f"({len(response)} bytes received)"
                )
            response += chunk
        return response


# wrappers to make testing easier
def stdout(content):
    # In Python 3, can't write bytes via sys.stdout.write
    #   http://bugs.python.org/issue18512
    if isinstance(content, bytes):
        out = sys.stdout.buffer
        newline = b"\n"
    else:
        out = sys.stdout
        newline = "\n"

    out.write(content + newline)


def stdin():
    # read_stream works on bytes, so read the binary buffer under sys.stdin.
    # A text stream with newline translation (Windows stdin, for one) can also
    # turn the "\r" segment separators into "\n". A sys.stdin that was already
    # replaced with a binary stream has no buffer and is used as is.
    return getattr(sys.stdin, "buffer", sys.stdin)


def stderr():
    return sys.stderr


def read_stream(stream, fast=False):
    """Buffer the stream and yield individual, stripped messages.

    When ``fast=True``, uses ``hl7hippo.MllpDecoder`` (requires
    ``pip install 'hl7[fast]'``).
    """
    if fast:
        from .fast import read_stream_fast

        yield from read_stream_fast(stream, recv_buffer=RECV_BUFFER)
        return

    _buffer = b""

    while True:
        data = stream.read(RECV_BUFFER)
        if data == b"":
            break
        # usually should be broken up by EB, but I have seen FF separating
        # messages
        messages = (_buffer + data).split(EB if FF not in data else FF)

        # whatever is in the last chunk is an uncompleted message, so put back
        # into the buffer
        _buffer = messages.pop(-1)

        for m in messages:
            yield m.strip(SB + CR)

    if len(_buffer.strip()) > 0:
        raise MLLPException(f"buffer not terminated: {_buffer}")


def read_loose(stream, fast=False):
    """Turn a HL7-like blob of text into a real HL7 messages.

    When ``fast=True``, uses ``hl7hippo.split_messages`` (requires
    ``pip install 'hl7[fast]'``).
    """
    if fast:
        from .fast import read_loose_fast

        yield from read_loose_fast(stream)
        return

    # look for the START_BLOCK to delineate messages
    START_BLOCK = rb"MSH|^~\&|"

    # load all the data
    data = stream.read()

    # Take out all the typical MLLP separators. In Python 3, iterating
    # through a bytestring returns ints, so we need to filter out the int
    # versions of the separators, then convert back from a list of ints to
    # a bytestring.
    # WARNING: There is an assumption here that we can treat the data as single bytes
    #   when filtering out the separators.
    separators = [bs[0] for bs in [EB, FF, SB]]
    data = bytes(b for b in data if b not in separators)
    # Windows & Unix new lines to segment separators
    data = data.replace(b"\r\n", b"\r").replace(b"\n", b"\r")

    for m in data.split(START_BLOCK):
        if not m:
            # the first element will not have any data from the split
            continue

        # strip any trailing whitespace
        m = m.strip(CR + b"\n ")

        # re-insert the START_BLOCK, which was removed via the split
        yield START_BLOCK + m


def _positive_timeout(value):
    """argparse type for ``--timeout``: a finite number of seconds above 0."""
    try:
        seconds = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid timeout: {value!r}") from None
    if not math.isfinite(seconds) or seconds <= 0:
        raise argparse.ArgumentTypeError(
            f"timeout must be a positive number of seconds, got {value!r}"
        )
    return seconds


def mllp_send():
    """Command line tool to send messages to an MLLP server"""
    # set up the command line options
    script_name = os.path.basename(sys.argv[0])
    parser = argparse.ArgumentParser(usage=script_name + " [options] <server>")

    parser.add_argument(
        "--version",
        action="store_true",
        dest="version",
        default=False,
        help="print current version and exit",
    )
    parser.add_argument(
        "-p",
        "--port",
        action="store",
        type=int,
        dest="port",
        default=6661,
        help="port to connect to",
    )
    parser.add_argument(
        "--timeout",
        action="store",
        type=_positive_timeout,
        dest="timeout",
        default=None,
        help="seconds to wait for the server before giving up (default: no timeout)",
    )
    parser.add_argument(
        "-f",
        "--file",
        dest="filename",
        help="read from FILE instead of stdin",
        metavar="FILE",
    )
    parser.add_argument(
        "-q",
        "--quiet",
        action="store_false",
        dest="verbose",
        default=True,
        help="do not print status messages to stdout",
    )
    parser.add_argument(
        "--loose",
        action="store_true",
        dest="loose",
        default=False,
        help=(
            "allow file to be a HL7-like object (\\r\\n instead "
            "of \\r). Requires that messages start with "
            '"MSH|^~\\&|". Requires --file option (no stdin)'
        ),
    )
    parser.add_argument(
        "--fast",
        action="store_true",
        dest="fast",
        default=False,
        help=(
            "use the optional hl7hippo SIMD engine for MLLP stream decoding "
            "and message splitting (requires pip install 'hl7[fast]')"
        ),
    )
    parser.add_argument("server", nargs="?")

    options = parser.parse_args()

    if options.version:
        import hl7

        stdout(hl7.__version__)
        return

    if options.server is not None:
        host = options.server
    else:
        # server not present
        parser.print_usage()
        stderr().write("server required\n")
        sys.exit(1)
        return  # for testing when sys.exit mocked

    if options.filename is not None:
        # Previously set stream to the open() handle, but then we did not
        # close the open file handle.  This new approach consumes the entire
        # file into memory before starting to process, which is not required
        # or ideal, since we can handle a stream
        with open(options.filename, "rb") as f:
            stream = io.BytesIO(f.read())
    else:
        if options.loose:
            stderr().write("--loose requires --file\n")
            sys.exit(1)
            return  # for testing when sys.exit mocked

        stream = stdin()

    use_fast = getattr(options, "fast", False)
    if use_fast:
        from .fast import _require_hl7hippo

        _require_hl7hippo()

    with MLLPClient(host, options.port, timeout=options.timeout) as client:
        message_stream = (
            read_stream(stream, fast=use_fast)
            if not options.loose
            else read_loose(stream, fast=use_fast)
        )

        for message in message_stream:
            result = client.send_message(message)
            if options.verbose:
                stdout(result)


if __name__ == "__main__":
    mllp_send()
