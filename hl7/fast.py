"""Optional SIMD-accelerated parsing backed by ``hl7hippo``.

Install with ``pip install 'hl7[fast]'`` (or ``pip install hl7hippo``) and pass
``fast=True`` to :func:`hl7.parse`, :func:`hl7.parse_hl7`,
:func:`hl7.parse_batch`, :func:`hl7.parse_file`, or ``--fast`` to
``mllp_send``.
"""

import re
from functools import lru_cache

from .accessor import Accessor
from .ack import AckMode
from .containers import (
    Component,
    Factory,
    Field,
    Message,
    Repetition,
    Segment,
    Sequence,
)
from .exceptions import ParseException

_HL7HIPPO = None
_EMPTY_FROZENSET = frozenset()
# Matches a segment terminator immediately followed by another terminator or
# ASCII whitespace (e.g. "\r\r", "\r ", "\r\t"), using CPython's fast memchr-
# accelerated regex prefix search on "\r".
_EMPTY_SEG_RE = re.compile(r"\r[\r \t\f\v]")

_list_new = list.__new__
_list_append = list.append
_list_extend = list.extend


def _require_hl7hippo():
    """Lazily import and cache ``hl7hippo``, raising a clear ImportError if absent."""
    global _HL7HIPPO
    if _HL7HIPPO is not None:
        return _HL7HIPPO
    try:
        import hl7hippo
    except ImportError as exc:
        raise ImportError(
            "The optional 'hl7hippo' package is required when fast=True. "
            "Install it with: pip install 'hl7[fast]'"
        ) from exc
    _HL7HIPPO = hl7hippo
    return hl7hippo


@lru_cache(maxsize=2048)
def _compile_key(key):
    """Parse an accessor key string and pre-compile its hl7hippo path."""
    acc = Accessor.parse_key(key)
    return _compile_accessor(acc)


@lru_cache(maxsize=2048)
def _compile_accessor(acc):
    """Pre-compile an :class:`hl7.Accessor` tuple into an hl7hippo path."""
    seg, seg_num, field_num, repeat_num, component_num, subcomponent_num = acc
    f = field_num or 1
    r = repeat_num or 1
    c = component_num or 1
    s = subcomponent_num or 1
    if seg_num < 1 or f < 1 or r < 1 or c < 1 or s < 1:
        hippo_path = None
    elif seg_num == 1:
        hippo_path = f"{seg}-{f}({r - 1})-{c}-{s}"
    else:
        hippo_path = f"{seg}[{seg_num - 1}]-{f}({r - 1})-{c}-{s}"
    return (
        seg,
        seg_num,
        field_num,
        repeat_num,
        component_num,
        subcomponent_num,
        hippo_path,
    )


def _new_container(cls, sep, esc, separators, factory):
    obj = _list_new(cls)
    obj.separator = sep
    obj.esc = esc
    obj.separators = separators
    obj.factory = factory
    return obj


def _parse_field_fast(text, sep_rep, sep_comp, sep_sub, esc, separators, factory):
    """Parse one field string into an :class:`hl7.Field` without ParsePlan."""
    if sep_rep not in text and sep_comp not in text and sep_sub not in text:
        fld = _new_container(Field, sep_rep, esc, separators, factory)
        _list_append(fld, text)
        return fld

    fld = _new_container(Field, sep_rep, esc, separators, factory)
    for rep_text in text.split(sep_rep):
        rep = _new_container(Repetition, sep_comp, esc, separators, factory)
        if sep_comp not in rep_text and sep_sub not in rep_text:
            _list_append(rep, rep_text)
        else:
            for comp_text in rep_text.split(sep_comp):
                comp = _new_container(Component, sep_sub, esc, separators, factory)
                if sep_sub not in comp_text:
                    _list_append(comp, comp_text)
                else:
                    _list_extend(comp, comp_text.split(sep_sub))
                _list_append(rep, comp)
        _list_append(fld, rep)
    return fld


