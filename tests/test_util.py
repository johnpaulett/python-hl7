import warnings
from unittest import TestCase

import hl7

from .samples import (
    sample_batch,
    sample_batch1,
    sample_batch2,
    sample_file,
    sample_file1,
    sample_file2,
    sample_hl7,
    sample_msh,
)


class IsHL7Test(TestCase):
    def test_ishl7(self):
        self.assertTrue(hl7.ishl7(sample_hl7))
        self.assertFalse(hl7.ishl7(sample_batch))
        self.assertFalse(hl7.ishl7(sample_batch1))
        self.assertFalse(hl7.ishl7(sample_batch2))
        self.assertFalse(hl7.ishl7(sample_file))
        self.assertFalse(hl7.ishl7(sample_file1))
        self.assertFalse(hl7.ishl7(sample_file2))
        self.assertTrue(hl7.ishl7(sample_msh))

    def test_ishl7_empty(self):
        self.assertFalse(hl7.ishl7(""))

    def test_ishl7_None(self):
        self.assertFalse(hl7.ishl7(None))

    def test_ishl7_wrongsegment(self):
        message = "OBX|1|SN|1554-5^GLUCOSE^POST 12H CFST:MCNC:PT:SER/PLAS:QN||^182|mg/dl|70_105|H|||F\r"
        self.assertFalse(hl7.ishl7(message))

    def test_isbatch(self):
        self.assertFalse(hl7.ishl7(sample_batch))
        self.assertFalse(hl7.ishl7(sample_batch1))
        self.assertFalse(hl7.ishl7(sample_batch2))
        self.assertTrue(hl7.isbatch(sample_batch))
        self.assertTrue(hl7.isbatch(sample_batch1))
        self.assertTrue(hl7.isbatch(sample_batch2))

    def test_isfile(self):
        self.assertFalse(hl7.ishl7(sample_file))
        self.assertFalse(hl7.ishl7(sample_file1))
        self.assertFalse(hl7.ishl7(sample_file2))
        self.assertFalse(hl7.isbatch(sample_file))
        self.assertFalse(hl7.isbatch(sample_file1))
        self.assertFalse(hl7.isbatch(sample_file2))
        self.assertTrue(hl7.isfile(sample_file))
        self.assertTrue(hl7.isfile(sample_file1))
        self.assertTrue(hl7.isfile(sample_file2))
        self.assertTrue(hl7.isfile(sample_batch))
        self.assertTrue(hl7.isfile(sample_batch1))
        self.assertTrue(hl7.isfile(sample_batch2))


class IsHL7LineEndsTest(TestCase):
    def test_two_messages_with_crlf(self):
        crlf = (sample_hl7 + sample_hl7).replace("\r", "\r\n")
        self.assertFalse(hl7.ishl7(crlf))
        batch = hl7.parse_hl7(crlf)
        self.assertIsInstance(batch, hl7.Batch)
        self.assertEqual(len(batch), 2)

    def test_blank_line_before_message(self):
        for blank in ["\r", "\r\n", "\r\r"]:
            with self.subTest(blank=blank):
                self.assertTrue(hl7.ishl7(blank + sample_hl7))
                msg = hl7.parse_hl7(blank + sample_hl7)
                self.assertIsInstance(msg, hl7.Message)
                self.assertEqual(str(msg), sample_hl7)


class GenerateMessageControlIdTest(TestCase):
    def test_format(self):
        message_id = hl7.generate_message_control_id()
        self.assertEqual(20, len(message_id))
        self.assertRegex(message_id[:16], r"^\d{16}$")

    def test_no_deprecation_warning(self):
        # datetime.utcnow() is deprecated as of Python 3.12
        with warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            hl7.generate_message_control_id()
