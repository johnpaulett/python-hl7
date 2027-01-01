import warnings
from unittest import TestCase

import hl7
from hl7 import Field, Segment

from .samples import sample_file, sample_hl7


class ContainerTest(TestCase):
    def test_unicode(self):
        msg = hl7.parse(sample_hl7)
        self.assertEqual(str(msg), sample_hl7)
        self.assertEqual(
            str(msg[3][3]), "1554-5^GLUCOSE^POST 12H CFST:MCNC:PT:SER/PLAS:QN"
        )

    def test_container_unicode(self):
        c = hl7.Container("|")
        c.extend(["1", "b", "data"])
        self.assertEqual(str(c), "1|b|data")


class MessageTest(TestCase):
    def test_accessor_error_messages(self):
        # Pin the error messages raised for paths that do not exist. The key
        # in the message is the normalized accessor key.
        msg = hl7.parse(sample_hl7)
        cases = [
            ("PID.F99.R1.C2", "Field not present: PID.99.1.2"),
            (
                "PID.F3.R1.C2",
                "Field reaches leaf node before completing path: PID.3.1.2",
            ),
            ("PID.F5.R1.C9.S2", "Component not present: PID.5.1.9.2"),
        ]
        for key, message in cases:
            with self.subTest(key=key):
                with self.assertRaises(IndexError) as cm:
                    msg[key]
                self.assertEqual(str(cm.exception), message)

    def test_segments_missing_error_message(self):
        msg = hl7.parse(sample_hl7)
        with self.assertRaises(KeyError) as cm:
            msg.segments("ZZZ")
        self.assertEqual(cm.exception.args[0], "No ZZZ segments")

    def test_segments(self):
        msg = hl7.parse(sample_hl7)
        s = msg.segments("OBX")
        self.assertEqual(len(s), 2)
        self.assertIsInstance(s[0], Segment)
        self.assertEqual(s[0][0:3], [["OBX"], ["1"], ["SN"]])
        self.assertEqual(s[1][0:3], [["OBX"], ["2"], ["FN"]])

        self.assertIsInstance(s[0][1], Field)

    def test_segments_does_not_exist(self):
        msg = hl7.parse(sample_hl7)
        self.assertRaises(KeyError, msg.segments, "BAD")

    def test_segment(self):
        msg = hl7.parse(sample_hl7)
        s = msg.segment("OBX")
        self.assertEqual(s[0:3], [["OBX"], ["1"], ["SN"]])

    def test_segment_does_not_exist(self):
        msg = hl7.parse(sample_hl7)
        self.assertRaises(KeyError, msg.segment, "BAD")

    def test_segments_dict_key(self):
        msg = hl7.parse(sample_hl7)
        s = msg["OBX"]
        self.assertEqual(len(s), 2)
        self.assertEqual(s[0][0:3], [["OBX"], ["1"], ["SN"]])
        self.assertEqual(s[1][0:3], [["OBX"], ["2"], ["FN"]])

    def test_MSH_1_field(self):
        msg = hl7.parse(sample_hl7)
        f = msg["MSH.1"]
        self.assertEqual(len(f), 1)
        self.assertEqual(f, "|")

    def test_MSH_2_field(self):
        msg = hl7.parse(sample_hl7)
        f = msg["MSH.2"]
        self.assertEqual(len(f), 4)
        self.assertEqual(f, "^~\\&")

    def test_BHS_FHS_2_field(self):
        file = hl7.parse_file(sample_file)
        self.assertEqual(file.header.extract_field(field_num=2), "^~\\&")
        self.assertEqual(file[0].header.extract_field(field_num=2), "^~\\&")
        self.assertEqual(file[0].header.extract_field(field_num=1), "|")

    def test_get_slice(self):
        msg = hl7.parse(sample_hl7)
        s = msg.segments("OBX")[0]
        self.assertIsInstance(s, Segment)
        self.assertIsInstance(s[0:3], Segment)

    def test_ack(self):
        msg = hl7.parse(sample_hl7)
        ack = msg.create_ack()
        self.assertEqual(msg["MSH.1"], ack["MSH.1"])
        self.assertEqual(msg["MSH.2"], ack["MSH.2"])
        self.assertEqual("ACK", ack["MSH.9.1.1"])
        self.assertEqual(msg["MSH.9.1.2"], ack["MSH.9.1.2"])
        self.assertEqual("ACK", ack["MSH.9.1.3"])
        self.assertNotEqual(msg["MSH.7"], ack["MSH.7"])
        self.assertNotEqual(msg["MSH.10"], ack["MSH.10"])
        self.assertEqual("AA", ack["MSA.1"])
        self.assertEqual(msg["MSH.10"], ack["MSA.2"])
        self.assertEqual(20, len(ack["MSH.10"]))
        self.assertEqual(msg["MSH.5"], ack["MSH.3"])
        self.assertEqual(msg["MSH.6"], ack["MSH.4"])
        self.assertEqual(msg["MSH.3"], ack["MSH.5"])
        self.assertEqual(msg["MSH.4"], ack["MSH.6"])
        ack2 = msg.create_ack(
            ack_code="AE", message_id="testid", application="python", facility="test"
        )
        self.assertEqual("AE", ack2["MSA.1"])
        self.assertEqual("testid", ack2["MSH.10"])
        self.assertEqual("python", ack2["MSH.3"])
        self.assertEqual("test", ack2["MSH.4"])
        self.assertNotEqual(ack["MSH.10"], ack2["MSH.10"])

    def test_ack_no_deprecation_warning(self):
        # datetime.utcnow() is deprecated as of Python 3.12
        msg = hl7.parse(sample_hl7)
        with warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            ack = msg.create_ack()
        self.assertRegex(str(ack["MSH.7"]), r"^\d{14}$")


