import asyncio
import asyncio.streams
from unittest import IsolatedAsyncioTestCase
from unittest.mock import create_autospec

import hl7
import hl7.mllp

START_BLOCK = b"\x0b"
END_BLOCK = b"\x1c"
CARRIAGE_RETURN = b"\x0d"


class MLLPStreamWriterTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.transport = create_autospec(asyncio.Transport)

    async def asyncSetUp(self):
        self.writer = hl7.mllp.MLLPStreamWriter(
            self.transport,
            create_autospec(asyncio.streams.StreamReaderProtocol),
            create_autospec(hl7.mllp.MLLPStreamReader),
            asyncio.get_running_loop(),
        )

    def test_writeblock(self):
        self.writer.writeblock(b"foobar")
        self.transport.write.assert_called_with(
            START_BLOCK + b"foobar" + END_BLOCK + CARRIAGE_RETURN
        )


class MLLPStreamReaderTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.reader = hl7.mllp.MLLPStreamReader()

    async def test_readblock(self):
        self.reader.feed_data(START_BLOCK + b"foobar" + END_BLOCK + CARRIAGE_RETURN)
        block = await self.reader.readblock()
        self.assertEqual(block, b"foobar")


class HL7StreamWriterTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.transport = create_autospec(asyncio.Transport)

    async def asyncSetUp(self):
        def mock_cb(reader, writer):
            pass

        reader = create_autospec(asyncio.streams.StreamReader)

        self.writer = hl7.mllp.HL7StreamWriter(
            self.transport,
            hl7.mllp.HL7StreamProtocol(reader, mock_cb, asyncio.get_running_loop()),
            reader,
            asyncio.get_running_loop(),
        )

    def test_writemessage(self):
        message = r"MSH|^~\&|LABADT|DH|EPICADT|DH|201301011228||ACK^A01^ACK|HL7ACK00001|P|2.3\r"
        message += "MSA|AA|HL7MSG00001\r"
        hl7_message = hl7.parse(message)
        self.writer.writemessage(hl7_message)
        self.transport.write.assert_called_with(
            START_BLOCK + message.encode() + END_BLOCK + CARRIAGE_RETURN
        )


class HL7StreamReaderTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.reader = hl7.mllp.HL7StreamReader()

    async def test_readblock(self):
        message = r"MSH|^~\&|LABADT|DH|EPICADT|DH|201301011228||ACK^A01^ACK|HL7ACK00001|P|2.3\r"
        message += "MSA|AA|HL7MSG00001\r"
        self.reader.feed_data(
            START_BLOCK + message.encode() + END_BLOCK + CARRIAGE_RETURN
        )
        hl7_message = await self.reader.readmessage()
        self.assertEqual(str(hl7_message), str(hl7.parse(message)))


SAMPLE = (
    r"MSH|^~\&|LABADT|DH|EPICADT|DH|201301011228||ORU^R01|HL7MSG00001|P|2.5"
    "\r"
    "PID|||555-44-4444\r"
)


def block(data):
    return START_BLOCK + data + END_BLOCK + CARRIAGE_RETURN


