from unittest import TestCase

import hl7
from hl7 import Accessor
from hl7.ack import AckCode, AckError, AckMode, AckType, ErrorCode, Severity


def make_message(version="2.5", msh15="", msh16=""):
    msh = f"MSH|^~\\&|SND|SNDFAC|RCV|RCVFAC|20260101120000||ADT^A01|MSG001|P|{version}"
    if msh15 or msh16:
        msh += f"|||{msh15}|{msh16}"
    return hl7.parse(msh + "\rPID|1||123\r")


class ConstantsTest(TestCase):
    def test_ack_codes(self):
        self.assertEqual(
            [c.value for c in AckCode], ["AA", "AE", "AR", "CA", "CE", "CR"]
        )
        self.assertEqual(str(AckCode.AE), "AE")
        self.assertEqual(AckCode.AE, "AE")

    def test_error_codes(self):
        self.assertEqual(ErrorCode.MESSAGE_ACCEPTED, 0)
        self.assertEqual(ErrorCode.REQUIRED_FIELD_MISSING, 101)
        self.assertEqual(ErrorCode.UNSUPPORTED_MESSAGE_TYPE, 200)
        self.assertEqual(ErrorCode.APPLICATION_INTERNAL_ERROR, 207)
        self.assertEqual(
            ErrorCode.UNSUPPORTED_MESSAGE_TYPE.text, "Unsupported message type"
        )
        # every code has a description
        for code in ErrorCode:
            self.assertTrue(code.text)

    def test_severity(self):
        self.assertEqual(Severity.ERROR, "E")
        self.assertEqual(Severity.WARNING, "W")
        self.assertEqual(Severity.INFORMATION, "I")

    def test_ack_types(self):
        self.assertEqual([t.value for t in AckType], ["AL", "NE", "ER", "SU"])


class AckErrorTest(TestCase):
    def test_defaults(self):
        error = AckError()
        self.assertEqual(error.code, ErrorCode.APPLICATION_INTERNAL_ERROR)
        self.assertEqual(error.severity, Severity.ERROR)
        self.assertIsNone(error.accessor)
        self.assertEqual(error.code_text, "Application internal error")

    def test_location_string(self):
        self.assertEqual(
            AckError(location="PID.3.1.2").accessor, Accessor("PID", 1, 3, 1, 2)
        )

    def test_location_accessor(self):
        accessor = Accessor("OBX", 2, 5)
        self.assertIs(AckError(location=accessor).accessor, accessor)

    def test_unknown_code(self):
        self.assertEqual(AckError(code=999).code_text, "")


class CreateAckErrTest(TestCase):
    def test_no_error_unchanged(self):
        ack = make_message().create_ack(message_id="ACK1")
        self.assertEqual(len(ack), 2)
        self.assertEqual(len(make_message().create_ack(error=[])), 2)

    def test_v25_single_error(self):
        msg = make_message("2.5")
        ack = msg.create_ack(
            AckCode.AE,
            error=AckError(
                ErrorCode.REQUIRED_FIELD_MISSING,
                location="PID.3.1.1",
                text="Patient identifier missing",
            ),
        )
        self.assertEqual(ack["MSA.1"], "AE")
        self.assertEqual(ack["MSA.2"], "MSG001")
        self.assertEqual(str(ack.segment("MSA")), "MSA|AE|MSG001")
        self.assertEqual(
            str(ack.segment("ERR")),
            "ERR||PID^1^3^1^1|101^Required field missing^HL70357|E||||"
            "Patient identifier missing",
        )

    def test_v25_multiple_errors(self):
        msg = make_message("2.6")
        ack = msg.create_ack(
            "AE",
            error=[
                AckError(ErrorCode.DATA_TYPE_ERROR, location=Accessor("PID", 1, 7)),
                AckError(ErrorCode.TABLE_VALUE_NOT_FOUND, Severity.WARNING),
            ],
        )
        errs = ack.segments("ERR")
        self.assertEqual(len(errs), 2)
        self.assertEqual(str(errs[0]), "ERR||PID^1^7|102^Data type error^HL70357|E")
        self.assertEqual(str(errs[1]), "ERR|||103^Table value not found^HL70357|W")

    def test_v251_and_composite_version(self):
        for version in ["2.5.1", "2.5.1^USA", "2.8", "3.0"]:
            ack = make_message(version).create_ack("AE", error=AckError())
            self.assertEqual(ack["ERR.F3.R1.C1"], "207", version)
            self.assertEqual(ack["ERR.F4"], "E", version)
            self.assertEqual(ack["MSA.F3"], "", version)

    def test_unknown_version_uses_v25(self):
        for version in ["", "abc"]:
            ack = make_message(version).create_ack("AE", error=AckError())
            self.assertEqual(ack["ERR.F3.R1.C1"], "207")

    def test_v25_text_is_escaped(self):
        ack = make_message().create_ack("AE", error=AckError(text="a|b^c"))
        self.assertIn(r"a\F\b\S\c", str(ack))
        self.assertEqual(ack["ERR.F8"], "a|b^c")

    def test_v25_unknown_code(self):
        ack = make_message().create_ack("AE", error=AckError(code=999))
        self.assertEqual(str(ack.segment("ERR")), "ERR|||999|E")

    def test_v24(self):
        msg = make_message("2.4")
        ack = msg.create_ack(
            "AR",
            error=AckError(
                ErrorCode.UNSUPPORTED_EVENT_CODE, location="MSH.9", text="No A01"
            ),
        )
        self.assertEqual(str(ack.segment("MSA")), "MSA|AR|MSG001|No A01")
        self.assertEqual(
            str(ack.segment("ERR")),
            "ERR|MSH^1^9^201&Unsupported event code&HL70357",
        )

    def test_v23_multiple_errors(self):
        msg = make_message("2.3")
        ack = msg.create_ack(
            "AE",
            error=[
                AckError(ErrorCode.REQUIRED_FIELD_MISSING, location="PID.3"),
                AckError(ErrorCode.DATA_TYPE_ERROR, location="PID2.7.1.2"),
            ],
        )
        self.assertEqual(len(ack.segments("ERR")), 1)
        self.assertEqual(
            str(ack.segment("ERR")),
            "ERR|PID^1^3^101&Required field missing&HL70357"
            "~PID^2^7^102&Data type error&HL70357",
        )
        # no text, so MSA-3 is the code's description
        self.assertEqual(ack["MSA.F3"], "Required field missing")

    def test_v23_no_location_and_escaped_text(self):
        ack = make_message("2.3.1").create_ack("AE", error=AckError(text="bad & worse"))
        self.assertEqual(
            str(ack.segment("ERR")), "ERR|^^^207&Application internal error&HL70357"
        )
        self.assertEqual(str(ack.segment("MSA")), r"MSA|AE|MSG001|bad \T\ worse")

    def test_v23_unknown_code(self):
        ack = make_message("2.3").create_ack("AE", error=AckError(code=999))
        self.assertEqual(str(ack.segment("ERR")), "ERR|^^^999")
        self.assertEqual(str(ack.segment("MSA")), "MSA|AE|MSG001")

    def test_ack_round_trips(self):
        for version in ["2.3", "2.5"]:
            ack = make_message(version).create_ack(
                "AE", error=[AckError(location="PID.3", text="x"), AckError()]
            )
            self.assertEqual(str(hl7.parse(str(ack))), str(ack))


