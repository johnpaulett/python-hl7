MLLP using asyncio
==================

.. versionadded:: 0.4.1

.. note::

   To use the examples below, install the required packages first, e.g.
   ``pip install aiorun hl7``.

python-hl7 includes classes for building HL7 clients and
servers using asyncio. The underlying protocol for these
clients and servers is MLLP.

The `hl7.mllp` package is designed the same as
the `asyncio.streams` package. `Examples in that documentation
<https://docs.python.org/3/library/asyncio-stream.html>`_
may be of assistance in writing production senders and
receivers.

HL7 Sender
----------

.. code:: python

    import asyncio
    # Using the third party `aiorun` instead of the `asyncio.run()` to avoid
    # boilerplate.
    import aiorun

    import hl7
    from hl7.mllp import open_hl7_connection


    async def main():
        message = 'MSH|^~\\&|GHH LAB|ELAB-3|GHH OE|BLDG4|200202150930||ORU^R01|CNTRL-3456|P|2.4\r'
        message += 'PID|||555-44-4444||EVERYWOMAN^EVE^E^^^^L|JONES|196203520|F|||153 FERNWOOD DR.^^STATESVILLE^OH^35292||(206)3345232|(206)752-121||||AC555444444||67-A4335^OH^20030520\r'
        message += 'OBR|1|845439^GHH OE|1045813^GHH LAB|1554-5^GLUCOSE|||200202150730||||||||555-55-5555^PRIMARY^PATRICIA P^^^^MD^^LEVEL SEVEN HEALTHCARE, INC.|||||||||F||||||444-44-4444^HIPPOCRATES^HOWARD H^^^^MD\r'
        message += 'OBX|1|SN|1554-5^GLUCOSE^POST 12H CFST:MCNC:PT:SER/PLAS:QN||^182|mg/dl|70_105|H|||F\r'

        # Open the connection to the HL7 receiver.
        # Using wait_for is optional, but recommended so
        # a dead receiver won't block you for long
        hl7_reader, hl7_writer = await asyncio.wait_for(
            open_hl7_connection("127.0.0.1", 2575),
            timeout=10,
        )

        hl7_message = hl7.parse(message)

        # Write the HL7 message, and then wait for the writer
        # to drain to actually send the message
        hl7_writer.writemessage(hl7_message)
        await hl7_writer.drain()
        print(f'Sent message\n {hl7_message}'.replace('\r', '\n'))

        # Now wait for the ACK message from the receiver
        hl7_ack = await asyncio.wait_for(
          hl7_reader.readmessage(),
          timeout=10
        )
        print(f'Received ACK\n {hl7_ack}'.replace('\r', '\n'))


    aiorun.run(main(), stop_on_unhandled_errors=True)

HL7 Receiver
------------

.. versionadded:: 0.6.0

:py:func:`hl7.mllp.serve_hl7` runs the usual receiver loop for you. Give it a
handler that takes an :py:class:`hl7.Message` and returns the ACK to send:

.. code:: python

    import asyncio

    import hl7
    from hl7.ack import AckCode, AckError, ErrorCode
    from hl7.mllp import serve_hl7


    async def handle(message):
        if message["MSH.9.1.1"] != "ADT":
            return message.create_ack(
                AckCode.AR, error=AckError(ErrorCode.UNSUPPORTED_MESSAGE_TYPE)
            )
        await store(message)  # your code
        return message.create_ack()


    async def main():
        server = await serve_hl7(handle, port=2575, timeout=300)
        async with server:
            await server.serve_forever()


    asyncio.run(main())

On each connection, ``serve_hl7`` reads one message, awaits the handler, writes
the ACK it returns, and only then reads the next message. Senders wait for each
ACK, and handling messages from one connection concurrently could reorder the
ACKs and the work behind them. Separate connections are handled concurrently.

* If the handler returns ``None``, an ``AA`` ACK is sent.
* A plain (non-async) handler is run with :py:func:`asyncio.to_thread`, so it
  can block on a database or ORM without stalling other connections.
* If the handler raises, the exception is logged on the ``hl7.mllp.server``
  logger and an ``AE`` ACK is sent with ERR code 207 (Application internal
  error), so the sender can retry. The exception text is not sent.
* A message over ``limit``, a block without a *<VT>*, or a message that can't
  be decoded or parsed gets an ``AR`` ACK with an ERR segment, and the
  connection carries on with the next message. Resending it would fail the
  same way, so ``AR`` tells the sender not to, rather than letting one bad
  message block its queue. If its MSH can't be read, MSA-2 is empty.
