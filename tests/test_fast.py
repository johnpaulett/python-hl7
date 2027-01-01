"""Tests for optional hl7hippo SIMD acceleration (fast=True)."""

import importlib.util
import os
import sys
from io import BytesIO
from shutil import rmtree
from tempfile import mkdtemp
from unittest import TestCase, skipUnless
from unittest.mock import patch

import hl7
import hl7.fast as hl7_fast
from hl7 import FastMessage, Message, ParseException, Segment
from hl7.client import (
    CR,
    EB,
    FF,
    RECV_BUFFER,
    SB,
    MLLPException,
    mllp_send,
    read_loose,
    read_stream,
)

from .samples import (
    rep_sample_hl7,
    sample_batch,
    sample_batch1,
    sample_batch2,
    sample_batch3,
    sample_batch4,
    sample_file,
    sample_file1,
    sample_file2,
    sample_file3,
    sample_file4,
    sample_file5,
    sample_file6,
    sample_hl7,
)
from .test_accessor import AccessorTest
from .test_ack import AckModeTest, CreateAckErrTest, CreateAckShortMshTest
from .test_client import ACK, ReadStreamTest
from .test_containers import ContainerTest, FactoryTest, MessageTest
from .test_parse import ParseTest

_HAS_HL7HIPPO = importlib.util.find_spec("hl7hippo") is not None


class FastMissingDepTest(TestCase):
    def test_missing_hl7hippo_raises_clear_importerror(self):
        orig_cached = hl7_fast._HL7HIPPO
        try:
            hl7_fast._HL7HIPPO = None
            with patch.dict(sys.modules, {"hl7hippo": None}):
                with self.assertRaises(ImportError) as cm:
                    hl7.parse(sample_hl7, fast=True)
                self.assertIn("hl7[fast]", str(cm.exception))
                self.assertIn("hl7hippo", str(cm.exception))

                with self.assertRaises(ImportError):
                    list(read_stream(BytesIO(SB + b"foo" + EB + CR), fast=True))

                with self.assertRaises(ImportError):
                    list(read_loose(BytesIO(b"MSH|^~\\&|foo\r"), fast=True))
        finally:
            hl7_fast._HL7HIPPO = orig_cached