class MLLPLimitTest(IsolatedAsyncioTestCase):
    def test_default_limit(self):
        self.assertEqual(hl7.mllp.DEFAULT_LIMIT, 16 * 1024 * 1024)
        self.assertEqual(hl7.mllp.MLLPStreamReader()._limit, hl7.mllp.DEFAULT_LIMIT)
        self.assertEqual(hl7.mllp.HL7StreamReader()._limit, hl7.mllp.DEFAULT_LIMIT)

    def test_message_too_large_error_types(self):
        # Callers that caught ValueError or InvalidBlockError still work
        self.assertTrue(issubclass(hl7.mllp.MessageTooLargeError, ValueError))
        self.assertTrue(
            issubclass(hl7.mllp.MessageTooLargeError, hl7.mllp.InvalidBlockError)
        )

    async def test_reads_block_larger_than_64k(self):
        reader = hl7.mllp.MLLPStreamReader()
        data = b"x" * (200 * 1024)
        reader.feed_data(block(data))
        self.assertEqual(await reader.readblock(), data)

    async def test_too_large_separator_in_buffer(self):
        reader = hl7.mllp.MLLPStreamReader(limit=10)
        reader.feed_data(block(b"x" * 50) + block(b"next"))
        with self.assertRaises(hl7.mllp.MessageTooLargeError):
            await reader.readblock()
        # the oversized block is consumed, the next one is intact
        self.assertEqual(await reader.readblock(), b"next")

    async def test_too_large_separator_arrives_later(self):
        reader = hl7.mllp.MLLPStreamReader(limit=10)
        task = asyncio.create_task(reader.readblock())
        reader.feed_data(START_BLOCK + b"x" * 30)
        await asyncio.sleep(0)
        # more of the oversized block, with the separator split across feeds
        reader.feed_data(b"y" * 30 + END_BLOCK)
        await asyncio.sleep(0)
        reader.feed_data(CARRIAGE_RETURN + block(b"next"))
        with self.assertRaises(hl7.mllp.MessageTooLargeError):
            await task
        self.assertEqual(await reader.readblock(), b"next")
        # the discarded data was not kept in the buffer
        self.assertEqual(len(reader._buffer), 0)

    async def test_too_large_then_eof(self):
        reader = hl7.mllp.MLLPStreamReader(limit=10)
        reader.feed_data(START_BLOCK + b"x" * 30)
        reader.feed_eof()
        with self.assertRaises(hl7.mllp.MessageTooLargeError):
            await reader.readblock()
        with self.assertRaises(asyncio.IncompleteReadError):
            await reader.readblock()

    async def test_hl7_reader_too_large(self):
        reader = hl7.mllp.HL7StreamReader(limit=20)
        reader.feed_data(block(SAMPLE.encode()) + block(b"MSH|^~\\&|\r"))
        with self.assertRaises(hl7.mllp.MessageTooLargeError):
            await reader.readmessage()
        message = await reader.readmessage()
        self.assertEqual(str(message), "MSH|^~\\&|\r")


class MLLPFramingTest(IsolatedAsyncioTestCase):
    async def test_newline_before_start_block(self):
        reader = hl7.mllp.MLLPStreamReader()
        reader.feed_data(block(b"one") + b"\n" + block(b"two") + b"\r\n" + block(b"3"))
        self.assertEqual(await reader.readblock(), b"one")
        with self.assertLogs("hl7.mllp.streams", "DEBUG") as logs:
            self.assertEqual(await reader.readblock(), b"two")
            self.assertEqual(await reader.readblock(), b"3")
        self.assertEqual(logs.records[0].levelname, "DEBUG")
        self.assertIn("Discarded 1 bytes", logs.output[0])
        self.assertIn("Discarded 2 bytes", logs.output[1])

    async def test_arbitrary_bytes_before_start_block(self):
        reader = hl7.mllp.MLLPStreamReader()
        reader.feed_data(b"garbage" + block(b"data"))
        with self.assertLogs("hl7.mllp.streams", "WARNING") as logs:
            self.assertEqual(await reader.readblock(), b"data")
        self.assertIn("Discarded 7 bytes", logs.output[0])

    async def test_first_start_block_is_used(self):
        reader = hl7.mllp.MLLPStreamReader()
        reader.feed_data(b"\n" + START_BLOCK + b"a" + START_BLOCK + b"b" + END_BLOCK)
        reader.feed_data(CARRIAGE_RETURN)
        with self.assertLogs("hl7.mllp.streams", "DEBUG"):
            self.assertEqual(await reader.readblock(), b"a" + START_BLOCK + b"b")

    async def test_no_start_block(self):
        reader = hl7.mllp.MLLPStreamReader()
        reader.feed_data(b"MSH|^~\\&|" + END_BLOCK + CARRIAGE_RETURN + block(b"ok"))
        with self.assertRaises(hl7.mllp.InvalidBlockError):
            await reader.readblock()
        # the stream is still usable
        self.assertEqual(await reader.readblock(), b"ok")

    async def test_empty_block_without_start(self):
        reader = hl7.mllp.MLLPStreamReader()
        reader.feed_data(END_BLOCK + CARRIAGE_RETURN)
        with self.assertRaises(hl7.mllp.InvalidBlockError):
            await reader.readblock()

    async def test_empty_block(self):
        reader = hl7.mllp.MLLPStreamReader()
        reader.feed_data(block(b""))
        self.assertEqual(await reader.readblock(), b"")

    async def test_no_warning_without_stray_bytes(self):
        reader = hl7.mllp.MLLPStreamReader()
        reader.feed_data(block(b"data"))
        with self.assertNoLogs("hl7.mllp.streams"):
            await reader.readblock()


