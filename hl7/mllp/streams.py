import asyncio
import logging
import warnings
from asyncio import (
    IncompleteReadError,
    LimitOverrunError,
    StreamReader,
    StreamReaderProtocol,
    StreamWriter,
    get_event_loop,
    iscoroutine,
)

from hl7.mllp.exceptions import InvalidBlockError, MessageTooLargeError
from hl7.parser import parse as hl7_parse

logger = logging.getLogger(__name__)

START_BLOCK = b"\x0b"
END_BLOCK = b"\x1c"
CARRIAGE_RETURN = b"\x0d"

#: Default maximum size, in bytes, of one MLLP block (16 MiB). Big enough for
#: messages that carry embedded documents (e.g. a base64 PDF in an OBX of type
#: ED), but still bounded so a misbehaving peer cannot use up all the memory.
DEFAULT_LIMIT = 16 * 1024 * 1024


async def open_hl7_connection(
    host=None,
    port=None,
    *,
    loop=None,
    limit=DEFAULT_LIMIT,
    encoding=None,
    encoding_errors=None,
    timeout=None,
    **kwds,
):
    """A wrapper for `loop.create_connection()` returning a (reader, writer) pair.

    The reader returned is a :py:class:`hl7.mllp.HL7StreamReader` instance; the writer is a
    :py:class:`hl7.mllp.HL7StreamWriter` instance.

    The arguments are all the usual arguments to create_connection()
    except `protocol_factory`; most common are positional `host` and `port`,
    with various optional keyword arguments following.

    Additional optional keyword arguments are `loop` (to set the event loop
    instance to use), `limit` (the maximum size in bytes of one MLLP block,
    passed to the :py:class:`hl7.mllp.HL7StreamReader`, default
    :py:data:`hl7.mllp.DEFAULT_LIMIT`), `encoding` (to set the encoding on the
    :py:class:`hl7.mllp.HL7StreamReader` and :py:class:`hl7.mllp.HL7StreamWriter`),
    `encoding_errors` (to set the encoding_errors on the
    :py:class:`hl7.mllp.HL7StreamReader` and :py:class:`hl7.mllp.HL7StreamWriter`)
    and `timeout` (seconds to wait for each complete block in
    :py:meth:`~hl7.mllp.MLLPStreamReader.readblock`, default ``None`` waits
    forever).

    .. versionchanged:: 0.6.0
       `limit` defaults to 16 MiB instead of asyncio's 64 KiB. Added `timeout`.
    """
    if loop is None:
        loop = get_event_loop()
    else:
        warnings.warn(
            "The loop argument is deprecated since Python 3.8, "
            "and scheduled for removal in Python 3.10.",
            DeprecationWarning,
            stacklevel=2,
        )
    reader = HL7StreamReader(
        limit=limit,
        loop=loop,
        encoding=encoding,
        encoding_errors=encoding_errors,
        timeout=timeout,
    )
    protocol = HL7StreamProtocol(
        reader, loop=loop, encoding=encoding, encoding_errors=encoding_errors
    )
    transport, _ = await loop.create_connection(lambda: protocol, host, port, **kwds)
    writer = HL7StreamWriter(
        transport, protocol, reader, loop, encoding, encoding_errors
    )
    return reader, writer


async def start_hl7_server(
    client_connected_cb,
    host=None,
    port=None,
    *,
    loop=None,
    limit=DEFAULT_LIMIT,
    encoding=None,
    encoding_errors=None,
    timeout=None,
    **kwds,
):
    """Start a socket server, call back for each client connected.

    The first parameter, `client_connected_cb`, takes two parameters:
    `client_reader`, `client_writer`.  `client_reader` is a
    :py:class:`hl7.mllp.HL7StreamReader` object, while `client_writer`
    is a :py:class:`hl7.mllp.HL7StreamWriter` object.  This
    parameter can either be a plain callback function or a coroutine;
    if it is a coroutine, it will be automatically converted into a
    `Task`.

    The rest of the arguments are all the usual arguments to
    `loop.create_server()` except `protocol_factory`; most common are
    positional `host` and `port`, with various optional keyword arguments
    following.

    Additional optional keyword arguments are `loop` (to set the event loop
    instance to use), `limit` (the maximum size in bytes of one MLLP block,
    default :py:data:`hl7.mllp.DEFAULT_LIMIT`), `encoding` and
    `encoding_errors` (used to decode and encode messages), and `timeout`
    (seconds to wait for each complete block, see
    :py:meth:`~hl7.mllp.MLLPStreamReader.readblock`; default ``None`` waits
    forever).

    If the callback is a coroutine and raises (for example ``TimeoutError``
    from `timeout`), the connection is closed.

    The return value is the same as `loop.create_server()`, i.e. a
    `Server` object which can be used to stop the service.

    .. versionchanged:: 0.6.0
       `limit` defaults to 16 MiB instead of asyncio's 64 KiB. Added `timeout`.
       The connection is closed when the callback coroutine raises.
    """
    if loop is None:
        loop = get_event_loop()
    else:
        warnings.warn(
            "The loop argument is deprecated since Python 3.8, "
            "and scheduled for removal in Python 3.10.",
            DeprecationWarning,
            stacklevel=2,
        )

    def factory():
        reader = HL7StreamReader(
            limit=limit,
            loop=loop,
            encoding=encoding,
            encoding_errors=encoding_errors,
            timeout=timeout,
        )
        protocol = HL7StreamProtocol(
            reader,
            client_connected_cb,
            loop=loop,
            encoding=encoding,
            encoding_errors=encoding_errors,
        )
        return protocol

    return await loop.create_server(factory, host, port, **kwds)