class CreateAckShortMshTest(TestCase):
    def test_msh9_without_trigger_event(self):
        for msh9 in ["ADT", ""]:
            with self.subTest(msh9=msh9):
                msg = hl7.parse(
                    f"MSH|^~\\&|SND|SNDFAC|RCV|RCVFAC|2026||{msh9}|MSG001|P|2.5\r"
                )
                ack = msg.create_ack()
                self.assertEqual(ack["MSH.F9.R1.C1"], "ACK")
                self.assertEqual(ack["MSH.F9.R1.C2"], "")
                self.assertEqual(ack["MSA.F2"], "MSG001")

    def test_msh_without_version(self):
        msg = hl7.parse("MSH|^~\\&|SND|SNDFAC|RCV|RCVFAC|2026||ADT^A01|MSG001\r")
        ack = msg.create_ack()
        self.assertEqual(ack["MSA.F2"], "MSG001")
        self.assertEqual(ack["MSH.F12"], "")

    def test_msh_ends_after_encoding_characters(self):
        msg = hl7.parse("MSH|^~\\&\rPID|1\r")
        ack = msg.create_ack()
        self.assertEqual(ack["MSH.F2"], "^~\\&")
        self.assertEqual(ack["MSH.F3"], "")
        self.assertEqual(ack["MSH.F9.R1.C1"], "ACK")
        self.assertEqual(ack["MSH.F9.R1.C2"], "")


class AckModeTest(TestCase):
    def test_original_mode(self):
        mode = make_message().ack_mode()
        self.assertEqual(mode, AckMode("", ""))
        self.assertTrue(mode.original)
        self.assertFalse(mode.enhanced)
        self.assertFalse(mode.accept_ack_wanted())
        self.assertTrue(mode.application_ack_wanted())
        self.assertTrue(mode.application_ack_wanted(error=True))

    def test_original_mode_short_msh(self):
        msg = hl7.parse("MSH|^~\\&|SND\rPID|1\r")
        self.assertTrue(msg.ack_mode().original)

    def test_enhanced_mode(self):
        mode = make_message(msh15="AL", msh16="NE").ack_mode()
        self.assertEqual(mode.accept_ack_type, AckType.ALWAYS)
        self.assertEqual(mode.application_ack_type, AckType.NEVER)
        self.assertTrue(mode.enhanced)
        self.assertFalse(mode.original)
        self.assertTrue(mode.accept_ack_wanted())
        self.assertTrue(mode.accept_ack_wanted(error=True))
        self.assertFalse(mode.application_ack_wanted())
        self.assertFalse(mode.application_ack_wanted(error=True))

    def test_error_and_success_conditions(self):
        mode = make_message(msh15="ER", msh16="SU").ack_mode()
        self.assertFalse(mode.accept_ack_wanted())
        self.assertTrue(mode.accept_ack_wanted(error=True))
        self.assertTrue(mode.application_ack_wanted())
        self.assertFalse(mode.application_ack_wanted(error=True))

    def test_enhanced_mode_one_field_empty(self):
        mode = make_message(msh16="ER").ack_mode()
        self.assertTrue(mode.enhanced)
        # empty MSH-15 in enhanced mode is treated as AL
        self.assertTrue(mode.accept_ack_wanted())
        self.assertFalse(mode.application_ack_wanted())

    def test_normalizes_case_and_whitespace(self):
        mode = make_message(msh15=" al", msh16="ne ").ack_mode()
        self.assertEqual(mode, AckMode("AL", "NE"))
