from unittest import TestCase

import hl7
from hl7 import Accessor, Field, Message, Segment


class AccessorTest(TestCase):
    def test_key_with_gaps(self):
        accessor = Accessor("OBX", 2, field_num=5, component_num=3)
        self.assertEqual(accessor.key, "OBX2.5.1.3")
        self.assertEqual(Accessor.parse_key(accessor.key), Accessor("OBX", 2, 5, 1, 3))
        self.assertEqual(Accessor("PID", 1, 3, None, None, 2).key, "PID.3.1.1.2")

    def test_key(self):
        self.assertEqual("FOO", Accessor("FOO").key)
        self.assertEqual("FOO2", Accessor("FOO", 2).key)
        self.assertEqual("FOO2.3", Accessor("FOO", 2, 3).key)
        self.assertEqual("FOO2.3.1.4.6", Accessor("FOO", 2, 3, 1, 4, 6).key)

    def test_parse(self):
        self.assertEqual(Accessor("FOO"), Accessor.parse_key("FOO"))
        self.assertEqual(
            Accessor("FOO", 2, 3, 1, 4, 6), Accessor.parse_key("FOO2.3.1.4.6")
        )

    def test_parse_dash_notation(self):
        cases = {
            "PID": Accessor("PID"),
            "PID-3": Accessor("PID", 1, 3),
            "PID-3[2]": Accessor("PID", 1, 3, 2),
            "PID-3[2].1": Accessor("PID", 1, 3, 2, 1),
            "PID-3[2].1.4": Accessor("PID", 1, 3, 2, 1, 4),
            # a component without a repetition means the first repetition
            "PID-3.1": Accessor("PID", 1, 3, 1, 1),
            "PID-3.1.2": Accessor("PID", 1, 3, 1, 1, 2),
            "OBX[2]": Accessor("OBX", 2),
            "OBX[2]-5": Accessor("OBX", 2, 5),
            "OBX[10]-5[3].2.1": Accessor("OBX", 10, 5, 3, 2, 1),
            "ZB1-12": Accessor("ZB1", 1, 12),
            " PID-3 ": Accessor("PID", 1, 3),
        }
        for key, expected in cases.items():
            with self.subTest(key=key):
                self.assertEqual(expected, Accessor.parse_key(key))

    def test_dash_notation_key_unchanged(self):
        # key still renders the dotted notation
        self.assertEqual("PID.3.2.1", Accessor.parse_key("PID-3[2].1").key)
        self.assertEqual("OBX2.5", Accessor.parse_key("OBX[2]-5").key)
        self.assertEqual("PID.3.1.1", Accessor.parse_key("PID-3.1").key)
        # and the dotted key parses back to the same Accessor
        accessor = Accessor.parse_key("OBX[2]-5[3].2.1")
        self.assertEqual(accessor, Accessor.parse_key(accessor.key))

    def test_parse_dash_notation_invalid(self):
        for key in [
            "PID-",
            "PID-x",
            "PID-3[",
            "PID-3[]",
            "PID-3[2]1",
            "PID-3.",
            "PID-3.1.2.3",
            "PID[2]3",
            "PI-3",
            "PID-3-4",
            "PID.3-4",
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                Accessor.parse_key(key)

    def test_parse_dash_notation_zero(self):
        for key in ["PID-0", "PID[0]-1", "PID-3[0]", "PID-3.0", "PID-3.1.0"]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                Accessor.parse_key(key)

    def test_dotted_notation_unchanged(self):
        self.assertEqual(Accessor("PID", 1, 3), Accessor.parse_key("PID.3"))
        self.assertEqual(Accessor("PID", 1, 3), Accessor.parse_key("PID.F3"))
        self.assertEqual(
            Accessor("PID", 2, 3, 1, 2, 2), Accessor.parse_key("PID2.F3.R1.C2.S2")
        )

    def test_equality(self):
        self.assertEqual(Accessor("FOO", 1, 3, 4), Accessor("FOO", 1, 3, 4))
        self.assertNotEqual(Accessor("FOO", 1), Accessor("FOO", 2))

    def test_string(self):
        SEP = "|^~\\&"
        CR_SEP = "\r"
        MSH = Segment(SEP[0], [Field(SEP[2], ["MSH"])])
        MSA = Segment(SEP[0], [Field(SEP[2], ["MSA"])])
        response = Message(CR_SEP, [MSH, MSA])
        response["MSH.F1.R1"] = SEP[0]
        response["MSH.F2.R1"] = SEP[1:]
        self.assertEqual(str(response), "MSH|^~\\&|\rMSA\r")

        response["MSH.F9.R1.C1"] = "ORU"
        response["MSH.F9.R1.C2"] = "R01"
        response["MSH.F9.R1.C3"] = ""
        response["MSH.F12.R1"] = "2.4"
        response["MSA.F1.R1"] = "AA"
        response["MSA.F3.R1"] = "Application Message"
        self.assertEqual(
            str(response),
            "MSH|^~\\&|||||||ORU^R01^|||2.4\rMSA|AA||Application Message\r",
        )

    def test_message_dash_notation(self):
        msg = hl7.parse(
            "MSH|^~\\&|\r"
            "PID|1||A^^^X~B1&B2^^^Y\r"
            "OBX|1|ST|C1||first\r"
            "OBX|2|ST|C2||second\r"
        )
        self.assertEqual(msg["PID-3[2].1"], msg["PID.3.2.1"])
        self.assertEqual(msg["PID-3[2].1"], "B1")
        self.assertEqual(msg["PID-3[2].1.2"], "B2")
        self.assertEqual(msg["PID-3[2].4"], "Y")
        self.assertEqual(msg["PID-3.4"], "X")
        self.assertEqual(msg["OBX[2]-5"], "second")
        self.assertEqual(msg["OBX-5"], "first")

        msg["OBX[2]-5"] = "changed"
        self.assertEqual(msg["OBX2.5"], "changed")
        # assigning a component without a repetition fills the first one
        msg["PID-3.4"] = "Z"
        self.assertEqual(str(msg.segment("PID")), "PID|1||A^^^Z~B1&B2^^^Y")