class MLLPStreamReader(StreamReader):
    """A :py:class:`asyncio.StreamReader` that reads MLLP blocks.

    `limit` is the maximum size in bytes of one block (default
    :py:data:`hl7.mllp.DEFAULT_LIMIT`). `timeout`, if set, is the number of
    seconds :py:meth:`readblock` waits for a complete block.

    .. versionchanged:: 0.6.0
       `limit` defaults to 16 MiB instead of asyncio's 64 KiB. Added `timeout`.
    """

    def __init__(self, limit=DEFAULT_LIMIT, loop=None, timeout=None):
        super().__init__(limit, loop)
        self.timeout = timeout

    async def readblock(self):
        """Read a chunk of data from the stream until the block termination
        separator (b'\\x1c\\x0d') are found.

        On success, the data and separator will be removed from the
        internal buffer (consumed). Returned data will not include the
        separator at the end or the MLLP start block character (b'\\x0b') at the
        beginning.

        Bytes before the start block character, such as a stray ``\\n`` or
        ``\\r`` a sender writes between messages, are discarded and logged on
        the ``hl7.mllp.streams`` logger: at ``DEBUG`` if they are all
        whitespace, otherwise at ``WARNING``. If the block has no start
        block character at all, :py:class:`hl7.mllp.InvalidBlockError` is
        raised.

        Configured stream limit is used to check result. Limit sets the
        maximal length of data that can be returned, not counting the
        separator. If the limit is reached,
        :py:class:`hl7.mllp.MessageTooLargeError` is raised, after the rest of
        the oversized block (up to and including the next separator) has been
        read and discarded, so the next call reads the next block. The error is
        also a ``ValueError``, which earlier versions raised.

        If an EOF occurs and the complete separator is still not found,
        an IncompleteReadError exception will be raised, and the internal
        buffer will be reset.  The IncompleteReadError.partial attribute
        may contain the separator partially.

        If `timeout` is set and no complete block arrives within that many
        seconds, ``TimeoutError`` is raised. Data received so far stays in the
        buffer.

        If stream was paused, this function will automatically resume it if
        needed.
        """
        if self.timeout is None:
            return await self._readblock()
        async with asyncio.timeout(self.timeout):
            return await self._readblock()

    async def _readblock(self):
        sep = END_BLOCK + CARRIAGE_RETURN
        seplen = len(sep)
        try:
            block = await self.readuntil(sep)
        except LimitOverrunError as loe:
            if self._buffer.startswith(sep, loe.consumed):
                del self._buffer[: loe.consumed + seplen]
                self._maybe_resume_transport()
            else:
                await self._discard_until(sep, loe.consumed)
            raise MessageTooLargeError(
                f"MLLP block is larger than the limit of {self._limit} bytes"
            ) from None
        start = block.find(START_BLOCK)
        if start == -1:
            raise InvalidBlockError(
                "Block does not begin with Start Block character <VT>"
            )
        if start > 0:
            # Whitespace between blocks is a common, harmless quirk; anything
            # else may mean a lost or corrupted message.
            level = logging.DEBUG if block[:start].isspace() else logging.WARNING
            logger.log(
                level,
                "Discarded %d bytes before the MLLP Start Block character <VT>",
                start,
            )
        return block[start + 1 : -seplen]

    async def _discard_until(self, sep, consumed):
        """Discard data up to and including the next `sep`, without holding
        more than `limit` bytes in the buffer. `consumed` bytes at the start of
        the buffer are known not to contain `sep`.
        """
        seplen = len(sep)
        while True:
            del self._buffer[:consumed]
            self._maybe_resume_transport()
            try:
                await self.readuntil(sep)
                return
            except LimitOverrunError as loe:
                if self._buffer.startswith(sep, loe.consumed):
                    del self._buffer[: loe.consumed + seplen]
                    self._maybe_resume_transport()
                    return
                consumed = loe.consumed
            except IncompleteReadError:
                # EOF before the end of the oversized block, nothing left
                return