class ExtractSkippedFieldTest(TestCase):
    """Fields skipped by assign_field() read like parsed empty fields."""

    def test_skipped_field(self):
        msg = hl7.parse("MSH|^~\\&|A\rPID|1\r")
        msg["PID.5"] = "Smith"
        for source in (msg, hl7.parse(str(msg))):
            with self.subTest(source=source):
                self.assertEqual(source["PID.5"], "Smith")
                self.assertEqual(source["PID.3"], "")
                self.assertEqual(source["PID-3.1"], "")
                with self.assertRaises(IndexError):
                    source["PID-3.2"]
                with self.assertRaises(IndexError):
                    source["PID-3[2]"]

    def test_ack_security_field(self):
        # create_ack() does not set MSH-8
        ack = hl7.parse(sample_hl7).create_ack()
        self.assertEqual(ack["MSH.8"], "")


class TestMessage(hl7.Message):
    pass


class TestSegment(hl7.Segment):
    pass


class TestField(hl7.Field):
    pass


class TestRepetition(hl7.Repetition):
    pass


class TestComponent(hl7.Component):
    pass


class TestFactory(hl7.Factory):
    create_message = TestMessage
    create_segment = TestSegment
    create_field = TestField
    create_repetition = TestRepetition
    create_component = TestComponent


class FactoryTest(TestCase):
    def test_parse(self):
        msg = hl7.parse(sample_hl7, factory=TestFactory)
        self.assertIsInstance(msg, TestMessage)
        s = msg.segments("OBX")
        self.assertIsInstance(s[0], TestSegment)
        self.assertIsInstance(s[0](3), TestField)
        self.assertIsInstance(s[0](3)(1), TestRepetition)
        self.assertIsInstance(s[0](3)(1)(1), TestComponent)
        self.assertEqual("1554-5", s[0](3)(1)(1)(1))

    def test_header_fields_keep_factory(self):
        msh = hl7.parse(sample_hl7, factory=TestFactory).segment("MSH")
        for field in msh:
            self.assertIs(field.factory, TestFactory)
        self.assertIsInstance(msh(1).create_repetition([]), TestRepetition)

    def test_batch_and_file_without_header_keep_factory(self):
        two = sample_hl7 + sample_hl7
        batch = hl7.parse_batch(two, factory=TestFactory)
        self.assertIsInstance(batch.create_message([]), TestMessage)
        self.assertIsInstance(batch.create_header(), TestSegment)
        file = hl7.parse_file(two, factory=TestFactory)
        self.assertIsInstance(file.create_message([]), TestMessage)
        self.assertIsInstance(file[0].create_message([]), TestMessage)

    def test_ack(self):
        msg = hl7.parse(sample_hl7, factory=TestFactory)
        ack = msg.create_ack()
        self.assertIsInstance(ack, TestMessage)
        self.assertIsInstance(ack(1)(9), TestField)
        self.assertIsInstance(ack(1)(9)(1), TestRepetition)
        self.assertIsInstance(ack(1)(9)(1)(2), TestComponent)
        self.assertEqual("R01", ack(1)(9)(1)(2)(1))
