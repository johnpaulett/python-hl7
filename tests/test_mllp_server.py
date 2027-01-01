import asyncio
import threading
import time
from unittest import IsolatedAsyncioTestCase, mock

import hl7
import hl7.mllp
from hl7.ack import AckCode, AckError, ErrorCode

START_BLOCK = b"\x0b"
END_BLOCK = b"\x1c"
CARRIAGE_RETURN = b"\x0d"


def make_message(control_id="MSG00001", version="2.5", extra=""):
    return hl7.parse(
        f"MSH|^~\\&|SND|SNDFAC|RCV|RCVFAC|20260101120000||ADT^A01|{control_id}|P|"
        f"{version}\rPID|1||12345{extra}\r"
    )


class ServeHL7Test(IsolatedAsyncioTestCase):
    """serve_hl7 tests over real local sockets."""

    async def serve(self, handler, **kwargs):
        server = await hl7.mllp.serve_hl7(handler, "127.0.0.1", 0, **kwargs)
        self.addAsyncCleanup(server.wait_closed)
        self.addCleanup(server.close)
        return server.sockets[0].getsockname()[1]

    async def connect(self, port):
        reader, writer = await hl7.mllp.open_hl7_connection(
            "127.0.0.1", port, timeout=5
        )
        self.addAsyncCleanup(self._close, writer)
        return reader, writer

    @staticmethod
    async def _close(writer):
        writer.close()
        try:
            await writer.wait_closed()
        except ConnectionError:
            pass

    async def send(self, reader, writer, message):
        writer.writemessage(message)
        await writer.drain()
        return await reader.readmessage()

    async def test_async_handler(self):
        received = []

        async def handler(message):
            received.append(message)
            return message.create_ack(message_id="ACK1")

        port = await self.serve(handler)
        reader, writer = await self.connect(port)
        message = make_message()
        ack = await self.send(reader, writer, message)
        self.assertEqual(ack["MSA.1"], "AA")
        self.assertEqual(ack["MSA.2"], "MSG00001")
        self.assertEqual(ack["MSH.10"], "ACK1")
        self.assertEqual([str(m) for m in received], [str(message)])

        # the connection stays open for the next message
        ack = await self.send(reader, writer, make_message("MSG00002"))
        self.assertEqual(ack["MSA.2"], "MSG00002")

    async def test_undecodable_msh(self):
        def handler(message):
            self.fail("the handler must not be called")

        text = str(make_message()).replace("SNDFAC", "H\xf4pital")
        for encoding, block in [
            (None, text.encode("latin-1")),
            ("cp1252", text.encode("cp1252").replace(b"\xf4", b"\x81")),
            ("utf-8", text.encode("latin-1")),
        ]:
            with self.subTest(encoding=encoding):
                port = await self.serve(handler, encoding=encoding)
                reader, writer = await self.connect(port)
                reader.encoding = encoding or "ascii"
                writer.writeblock(block)
                ack = await reader.readmessage()
                self.assertEqual(ack["MSA.1"], "AR")
                self.assertEqual(ack["MSA.2"], "MSG00001")
                self.assertEqual(ack["MSH.5"], "SND")

                # the connection is still usable
                writer.writeblock(block)
                ack = await reader.readmessage()
                self.assertEqual(ack["MSA.1"], "AR")

    async def test_too_many_separators(self):
        received = []
        port = await self.serve(received.append, max_separators=100)
        reader, writer = await self.connect(port)
        for sep in "|^~&\r":
            with self.subTest(sep=sep):
                message = str(make_message()) + "OBX|1|TX|||a" + sep * 100 + "b\r"
                with self.assertLogs("hl7.mllp.server", "WARNING"):
                    writer.writeblock(message.encode())
                    ack = await reader.readmessage()
                self.assertEqual(ack["MSA.1"], "AR")
                self.assertEqual(ack["MSA.2"], "MSG00001")
        self.assertEqual(received, [])

        # the connection is still usable, and text that is not separators is fine
        ack = await self.send(reader, writer, make_message(extra="x" * 1000))
        self.assertEqual(ack["MSA.1"], "AA")
        self.assertEqual(len(received), 1)

    async def test_too_many_separators_in_msh(self):
        # the MSH is also read for the ACK of a message that can't be decoded
        port = await self.serve(self.fail, max_separators=100)
        reader, writer = await self.connect(port)
        msh = str(make_message()).split("\r")[0].encode() + b"|" * 100
        for block in [msh + b"\r", msh + b"\rPID|\xff\r"]:
            with self.subTest(block=block[-6:]):
                with self.assertLogs("hl7.mllp.server", "WARNING"):
                    writer.writeblock(block)
                    ack = await reader.readmessage()
                self.assertEqual(ack["MSA.1"], "AR")
                self.assertEqual(ack["MSA.2"], "")

    async def test_max_separators_default_and_none(self):
        extra = "~" * (hl7.mllp.DEFAULT_MAX_SEPARATORS + 1)
        block = str(make_message()).encode() + b"NTE|1||" + extra.encode() + b"\r"
        with mock.patch(
            "hl7.mllp.server.hl7_parse", autospec=True, side_effect=hl7.parse
        ) as parse:
            port = await self.serve(self.fail)
            reader, writer = await self.connect(port)
            with self.assertLogs("hl7.mllp.server", "WARNING"):
                writer.writeblock(block)
                ack = await reader.readmessage()
            self.assertEqual(ack["MSA.1"], "AR")
            # only the MSH was parsed
            self.assertLess(max(len(c.args[0]) for c in parse.call_args_list), 200)

        port = await self.serve(lambda message: None, max_separators=None)
        reader, writer = await self.connect(port)
        message = make_message(extra="~" * 1000)
        ack = await self.send(reader, writer, message)
        self.assertEqual(ack["MSA.1"], "AA")

    async def test_handler_returns_none(self):
        async def handler(message):
            return None

        port = await self.serve(handler)
        reader, writer = await self.connect(port)
        ack = await self.send(reader, writer, make_message())
        self.assertEqual(ack["MSA.1"], "AA")
        self.assertEqual(ack["MSA.2"], "MSG00001")
        self.assertEqual(len(ack), 2)

    async def test_handler_custom_ack(self):
        async def handler(message):
            return message.create_ack(
                AckCode.AR, error=AckError(ErrorCode.UNSUPPORTED_EVENT_CODE)
            )

        port = await self.serve(handler)
        reader, writer = await self.connect(port)
        ack = await self.send(reader, writer, make_message())
        self.assertEqual(ack["MSA.1"], "AR")
        self.assertEqual(ack["ERR.F3.R1.C1"], "201")

    async def test_sync_handler_runs_in_thread(self):
        threads = []

        def handler(message):
            threads.append(threading.current_thread())
            time.sleep(0.01)  # blocking is fine in a thread
            return message.create_ack()

        port = await self.serve(handler)
        reader, writer = await self.connect(port)
        ack = await self.send(reader, writer, make_message())
        self.assertEqual(ack["MSA.1"], "AA")
        self.assertIsNot(threads[0], threading.main_thread())

    async def test_sync_handler_returning_coroutine(self):
        async def make_ack(message):
            return message.create_ack("AE")

        port = await self.serve(lambda message: make_ack(message))
        reader, writer = await self.connect(port)
        ack = await self.send(reader, writer, make_message())
        self.assertEqual(ack["MSA.1"], "AE")

    async def test_async_callable_object(self):
        class Handler:
            def __init__(self):
                self.threads = []

            async def __call__(self, message):
                self.threads.append(threading.current_thread())
                return message.create_ack()

        handler = Handler()
        port = await self.serve(handler)
        reader, writer = await self.connect(port)
        ack = await self.send(reader, writer, make_message())
        self.assertEqual(ack["MSA.1"], "AA")
        self.assertIs(handler.threads[0], threading.main_thread())

    async def test_handler_exception_is_ae(self):
        async def handler(message):
            if message["MSH.10"] == "BAD":
                raise RuntimeError("database is down")
            return message.create_ack()

        port = await self.serve(handler)
        reader, writer = await self.connect(port)
        with self.assertLogs("hl7.mllp.server", "ERROR") as logs:
            ack = await self.send(reader, writer, make_message("BAD"))
        self.assertIn("Unhandled exception in HL7 handler", logs.output[0])
        self.assertEqual(ack["MSA.1"], "AE")
        self.assertEqual(ack["MSA.2"], "BAD")
        self.assertEqual(ack["ERR.F3.R1.C1"], "207")
        self.assertEqual(ack["ERR.F4"], "E")
        # the exception text is not sent to the peer
        self.assertNotIn("database", str(ack))

        # the connection is still usable
        ack = await self.send(reader, writer, make_message("GOOD"))
        self.assertEqual(ack["MSA.1"], "AA")

    async def test_sync_handler_exception_is_ae(self):
        def handler(message):
            raise ValueError("bad")

        port = await self.serve(handler)
        reader, writer = await self.connect(port)
        with self.assertLogs("hl7.mllp.server", "ERROR"):
            ack = await self.send(reader, writer, make_message(version="2.3"))
        self.assertEqual(ack["MSA.1"], "AE")
        # v2.3 layout
        self.assertEqual(ack["ERR.F1.R1.C4.S1"], "207")

    async def test_messages_handled_in_order(self):
        events = []

        async def handler(message):
            control_id = message["MSH.10"]
            events.append(("start", control_id))
            # the first message is the slowest
            await asyncio.sleep(0.03 * (3 - int(control_id[-1])))
            events.append(("end", control_id))
            return message.create_ack()

        port = await self.serve(handler)
        reader, writer = await self.connect(port)
        # send all three without waiting for ACKs
        for i in range(3):
            writer.writemessage(make_message(f"MSG{i}"))
        await writer.drain()
        acks = [await reader.readmessage() for _ in range(3)]
        self.assertEqual([a["MSA.2"] for a in acks], ["MSG0", "MSG1", "MSG2"])
        self.assertEqual(
            events,
            [
                ("start", "MSG0"),
                ("end", "MSG0"),
                ("start", "MSG1"),
                ("end", "MSG1"),
                ("start", "MSG2"),
                ("end", "MSG2"),
            ],
        )

    async def test_connections_are_concurrent(self):
        release = asyncio.Event()

        async def handler(message):
            if message["MSH.10"] == "SLOW":
                await release.wait()
            return message.create_ack()

        port = await self.serve(handler)
        slow_reader, slow_writer = await self.connect(port)
        slow_writer.writemessage(make_message("SLOW"))
        await slow_writer.drain()

        # a second connection is not blocked by the first
        reader, writer = await self.connect(port)
        ack = await asyncio.wait_for(self.send(reader, writer, make_message("FAST")), 5)
        self.assertEqual(ack["MSA.2"], "FAST")

        release.set()
        ack = await asyncio.wait_for(slow_reader.readmessage(), 5)
        self.assertEqual(ack["MSA.2"], "SLOW")

    async def test_message_too_large(self):
        handled = []

        async def handler(message):
            handled.append(message["MSH.10"])
            return message.create_ack()

        port = await self.serve(handler, limit=500)
        reader, writer = await self.connect(port)
        with self.assertLogs("hl7.mllp.server", "WARNING"):
            ack = await self.send(
                reader, writer, make_message("BIG", extra="^" + "x" * 1000)
            )
        self.assertEqual(ack["MSA.1"], "AR")
        self.assertEqual(ack["MSA.2"], "")
        self.assertEqual(ack["ERR.F3.R1.C1"], "207")
        self.assertEqual(ack["ERR.F8"], "Message exceeds the size limit")

        # the stream is still in sync
        ack = await self.send(reader, writer, make_message("SMALL"))
        self.assertEqual(ack["MSA.1"], "AA")
        self.assertEqual(handled, ["SMALL"])

    async def test_invalid_framing(self):
        async def handler(message):
            return message.create_ack()

        port = await self.serve(handler)
        reader, writer = await self.connect(port)
        # no <VT> start block character
        writer.write(str(make_message("NOVT")).encode() + END_BLOCK + CARRIAGE_RETURN)
        await writer.drain()
        with self.assertLogs("hl7.mllp.server", "WARNING"):
            ack = await reader.readmessage()
        self.assertEqual(ack["MSA.1"], "AR")
        self.assertEqual(ack["ERR.F8"], "Invalid MLLP framing")

        ack = await self.send(reader, writer, make_message("OK"))
        self.assertEqual(ack["MSA.2"], "OK")

    async def test_undecodable_message(self):
        handled = []

        async def handler(message):
            handled.append(message)
            return message.create_ack()

        port = await self.serve(handler)  # default encoding is ascii
        reader, writer = await self.connect(port)
        data = str(make_message("LATIN1")).replace("12345", "Müller")
        writer.writeblock(data.encode("latin-1"))
        await writer.drain()
        with self.assertLogs("hl7.mllp.server", "WARNING"):
            ack = await reader.readmessage()
        self.assertEqual(ack["MSA.1"], "AR")
        # the MSH could still be read, so the ACK is addressed properly
        self.assertEqual(ack["MSA.2"], "LATIN1")
        self.assertEqual(ack["MSH.5"], "SND")
        self.assertEqual(ack["ERR.F8"], "Message could not be decoded")
        self.assertEqual(handled, [])

    async def test_encoding(self):
        async def handler(message):
            return message.create_ack()

        port = await self.serve(handler, encoding="latin-1")
        reader, writer = await self.connect(port)
        data = str(make_message("LATIN1")).replace("12345", "Müller")
        writer.writeblock(data.encode("latin-1"))
        await writer.drain()
        ack = await reader.readmessage()
        self.assertEqual(ack["MSA.1"], "AA")

    async def test_unparseable_message(self):
        port = await self.serve(lambda message: message.create_ack())
        reader, writer = await self.connect(port)
        writer.writeblock(b"this is not HL7")
        await writer.drain()
        with self.assertLogs("hl7.mllp.server", "WARNING"):
            ack = await reader.readmessage()
        self.assertEqual(ack["MSA.1"], "AR")
        self.assertEqual(ack["MSA.2"], "")
        self.assertEqual(ack["ERR.F8"], "Message could not be parsed")

    async def test_incomplete_msh(self):
        # parses, with too few MSH fields to copy them all into the ACK
        port = await self.serve(lambda message: None)
        reader, writer = await self.connect(port)
        writer.writeblock(b"MSH|^~\\&|SND\rPID|1\r")
        await writer.drain()
        ack = await reader.readmessage()
        self.assertEqual(ack["MSA.1"], "AA")
        self.assertEqual(ack["MSA.2"], "")

    async def test_no_msh(self):
        # parses, but has no MSH for create_ack to address the ACK from
        port = await self.serve(lambda message: None)
        reader, writer = await self.connect(port)
        writer.writeblock(b"BHS|^~\\&|SND\r")
        await writer.drain()
        ack = await reader.readmessage()
        self.assertEqual(ack["MSA.1"], "AA")
        self.assertEqual(ack["MSA.2"], "")
        self.assertEqual(ack["MSH.F12"], "")

    async def test_timeout_closes_idle_connection(self):
        port = await self.serve(lambda message: None, timeout=0.05)
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        self.addAsyncCleanup(self._close, writer)
        # send half a block, then go silent
        writer.write(START_BLOCK + b"MSH|^~\\&|")
        await writer.drain()
        with self.assertLogs("hl7.mllp.server", "INFO") as logs:
            self.assertEqual(await asyncio.wait_for(reader.read(), 5), b"")
        self.assertIn("Closing idle connection", logs.output[0])

    async def test_peer_disconnect(self):
        handled = asyncio.Event()

        async def handler(message):
            handled.set()
            return message.create_ack()

        port = await self.serve(handler)
        reader, writer = await self.connect(port)
        writer.writemessage(make_message())
        await writer.drain()
        await asyncio.wait_for(handled.wait(), 5)
        writer.close()
        await writer.wait_closed()
        # a new connection still works
        reader, writer = await self.connect(port)
        ack = await self.send(reader, writer, make_message("AGAIN"))
        self.assertEqual(ack["MSA.2"], "AGAIN")