class MLLPStreamWriter(StreamWriter):
    def __init__(self, transport, protocol, reader, loop):
        super().__init__(transport, protocol, reader, loop)

    def writeblock(self, data):
        """Write a block of data to the stream,
        encapsulating the block with b'\\x0b' at the beginning
        and b'\\x1c\\x0d' at the end.
        """
        self.write(START_BLOCK + data + END_BLOCK + CARRIAGE_RETURN)


class HL7StreamProtocol(StreamReaderProtocol):
    def __init__(
        self,
        stream_reader,
        client_connected_cb=None,
        loop=None,
        encoding=None,
        encoding_errors=None,
    ):
        super().__init__(stream_reader, client_connected_cb, loop)
        self._encoding = encoding
        self._encoding_errors = encoding_errors

    def connection_made(self, transport):
        # _reject_connection not added until 3.8
        if getattr(self, "_reject_connection", False):
            context = {
                "message": (
                    "An open stream was garbage collected prior to "
                    "establishing network connection; "
                    'call "stream.close()" explicitly.'
                )
            }
            if self._source_traceback:
                context["source_traceback"] = self._source_traceback
            self._loop.call_exception_handler(context)
            transport.abort()
            return
        self._transport = transport
        reader = self._stream_reader
        if reader is not None:
            reader.set_transport(transport)
        self._over_ssl = transport.get_extra_info("sslcontext") is not None
        if self._client_connected_cb is not None:
            self._stream_writer = HL7StreamWriter(
                transport,
                self,
                reader,
                self._loop,
                self._encoding,
                self._encoding_errors,
            )
            res = self._client_connected_cb(reader, self._stream_writer)
            if iscoroutine(res):
                # Keep a reference to the task, and close the connection if
                # the callback raises (e.g. TimeoutError), as
                # asyncio.StreamReaderProtocol does.
                def callback(task):
                    if task.cancelled():
                        transport.close()
                        return
                    exc = task.exception()
                    if exc is not None:
                        self._loop.call_exception_handler(
                            {
                                "message": "Unhandled exception in client_connected_cb",
                                "exception": exc,
                                "transport": transport,
                            }
                        )
                        transport.close()

                self._task = self._loop.create_task(res)
                self._task.add_done_callback(callback)
            self._strong_reader = None


class HL7StreamReader(MLLPStreamReader):
    def __init__(
        self,
        limit=DEFAULT_LIMIT,
        loop=None,
        encoding=None,
        encoding_errors=None,
        timeout=None,
    ):
        super().__init__(limit=limit, loop=loop, timeout=timeout)
        self.encoding = encoding
        self.encoding_errors = encoding_errors

    @property
    def encoding(self):
        return self._encoding

    @encoding.setter
    def encoding(self, encoding):
        if encoding and not isinstance(encoding, str):
            raise TypeError("encoding must be a str or None")
        self._encoding = encoding or "ascii"

    @property
    def encoding_errors(self):
        return self._encoding_errors

    @encoding_errors.setter
    def encoding_errors(self, encoding_errors):
        if encoding_errors and not isinstance(encoding_errors, str):
            raise TypeError("encoding_errors must be a str or None")
        self._encoding_errors = encoding_errors or "strict"

    async def readmessage(self):
        """Reads a full HL7 message from the stream.

        This will return an :py:class:`hl7.Message`.

        If `limit` is reached, :py:class:`hl7.mllp.MessageTooLargeError` (a
        ``ValueError``) is raised, and the oversized block is discarded. Limit
        is compared against the block without the separator.

        If an invalid MLLP block is encountered, :py:class:`hl7.mllp.InvalidBlockError` will be
        raised.

        If `timeout` is set and no complete block arrives in time,
        ``TimeoutError`` is raised.

        See :py:meth:`hl7.mllp.MLLPStreamReader.readblock`.
        """
        block = await self.readblock()
        return hl7_parse(block.decode(self.encoding, self.encoding_errors))


class HL7StreamWriter(MLLPStreamWriter):
    def __init__(
        self, transport, protocol, reader, loop, encoding=None, encoding_errors=None
    ):
        super().__init__(transport, protocol, reader, loop)
        self.encoding = encoding
        self.encoding_errors = encoding_errors

    @property
    def encoding(self):
        return self._encoding

    @encoding.setter
    def encoding(self, encoding):
        if encoding and not isinstance(encoding, str):
            raise TypeError("encoding must be a str or None")
        self._encoding = encoding or "ascii"

    @property
    def encoding_errors(self):
        return self._encoding_errors

    @encoding_errors.setter
    def encoding_errors(self, encoding_errors):
        if encoding_errors and not isinstance(encoding_errors, str):
            raise TypeError("encoding_errors must be a str or None")
        self._encoding_errors = encoding_errors or "strict"

    def writemessage(self, message):
        """Writes an :py:class:`hl7.Message` to the stream."""
        self.writeblock(str(message).encode(self.encoding, self.encoding_errors))