def _parse_segment_fast(raw_seg, esc, separators, factory):
    """Parse one raw segment string into an :class:`hl7.Segment`."""
    sep_field = separators[1]
    sep_rep = separators[2]
    sep_comp = separators[3]
    sep_sub = separators[4]

    seg = _new_container(Segment, sep_field, esc, separators, factory)

    if (
        sep_field not in raw_seg
        and sep_rep not in raw_seg
        and sep_comp not in raw_seg
        and sep_sub not in raw_seg
    ):
        fld = _new_container(Field, sep_rep, esc, separators, factory)
        _list_append(fld, raw_seg)
        _list_append(seg, fld)
        return seg

    seg_id = raw_seg[:3]
    if seg_id in ("MSH", "BHS", "FHS"):
        sep0 = raw_seg[3]
        sep_end_off = raw_seg.find(sep0, 4)
        if sep_end_off == -1:
            sep_end_off = len(raw_seg)
        seps = raw_seg[4:sep_end_off]
        rest = raw_seg[sep_end_off + 1 :]
        for val in (seg_id, sep0, seps):
            fld = _new_container(Field, sep_rep, esc, separators, factory)
            _list_append(fld, val)
            _list_append(seg, fld)
        if rest:
            _list_extend(
                seg,
                (
                    _parse_field_fast(
                        f, sep_rep, sep_comp, sep_sub, esc, separators, factory
                    )
                    for f in rest.split(sep_field)
                ),
            )
    else:
        _list_extend(
            seg,
            (
                _parse_field_fast(
                    f, sep_rep, sep_comp, sep_sub, esc, separators, factory
                )
                for f in raw_seg.split(sep_field)
            ),
        )

    return seg


