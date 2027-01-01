import os
import socket
import threading
import time
from argparse import Namespace
from io import BytesIO, StringIO, TextIOWrapper
from shutil import rmtree
from tempfile import mkdtemp
from unittest import TestCase
from unittest.mock import Mock, call, patch

import hl7
from hl7 import __version__ as hl7_version
from hl7.client import (
    CR,
    EB,
    FF,
    RECV_BUFFER,
    SB,
    MLLPClient,
    MLLPException,
    _positive_timeout,
    mllp_send,
    read_stream,
)

# a server response, wrapped in its MLLP container
ACK = SB + b"thanks" + EB + CR


class MLLPClientTest(TestCase):
    def setUp(self):
        # use a mock version of socket
        self.socket_patch = patch("hl7.client.socket.socket")
        self.mock_socket = self.socket_patch.start()

        self.client = MLLPClient("localhost", 6666)

    def tearDown(self):
        # unpatch socket
        self.socket_patch.stop()

    def test_connect(self):
        self.mock_socket.assert_called_once_with(socket.AF_INET, socket.SOCK_STREAM)
        self.client.socket.connect.assert_called_once_with(("localhost", 6666))

    def test_no_timeout_by_default(self):
        self.assertFalse(self.client.socket.settimeout.called)

    def test_timeout_set_before_connect(self):
        self.mock_socket.reset_mock()

        MLLPClient("localhost", 6666, timeout=2.5)

        self.assertEqual(
            self.mock_socket.return_value.mock_calls,
            [call.settimeout(2.5), call.connect(("localhost", 6666))],
        )

    def test_socket_closed_when_connect_times_out(self):
        self.mock_socket.reset_mock()
        self.mock_socket.return_value.connect.side_effect = socket.timeout

        with self.assertRaises(socket.timeout):
            MLLPClient("localhost", 6666, timeout=1)

        self.mock_socket.return_value.close.assert_called_once_with()

    def test_socket_closed_when_connect_refused(self):
        self.mock_socket.reset_mock()
        self.mock_socket.return_value.connect.side_effect = ConnectionRefusedError

        with self.assertRaises(ConnectionRefusedError):
            MLLPClient("localhost", 6666)

        self.mock_socket.return_value.close.assert_called_once_with()

    def test_close(self):
        self.client.close()
        self.client.socket.close.assert_called_once_with()

    def test_send(self):
        self.client.socket.recv.return_value = ACK

        result = self.client.send("foobar\n")
        self.assertEqual(result, ACK)

        self.client.socket.sendall.assert_called_once_with("foobar\n")
        self.client.socket.recv.assert_called_once_with(4096)

    def test_send_message_unicode(self):
        self.client.socket.recv.return_value = ACK

        result = self.client.send_message("foobar")
        self.assertEqual(result, ACK)

        self.client.socket.sendall.assert_called_once_with(b"\x0bfoobar\x1c\x0d")

    def test_send_message_bytestring(self):
        self.client.socket.recv.return_value = ACK

        result = self.client.send_message(b"foobar")
        self.assertEqual(result, ACK)

        self.client.socket.sendall.assert_called_once_with(b"\x0bfoobar\x1c\x0d")

    def test_send_message_hl7_message(self):
        self.client.socket.recv.return_value = ACK

        message = hl7.parse(r"MSH|^~\&|GHH LAB|ELAB")

        result = self.client.send_message(message)
        self.assertEqual(result, ACK)

        self.client.socket.sendall.assert_called_once_with(
            b"\x0bMSH|^~\\&|GHH LAB|ELAB\r\x1c\x0d"
        )

    def test_send_response_in_pieces(self):
        # the server may split the response over several TCP packets
        self.client.socket.recv.side_effect = [SB, b"MSH|^~\\&|", b"ACK" + EB, CR]

        result = self.client.send(b"foobar")

        self.assertEqual(result, SB + b"MSH|^~\\&|ACK" + EB + CR)
        self.assertEqual(self.client.socket.recv.call_count, 4)

    def test_send_response_with_eb_in_one_piece_and_cr_in_next(self):
        self.client.socket.recv.side_effect = [SB + b"thanks" + EB, CR]

        self.assertEqual(self.client.send(b"foobar"), ACK)

    def test_send_connection_closed_before_full_response(self):
        self.client.socket.recv.side_effect = [SB + b"tha", b""]

        with self.assertRaises(MLLPException) as cm:
            self.client.send(b"foobar")

        self.assertIn("4 bytes received", str(cm.exception))
        # the partial response is not in the message, it may hold patient data
        self.assertNotIn("tha", str(cm.exception))

    def test_send_connection_closed_without_response(self):
        self.client.socket.recv.return_value = b""

        with self.assertRaises(MLLPException):
            self.client.send(b"foobar")

    def test_context_manager(self):
        self.client.socket.recv.return_value = ACK
        with MLLPClient("localhost", 6666) as client:
            client.send("hello world")

        self.client.socket.sendall.assert_called_once_with("hello world")
        self.client.socket.close.assert_called_once_with()

    def test_context_manager_exception(self):
        with self.assertRaises(ValueError), MLLPClient("localhost", 6666):
            raise ValueError()

        # socket.close should be called via the with statement
        self.client.socket.close.assert_called_once_with()


