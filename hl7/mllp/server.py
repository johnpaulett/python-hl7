import asyncio
import inspect
import logging

from hl7.ack import AckCode, AckError, ErrorCode
from hl7.containers import Message
from hl7.exceptions import ParseException
from hl7.mllp.exceptions import InvalidBlockError, MessageTooLargeError
from hl7.mllp.streams import DEFAULT_LIMIT, start_hl7_server
from hl7.parser import create_parse_plan
from hl7.parser import parse as hl7_parse

logger = logging.getLogger(__name__)

#: Default for the most separators :py:func:`hl7.mllp.serve_hl7` accepts in one
#: message (500,000). Each one can become a Python object, so a message of mostly
#: separators needs far more memory than its size. An ORU^R01 with 20,000 OBX
#: segments has about 300,000.
#:
#: .. versionadded:: 0.6.2
DEFAULT_MAX_SEPARATORS = 500_000


async def serve_hl7(
    handler,
    host=None,
    port=None,
    *,
    limit=DEFAULT_LIMIT,
    encoding=None,
    encoding_errors=None,
    timeout=None,
    max_separators=DEFAULT_MAX_SEPARATORS,
    **kwds,
):
    """Start an MLLP server that calls `handler` for each HL7 message and
    sends back the acknowledgment it returns.

    `handler` takes an :py:class:`hl7.Message` and returns the ACK to send,
    usually built with :py:meth:`hl7.Message.create_ack`. If it returns
    ``None``, an ``AA`` ACK is sent. It can be a coroutine function, or a plain
    function, which is run in a thread with :py:func:`asyncio.to_thread` so it
    can block (e.g. on a database) without stalling other connections.

    Each connection is handled strictly in order: read one message, await the
    handler, write its ACK, then read the next message. Messages from different
    connections are handled concurrently.

    Errors are acknowledged instead of dropping the connection:

    * If `handler` raises, the exception is logged and an ``AE`` ACK is sent
      with an ERR segment (207, Application internal error), so the sender can
      retry.
    * If a block is larger than `limit`, has no start block character, cannot
      be decoded with `encoding`, has more than `max_separators` separators, or
      cannot be parsed, an ``AR`` ACK with an ERR segment is sent, and the next
      message is read. Resending the same message would fail the same way, and
      ``AR`` tells the sender not to, so one bad message doesn't block the
      sender's queue. If the message's MSH could not be read, the ACK has an
      empty MSA-2.

    The connection is closed when the peer closes it, or after `timeout`
    seconds without a complete message (default ``None``, wait forever).

    `limit`, `encoding` and `encoding_errors` are as for
    :py:func:`hl7.mllp.start_hl7_server`. The other arguments are passed to
    `loop.create_server()`; most common are `host` and `port`.

    `max_separators` is the most separators (segment, field, component,
    repetition and sub-component) a message can have, default
    :py:data:`hl7.mllp.DEFAULT_MAX_SEPARATORS`. It bounds the memory and time
    that parsing takes, which depend on the number of separators more than on
    the size. ``None`` turns it off.

    Returns the `asyncio.Server`, as :py:func:`hl7.mllp.start_hl7_server` does.

    .. versionadded:: 0.6.0

    .. versionchanged:: 0.6.2
       Added `max_separators`.
    """
    call_handler = _wrap_handler(handler)

    async def on_connection(reader, writer):
        await _serve_connection(call_handler, reader, writer, max_separators)

    return await start_hl7_server(
        on_connection,
        host,
        port,
        limit=limit,
        encoding=encoding,
        encoding_errors=encoding_errors,
        timeout=timeout,
        **kwds,
    )


def _is_async(handler):
    # also detect callable objects with an async __call__
    return inspect.iscoroutinefunction(handler) or inspect.iscoroutinefunction(
        type(handler).__call__
    )


def _wrap_handler(handler):
    if _is_async(handler):

        async def call(message):
            return await handler(message)

    else:

        async def call(message):
            result = await asyncio.to_thread(handler, message)
            if inspect.isawaitable(result):
                result = await result
            return result

    return call