class FastMessage(Message):
    """Lazy Rust-backed :class:`hl7.Message` subclass powered by ``hl7hippo``.

    Avoids eagerly allocating Python :class:`hl7.Segment`, :class:`hl7.Field`,
    :class:`hl7.Repetition`, and :class:`hl7.Component` trees on parse.
    Field path queries (e.g. ``msg["PID.5.1"]`` or ``msg["PID-5.1"]``),
    ``len(msg)``, ``str(msg)``, and ``msg.ack_mode()`` execute directly against
    the Rust SIMD tape; segment lookups materialize only the requested segments;
    and full ``list`` operations transparently materialize the remaining
    segments while preserving 100% :class:`hl7.Message` semantics.

    .. versionadded:: 0.6.2
    """

    def __init__(
        self, separator=None, sequence=(), esc="\\", separators="\r|~^&", factory=None
    ):
        super().__init__(
            separator=separator,
            sequence=sequence,
            esc=esc,
            separators=separators,
            factory=factory,
        )
        self._hippo = None
        self._raw = None
        self._body_offset = 0
        self._header_has_trailing_sep = True
        self._escaped_seg_ids = None
        self._raw_segments = None
        self._seg_index = None
        self._touched_segments = {}
        self._touched_seg_ids = set()
        self._materialized = True

    @classmethod
    def _from_hippo(
        cls,
        hippo_msg,
        raw,
        esc,
        separators,
        body_offset,
        header_has_trailing_sep,
        factory=Factory,
    ):
        msg = _list_new(cls)
        msg.separator = separators[0]
        msg.esc = esc
        msg.separators = separators
        msg.factory = factory
        msg._hippo = hippo_msg
        msg._raw = raw
        msg._body_offset = body_offset
        msg._header_has_trailing_sep = header_has_trailing_sep
        msg._escaped_seg_ids = None
        msg._raw_segments = None
        msg._seg_index = None
        msg._touched_segments = {}
        msg._touched_seg_ids = set()
        msg._materialized = False
        return msg

    def _ensure_escaped_seg_ids(self):
        """Return the set of segment IDs containing an escape character.

        Jumps directly between escape characters via C-speed ``str.find`` so
        clean segments (such as MSH/PID) stay on the zero-allocation Rust path
        even when later NTE/OBX segments contain escape sequences.
        """
        escaped = self._escaped_seg_ids
        if escaped is not None:
            return escaped
        raw = self._raw
        esc = self.esc
        pos = raw.find(esc, self._body_offset)
        if pos == -1:
            escaped = _EMPTY_FROZENSET
        else:
            sep = self.separator
            s = set()
            while pos != -1:
                seg_start = raw.rfind(sep, 0, pos) + 1
                s.add(raw[seg_start : seg_start + 3])
                seg_end = raw.find(sep, pos + 1)
                if seg_end == -1:
                    break
                pos = raw.find(esc, seg_end + 1)
            escaped = s
        self._escaped_seg_ids = escaped
        return escaped

    def _ensure_raw_segments(self):
        raw_segs = self._raw_segments
        if raw_segs is None:
            raw_segs = self._raw.split(self.separator)
            self._raw_segments = raw_segs
        return raw_segs

    def _ensure_seg_index(self):
        seg_index = self._seg_index
        if seg_index is None:
            seg_index = {}
            for idx, seg_id in enumerate(self._hippo.segment_ids()):
                lst = seg_index.get(seg_id)
                if lst is None:
                    seg_index[seg_id] = [idx]
                else:
                    lst.append(idx)
            self._seg_index = seg_index
        return seg_index

    def _get_segment_at(self, index):
        seg = self._touched_segments.get(index)
        if seg is not None:
            return seg
        raw_segs = self._ensure_raw_segments()
        raw_seg = raw_segs[index]
        seg = _parse_segment_fast(raw_seg, self.esc, self.separators, self.factory)
        self._touched_segments[index] = seg
        self._touched_seg_ids.add(seg[0][0])
        return seg

    def _materialize(self):
        if self._materialized:
            return
        raw_segs = self._ensure_raw_segments()
        touched = self._touched_segments
        esc = self.esc
        separators = self.separators
        factory = self.factory
        segments = [
            touched[i]
            if i in touched
            else _parse_segment_fast(raw_seg, esc, separators, factory)
            for i, raw_seg in enumerate(raw_segs)
        ]
        super().extend(segments)
        self._materialized = True
        self._touched_segments.clear()
        self._touched_seg_ids.clear()
        self._raw_segments = None
        self._seg_index = None

    def _extract_field_slow(
        self,
        segment,
        segment_num=1,
        field_num=1,
        repeat_num=1,
        component_num=1,
        subcomponent_num=1,
    ):
        return self.segments(segment)(segment_num).extract_field(
            segment_num, field_num, repeat_num, component_num, subcomponent_num
        )

    def _fast_extract(self, seg, seg_num, f, r, c, s, hippo_path):
        if hippo_path is not None and seg not in self._touched_seg_ids:
            escaped = self._escaped_seg_ids
            if escaped is None:
                escaped = self._ensure_escaped_seg_ids()
            if seg not in escaped:
                val = self._hippo.get(hippo_path)
                if val is not None:
                    return val
                # Optional non-present field/component/subcomponent at (r=1, c=1, s=1)
                # always returns "" when the target segment occurrence exists.
                if (r or 1) == 1 and (c or 1) == 1 and (s or 1) == 1:
                    if seg_num == 1 and seg == self._raw[:3]:
                        return ""
                    indices = self._ensure_seg_index().get(seg)
                    if not indices:
                        raise KeyError(f"No {seg} segments")
                    if seg_num <= len(indices):
                        return ""
                    raise IndexError("list index out of range")
        return self._extract_field_slow(seg, seg_num, f, r, c, s)

    def __len__(self):
        if not self._materialized:
            return self._hippo.segment_count
        return super().__len__()

    def __bool__(self):
        return len(self) > 0

    def __getitem__(self, key):
        if isinstance(key, str):
            if len(key) == 3:
                return self.segments(key)
            if not self._materialized:
                return self._fast_extract(*_compile_key(key))
            return self.extract_field(*Accessor.parse_key(key))

        if isinstance(key, Accessor):
            if not self._materialized:
                return self._fast_extract(*_compile_accessor(key))
            return self.extract_field(*key)

        if not self._materialized:
            if isinstance(key, int):
                count = self._hippo.segment_count
                idx = key + count if key < 0 else key
                if idx < 0 or idx >= count:
                    raise IndexError("list index out of range")
                return self._get_segment_at(idx)
            if isinstance(key, slice):
                count = self._hippo.segment_count
                indices = range(*key.indices(count))
                return self.factory.create_message(
                    sequence=[self._get_segment_at(i) for i in indices],
                    esc=self.esc,
                    separators=self.separators,
                    factory=self.factory,
                )
        return super().__getitem__(key)

    def __setitem__(self, key, value):
        if isinstance(key, str) and len(key) > 3 and isinstance(value, str):
            return self.assign_field(value, *Accessor.parse_key(key))
        if isinstance(key, Accessor):
            return self.assign_field(value, *key)
        self._materialize()
        return super().__setitem__(key, value)

    def segments(self, segment_id):
        if not self._materialized:
            indices = self._ensure_seg_index().get(segment_id)
            if not indices:
                raise KeyError(f"No {segment_id} segments")
            return Sequence(self._get_segment_at(i) for i in indices)
        return super().segments(segment_id)

    def segment(self, segment_id):
        if not self._materialized:
            # Fast single-segment lookup without splitting the entire message
            # or indexing all segment IDs when only the first match is needed.
            if self._seg_index is None and self._raw_segments is None:
                raw = self._raw
                sep = self.separator
                sep_field = self.separators[1]
                # Segment 0 (MSH / BHS / FHS) fast path
                if raw[:3] == segment_id and (
                    len(raw) == 3 or raw[3] == sep_field or raw[3] == sep
                ):
                    seg = self._touched_segments.get(0)
                    if seg is not None:
                        return seg
                    end = raw.find(sep)
                    raw_seg = raw if end == -1 else raw[:end]
                    seg = _parse_segment_fast(
                        raw_seg, self.esc, self.separators, self.factory
                    )
                    self._touched_segments[0] = seg
                    self._touched_seg_ids.add(segment_id)
                    return seg

                # Direct scan for "\r<SEG>" followed by field sep, "\r", or EOF
                needle = sep + segment_id
                needle_len = len(needle)
                raw_len = len(raw)
                pos = raw.find(needle)
                while pos != -1:
                    after = pos + needle_len
                    if after == raw_len or raw[after] == sep_field or raw[after] == sep:
                        idx = raw.count(sep, 0, pos) + 1
                        seg = self._touched_segments.get(idx)
                        if seg is not None:
                            return seg
                        end = raw.find(sep, after)
                        raw_seg = raw[pos + 1 :] if end == -1 else raw[pos + 1 : end]
                        seg = _parse_segment_fast(
                            raw_seg, self.esc, self.separators, self.factory
                        )
                        self._touched_segments[idx] = seg
                        self._touched_seg_ids.add(segment_id)
                        return seg
                    pos = raw.find(needle, pos + 1)
                raise KeyError(f"No {segment_id} segments")

            indices = self._ensure_seg_index().get(segment_id)
            if not indices:
                raise KeyError(f"No {segment_id} segments")
            return self._get_segment_at(indices[0])
        return super().segment(segment_id)

    def extract_field(
        self,
        segment,
        segment_num=1,
        field_num=1,
        repeat_num=1,
        component_num=1,
        subcomponent_num=1,
    ):
        if not self._materialized and segment not in self._touched_seg_ids:
            acc = Accessor(
                segment,
                segment_num,
                field_num,
                repeat_num,
                component_num,
                subcomponent_num,
            )
            return self._fast_extract(*_compile_accessor(acc))
        return super().extract_field(
            segment,
            segment_num,
            field_num,
            repeat_num,
            component_num,
            subcomponent_num,
        )

    def ack_mode(self):
        if (
            not self._materialized
            and "MSH" not in self._touched_seg_ids
            and self._raw[:3] == "MSH"
        ):
            escaped = self._escaped_seg_ids
            if escaped is None:
                escaped = self._ensure_escaped_seg_ids()
            if "MSH" not in escaped:
                v15 = self._hippo.get("MSH-15(0)-1-1") or ""
                v16 = self._hippo.get("MSH-16(0)-1-1") or ""
                return AckMode(v15.strip().upper(), v16.strip().upper())
        return super().ack_mode()

    def __str__(self):
        if not self._materialized:
            if not self._touched_segments:
                if self._header_has_trailing_sep:
                    return self._raw + self.separator
                # Header ended directly after MSH-2 with no trailing field sep;
                # Segment.__str__ emits the field separator after MSH-2.
                raw_segs = self._ensure_raw_segments()
                first = raw_segs[0] + self.separators[1]
                if len(raw_segs) == 1:
                    return first + self.separator
                return (
                    first
                    + self.separator
                    + self.separator.join(raw_segs[1:])
                    + self.separator
                )
            raw_segs = self._ensure_raw_segments()
            touched = self._touched_segments
            parts = []
            for i, raw_seg in enumerate(raw_segs):
                seg = touched.get(i)
                if seg is not None:
                    parts.append(str(seg))
                elif i == 0 and not self._header_has_trailing_sep:
                    parts.append(raw_seg + self.separators[1])
                else:
                    parts.append(raw_seg)
            return self.separator.join(parts) + self.separator
        return super().__str__()

    def __iter__(self):
        if not self._materialized:
            for i in range(self._hippo.segment_count):
                yield self._get_segment_at(i)
            return
        yield from super().__iter__()

    def __reversed__(self):
        if not self._materialized:
            for i in range(self._hippo.segment_count - 1, -1, -1):
                yield self._get_segment_at(i)
            return
        yield from super().__reversed__()

    def __repr__(self):
        self._materialize()
        return super().__repr__()

    def __eq__(self, other):
        if (
            isinstance(other, FastMessage)
            and not self._materialized
            and not other._materialized
            and not self._touched_segments
            and not other._touched_segments
            and self.separators == other.separators
            and self.esc == other.esc
            and self._raw == other._raw
        ):
            return True
        self._materialize()
        if isinstance(other, FastMessage):
            other._materialize()
        return super().__eq__(other)

    def __ne__(self, other):
        return not self.__eq__(other)

    def __lt__(self, other):
        self._materialize()
        if isinstance(other, FastMessage):
            other._materialize()
        return super().__lt__(other)

    def __le__(self, other):
        self._materialize()
        if isinstance(other, FastMessage):
            other._materialize()
        return super().__le__(other)

    def __gt__(self, other):
        self._materialize()
        if isinstance(other, FastMessage):
            other._materialize()
        return super().__gt__(other)

    def __ge__(self, other):
        self._materialize()
        if isinstance(other, FastMessage):
            other._materialize()
        return super().__ge__(other)

    def __contains__(self, item):
        self._materialize()
        return super().__contains__(item)

    def __delitem__(self, key):
        self._materialize()
        return super().__delitem__(key)

    def __add__(self, other):
        self._materialize()
        if isinstance(other, FastMessage):
            other._materialize()
        return super().__add__(other)

    def __radd__(self, other):
        self._materialize()
        return list.__add__(other, self)

    def __iadd__(self, other):
        self._materialize()
        if isinstance(other, FastMessage):
            other._materialize()
        return super().__iadd__(other)

    def __mul__(self, n):
        self._materialize()
        return super().__mul__(n)

    def __rmul__(self, n):
        self._materialize()
        return super().__rmul__(n)

    def __imul__(self, n):
        self._materialize()
        return super().__imul__(n)

    def append(self, item):
        self._materialize()
        return super().append(item)

    def extend(self, iterable):
        self._materialize()
        return super().extend(iterable)

    def insert(self, index, item):
        self._materialize()
        return super().insert(index, item)

    def pop(self, index=-1):
        self._materialize()
        return super().pop(index)

    def remove(self, item):
        self._materialize()
        return super().remove(item)

    def clear(self):
        self._materialize()
        return super().clear()

    def reverse(self):
        self._materialize()
        return super().reverse()

    def sort(self, *, key=None, reverse=False):
        self._materialize()
        return super().sort(key=key, reverse=reverse)

    def copy(self):
        self._materialize()
        return super().copy()

    def count(self, item):
        self._materialize()
        return super().count(item)

    def index(self, item, *args):
        self._materialize()
        return super().index(item, *args)