@skipUnless(_HAS_HL7HIPPO, "optional 'hl7hippo' extra not installed")
class FastMessageTest(TestCase):
    def test_isinstance_and_lazy_parse(self):
        msg = hl7.parse(sample_hl7, fast=True)
        self.assertIsInstance(msg, Message)
        self.assertIsInstance(msg, FastMessage)
        self.assertFalse(msg._materialized)

        # O(1) operations do not trigger full materialization
        self.assertEqual(len(msg), 5)
        self.assertTrue(bool(msg))
        self.assertEqual(str(msg), sample_hl7)
        self.assertEqual(msg["MSH.9.1.1"], "ORU")
        self.assertEqual(msg["MSH.9.1.2"], "R01")
        self.assertEqual(msg["MSH-10"], "CNTRL-3456")
        self.assertEqual(msg["PID.5.1.1"], "EVERYWOMAN")
        self.assertEqual(msg["PID-5.2"], "EVE")
        self.assertEqual(msg["OBX[1]-3.1"], "1554-5")
        self.assertEqual(msg["OBX[2]-3.1"], "1553-5")
        self.assertTrue(msg.ack_mode().original)
        self.assertFalse(msg._materialized)
        self.assertEqual(len(msg._touched_segments), 0)

    def test_partial_segment_materialization(self):
        msg = hl7.parse(sample_hl7, fast=True)
        pid = msg.segment("PID")
        self.assertIsInstance(pid, Segment)
        self.assertEqual(pid[3][0], "555-44-4444")
        # Only PID was materialized, not all 5 segments
        self.assertFalse(msg._materialized)
        self.assertEqual(list(msg._touched_segments.keys()), [1])

        # OBX queries still use the Rust tape without materializing OBX
        self.assertEqual(msg["OBX[1]-3.1"], "1554-5")
        self.assertEqual(list(msg._touched_segments.keys()), [1])

    def test_inplace_segment_mutation_reflected_in_str_and_lookup(self):
        msg = hl7.parse(sample_hl7, fast=True)
        pid = msg.segment("PID")
        pid[3][0] = "999-99-9999"
        self.assertEqual(msg["PID.3"], "999-99-9999")
        self.assertIn("999-99-9999", str(msg))
        self.assertNotIn("555-44-4444", str(msg))
        self.assertFalse(msg._materialized)

        # Round-trip matches standard parse
        reparsed = hl7.parse(str(msg))
        self.assertEqual(reparsed["PID.3"], "999-99-9999")

    def test_assign_field_and_list_mutations(self):
        msg = hl7.parse(rep_sample_hl7, fast=True)
        ref = hl7.parse(rep_sample_hl7)

        msg["MSH.20"] = "FIELD 20"
        ref["MSH.20"] = "FIELD 20"
        msg["PID-5.2"] = "GIVEN"
        ref["PID-5.2"] = "GIVEN"
        self.assertEqual(str(msg), str(ref))
        self.assertEqual(msg["MSH.20"], "FIELD 20")
        self.assertEqual(msg["PID-5.2"], "GIVEN")

        # List operations transparently materialize
        msg.append(
            msg.create_segment([msg.create_field(["Z99"]), msg.create_field(["OK"])])
        )
        ref.append(
            ref.create_segment([ref.create_field(["Z99"]), ref.create_field(["OK"])])
        )
        self.assertTrue(msg._materialized)
        self.assertEqual(msg, ref)
        self.assertEqual(str(msg), str(ref))

        popped = msg.pop()
        self.assertEqual(popped[0][0], "Z99")
        ref.pop()
        self.assertEqual(msg, ref)

    def test_indexing_slicing_iteration_equality(self):
        msg = hl7.parse(sample_hl7, fast=True)
        ref = hl7.parse(sample_hl7)

        # Negative indexing
        self.assertEqual(msg[-1][0][0], "OBX")
        self.assertEqual(msg[-1], ref[-1])
        with self.assertRaises(IndexError):
            _ = msg[99]
        with self.assertRaises(IndexError):
            _ = msg[-99]

        # Slicing returns a Message
        sliced = msg[0:2]
        self.assertIsInstance(sliced, Message)
        self.assertEqual(sliced, ref[0:2])

        # Fast-to-fast equality without materializing
        msg2 = hl7.parse(sample_hl7, fast=True)
        msg3 = hl7.parse(sample_hl7, fast=True)
        self.assertEqual(msg2, msg3)
        self.assertFalse(msg2._materialized)
        self.assertFalse(msg3._materialized)

        # Fast-to-standard equality and repr
        self.assertEqual(msg2, ref)
        self.assertEqual(repr(msg2), repr(ref))

        # Iteration and reversed
        msg4 = hl7.parse(sample_hl7, fast=True)
        self.assertEqual([s[0][0] for s in msg4], ["MSH", "PID", "OBR", "OBX", "OBX"])
        self.assertEqual(
            [s[0][0] for s in reversed(msg4)], ["OBX", "OBX", "OBR", "PID", "MSH"]
        )

    def test_edge_cases_parity(self):
        cases = [
            sample_hl7,
            rep_sample_hl7,
            # Non-standard separators
            "MSH$%~\\&$GHH LAB\rPID$$$555-44-4444$$EVERYWOMAN%EVE%E%%%L\r",
            # Header ending immediately after encoding chars
            "MSH|^~\\&\rPID|1~2^3&4\r",
            # Truncated header encoding chars
            "MSH|^~\rPID|1\\2&3|X\r",
            "MSH|\rPID|1\r",
            # Z-segment without fields
            sample_hl7.replace("\rPID", "\rZXX\rPID"),
            # Doubled / blank segment terminators
            sample_hl7.replace("\rPID", "\r\rPID"),
            sample_hl7.replace("\rPID", "\r \rPID"),
            # CRLF
            sample_hl7.replace("\r", "\r\n"),
            # Escapes including \H\, \N\, \.br\, hex, and standard delimiters
            (
                "MSH|^~\\&|APP|FAC|||20260101||ADT^A01|1|P|2.5\r"
                "PID|1||A\\F\\B\\S\\C\\T\\D\\R\\E\\E\\"
                "||\\H\\BOLD\\N\\^\\.br\\^\\Xe1\\\r"
                "Z custom|val1~val2|c1^s1&s2\r"
            ),
            # Empty initial repetition
            rep_sample_hl7.replace("Repeat1", ""),
        ]
        for raw in cases:
            with self.subTest(raw=raw[:40]):
                ref = hl7.parse(raw)
                fast = hl7.parse(raw, fast=True)
                self.assertIsInstance(fast, Message)
                self.assertEqual(len(fast), len(ref))
                self.assertEqual(str(fast), str(ref))
                self.assertEqual(fast.separators, ref.separators)
                self.assertEqual(fast.esc, ref.esc)
                # Verify field extraction parity on MSH and PID if present
                self.assertEqual(fast["MSH.1"], ref["MSH.1"])
                self.assertEqual(fast["MSH.2"], ref["MSH.2"])
                if any(s[0][0] == "PID" for s in ref):
                    for key in ("PID.1", "PID.3", "PID.5", "PID.5.1.1", "PID.5.1.2"):
                        try:
                            expected = ref[key]
                        except (KeyError, IndexError) as exc:
                            with self.assertRaises(type(exc)):
                                _ = fast[key]
                        else:
                            self.assertEqual(fast[key], expected)
                # Verify full tree equality
                self.assertEqual(fast, ref)

    def test_escapes_unterminated_and_highlighting(self):
        raw = (
            "MSH|^~\\&|APP|FAC|||20260101||ADT^A01|1|P|2.5\r"
            "PID|1||\\H\\text\\N\\|abc\\F|\\Xe1\\\\Xe9\\|a\\.br\\b\r"
        )
        ref = hl7.parse(raw)
        fast = hl7.parse(raw, fast=True)
        self.assertEqual(fast["PID.3"], ref["PID.3"])
        self.assertEqual(fast["PID.3"], "_text_")
        self.assertEqual(fast["PID.4"], ref["PID.4"])
        self.assertEqual(fast["PID.4"], "abc\\F")
        self.assertEqual(fast["PID.5"], ref["PID.5"])
        self.assertEqual(fast["PID.5"], "áé")
        self.assertEqual(fast["PID.6"], ref["PID.6"])
        self.assertEqual(fast["PID.6"], "a\rb")

    def test_batch_file_and_parse_hl7_fast(self):
        for sample in (
            sample_batch,
            sample_batch1,
            sample_batch2,
            sample_batch3,
            sample_batch4,
        ):
            ref = hl7.parse_batch(sample)
            fast = hl7.parse_batch(sample, fast=True)
            self.assertEqual(len(fast), len(ref))
            self.assertEqual(str(fast), str(ref))
            self.assertEqual(fast, ref)

        for sample in (
            sample_file,
            sample_file1,
            sample_file2,
            sample_file3,
            sample_file4,
            sample_file5,
            sample_file6,
        ):
            ref = hl7.parse_file(sample)
            fast = hl7.parse_file(sample, fast=True)
            self.assertEqual(len(fast), len(ref))
            self.assertEqual(str(fast), str(ref))
            self.assertEqual(fast, ref)

        for sample in (sample_hl7, sample_batch1, sample_file1):
            ref = hl7.parse_hl7(sample)
            fast = hl7.parse_hl7(sample, fast=True)
            self.assertEqual(type(fast).__mro__[-4:], type(ref).__mro__[-4:])
            self.assertEqual(str(fast), str(ref))
            self.assertEqual(fast, ref)

    def test_encoding_and_errors(self):
        msg = hl7.parse(b"MSH|^~\\&|GHH LAB|ELAB\x963", encoding="cp1252", fast=True)
        self.assertEqual(msg[0][4][0], "ELAB\u20133")
        with self.assertRaises(UnicodeDecodeError):
            hl7.parse(b"MSH|^~\\&|GHH LAB|ELAB\x963", fast=True)
        with self.assertRaises(ParseException):
            hl7.parse("PID|1", fast=True)
        with self.assertRaises(ParseException):
            hl7.parse("", fast=True)


