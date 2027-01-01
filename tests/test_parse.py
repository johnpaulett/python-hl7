import tracemalloc
from unittest import TestCase

import hl7
from hl7 import Accessor, Component, Field, Message, ParseException, Repetition, Segment

from .samples import (
    rep_sample_hl7,
    sample_bad_batch,
    sample_bad_batch1,
    sample_bad_file,
    sample_bad_file1,
    sample_bad_file2,
    sample_bad_file3,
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


class ParseTest(TestCase):
    def test_parse(self):
        msg = hl7.parse(sample_hl7)
        self.assertEqual(len(msg), 5)
        self.assertIsInstance(msg[0][0][0], str)
        self.assertEqual(msg[0][0][0], "MSH")
        self.assertEqual(msg[3][0][0], "OBX")
        self.assertEqual(
            msg[3][3],
            [[["1554-5"], ["GLUCOSE"], ["POST 12H CFST:MCNC:PT:SER/PLAS:QN"]]],
        )
        # Make sure MSH-1 and MSH-2 are valid
        self.assertEqual(msg[0][1][0], "|")
        self.assertIsInstance(msg[0][1], hl7.Field)
        self.assertEqual(msg[0][2][0], r"^~\&")
        self.assertIsInstance(msg[0][2], hl7.Field)
        # MSH-9 is the message type
        self.assertEqual(msg[0][9], [[["ORU"], ["R01"]]])
        # Do it twice to make sure text coercion is idempotent
        self.assertEqual(str(msg), sample_hl7)
        self.assertEqual(str(msg), sample_hl7)

    def test_parse_batch(self):
        batch = hl7.parse_batch(sample_batch)
        self.assertEqual(len(batch), 1)
        self.assertIsInstance(batch[0], hl7.Message)
        self.assertIsInstance(batch.header, hl7.Segment)
        self.assertEqual(batch.header[0][0], "BHS")
        self.assertEqual(batch.header[4][0], "ABCHS")
        self.assertIsInstance(batch.trailer, hl7.Segment)
        self.assertEqual(batch.trailer[0][0], "BTS")
        self.assertEqual(batch.trailer[1][0], "1")

    def test_parse_batch1(self):
        batch = hl7.parse_batch(sample_batch1)
        self.assertEqual(len(batch), 2)
        self.assertIsInstance(batch[0], hl7.Message)
        self.assertEqual(batch[0][0][10][0], "12334456778890")
        self.assertIsInstance(batch[1], hl7.Message)
        self.assertEqual(batch[1][0][10][0], "12334456778891")
        self.assertIsInstance(batch.header, hl7.Segment)
        self.assertEqual(batch.header[0][0], "BHS")
        self.assertEqual(batch.header[4][0], "ABCHS")
        self.assertIsInstance(batch.trailer, hl7.Segment)
        self.assertEqual(batch.trailer[0][0], "BTS")
        self.assertEqual(batch.trailer[1][0], "2")

    def test_parse_batch2(self):
        batch = hl7.parse_batch(sample_batch2)
        self.assertEqual(len(batch), 2)
        self.assertIsInstance(batch[0], hl7.Message)
        self.assertEqual(batch[0][0][10][0], "12334456778890")
        self.assertIsInstance(batch[1], hl7.Message)
        self.assertEqual(batch[1][0][10][0], "12334456778891")
        self.assertFalse(batch.header)
        self.assertFalse(batch.trailer)

    def test_parse_batch3(self):
        batch = hl7.parse_batch(sample_batch3)
        self.assertEqual(len(batch), 1)
        self.assertIsInstance(batch[0], hl7.Message)
        self.assertIsInstance(batch.header, hl7.Segment)
        self.assertEqual(batch.header[0][0], "BHS")
        self.assertEqual(batch.header[4][0], "ABCHS")
        self.assertIsInstance(batch.trailer, hl7.Segment)
        self.assertEqual(batch.trailer[0][0], "BTS")

    def test_parse_batch4(self):
        batch = hl7.parse_batch(sample_batch4)
        self.assertEqual(len(batch), 1)
        self.assertIsInstance(batch[0], hl7.Message)
        self.assertIsNone(batch.header)
        self.assertIsNone(batch.trailer)

    def test_parse_bad_batch(self):
        with self.assertRaises(ParseException) as cm:
            hl7.parse_batch(sample_bad_batch)
        self.assertIn("Segment received before message header", cm.exception.args[0])

    def test_parse_bad_batch1(self):
        with self.assertRaises(ParseException) as cm:
            hl7.parse_batch(sample_bad_batch1)
        self.assertIn(
            "Batch cannot have more than one BHS segment", cm.exception.args[0]
        )

    def test_parse_file(self):
        file = hl7.parse_file(sample_file)
        self.assertEqual(len(file), 1)
        self.assertIsInstance(file[0], hl7.Batch)
        self.assertIsInstance(file.header, hl7.Segment)
        self.assertEqual(file.header[0][0], "FHS")
        self.assertEqual(file.header[4][0], "ABCHS")
        self.assertIsInstance(file.trailer, hl7.Segment)
        self.assertEqual(file.trailer[0][0], "FTS")
        self.assertEqual(file.trailer[1][0], "1")

    def test_parse_file1(self):
        file = hl7.parse_file(sample_file1)
        self.assertEqual(len(file), 2)
        self.assertIsInstance(file[0], hl7.Batch)
        self.assertEqual(file[0].trailer[1][0], "2")
        self.assertIsInstance(file[1], hl7.Batch)
        self.assertEqual(file[1].trailer[1][0], "1")
        self.assertNotEqual(file[0], file[1])
        self.assertIsInstance(file.header, hl7.Segment)
        self.assertEqual(file.header[0][0], "FHS")
        self.assertEqual(file.header[4][0], "ABCHS")
        self.assertIsInstance(file.trailer, hl7.Segment)
        self.assertEqual(file.trailer[0][0], "FTS")
        self.assertEqual(file.trailer[1][0], "2")

    def test_parse_file2(self):
        file = hl7.parse_file(sample_file2)
        self.assertEqual(len(file), 1)
        self.assertIsInstance(file[0], hl7.Batch)
        self.assertIsInstance(file.header, hl7.Segment)
        self.assertEqual(file.header[0][0], "FHS")
        self.assertEqual(file.header[4][0], "ABCHS")
        self.assertIsInstance(file.trailer, hl7.Segment)
        self.assertEqual(file.trailer[0][0], "FTS")
        self.assertEqual(file.trailer[1][0], "1")

    def test_parse_file3(self):
        file = hl7.parse_file(sample_file3)
        self.assertEqual(len(file), 1)
        self.assertIsInstance(file[0], hl7.Batch)
        self.assertIsInstance(file.header, hl7.Segment)
        self.assertEqual(file.header[0][0], "FHS")
        self.assertEqual(file.header[4][0], "ABCHS")
        self.assertIsInstance(file.trailer, hl7.Segment)
        self.assertEqual(file.trailer[0][0], "FTS")

    def test_parse_file4(self):
        file = hl7.parse_file(sample_file4)
        self.assertEqual(len(file), 1)
        self.assertIsInstance(file[0], hl7.Batch)
        self.assertIsNone(file.header)
        self.assertIsNone(file.trailer)

    def test_parse_file5(self):
        file = hl7.parse_file(sample_file5)
        self.assertEqual(len(file), 1)
        self.assertIsInstance(file[0], hl7.Batch)
        self.assertIsInstance(file.header, hl7.Segment)
        self.assertEqual(file.header[0][0], "FHS")
        self.assertEqual(file.header[4][0], "ABCHS")
        self.assertIsInstance(file.trailer, hl7.Segment)
        self.assertEqual(file.trailer[0][0], "FTS")
        self.assertEqual(file.trailer[1][0], "1")

    def test_parse_file6(self):
        file = hl7.parse_file(sample_file6)
        self.assertEqual(len(file), 1)
        self.assertIsInstance(file[0], hl7.Batch)
        self.assertIsInstance(file.header, hl7.Segment)
        self.assertEqual(file.header[0][0], "FHS")
        self.assertEqual(file.header[4][0], "ABCHS")
        self.assertIsInstance(file.trailer, hl7.Segment)
        self.assertEqual(file.trailer[0][0], "FTS")
        self.assertEqual(file.trailer[1][0], "1")

    def test_parse_bad_file(self):
        with self.assertRaises(ParseException) as cm:
            hl7.parse_file(sample_bad_file)
        self.assertIn("Segment received before message header", cm.exception.args[0])

    def test_parse_bad_file1(self):
        with self.assertRaises(ParseException) as cm:
            hl7.parse_file(sample_bad_file1)
        self.assertIn(
            "Batch cannot have more than one BHS segment", cm.exception.args[0]
        )

    def test_parse_bad_file2(self):
        with self.assertRaises(ParseException) as cm:
            hl7.parse_file(sample_bad_file2)
        self.assertIn(
            "File cannot have more than one FHS segment", cm.exception.args[0]
        )

    def test_parse_bad_file3(self):
        with self.assertRaises(ParseException) as cm:
            hl7.parse_file(sample_bad_file3)
        self.assertIn("Segment received before message header", cm.exception.args[0])

    def test_parse_hl7(self):
        obj = hl7.parse_hl7(sample_hl7)
        self.assertIsInstance(obj, hl7.Message)
        obj = hl7.parse_hl7(sample_batch)
        self.assertIsInstance(obj, hl7.Batch)
        obj = hl7.parse_hl7(sample_batch1)
        self.assertIsInstance(obj, hl7.Batch)
        obj = hl7.parse_hl7(sample_batch2)
        self.assertIsInstance(obj, hl7.Batch)
        obj = hl7.parse_hl7(sample_file)
        self.assertIsInstance(obj, hl7.File)
        obj = hl7.parse_hl7(sample_file1)
        self.assertIsInstance(obj, hl7.File)
        obj = hl7.parse_hl7(sample_file2)
        self.assertIsInstance(obj, hl7.File)

    def test_bytestring_converted_to_unicode(self):
        msg = hl7.parse(str(sample_hl7))
        self.assertEqual(len(msg), 5)
        self.assertIsInstance(msg[0][0][0], str)
        self.assertEqual(msg[0][0][0], "MSH")

    def test_non_ascii_bytestring(self):
        # \x96 - valid cp1252, not valid utf8
        # it is the responsibility of the caller to convert to unicode
        msg = hl7.parse(b"MSH|^~\\&|GHH LAB|ELAB\x963", encoding="cp1252")
        self.assertEqual(msg[0][4][0], "ELAB\u20133")

    def test_non_ascii_bytestring_no_encoding(self):
        # \x96 - valid cp1252, not valid utf8
        # it is the responsibility of the caller to convert to unicode
        self.assertRaises(UnicodeDecodeError, hl7.parse, b"MSH|^~\\&|GHH LAB|ELAB\x963")

    def test_parsing_classes(self):
        msg = hl7.parse(sample_hl7)

        self.assertIsInstance(msg, hl7.Message)
        self.assertIsInstance(msg[3], hl7.Segment)
        self.assertIsInstance(msg[3][0], hl7.Field)
        self.assertIsInstance(msg[3][0][0], str)

    def test_nonstandard_separators(self):
        nonstd = "MSH$%~\\&$GHH LAB\rPID$$$555-44-4444$$EVERYWOMAN%EVE%E%%%L\r"
        msg = hl7.parse(nonstd)

        self.assertEqual(str(msg), nonstd)
        self.assertEqual(len(msg), 2)
        self.assertEqual(
            msg[1][5], [[["EVERYWOMAN"], ["EVE"], ["E"], [""], [""], ["L"]]]
        )

    def test_header_ends_after_encoding_characters(self):
        # no field separator follows MSH-2
        msg = hl7.parse("MSH|^~\\&\rPID|1~2^3&4\r")
        self.assertEqual(len(msg.segment("MSH")), 3)
        self.assertEqual(msg["MSH.F2"], "^~\\&")
        self.assertEqual(msg["PID.F1.R2.C2.S2"], "4")
        # str() writes the field separator after MSH-2
        self.assertEqual(str(msg), "MSH|^~\\&|\rPID|1~2^3&4\r")

        batch = hl7.parse_batch("BHS|^~\\&\r" + sample_hl7 + "\rBTS\r")
        self.assertEqual(str(batch.header), "BHS|^~\\&|")
        self.assertEqual(len(batch), 1)
        file = hl7.parse_file("FHS|^~\\&\r" + sample_hl7 + "\rFTS\r")
        self.assertEqual(str(file.header), "FHS|^~\\&|")
        self.assertEqual(len(file[0]), 1)

    def test_repetition(self):
        msg = hl7.parse(rep_sample_hl7)
        self.assertEqual(msg[1][4], [["Repeat1"], ["Repeat2"]])
        self.assertIsInstance(msg[1][4], Field)
        self.assertIsInstance(msg[1][4][0], Repetition)
        self.assertIsInstance(msg[1][4][1], Repetition)
        self.assertEqual(str(msg[1][4][0][0]), "Repeat1")
        self.assertIsInstance(msg[1][4][0][0], str)
        self.assertEqual(str(msg[1][4][1][0]), "Repeat2")
        self.assertIsInstance(msg[1][4][1][0], str)

    def test_empty_initial_repetition(self):
        # Switch to look like "|~Repeat2|
        msg = hl7.parse(rep_sample_hl7.replace("Repeat1", ""))
        self.assertEqual(msg[1][4], [[""], ["Repeat2"]])

    def test_subcomponent(self):
        msg = hl7.parse(rep_sample_hl7)
        self.assertEqual(
            msg[1][3],
            [[["Component1"], ["Sub-Component1", "Sub-Component2"], ["Component3"]]],
        )

    def test_elementnumbering(self):
        # Make sure that the numbering of repetitions. components and
        # sub-components is indexed from 1 when invoked as callable
        # (for compatibility with HL7 spec numbering)
        # and not 0-based (default for Python list)
        msg = hl7.parse(rep_sample_hl7)
        f = msg(2)(3)(1)(2)(2)
        self.assertIs(f, msg["PID.3.1.2.2"])
        self.assertIs(f, msg[1][3][0][1][1])
        f = msg(2)(4)(2)(1)
        self.assertIs(f, msg["PID.4.2.1"])
        self.assertIs(f, msg[1][4][1][0])
        # Repetition level accessed in list-form doesn't make much sense...
        self.assertIs(f, msg["PID.4.2"])

    def test_extract(self):
        msg = hl7.parse(rep_sample_hl7)

        # Full correct path
        self.assertEqual(msg["PID.3.1.2.2"], "Sub-Component2")
        self.assertEqual(msg[Accessor("PID", 1, 3, 1, 2, 2)], "Sub-Component2")

        # Shorter Paths
        self.assertEqual(msg["PID.1.1"], "Field1")
        self.assertEqual(msg[Accessor("PID", 1, 1, 1)], "Field1")
        self.assertEqual(msg["PID.1"], "Field1")
        self.assertEqual(msg["PID1.1"], "Field1")
        self.assertEqual(msg["PID.3.1.2"], "Sub-Component1")

        # Longer Paths
        self.assertEqual(msg["PID.1.1.1.1"], "Field1")

        # Incorrect path
        self.assertRaisesRegex(
            IndexError,
            "PID.1.1.1.2",
            msg.extract_field,
            *Accessor.parse_key("PID.1.1.1.2"),
        )

        # Optional field, not included in message
        self.assertEqual(msg["MSH.20"], "")

        # Optional sub-component, not included in message
        self.assertEqual(msg["PID.3.1.2.3"], "")
        self.assertEqual(msg["PID.3.1.3"], "Component3")
        self.assertEqual(msg["PID.3.1.4"], "")

    def test_assign(self):
        msg = hl7.parse(rep_sample_hl7)

        # Field
        msg["MSH.20"] = "FIELD 20"
        self.assertEqual(msg["MSH.20"], "FIELD 20")

        # Component
        msg["MSH.21.1.1"] = "COMPONENT 21.1.1"
        self.assertEqual(msg["MSH.21.1.1"], "COMPONENT 21.1.1")

        # Sub-Component
        msg["MSH.21.1.2.4"] = "SUBCOMPONENT 21.1.2.4"
        self.assertEqual(msg["MSH.21.1.2.4"], "SUBCOMPONENT 21.1.2.4")

        # Verify round-tripping (i.e. that separators are correct)
        msg2 = hl7.parse(str(msg))
        self.assertEqual(msg2["MSH.20"], "FIELD 20")
        self.assertEqual(msg2["MSH.21.1.1"], "COMPONENT 21.1.1")
        self.assertEqual(msg2["MSH.21.1.2.4"], "SUBCOMPONENT 21.1.2.4")

    def test_assign_below_plain_value(self):
        # Assigning a component or sub-component of a field that holds a
        # plain value used to raise TypeError ('str' object is not callable),
        # or AttributeError for an empty field. A plain value is the first
        # component (and sub-component), so it is kept.
        cases = [
            ("PID|1||||Old", "PID-5.2", "PID|1||||Old^New"),
            ("PID|1||||Old", "PID-5.1", "PID|1||||New"),
            ("PID|1||||Old", "PID-5.1.2", "PID|1||||Old&New"),
            ("PID|1||||Old", "PID-5.2.2", "PID|1||||Old^&New"),
            ("PID|1||A^B~C", "PID-3[2].1.2", "PID|1||A^B~C&New"),
            ("PID|1||A^B~C", "PID-3[1].2.2", "PID|1||A^B&New~C"),
            ("PID|1||", "PID-3.2", "PID|1||^New"),
        ]
        for segment, key, expected in cases:
            with self.subTest(segment=segment, key=key):
                msg = hl7.parse(f"MSH|^~\\&|SENDER\r{segment}\r")
                msg[key] = "New"
                self.assertEqual(str(msg.segment("PID")), expected)
                self.assertEqual(msg[key], "New")
                # and it round-trips through the parser
                self.assertEqual(hl7.parse(str(msg))[key], "New")

    def test_unescape(self):
        msg = hl7.parse(rep_sample_hl7)

        # Replace Separators
        self.assertEqual(msg.unescape("\\E\\"), "\\")
        self.assertEqual(msg.unescape("\\F\\"), "|")
        self.assertEqual(msg.unescape("\\S\\"), "^")
        self.assertEqual(msg.unescape("\\T\\"), "&")
        self.assertEqual(msg.unescape("\\R\\"), "~")

        # Replace Highlighting
        self.assertEqual(msg.unescape("\\H\\text\\N\\"), "_text_")

        # Application Overrides
        self.assertEqual(msg.unescape("\\H\\text\\N\\", {"H": "*", "N": "*"}), "*text*")

        # Hex Codes
        self.assertEqual(msg.unescape("\\X20202020\\"), "    ")
        self.assertEqual(msg.unescape("\\Xe1\\\\Xe9\\\\Xed\\\\Xf3\\\\Xfa\\"), "áéíóú")

    def test_unescape_repeat_count(self):
        msg = hl7.parse(rep_sample_hl7)
        for field, expected in [
            ("a\\.sp3\\b", "a\r\r\rb"),
            ("a\\.in+2\\b", "a" + " " * 8 + "b"),
            ("a\\.ti-2\\b", "ab"),
            ("a\\.sk65536\\b", "a" + " " * 65536 + "b"),
        ]:
            with self.subTest(field=field), self.assertNoLogs("hl7.util"):
                self.assertEqual(msg.unescape(field), expected)

    def test_unescape_repeat_count_limit(self):
        # the count comes from the message, so it can't decide the memory used
        msg = hl7.parse(rep_sample_hl7)
        for count in ["65537", "10000000", "9" * 30, "9" * 5000, "x", "1.5"]:
            for command in ["sk", "sp", "in", "fi", "nf"]:
                with self.subTest(command=command, count=count[:20]):
                    with self.assertLogs("hl7.util", "WARNING") as logs:
                        value = msg.unescape(f"a\\.{command}{count}\\b")
                    self.assertEqual(value, "ab")
                    self.assertEqual(len(logs.records), 1)

        # the limit is for the whole value, and covers an app_map
        with self.assertLogs("hl7.util", "WARNING"):
            self.assertEqual(len(msg.unescape("\\.sk40000\\" * 50)), 40000)
        with self.assertLogs("hl7.util", "WARNING"):
            self.assertEqual(msg.unescape("\\.zz9\\", {".zz": "x" * 10000}), "")

        with self.assertLogs("hl7.util", "WARNING"):
            self.assertEqual(msg.unescape("a\\.zz" + "9" * 30 + "\\", {".zz": ""}), "a")

    def test_unescape_repeat_count_long_value(self):
        # many normal counts in a long report are not limited
        msg = hl7.parse(rep_sample_hl7)
        report = "".join(f"\\.in8\\line {i}\\.sp1\\" for i in range(5000))
        with self.assertNoLogs("hl7.util"):
            value = msg.unescape(report)
        self.assertEqual(value, "".join(f"{' ' * 32}line {i}\r" for i in range(5000)))

    def test_unescape_invalid_hex(self):
        # removed as a whole, also when it starts with valid pairs
        msg = hl7.parse(rep_sample_hl7)
        with self.assertLogs("hl7.util", "WARNING"):
            self.assertEqual(msg.unescape("a\\X41zz\\b"), "ab")

    def test_unescape_logs_once_without_the_value(self):
        msg = hl7.parse(rep_sample_hl7)
        for sequence in ["\\\\", "\\Xzz\\", "\\C2842\\", "\\M244242\\", "\\?\\"]:
            with self.subTest(sequence=sequence):
                with self.assertLogs("hl7.util", "WARNING") as logs:
                    self.assertEqual(msg.unescape("DOE\n" + sequence * 500), "DOE\n")
                self.assertEqual(len(logs.output), 1)
                self.assertIn("500", logs.output[0])
                self.assertNotIn("DOE", logs.output[0])
                self.assertNotIn(sequence, logs.output[0])

    def test_unescape_unterminated_sequence(self):
        # an escape character with no closing one is kept, not dropped
        msg = hl7.parse(rep_sample_hl7)
        cases = {
            "\\E\\R\\": "\\R\\",
            "abc\\": "abc\\",
            "abc\\F": "abc\\F",
            "\\F\\x\\Xzz": "|x\\Xzz",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                with self.assertLogs("hl7.util", "WARNING") as logs:
                    self.assertEqual(msg.unescape(text), expected)
                self.assertNotIn(text, logs.output[0])

    def test_escape(self):
        msg = hl7.parse(rep_sample_hl7)

        # Escape Separators
        self.assertEqual(msg.escape("\\"), "\\E\\")
        self.assertEqual(msg.escape("|"), "\\F\\")
        self.assertEqual(msg.escape("^"), "\\S\\")
        self.assertEqual(msg.escape("&"), "\\T\\")
        self.assertEqual(msg.escape("~"), "\\R\\")

        # Escape ASCII characters
        self.assertEqual(msg.escape("asdf"), "asdf")

        # Escape non-ASCII characters
        self.assertEqual(msg.escape("áéíóú"), "\\Xe1\\\\Xe9\\\\Xed\\\\Xf3\\\\Xfa\\")
        self.assertEqual(msg.escape("äsdf"), "\\Xe4\\sdf")

    def test_escape_control_characters(self):
        # Hex escapes are always two digits. Characters below 0x10 used to be
        # space padded, e.g. "\n" became "\X a\" instead of "\X0a\".
        msg = hl7.parse(rep_sample_hl7)

        self.assertEqual(msg.escape("\x00"), "\\X00\\")
        self.assertEqual(msg.escape("a\tb"), "a\\X09\\b")
        self.assertEqual(msg.escape("a\nb"), "a\\X0a\\b")
        self.assertEqual(msg.escape("\x1f"), "\\X1f\\")
        # \r keeps its own escape sequence
        self.assertEqual(msg.escape("a\rb"), "a\\.br\\b")

        for text in ["\x00", "a\tb", "a\nb", "\x1f", "a\rb"]:
            with self.subTest(text=text):
                self.assertEqual(msg.unescape(msg.escape(text)), text)

    def test_escape_characters_above_latin1(self):
        # A hex escape holds one byte per pair of digits, so a character above
        # U+00FF has none. "€" used to become "\X20ac\", which unescapes to " ¬".
        msg = hl7.parse(rep_sample_hl7)

        self.assertEqual(msg.escape("€"), "€")
        self.assertEqual(msg.escape("Zoë €|5"), "Zo\\Xeb\\ €\\F\\5")

        for text in ["€", "Ā", "Łódź", "東京", "😀", "Zoë €|5"]:
            with self.subTest(text=text):
                self.assertEqual(msg.unescape(msg.escape(text)), text)

    def test_file(self):
        # Extract message from file
        self.assertTrue(hl7.isfile(sample_file))
        messages = hl7.split_file(sample_file)
        self.assertEqual(len(messages), 1)

        # message can be parsed
        msg = hl7.parse(messages[0])

        # message has expected content
        self.assertEqual(
            [s[0][0] for s in msg], ["MSH", "EVN", "PID", "PD1", "NK1", "PV1"]
        )

    def test_empty_segment_line(self):
        # A doubled segment terminator leaves an empty segment line, which
        # is skipped instead of being parsed as an empty segment
        clean = hl7.parse(sample_hl7)
        variants = [
            sample_hl7.replace("\rPID", "\r\rPID"),
            sample_hl7.replace("\rPID", "\r\r\rPID"),
            sample_hl7.replace("\rOBX|2", "\r\rOBX|2"),
            sample_hl7.replace("\r", "\r\r"),
            sample_hl7.replace("\rPID", "\r \rPID"),
            sample_hl7.replace("\rPID", "\r\n\rPID"),
        ]
        for text in variants:
            with self.subTest(text=text):
                msg = hl7.parse(text)
                self.assertEqual(msg, clean)
                self.assertEqual(str(msg), sample_hl7)
                self.assertEqual(msg.segment("PID")[3][0], "555-44-4444")
                self.assertEqual(msg["PID.F3"], "555-44-4444")
                self.assertEqual(len(msg.segments("OBX")), 2)
                self.assertIsInstance(msg.create_ack(), hl7.Message)

    def test_empty_segment_line_crlf(self):
        crlf = sample_hl7.replace("\r", "\r\n")
        clean = hl7.parse(crlf)
        variants = [
            crlf.replace("\r\nPID", "\r\n\r\nPID"),
            crlf.replace("\r\nOBX|2", "\r\n\r\nOBX|2"),
        ]
        for text in variants:
            with self.subTest(text=text):
                msg = hl7.parse(text)
                self.assertEqual(msg, clean)
                self.assertEqual(str(msg), str(clean))
                self.assertEqual(len(msg), 5)

    def test_empty_segment_line_at_start_or_end(self):
        # Already handled by the strip() in parse; pinned here as a guard.
        clean = hl7.parse(sample_hl7)
        for text in [
            "\r\r" + sample_hl7,
            sample_hl7 + "\r\r",
            "\r\n\r\n" + sample_hl7,
            sample_hl7 + "\r\n\r\n",
        ]:
            with self.subTest(text=text):
                self.assertEqual(hl7.parse(text), clean)

    def test_only_segment_terminators(self):
        # Already handled by the strip() in parse; pinned here as a guard.
        for text in ["", "\r", "\r\r", "\r\n\r\n", "\n\n"]:
            with self.subTest(text=text), self.assertRaises(ParseException):
                hl7.parse(text)

    def test_parse_hl7_empty_segment_line(self):
        msg = hl7.parse_hl7(sample_hl7.replace("\rPID", "\r\rPID"))
        self.assertIsInstance(msg, hl7.Message)
        self.assertEqual(msg, hl7.parse(sample_hl7))

    def test_parse_segment_without_fields(self):
        # a segment that is only its ID has no field separator
        text = sample_hl7.replace("\rPID", "\rZXX\rPID")
        msg = hl7.parse(text)
        self.assertEqual(str(msg), text)
        self.assertEqual(len(msg.segments("ZXX")), 1)
        self.assertEqual(msg.segment("ZXX")[0][0], "ZXX")
        self.assertEqual(msg["ZXX.F1"], "")

    def test_str_multi_message_batch_and_file(self):
        # no empty segment between the messages
        self.assertEqual(str(hl7.parse_batch(sample_batch1)), sample_batch1)
        self.assertEqual(str(hl7.parse_file(sample_file1)), sample_file1)
        two = sample_hl7 + sample_hl7
        self.assertEqual(str(hl7.parse_batch(two)), two)
        two_batches = sample_batch1 + sample_batch1
        self.assertEqual(str(hl7.parse_file(two_batches)), two_batches)

    def test_parse_batch_empty_segment_line(self):
        clean = hl7.parse_batch(sample_batch1)
        variants = [
            sample_batch1.replace("\rEVN", "\r\rEVN"),
            sample_batch1.replace("\rPID", "\r \rPID"),
            sample_batch1.replace("\rEVN", "\r\n\r\nEVN"),
            sample_batch1.replace("^^^^^1\rMSH", "^^^^^1\r\rMSH"),
            sample_batch1.replace("\rBTS", "\r\rBTS"),
            sample_batch1 + "\r\r",
        ]
        for text in variants:
            with self.subTest(text=text):
                batch = hl7.parse_batch(text)
                self.assertEqual(str(batch), str(clean))
                self.assertEqual(len(batch), 2)
                self.assertEqual(batch.trailer[1][0], "2")
                self.assertEqual(batch[1].segment("PID")[3][0][0][0], "0000112234")

    def test_parse_batch_and_file_field_with_line_boundary(self):
        # str.splitlines() also splits at these, but they are not HL7 delimiters,
        # so the text after one must not become a segment or message of its own
        for char in ["\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"]:
            field = f"note {char}MSH|^~\\&|OTHER|X|||||ADT^A08|999|P|2.5"
            message = f"MSH|^~\\&|A|B|||||ORU^R01|1|P|2.5\rOBX|1|TX|||{field}\r"
            batch = f"BHS|^~\\&|A\r{message}BTS|1\r"
            with self.subTest(char=char):
                parsed = hl7.parse_batch(batch)
                self.assertEqual(len(parsed), 1)
                self.assertEqual(str(parsed[0]), message)
                parsed = hl7.parse_file(f"FHS|^~\\&|A\r{batch}FTS|1\r")
                self.assertEqual([len(b) for b in parsed], [1])
                self.assertEqual(str(parsed[0][0]), message)

    def test_parse_batch_and_file_line_ends(self):
        message = "MSH|^~\\&|A|B|||||ORU^R01|1|P|2.5\rOBX|1|TX|||note\r"
        batch = f"BHS|^~\\&|A\r{message}{message}BTS|2\r"
        file = f"FHS|^~\\&|A\r{batch}FTS|1\r"
        for end in ["\r", "\r\n", "\r\r\n", "\n\r", "\r\n  ", "\r\x1c", "\r\x1c\r\x0b"]:
            with self.subTest(end=end):
                self.assertEqual(str(hl7.parse_batch(batch.replace("\r", end))), batch)
                self.assertEqual(str(hl7.parse_file(file.replace("\r", end))), file)

        # messages separated by only a line feed, vertical tab or form feed
        header = "MSH|^~\\&|A|B|||||ORU^R01|1|P|2.5"
        for end in ["\n", "\v", "\f", "\n\n", "\n  ", " \n\t\n"]:
            with self.subTest(end=end):
                parsed = hl7.parse_batch(end.join([header, header]))
                self.assertEqual([str(m) for m in parsed], [header + "\r"] * 2)
                lines = ["FHS|^~\\&|A", "BHS|^~\\&|A", header, "BTS", "FTS|1"]
                parsed = hl7.parse_file(end.join(lines))
                self.assertEqual(str(parsed), "\r".join([*lines, ""]))

    def test_parse_batch_keeps_line_feed_in_field(self):
        message = "MSH|^~\\&|A|B|||||ORU^R01|1|P|2.5\rOBX|1|TX|||one \n two\r"
        self.assertEqual(str(hl7.parse_batch(message)[0]), message)

        # text that only starts like a header or trailer is not one
        for text in ["MSH pending", "BTS pending", "FTSE"]:
            with self.subTest(text=text):
                message = f"MSH|^~\\&|A\rOBX|1|TX|||one\n{text}\rPV1|1\r"
                batch = f"BHS|^~\\&|A\r{message}BTS|1\r"
                self.assertEqual(str(hl7.parse_batch(batch)), batch)

    def test_parse_batch_long_whitespace(self):
        # linear, this took minutes with a quadratic split
        text = "MSH|^~\\&|A\rOBX|1|TX|||a" + "\n " * 200_000 + "b\r"
        self.assertEqual(str(hl7.parse_batch(text)[0]), text)

    def test_segment_before_header_error_has_no_content(self):
        for text in ["PID|1|DOE\r", "BHS|^~\\&|A\rPID|1|DOE\rBTS|1\r"]:
            for parse in [hl7.parse_batch, hl7.parse_file]:
                with self.subTest(text=text, parse=parse.__name__):
                    with self.assertRaises(hl7.ParseException) as cm:
                        parse(text)
                    self.assertEqual(
                        str(cm.exception), "Segment received before message header PID"
                    )

    def test_parse_file_empty_segment_line(self):
        clean = hl7.parse_file(sample_file1)
        variants = [
            sample_file1.replace("\rEVN", "\r\rEVN"),
            sample_file1.replace("\rPID", "\r \rPID"),
            sample_file1.replace("\rEVN", "\r\n\r\nEVN"),
            sample_file1.replace("^^^^^1\rMSH", "^^^^^1\r\rMSH"),
            sample_file1.replace("\rBTS", "\r\rBTS"),
        ]
        for text in variants:
            with self.subTest(text=text):
                file = hl7.parse_file(text)
                self.assertEqual(str(file), str(clean))
                self.assertEqual(len(file), 2)
                self.assertEqual(file[0][1].segment("PID")[3][0][0][0], "0000112234")


class ParsePlanTest(TestCase):
    def test_create_parse_plan_long_encoding_characters(self):
        # only the characters it needs are taken from a header without other fields
        text = "MSH|^~\\&" + "x" * 2_000_000
        tracemalloc.start()
        self.addCleanup(tracemalloc.stop)
        plan = hl7.parser.create_parse_plan(text)
        _, peak = tracemalloc.get_traced_memory()
        self.assertEqual((plan.separators, plan.esc), ("\r|~^&", "\\"))
        self.assertLess(peak, 8_000_000)

    def test_create_parse_plan(self):
        plan = hl7.parser.create_parse_plan(sample_hl7)

        self.assertEqual(plan.separators, "\r|~^&")
        self.assertEqual(
            plan.containers, [Message, Segment, Field, Repetition, Component]
        )

    def test_parse_plan(self):
        plan = hl7.parser.create_parse_plan(sample_hl7)

        self.assertEqual(plan.separator, "\r")
        con = plan.container([1, 2])
        self.assertIsInstance(con, Message)
        self.assertEqual(con, [1, 2])
        self.assertEqual(con.separator, "\r")

    def test_parse_plan_next(self):
        plan = hl7.parser.create_parse_plan(sample_hl7)

        n1 = plan.next()
        self.assertEqual(n1.separators, "\r|~^&")
        self.assertEqual(n1.separator, "|")
        self.assertEqual(n1.containers, [Segment, Field, Repetition, Component])

        n2 = n1.next()
        self.assertEqual(n2.separators, "\r|~^&")
        self.assertEqual(n2.separator, "~")
        self.assertEqual(n2.containers, [Field, Repetition, Component])

        n3 = n2.next()
        self.assertEqual(n3.separators, "\r|~^&")
        self.assertEqual(n3.separator, "^")
        self.assertEqual(n3.containers, [Repetition, Component])

        n4 = n3.next()
        self.assertEqual(n4.separators, "\r|~^&")
        self.assertEqual(n4.separator, "&")
        self.assertEqual(n4.containers, [Component])

        n5 = n4.next()
        self.assertTrue(n5 is None)

    def test_create_parse_plan_invalid_segment(self):
        with self.assertRaises(ParseException) as cm:
            hl7.parser.create_parse_plan("PID|^~\\&|GHH LAB")
        self.assertIn("must be one of MSH, FHS or BHS", cm.exception.args[0])

    def test_create_parse_plan_header_ends_after_encoding_characters(self):
        # the encoding characters end with the MSH segment, not at the next
        # field separator in a later segment; defaults fill in the rest
        for text in ["MSH|^~\rPID|1\\2&3|X", "MSH|^~", "MSH|"]:
            with self.subTest(text=text):
                plan = hl7.parser.create_parse_plan(text)
                self.assertEqual(plan.separators, "\r|~^&")
                self.assertEqual(plan.esc, "\\")

    def test_create_parse_plan_without_field_separator(self):
        with self.assertRaises(ParseException) as cm:
            hl7.parser.create_parse_plan("MSH\rPID|1")
        self.assertIn("no field separator", cm.exception.args[0])