async def _serve_connection(call_handler, reader, writer, max_separators):
    peername = writer.get_extra_info("peername")
    logger.debug("Connection from %s", peername)
    try:
        while True:
            try:
                ack = await _receive_and_handle(call_handler, reader, max_separators)
            except asyncio.IncompleteReadError:
                # peer closed the connection
                break
            except TimeoutError:
                logger.info("Closing idle connection from %s", peername)
                break
            except ConnectionError:
                break
            writer.writemessage(ack)
            await writer.drain()
    except ConnectionError:
        pass
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except ConnectionError:
            pass
        logger.debug("Connection from %s closed", peername)


async def _receive_and_handle(call_handler, reader, max_separators):
    """Read one message, call the handler, and return the ACK to send."""
    try:
        block = await reader.readblock()
    except MessageTooLargeError:
        logger.warning("Rejected a message larger than the limit")
        return _ack_for(
            None, AckError(text="Message exceeds the size limit"), AckCode.AR
        )
    except InvalidBlockError:
        logger.warning("Received an MLLP block without a start block character")
        return _ack_for(None, AckError(text="Invalid MLLP framing"), AckCode.AR)

    try:
        text = block.decode(reader.encoding, reader.encoding_errors)
    except UnicodeDecodeError:
        logger.warning("Could not decode a message as %s", reader.encoding)
        text = block.decode(reader.encoding, "replace")
        # The ACK repeats MSH fields, and U+FFFD can't be sent in most encodings
        text = text.encode(reader.encoding, "replace").decode(reader.encoding)
        return _ack_for(
            _parse_msh(text, max_separators),
            AckError(text="Message could not be decoded"),
            AckCode.AR,
        )

    if _has_too_many_separators(text, max_separators):
        logger.warning(
            "Rejected a message with more than %d separators", max_separators
        )
        return _ack_for(
            _parse_msh(text, max_separators),
            AckError(text="Message has too many separators"),
            AckCode.AR,
        )

    try:
        message = hl7_parse(text)
    except Exception:
        logger.warning("Could not parse a message", exc_info=True)
        return _ack_for(
            _parse_msh(text, max_separators),
            AckError(text="Message could not be parsed"),
            AckCode.AR,
        )

    try:
        ack = await call_handler(message)
    except Exception:
        logger.exception("Unhandled exception in HL7 handler")
        return _ack_for(message, AckError(ErrorCode.APPLICATION_INTERNAL_ERROR))
    if ack is None:
        ack = _ack_for(message, None, AckCode.AA)
    return ack


def _has_too_many_separators(text, max_separators):
    # a text can't have more separators than characters
    if max_separators is None or len(text) <= max_separators:
        return False
    try:
        separators = create_parse_plan(text.lstrip()).separators
    except ParseException:
        return False  # not HL7, parsing it reports that
    # Empty segments count too: they are not kept, but splitting them off has a cost
    return sum(text.count(sep) for sep in set(separators)) > max_separators


def _parse_msh(text, max_separators):
    """Parse just the MSH segment, to address an ACK for a message that could
    not be parsed. Returns ``None`` if that fails too, or if the segment alone
    has more than `max_separators` separators.
    """
    first = text.lstrip().replace("\n", "\r").split("\r", 1)[0]
    if _has_too_many_separators(first, max_separators):
        return None
    try:
        return hl7_parse(first)
    except Exception:
        logger.debug("Could not parse the MSH segment", exc_info=True)
        return None


def _ack_for(message, error, ack_code=AckCode.AE):
    """Build an ACK for `message`, falling back to a minimal ACK, with an empty
    MSA-2, when `message` is missing or has no MSH segment (a block with only a
    BHS or FHS).
    """
    if isinstance(message, Message):
        try:
            return message.create_ack(ack_code, error=error)
        except Exception:
            logger.debug("Could not build an ACK from the message", exc_info=True)

    stub = hl7_parse("MSH|^~\\&|||||||ACK^||P|\r")
    return stub.create_ack(ack_code, error=error)