@skipUnless(_HAS_HL7HIPPO, "optional 'hl7hippo' extra not installed")
class FastMllpClientTest(TestCase):
    def test_read_stream_fast_parity(self):
        # Run all ReadStreamTest cases with fast=True
        messages = [
            ReadStreamTest.make_message(1, RECV_BUFFER * 3 + 100),
            ReadStreamTest.make_message(2, RECV_BUFFER - 10),
            ReadStreamTest.make_message(3, 50),
        ]
        raw = b"".join(SB + m + EB + CR for m in messages)
        self.assertEqual(list(read_stream(BytesIO(raw), fast=True)), messages)

        # Short 1-byte reads
        class OneByteStream:
            def __init__(self, data):
                self.stream = BytesIO(data)

            def read(self, size):
                return self.stream.read(1)

        short_raw = b"".join(SB + m + EB + CR for m in messages[1:])
        self.assertEqual(
            list(read_stream(OneByteStream(short_raw), fast=True)), messages[1:]
        )

        # Form-feed separated across chunks
        ff_msgs = [
            ReadStreamTest.make_message(1, RECV_BUFFER + 500),
            ReadStreamTest.make_message(2, RECV_BUFFER - 100),
            ReadStreamTest.make_message(3, 300),
        ]
        ff_raw = b"".join(m + FF for m in ff_msgs)
        self.assertEqual(list(read_stream(BytesIO(ff_raw), fast=True)), ff_msgs)

        # Unterminated raises MLLPException
        with self.assertRaises(MLLPException):
            list(
                read_stream(
                    BytesIO(SB + ReadStreamTest.make_message(1, RECV_BUFFER + 10)),
                    fast=True,
                )
            )

    def test_read_loose_fast_parity(self):
        samples = [
            SB + b"MSH|^~\\&|foo\r\nbar\r\n" + EB + CR,
            SB + b"MSH|^~\\&|foo\nbar\n" + EB + CR,
            b"MSH|^~\\&|foo\r\nbar\r\n",
            b"MSH|^~\\&|1\r\nOBX|1\r\nMSH|^~\\&|2\r\nOBX|2\r\n",
        ]
        for raw in samples:
            self.assertEqual(
                list(read_loose(BytesIO(raw), fast=True)),
                list(read_loose(BytesIO(raw), fast=False)),
            )

    def test_mllp_send_cli_fast_option(self):
        tmpdir = mkdtemp()
        try:
            path = os.path.join(tmpdir, "test.hl7")
            with open(path, "wb") as f:
                f.write(SB + b"MSH|^~\\&|1\rPID|1" + EB + CR)

            argv = ["mllp_send", "--fast", "--quiet", "--file", path, "localhost"]
            with (
                patch("hl7.client.sys.argv", argv),
                patch("hl7.client.socket.socket") as mock_socket,
            ):
                mock_socket.return_value.recv.return_value = ACK
                mllp_send()
                mock_socket.return_value.sendall.assert_called_once_with(
                    SB + b"MSH|^~\\&|1\rPID|1" + EB + CR
                )
        finally:
            rmtree(tmpdir)