class MLLPClientTimeoutTest(TestCase):
    def setUp(self):
        # real loopback server that accepts a connection but never replies
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.addCleanup(self.server.close)
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(1)
        self.server.settimeout(5)
        self.port = self.server.getsockname()[1]

        self.done = threading.Event()
        self.thread = threading.Thread(target=self.accept_and_ignore, daemon=True)
        self.thread.start()
        # cleanups run in reverse: release the thread, join it, close server
        self.addCleanup(self.thread.join, 5)
        self.addCleanup(self.done.set)

    def accept_and_ignore(self):
        try:
            conn, _ = self.server.accept()
        except OSError:
            return
        with conn:
            self.done.wait(5)

    def test_send_message_times_out(self):
        with (
            MLLPClient("127.0.0.1", self.port, timeout=0.2) as client,
            self.assertRaises(socket.timeout),
        ):
            client.send_message(b"MSH|^~\\&|foo")


class MLLPClientSplitResponseTest(TestCase):
    def setUp(self):
        # real loopback server that sends its response in several pieces
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.addCleanup(self.server.close)
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(1)
        self.server.settimeout(5)
        self.port = self.server.getsockname()[1]

        self.thread = threading.Thread(target=self.reply_in_pieces, daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join, 5)

    def reply_in_pieces(self):
        try:
            conn, _ = self.server.accept()
        except OSError:
            return
        with conn:
            conn.settimeout(5)
            conn.recv(RECV_BUFFER)
            for piece in [SB, b"MSH|^~\\&|ACK", EB, CR]:
                conn.sendall(piece)
                # give the client time to read each piece on its own
                time.sleep(0.05)

    def test_send_message_reads_full_response(self):
        with MLLPClient("127.0.0.1", self.port, timeout=5) as client:
            result = client.send_message(b"MSH|^~\\&|foo")

        self.assertEqual(result, SB + b"MSH|^~\\&|ACK" + EB + CR)