class MLLPTimeoutTest(IsolatedAsyncioTestCase):
    def test_no_timeout_by_default(self):
        self.assertIsNone(hl7.mllp.MLLPStreamReader().timeout)
        self.assertIsNone(hl7.mllp.HL7StreamReader().timeout)

    async def test_timeout_no_data(self):
        reader = hl7.mllp.HL7StreamReader(timeout=0.05)
        with self.assertRaises(TimeoutError):
            await reader.readmessage()

    async def test_timeout_partial_block_keeps_data(self):
        reader = hl7.mllp.MLLPStreamReader(timeout=0.05)
        reader.feed_data(START_BLOCK + b"part")
        with self.assertRaises(TimeoutError):
            await reader.readblock()
        reader.feed_data(b"ial" + END_BLOCK + CARRIAGE_RETURN)
        self.assertEqual(await reader.readblock(), b"partial")

    async def test_block_within_timeout(self):
        reader = hl7.mllp.MLLPStreamReader(timeout=5)
        reader.feed_data(block(b"data"))
        self.assertEqual(await reader.readblock(), b"data")


class MLLPServerTest(IsolatedAsyncioTestCase):
    """End to end tests over a real local socket."""

    async def asyncSetUp(self):
        self.received = []
        self.errors = []
        loop = asyncio.get_running_loop()
        loop.set_exception_handler(lambda loop, context: self.errors.append(context))

    async def start(self, cb=None, **kwargs):
        async def echo_ack(reader, writer):
            try:
                while True:
                    message = await reader.readmessage()
                    self.received.append(message)
                    writer.writemessage(message.create_ack())
                    await writer.drain()
            except asyncio.IncompleteReadError:
                writer.close()

        server = await hl7.mllp.start_hl7_server(
            cb or echo_ack, "127.0.0.1", 0, **kwargs
        )
        self.addAsyncCleanup(server.wait_closed)
        self.addCleanup(server.close)
        return server.sockets[0].getsockname()[1]

    async def connect(self, port, **kwargs):
        reader, writer = await hl7.mllp.open_hl7_connection(
            "127.0.0.1", port, timeout=5, **kwargs
        )
        self.addAsyncCleanup(writer.wait_closed)
        self.addCleanup(writer.close)
        return reader, writer

    async def test_large_message_with_default_limit(self):
        port = await self.start()
        reader, writer = await self.connect(port)
        document = "A" * (1024 * 1024)  # e.g. a base64 encoded PDF
        message = hl7.parse(
            SAMPLE + f"OBX|1|ED|PDF^Report||^AP^PDF^Base64^{document}\r"
        )
        writer.writemessage(message)
        await writer.drain()
        ack = await reader.readmessage()
        self.assertEqual(ack["MSA.1"], "AA")
        self.assertEqual(str(self.received[0]), str(message))

    async def test_stray_newline_between_messages(self):
        port = await self.start()
        reader, writer = await self.connect(port)
        for i in range(3):
            writer.writemessage(hl7.parse(SAMPLE.replace("HL7MSG00001", f"MSG{i}")))
            writer.write(b"\n")
            await writer.drain()
            ack = await reader.readmessage()
            self.assertEqual(ack["MSA.2"], f"MSG{i}")
        self.assertEqual(len(self.received), 3)

    async def test_server_timeout_closes_idle_connection(self):
        port = await self.start(timeout=0.05)
        # a peer that connects and sends half a block, then goes silent
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        self.addCleanup(writer.close)
        writer.write(START_BLOCK + b"MSH|^~\\&|")
        await writer.drain()
        self.assertEqual(await asyncio.wait_for(reader.read(), 5), b"")
        self.assertIsInstance(self.errors[0]["exception"], TimeoutError)

    async def test_server_closes_connection_when_callback_raises(self):
        async def broken(reader, writer):
            raise RuntimeError("boom")

        port = await self.start(broken)
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        self.addCleanup(writer.close)
        self.assertEqual(await asyncio.wait_for(reader.read(), 5), b"")
        self.assertEqual(
            self.errors[0]["message"], "Unhandled exception in client_connected_cb"
        )

    async def test_server_limit(self):
        received_errors = []

        async def cb(reader, writer):
            try:
                await reader.readmessage()
            except hl7.mllp.MessageTooLargeError as e:
                received_errors.append(e)
            writer.close()

        port = await self.start(cb, limit=100)
        reader, writer = await self.connect(port)
        writer.writeblock(b"x" * 500)
        await writer.drain()
        with self.assertRaises(asyncio.IncompleteReadError):
            await reader.readblock()
        self.assertEqual(len(received_errors), 1)

    async def test_client_timeout(self):
        async def silent(reader, writer):
            await reader.read()
            writer.close()

        port = await self.start(silent)
        reader, _writer = await self.connect(port)
        self.assertEqual(reader.timeout, 5)
        reader.timeout = 0.05
        with self.assertRaises(TimeoutError):
            await reader.readmessage()