def _make_fast_suite_mixin(base_cls):
    """Run an entire upstream TestCase class with hl7.parse* defaulting to fast=True."""
    orig_parse = hl7.parse
    orig_parse_batch = hl7.parse_batch
    orig_parse_file = hl7.parse_file
    orig_parse_hl7 = hl7.parse_hl7

    def fast_parse(lines, encoding="utf-8", factory=hl7.Factory, fast=True):
        return orig_parse(lines, encoding=encoding, factory=factory, fast=fast)

    def fast_parse_batch(lines, encoding="utf-8", factory=hl7.Factory, fast=True):
        return orig_parse_batch(lines, encoding=encoding, factory=factory, fast=fast)

    def fast_parse_file(lines, encoding="utf-8", factory=hl7.Factory, fast=True):
        return orig_parse_file(lines, encoding=encoding, factory=factory, fast=fast)

    def fast_parse_hl7(line, encoding="utf-8", factory=hl7.Factory, fast=True):
        return orig_parse_hl7(line, encoding=encoding, factory=factory, fast=fast)

    @skipUnless(_HAS_HL7HIPPO, "optional 'hl7hippo' extra not installed")
    class FastMirror(base_cls):
        def setUp(self):
            super().setUp()
            self._fast_patches = [
                patch.object(hl7, "parse", new=fast_parse),
                patch.object(hl7, "parse_batch", new=fast_parse_batch),
                patch.object(hl7, "parse_file", new=fast_parse_file),
                patch.object(hl7, "parse_hl7", new=fast_parse_hl7),
            ]
            for p in self._fast_patches:
                p.start()

        def tearDown(self):
            for p in reversed(self._fast_patches):
                p.stop()
            super().tearDown()

    FastMirror.__name__ = f"Fast{base_cls.__name__}"
    FastMirror.__qualname__ = FastMirror.__name__
    return FastMirror


FastParseTest = _make_fast_suite_mixin(ParseTest)
FastContainerTest = _make_fast_suite_mixin(ContainerTest)
FastMessageTestMirror = _make_fast_suite_mixin(MessageTest)
FastFactoryTest = _make_fast_suite_mixin(FactoryTest)
FastAccessorTest = _make_fast_suite_mixin(AccessorTest)
FastAckModeTest = _make_fast_suite_mixin(AckModeTest)
FastCreateAckErrTest = _make_fast_suite_mixin(CreateAckErrTest)
FastCreateAckShortMshTest = _make_fast_suite_mixin(CreateAckShortMshTest)