def parse_fast(lines, encoding="utf-8", factory=Factory):
    """Parse an HL7 message using the optional ``hl7hippo`` SIMD engine."""
    hippo = _require_hl7hippo()

    if isinstance(lines, bytes):
        lines = lines.decode(encoding)

    strmsg = lines.strip()
    if not strmsg:
        raise ParseException("First segment is , must be one of MSH, FHS or BHS")

    # Single-char memchr scan for '\n' (CRLF messages preserve leading '\n'
    # inside segment IDs in python-hl7, so delegate CRLF inputs to _split).
    if "\n" in strmsg:
        from .parser import _split, create_parse_plan

        strmsg = "\r".join(segment for segment in strmsg.split("\r") if segment.strip())
        return _split(strmsg, create_parse_plan(strmsg, factory))

    # Fast single-pass scan for doubled terminators or blank segment lines.
    if _EMPTY_SEG_RE.search(strmsg) is not None:
        strmsg = "\r".join(segment for segment in strmsg.split("\r") if segment.strip())

    header_id = strmsg[:3]
    if header_id not in ("MSH", "FHS", "BHS"):
        raise ParseException(
            f"First segment is {header_id}, must be one of MSH, FHS or BHS"
        )

    # Custom Factory subclasses expect instances of their custom container types.
    if factory is not Factory:
        from .parser import _split, create_parse_plan

        return _split(strmsg, create_parse_plan(strmsg, factory))

    # O(1) fast path for standard HL7 delimiters: MSH|^~\&|...
    if len(strmsg) >= 8 and strmsg[3:8] == "|^~\\&":
        if len(strmsg) == 8 or strmsg[8] == "\r":
            separators = "\r|~^&"
            esc = "\\"
            body_offset = 8
            header_has_trailing_sep = False
        elif strmsg[8] == "|":
            separators = "\r|~^&"
            esc = "\\"
            body_offset = 9
            header_has_trailing_sep = True
        else:
            separators = None
    else:
        separators = None

    if separators is None:
        cr = strmsg.find("\r")
        header = strmsg if cr == -1 else strmsg[:cr]
        if len(header) < 4:
            raise ParseException(f"{header[:3]} segment has no field separator")
        sep0 = header[3]
        sep_end_off = header.find(sep0, 4)
        header_has_trailing_sep = sep_end_off != -1
        seps = header[3:sep_end_off] if sep_end_off != -1 else header[3:]
        # hl7hippo requires full 5-char MSH-1 + MSH-2 delimiters; delegate
        # truncated/incomplete encoding headers to the pure-Python parser.
        if len(seps) < 5:
            from .parser import _split, create_parse_plan

            return _split(strmsg, create_parse_plan(strmsg, factory))
        separators = "\r" + seps[0] + seps[2] + seps[1] + seps[4]
        esc = seps[3]
        body_offset = (sep_end_off + 1) if sep_end_off != -1 else len(header)

    try:
        hippo_msg = hippo.parse(strmsg)
    except ValueError as exc:
        raise ParseException(str(exc)) from exc

    return FastMessage._from_hippo(
        hippo_msg=hippo_msg,
        raw=strmsg,
        esc=esc,
        separators=separators,
        body_offset=body_offset,
        header_has_trailing_sep=header_has_trailing_sep,
        factory=factory,
    )


