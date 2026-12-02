"""python-hl7 is a simple library for parsing messages of Health Level 7
(HL7) version 2.x into Python objects.

* Documentation: http://python-hl7.readthedocs.org
* Source Code: http://github.com/johnpaulett/python-hl7
"""

from importlib import metadata as _metadata

from .accessor import Accessor
from .containers import (
    Batch,
    Component,
    Container,
    Factory,
    Field,
    File,
    Message,
    Repetition,
    Segment,
    Sequence,
)
from .datatypes import parse_datetime
from .exceptions import (
    HL7Exception,
    MalformedBatchException,
    MalformedFileException,
    MalformedSegmentException,
    ParseException,
)
from .parser import parse, parse_batch, parse_file, parse_hl7
from .util import generate_message_control_id, isbatch, isfile, ishl7, split_file

try:
    __version__ = _metadata.version("hl7")
except _metadata.PackageNotFoundError:  # pragma: no cover
    # running from a source checkout that is not installed
    __version__ = "0.0.0.dev0"
__author__ = "John Paulett"
__email__ = "john -at- paulett.org"
__license__ = "BSD-3-Clause"
__copyright__ = "Copyright 2009-2026, John Paulett <john -at- paulett.org>"

#: This is the HL7 Null value. It means that a field is present and blank.
NULL = '""'


__all__ = [
    "parse",
    "parse_hl7",
    "parse_batch",
    "parse_file",
    "Sequence",
    "Container",
    "File",
    "Batch",
    "Message",
    "Segment",
    "Field",
    "Repetition",
    "Component",
    "Factory",
    "Accessor",
    "ishl7",
    "isbatch",
    "isfile",
    "split_file",
    "generate_message_control_id",
    "parse_datetime",
    "HL7Exception",
    "MalformedBatchException",
    "MalformedFileException",
    "MalformedSegmentException",
    "ParseException",
]