* A message with more than ``max_separators`` separators (default
  :py:data:`hl7.mllp.DEFAULT_MAX_SEPARATORS`, 500,000) gets an ``AR`` ACK too.
  Parsing makes an object for each part of a message, so this bounds memory
  better than ``limit`` does. Raise it, or pass ``None``, if you expect messages
  with more parts. Other connections wait while a message is parsed, which can
  take a second or more near the default, so use a lower value for a server that
  senders you don't trust can reach. This only applies to ``serve_hl7``, not to
  the low-level receiver below.
* ``timeout`` closes a connection that sends no complete message for that many
  seconds. ``limit``, ``encoding`` and ``encoding_errors`` work as for
  :py:func:`~hl7.mllp.start_hl7_server` (see below).

See :doc:`ack` for building ACKs with ERR segments.

Low-level receiver
^^^^^^^^^^^^^^^^^^

For full control, :py:func:`hl7.mllp.start_hl7_server` gives your callback the
reader and writer for each connection:

.. code:: python

    import asyncio
    # Using the third party `aiorun` instead of the `asyncio.run()` to avoid
    # boilerplate.
    import aiorun

    import hl7
    from hl7.mllp import start_hl7_server


    async def process_hl7_messages(hl7_reader, hl7_writer):
        """This will be called every time a socket connects
        with us.
        """
        peername = hl7_writer.get_extra_info("peername")
        print(f"Connection established {peername}")
        try:
            # We're going to keep listening until the writer
            # is closed. Only writers have closed status.
            while not hl7_writer.is_closing():
                hl7_message = await hl7_reader.readmessage()
                print(f'Received message\n {hl7_message}'.replace('\r', '\n'))
                # Now let's send the ACK and wait for the
                # writer to drain
                hl7_writer.writemessage(hl7_message.create_ack())
                await hl7_writer.drain()
        except asyncio.IncompleteReadError:
            # Oops, something went wrong, if the writer is not
            # closed or closing, close it.
            if not hl7_writer.is_closing():
                hl7_writer.close()
                await hl7_writer.wait_closed()
        print(f"Connection closed {peername}")


    async def main():
        try:
            # Start the server in a with clause to make sure we
            # close it
            async with await start_hl7_server(
                process_hl7_messages, port=2575
            ) as hl7_server:
                # And now we server forever. Or until we are
                # cancelled...
                await hl7_server.serve_forever()
        except asyncio.CancelledError:
            # Cancelled errors are expected
            pass
        except Exception:
            print("Error occurred in main")


    aiorun.run(main(), stop_on_unhandled_errors=True)


Limits, framing and timeouts
----------------------------

.. versionchanged:: 0.6.0

**Size limit.** ``limit`` is the largest MLLP block, in bytes, that
:py:func:`~hl7.mllp.start_hl7_server`, :py:func:`~hl7.mllp.open_hl7_connection`
and the stream readers accept. It defaults to
:py:data:`hl7.mllp.DEFAULT_LIMIT` (16 MiB). Messages often go well past
asyncio's own 64 KiB default, for example an ORU^R01 with a base64 encoded PDF
or image in an OBX segment of type ED. The limit is still bounded so a
misbehaving peer cannot use up all the memory; raise it if you expect bigger
messages.

A block over the limit raises :py:class:`hl7.mllp.MessageTooLargeError` (a
subclass of both :py:class:`hl7.mllp.InvalidBlockError` and ``ValueError``).
The rest of the oversized block is read and discarded, so the connection stays
in sync and the next ``readmessage()`` returns the next message. A receiver can
log the error and reply with an ``AE`` acknowledgment.

**Framing tolerance.** Some senders write a stray byte between messages, most
often ``\n`` or ``\r`` after the *<FS><CR>* that ends a block. Bytes before the
*<VT>* start block character are discarded, and logged on the
``hl7.mllp.streams`` logger (``DEBUG`` for whitespace, ``WARNING`` for anything
else). A block with no *<VT>* at all still raises
:py:class:`hl7.mllp.InvalidBlockError`.

**Timeouts.** Pass ``timeout`` (in seconds) to
:py:func:`~hl7.mllp.start_hl7_server` or
:py:func:`~hl7.mllp.open_hl7_connection` to bound how long ``readmessage()`` and
``readblock()`` wait for a complete block. When it passes, ``TimeoutError`` is
raised. Without a timeout, a peer that connects and goes silent, or sends half
a block and stops, holds its connection open forever. The default is ``None``
(wait forever), so existing receivers that keep idle connections open are not
affected.

If a ``start_hl7_server`` callback coroutine raises, including with this
``TimeoutError``, the connection is closed and the exception is passed to the
event loop's exception handler.

.. code:: python

    server = await start_hl7_server(
        process_hl7_messages,
        port=2575,
        limit=32 * 1024 * 1024,  # 32 MiB
        timeout=300,  # close connections idle for 5 minutes
    )