class MLLPSendTest(TestCase):
    def setUp(self):
        # patch to avoid touching sys and socket
        self.socket_patch = patch("hl7.client.socket.socket")
        self.mock_socket = self.socket_patch.start()
        self.mock_socket().recv.return_value = ACK

        self.stdout_patch = patch("hl7.client.stdout")
        self.mock_stdout = self.stdout_patch.start()

        self.stdin_patch = patch("hl7.client.stdin")
        self.mock_stdin = self.stdin_patch.start()

        self.stderr_patch = patch("hl7.client.stderr")
        self.mock_stderr = self.stderr_patch.start()

        self.exit_patch = patch("hl7.client.sys.exit")
        self.mock_exit = self.exit_patch.start()

        # we need a temporary directory
        self.dir = mkdtemp()
        self.write(SB + b"foobar" + EB + CR)

        self.option_values = Namespace(
            port=6661,
            timeout=None,
            filename=os.path.join(self.dir, "test.hl7"),
            verbose=True,
            loose=False,
            version=False,
            server="localhost",
        )

        self.options_patch = patch("hl7.client.argparse.ArgumentParser")
        option_parser = self.options_patch.start()
        self.mock_options = Mock()
        option_parser.return_value = self.mock_options
        self.mock_options.parse_args.return_value = self.option_values

    def tearDown(self):
        # unpatch
        self.socket_patch.stop()
        self.options_patch.stop()
        self.stdout_patch.stop()
        self.stdin_patch.stop()
        self.stderr_patch.stop()
        self.exit_patch.stop()

        # clean up the temp directory
        rmtree(self.dir)

    def write(self, content, path="test.hl7"):
        with open(os.path.join(self.dir, path), "wb") as f:
            f.write(content)

    def test_send(self):
        mllp_send()

        self.mock_socket().connect.assert_called_once_with(("localhost", 6661))
        self.mock_socket().sendall.assert_called_once_with(SB + b"foobar" + EB + CR)
        self.mock_stdout.assert_called_once_with(ACK)
        self.assertFalse(self.mock_exit.called)

    def test_send_multiple(self):
        self.mock_socket().recv.return_value = ACK
        self.write(SB + b"foobar" + EB + CR + SB + b"hello" + EB + CR)

        mllp_send()

        self.assertEqual(
            self.mock_socket().sendall.call_args_list[0][0][0], SB + b"foobar" + EB + CR
        )
        self.assertEqual(
            self.mock_socket().sendall.call_args_list[1][0][0], SB + b"hello" + EB + CR
        )

    def test_leftover_buffer(self):
        self.write(SB + b"foobar" + EB + CR + SB + b"stuff")

        self.assertRaises(MLLPException, mllp_send)

        self.mock_socket().sendall.assert_called_once_with(SB + b"foobar" + EB + CR)

    def test_quiet(self):
        self.option_values.verbose = False

        mllp_send()

        self.mock_socket().sendall.assert_called_once_with(SB + b"foobar" + EB + CR)
        self.assertFalse(self.mock_stdout.called)

    def test_port(self):
        self.option_values.port = 7890

        mllp_send()

        self.mock_socket().connect.assert_called_once_with(("localhost", 7890))

    def test_no_timeout(self):
        mllp_send()

        self.assertFalse(self.mock_socket().settimeout.called)

    def test_timeout(self):
        self.option_values.timeout = 2.5

        mllp_send()

        self.mock_socket().settimeout.assert_called_once_with(2.5)

    def test_stdin(self):
        self.option_values.filename = None
        self.mock_stdin.return_value = FakeStream()

        mllp_send()

        self.mock_socket().sendall.assert_called_once_with(SB + b"hello" + EB + CR)

    def test_stdin_real_text_stream(self):
        # sys.stdin is a text stream; mllp_send must read its bytes so that
        # read_stream can split on the MLLP bytes and "\r" is kept as is.
        self.stdin_patch.stop()
        self.option_values.filename = None
        piped = TextIOWrapper(BytesIO(SB + b"MSH|1\rPID|2" + EB + CR))

        with patch("hl7.client.sys.stdin", piped):
            mllp_send()

        self.mock_socket().sendall.assert_called_once_with(
            SB + b"MSH|1\rPID|2" + EB + CR
        )

    def test_stdin_replaced_with_binary_stream(self):
        # A sys.stdin already replaced with a binary stream has no buffer.
        self.stdin_patch.stop()
        self.option_values.filename = None

        with patch("hl7.client.sys.stdin", BytesIO(SB + b"MSH|1" + EB + CR)):
            mllp_send()

        self.mock_socket().sendall.assert_called_once_with(SB + b"MSH|1" + EB + CR)

    def test_loose_no_stdin(self):
        self.option_values.loose = True
        self.option_values.filename = None
        self.mock_stdin.return_value = FakeStream()

        mllp_send()

        self.assertFalse(self.mock_socket().sendall.called)
        self.mock_stderr().write.assert_called_with("--loose requires --file\n")
        self.mock_exit.assert_called_with(1)

    def test_loose_windows_newline(self):
        self.option_values.loose = True
        self.write(SB + b"MSH|^~\\&|foo\r\nbar\r\n" + EB + CR)

        mllp_send()

        self.mock_socket().sendall.assert_called_once_with(
            SB + b"MSH|^~\\&|foo\rbar" + EB + CR
        )

    def test_loose_unix_newline(self):
        self.option_values.loose = True
        self.write(SB + b"MSH|^~\\&|foo\nbar\n" + EB + CR)

        mllp_send()

        self.mock_socket().sendall.assert_called_once_with(
            SB + b"MSH|^~\\&|foo\rbar" + EB + CR
        )

    def test_loose_data_before_first_message(self):
        self.option_values.loose = True
        for prefix in [b"\n", b"\r\n\r\n", b"\xef\xbb\xbf"]:
            with self.subTest(prefix=prefix):
                self.mock_socket().sendall.reset_mock()
                self.write(prefix + SB + b"MSH|^~\\&|1\nPID|2" + EB + CR)

                mllp_send()

                self.mock_socket().sendall.assert_called_once_with(
                    SB + b"MSH|^~\\&|1\rPID|2" + EB + CR
                )

    def test_loose_empty_message(self):
        self.option_values.loose = True
        self.write(b"MSH|^~\\&|1\nPID|2\nMSH|^~\\&|")

        mllp_send()

        self.mock_socket().sendall.assert_called_once_with(
            SB + b"MSH|^~\\&|1\rPID|2" + EB + CR
        )

    def test_loose_no_mllp_characters(self):
        self.option_values.loose = True
        self.write(b"MSH|^~\\&|foo\r\nbar\r\n")

        mllp_send()

        self.mock_socket().sendall.assert_called_once_with(
            SB + b"MSH|^~\\&|foo\rbar" + EB + CR
        )

    def test_loose_send_mutliple(self):
        self.option_values.loose = True
        self.mock_socket().recv.return_value = ACK
        self.write(b"MSH|^~\\&|1\r\nOBX|1\r\nMSH|^~\\&|2\r\nOBX|2\r\n")

        mllp_send()

        self.assertEqual(
            self.mock_socket().sendall.call_args_list[0][0][0],
            SB + b"MSH|^~\\&|1\rOBX|1" + EB + CR,
        )
        self.assertEqual(
            self.mock_socket().sendall.call_args_list[1][0][0],
            SB + b"MSH|^~\\&|2\rOBX|2" + EB + CR,
        )

    def test_version(self):
        self.option_values.version = True

        mllp_send()

        self.assertFalse(self.mock_socket().connect.called)
        self.mock_stdout.assert_called_once_with(str(hl7_version))

    def test_missing_server(self):
        self.option_values.server = None

        mllp_send()

        self.assertFalse(self.mock_socket().connect.called)
        self.mock_options.print_usage.assert_called_once_with()
        self.mock_stderr().write.assert_called_with("server required\n")
        self.mock_exit.assert_called_with(1)

    def test_quiet_cli_option_suppresses_output(self):
        argv = [
            "mllp_send",
            "--file",
            os.path.join(self.dir, "test.hl7"),
            "--quiet",
            "localhost",
        ]
        # stop patched parser to use real CLI parsing
        self.options_patch.stop()
        with patch("hl7.client.sys.argv", argv):
            mllp_send()
        self.assertFalse(self.mock_stdout.called)

    def test_timeout_cli_option(self):
        argv = [
            "mllp_send",
            "--file",
            os.path.join(self.dir, "test.hl7"),
            "--timeout",
            "2.5",
            "localhost",
        ]
        # stop patched parser to use real CLI parsing
        self.options_patch.stop()
        with patch("hl7.client.sys.argv", argv):
            mllp_send()
        self.mock_socket().settimeout.assert_called_once_with(2.5)

    def test_timeout_expiry_raises_and_closes(self):
        self.option_values.timeout = 0.5
        self.mock_socket().recv.side_effect = socket.timeout

        with self.assertRaises(socket.timeout):
            mllp_send()

        self.mock_socket().close.assert_called_once_with()

    def test_invalid_timeout_cli_option_is_rejected(self):
        # stop patched parser to use real CLI parsing
        self.options_patch.stop()
        self.mock_exit.side_effect = SystemExit(2)
        for value in ["0", "-1", "nan", "inf", "soon"]:
            with self.subTest(value=value):
                argv = [
                    "mllp_send",
                    "--file",
                    os.path.join(self.dir, "test.hl7"),
                    "--timeout",
                    value,
                    "localhost",
                ]
                with (
                    patch("hl7.client.sys.argv", argv),
                    patch("sys.stderr", new_callable=StringIO) as err,
                    self.assertRaises(SystemExit),
                ):
                    mllp_send()
                self.assertIn("timeout", err.getvalue())
                self.assertFalse(self.mock_socket().connect.called)

    def test_positive_timeout_accepts_seconds(self):
        self.assertEqual(_positive_timeout("2.5"), 2.5)
        self.assertEqual(_positive_timeout("10"), 10.0)