def read_stream_fast(stream, recv_buffer=4096):
    """Streaming MLLP reader backed by ``hl7hippo.MllpDecoder``."""
    from .client import CR, EB, FF, SB, MLLPException

    hippo = _require_hl7hippo()
    decoder = hippo.MllpDecoder()
    pending = bytearray()

    while True:
        chunk = stream.read(recv_buffer)
        if chunk == b"":
            break
        # Fall back to form-feed splitting when FF is used as a message delimiter.
        if (
            FF in chunk
            and SB not in chunk
            and EB not in chunk
            and SB not in pending
            and EB not in pending
        ):
            buf = bytes(pending) + chunk
            while True:
                more = stream.read(recv_buffer)
                if more == b"":
                    break
                buf += more
            messages = buf.split(FF)
            tail = messages.pop(-1)
            for m in messages:
                yield m.strip(SB + CR)
            if len(tail.strip()) > 0:
                raise MLLPException(f"buffer not terminated: {tail}")
            return

        pending.extend(chunk)
        frames = decoder.feed(chunk)
        if frames:
            for frame in frames:
                yield frame.strip(SB + CR)
            # Keep only bytes after the last EB+CR boundary to detect
            # unterminated trailing payloads on EOF.
            last_end = pending.rfind(EB + CR)
            if last_end != -1:
                del pending[: last_end + 2]
            else:
                pending.clear()

    if len(bytes(pending).strip()) > 0:
        raise MLLPException(f"buffer not terminated: {bytes(pending)}")


def read_loose_fast(stream):
    """Loose multi-message reader backed by ``hl7hippo.split_messages``."""
    from .client import CR, EB, FF, SB

    hippo = _require_hl7hippo()
    data = stream.read()
    # Strip MLLP/form-feed framing bytes and normalize newlines so
    # hl7hippo.split_messages matches read_loose() exactly.
    data = data.translate(None, SB + EB + FF)
    data = data.replace(b"\r\n", b"\r").replace(b"\n", b"\r")
    for msg in hippo.split_messages(data):
        m = msg.strip(CR + b"\n ")
        if m:
            yield m
