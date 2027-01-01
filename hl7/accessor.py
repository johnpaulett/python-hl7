import re
from collections import namedtuple

# PID-3[2].1.2 or OBX[2]-5: segment, optional [segment repeat], then -field,
# optional [field repetition], .component and .subcomponent
_DASH_KEY = re.compile(
    r"^(?P<segment>[A-Za-z0-9]{3})"
    r"(?:\[(?P<segment_num>\d+)\])?"
    r"(?:-(?P<field_num>\d+)"
    r"(?:\[(?P<repeat_num>\d+)\])?"
    r"(?:\.(?P<component_num>\d+)"
    r"(?:\.(?P<subcomponent_num>\d+))?)?)?$"
)


class Accessor(
    namedtuple(
        "Accessor",
        [
            "segment",
            "segment_num",
            "field_num",
            "repeat_num",
            "component_num",
            "subcomponent_num",
        ],
    )
):
    __slots__ = ()

    def __new__(
        cls,
        segment,
        segment_num=1,
        field_num=None,
        repeat_num=None,
        component_num=None,
        subcomponent_num=None,
    ):
        """Create a new instance of Accessor for *segment*. Index numbers start from 1."""
        return super().__new__(
            cls,
            segment,
            segment_num,
            field_num,
            repeat_num,
            component_num,
            subcomponent_num,
        )

    @property
    def key(self):
        """Return the string accessor key that represents this instance"""
        seg = (
            self.segment
            if self.segment_num == 1
            else self.segment + str(self.segment_num)
        )
        nums = list(self[2:])
        while nums and nums[-1] is None:
            nums.pop()
        # A number left out before a later one means the first, and has to be
        # written to keep the later ones in place
        return ".".join([seg, *("1" if n is None else str(n) for n in nums)])

    def __str__(self):
        return self.key

    @classmethod
    def parse_key(cls, key):
        """Create an Accessor by parsing an accessor key.

        Two notations are accepted. The common HL7 notation, used by most
        specifications and interface engines:

            |   SEG[n]-F[R].C.S
            |
            |   PID-3          PID, field 3
            |   PID-3[2]       field 3, repetition 2
            |   PID-3[2].1     field 3, repetition 2, component 1
            |   PID-3.1.2      field 3, component 1, sub-component 2
            |   OBX[2]-5       the second OBX segment, field 5

        When a component is given without a repetition (``PID-3.1``), the
        first repetition is used. So ``PID-3.1`` is the same as ``PID.3.1.1``.

        And the dotted notation, which :py:attr:`key` returns:

            |   SEG[n]-Fn-Rn-Cn-Sn
            |       F   Field
            |       R   Repeat
            |       C   Component
            |       S   Sub-Component
            |
            |   *Indexing is from 1 for compatibility with HL7 spec numbering.*

        Example:

            |   PID.F1.R1.C2.S2 or PID.1.1.2.2
            |
            |   PID (default to first PID segment, counting from 1)
            |   F1  (first after segment id, HL7 Spec numbering)
            |   R1  (repeat counting from 1)
            |   C2  (component 2 counting from 1)
            |   S2  (component 2 counting from 1)
        """

        if "-" in key or "[" in key:
            return cls._parse_dash_key(key)

        def parse_part(keyparts, index, prefix):
            if len(keyparts) > index:
                num = keyparts[index]
                if num[0].upper() == prefix:
                    num = num[1:]
                return int(num)
            else:
                return None

        parts = key.split(".")
        segment = parts[0][:3]
        if len(parts[0]) > 3:
            segment_num = int(parts[0][3:])
        else:
            segment_num = 1
        field_num = parse_part(parts, 1, "F")
        repeat_num = parse_part(parts, 2, "R")
        component_num = parse_part(parts, 3, "C")
        subcomponent_num = parse_part(parts, 4, "S")
        return cls(
            segment, segment_num, field_num, repeat_num, component_num, subcomponent_num
        )

    @classmethod
    def _parse_dash_key(cls, key):
        match = _DASH_KEY.match(key.strip())
        if match is None:
            raise ValueError(f"Invalid accessor key: {key!r}")
        parts = match.groupdict()
        nums = {
            name: int(value) if value is not None else None
            for name, value in parts.items()
            if name != "segment"
        }
        if any(num == 0 for num in nums.values()):
            raise ValueError(f"Accessor indexes start from 1: {key!r}")
        if nums["component_num"] is not None and nums["repeat_num"] is None:
            nums["repeat_num"] = 1
        if nums["segment_num"] is None:
            nums["segment_num"] = 1
        return cls(parts["segment"], **nums)