class ReadStreamTest(TestCase):
    """read_stream must reassemble messages that span several reads."""

    @staticmethod
    def make_message(number, size):
        # a segment-shaped body of exactly `size` bytes
        body = f"MSH|^~\\&|APP|FAC|||||ADT^A01|{number}|P|2.4\rPID|1|"
        return (body + "X" * size).encode()[:size]

    def test_message_longer_than_recv_buffer(self):
        # regression test for issue #17
        message = self.make_message(1, RECV_BUFFER * 3 + 100)
        stream = BytesIO(SB + message + EB + CR)

        self.assertEqual(list(read_stream(stream)), [message])

    def test_messages_split_across_chunk_boundaries(self):
        messages = [
            self.make_message(1, RECV_BUFFER - 10),
            self.make_message(2, RECV_BUFFER + 10),
            self.make_message(3, 50),
            self.make_message(4, RECV_BUFFER * 2),
        ]
        stream = BytesIO(b"".join(SB + m + EB + CR for m in messages))

        self.assertEqual(list(read_stream(stream)), messages)

    def test_short_reads(self):
        # a stream may return fewer bytes than asked for
        class OneByteStream:
            def __init__(self, data):
                self.stream = BytesIO(data)

            def read(self, size):
                return self.stream.read(1)

        messages = [self.make_message(1, 120), self.make_message(2, 80)]
        stream = OneByteStream(b"".join(SB + m + EB + CR for m in messages))

        self.assertEqual(list(read_stream(stream)), messages)

    def test_form_feed_separated_messages_across_chunks(self):
        messages = [
            self.make_message(1, RECV_BUFFER + 500),
            self.make_message(2, RECV_BUFFER - 100),
            self.make_message(3, 300),
        ]
        stream = BytesIO(b"".join(m + FF for m in messages))

        self.assertEqual(list(read_stream(stream)), messages)

    def test_unterminated_message_raises(self):
        stream = BytesIO(SB + self.make_message(1, RECV_BUFFER + 10))

        with self.assertRaises(MLLPException):
            list(read_stream(stream))


class FakeStream:
    count = 0

    def read(self, buf):
        self.count += 1
        if self.count == 1:
            return SB + b"hello" + EB + CR
        else:
            return b""
