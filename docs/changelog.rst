Changelog
=========

.. _changelog-0-6-3:

0.6.3 - Unreleased
------------------

.. _changelog-0-6-2:

0.6.2 - January 2027
--------------------

**Upgrade if you use** :py:func:`hl7.mllp.serve_hl7`, **or read fields of messages
from senders you don't control.** The first two fixes stop a small message from
using up the memory of the process or filling its logs.

* :py:meth:`hl7.Message.unescape`, and so reading a field with an accessor, limits
  the text that the repeat counts of formatting commands (``\.in5\``) can add to
  one value to 64 KiB, or 16 times its length if that is more. A few bytes could ask
  for gigabytes before, and :py:func:`hl7.mllp.serve_hl7` could do so before calling
  the handler. A count that is not a number no longer raises ``ValueError``.
* :py:meth:`hl7.Message.unescape` logs one warning for a value with escape
  sequences that can't be decoded, without the value. It logged the whole value
  for each sequence before, which could write gigabytes, and put message content
  in the logs.
* :py:func:`hl7.mllp.serve_hl7` answers a message with more than 500,000
  separators with an ``AR`` ACK instead of parsing it, because parsing one needs
  far more memory than its size. Use ``max_separators`` to change the limit.
* :py:func:`hl7.parse_batch`, :py:func:`hl7.parse_file` and
  :py:func:`hl7.parse_hl7` no longer split a batch or file at characters such as
  U+2028 and U+0085, which could turn the text of a field into a separate message.
  Line feeds inside a field are kept, and blank lines before the first message are
  skipped. The ``ParseException`` for a segment before the first header no longer
  has the text of the segment.
* :py:func:`hl7.mllp.serve_hl7` sends the ``AR`` ACK for a message with a
  character that can't be decoded in its MSH. It closed the connection before.
* :py:meth:`hl7.Message.escape` keeps characters above U+00FF. They were written as
  a hex escape that :py:meth:`hl7.Message.unescape` read back as other characters.
  Sending them needs an encoding that has them, such as UTF-8; the default of
  :py:mod:`hl7.mllp` is ASCII.
* Reading a field that was skipped by assigning a later one returns ``""`` instead
  of raising ``IndexError``.
* A custom :py:class:`hl7.Factory` is kept on the header fields of a message, and on
  a batch or file without a header segment.

Thanks to `@tlo1216 <https://github.com/tlo1216>`_,
`@bakayaroww <https://github.com/bakayaroww>`_,
`@marco8154 <https://github.com/marco8154>`_,
`@HLMLSAMDO <https://github.com/HLMLSAMDO>`_ (F1Security Team HLML) and
`@skeletonsec <https://github.com/skeletonsec>`_ for reporting the first four
privately.

.. _changelog-0-6-1:

0.6.1 - December 2026
---------------------

* Fixed ``str()`` of a :py:class:`hl7.Batch` or :py:class:`hl7.File` with more
  than one message, which put an empty segment (``\r\r``) between the
  messages. Parsed batches and files now give back the text they were parsed
  from, and sending ``str(batch)`` over MLLP no longer sends an empty segment.
* :py:meth:`hl7.Message.create_ack` no longer raises on an MSH that ends before
  MSH-12, or whose MSH-9 is empty or has no trigger event. Missing fields are
  left empty in the ACK, so :py:func:`hl7.mllp.serve_hl7` answers these
  messages with a full ACK instead of its minimal fallback.
* Fixed parsing an MSH, BHS or FHS that ends after the encoding characters
  (``MSH|^~\&``), which repeated the segment as extra fields and could take
  the separators from a later segment. A header with no field separator raises
  ``hl7.ParseException`` instead of ``IndexError``.
* Fixed finding a segment that is only its ID, with no field separator (a
  ``ZXX`` line): :py:meth:`hl7.Message.segments`,
  :py:meth:`hl7.Message.segment` and accessors raised ``KeyError``.
* :py:meth:`hl7.Message.unescape` keeps an escape sequence that has no closing
  escape character, and the text after it, instead of removing them, so
  ``\E\R\`` unescapes to ``\R\``.
  `python-hl7#84 <https://github.com/johnpaulett/python-hl7/issues/84>`_

.. _changelog-0-6-0:

0.6.0 - December 2026
---------------------

* Added :py:func:`hl7.mllp.serve_hl7`, an MLLP receiver that calls a handler
  for each message and sends back its ACK, in order on each connection.
  Handler errors are answered with ``AE``; oversized, malformed or unparseable
  messages with ``AR``.
  `python-hl7#122 <https://github.com/johnpaulett/python-hl7/issues/122>`_
* :py:meth:`hl7.Message.create_ack` takes an ``error`` and adds an ERR segment
  laid out for the message's HL7 version. Added the :py:mod:`hl7.ack` module of
  HL7 table constants, and :py:meth:`hl7.Message.ack_mode` for MSH-15/16. See
  :doc:`ack`.
  `python-hl7#121 <https://github.com/johnpaulett/python-hl7/issues/121>`_
* Accessor keys accept the ``PID-3[2].1`` and ``OBX[2]-5`` notation used in HL7
  specifications.
  `python-hl7#123 <https://github.com/johnpaulett/python-hl7/issues/123>`_
* ``hl7.mllp``: the default stream ``limit`` is 16 MiB instead of 64 KiB. An
  oversized block raises :py:class:`hl7.mllp.MessageTooLargeError` (a
  ``ValueError``) and is discarded, so the connection stays usable.
  `python-hl7#118 <https://github.com/johnpaulett/python-hl7/issues/118>`_
* ``hl7.mllp``: ``readblock()`` skips bytes before the *<VT>* start character
  instead of raising :py:class:`hl7.mllp.InvalidBlockError`.
  `python-hl7#119 <https://github.com/johnpaulett/python-hl7/issues/119>`_
* ``hl7.mllp``: added an optional ``timeout`` to ``start_hl7_server``,
  ``open_hl7_connection`` and the stream readers. ``start_hl7_server`` now
  closes the connection when its callback raises.
  `python-hl7#120 <https://github.com/johnpaulett/python-hl7/issues/120>`_
* Fixed assigning a component or sub-component below a plain value
  (``msg["PID-5.2"] = "Jo"`` on ``Smith``), which raised ``TypeError``. The
  plain value is kept as the first component.
* Fixed :py:func:`hl7.util.escape` hex escapes below ``0x10``, which were
  space-padded (``\X a\``) instead of zero-padded (``\X0a\``).
* :py:meth:`hl7.Segment.extract_field` returns BHS-2 and FHS-2 unescaped, as it
  does MSH-2.
* Fixed ``mllp_send`` failing with ``TypeError`` when reading from stdin.
* The ``hl7.containers`` and ``hl7.util`` loggers are named after their modules.
* Added a "Building a message" section to the docs.
  `python-hl7#61 <https://github.com/johnpaulett/python-hl7/issues/61>`_, `python-hl7#63 <https://github.com/johnpaulett/python-hl7/issues/63>`_

.. _changelog-0-5-1:

0.5.1 - December 2026
---------------------

* ``hl7.__version__`` is now read from the installed package metadata, so the
  version is only set in ``pyproject.toml``.
* Development dependencies moved from the ``dev`` extra to a ``dev`` dependency
  group (PEP 735), so ``pip install hl7[dev]`` no longer exists. Use
  ``uv sync`` for development.
* Releases are published to PyPI from GitHub Actions with trusted publishing,
  and the ``make upload`` target is removed.
* The documentation builds on `Read the Docs <https://python-hl7.readthedocs.io/>`_
  again, with a ``.readthedocs.yaml``.
* Added Documentation, Changelog and Issues links to the PyPI project page, and
  marked the package as Production/Stable.
* Removed ``commitizen``, ``MANIFEST.in``, ``.hgignore`` and ``docs/make.bat``.
* ``LICENSE`` now uses the standard SPDX ``BSD-3-Clause`` wording (no change in
  terms), and the package metadata declares ``License-Expression: BSD-3-Clause``.

.. _changelog-0-5-0:

0.5.0 - December 2026
---------------------

.. warning::

  0.5.0 has a few backwards-incompatible changes:

  * Python 3.7 - 3.10 are no longer supported.
  * The deprecated ``hl7.version`` module is removed; use ``hl7.__version__``.
  * :py:meth:`hl7.client.MLLPClient.send` now waits for the end of the MLLP
    response (*<EB><CR>*). A server that does not send it makes ``send`` wait,
    so set a ``timeout``.

Thanks to the RSNA 2026 Hackathon!

* Dropped support for Python 3.7, 3.8, 3.9, and 3.10 (all end-of-life).
  Python 3.11 - 3.15 are now supported.
* Replaced deprecated ``datetime.utcnow()`` with ``datetime.now(datetime.UTC)``
  in ``Message.create_ack`` and ``generate_message_control_id``, removing
  ``DeprecationWarning`` on Python 3.12+. Generated values are unchanged.
* Fixed invalid escape sequences (``SyntaxWarning``) in documentation examples.
* Upgraded development dependencies (Sphinx 9, coverage 7, ruff 0.17, tox 4.67,
  commitizen 4) and GitHub Actions.
* Switched development dependencies to be installed using ``uv`` instead of ``pip``.
* Converted packaging to ``pyproject.toml`` using ``hatchling`` and removed
  ``requirements.txt``.
* Added ``commitizen`` to manage version bumps and changelog entries.
* Added ``make bump`` target and replaced ``make env`` with ``make init`` for
  setting up the development environment.
* Removed deprecated ``hl7.version`` module; use ``hl7.__version__`` instead.
* Switched the ``mllp_send`` command line parsing from ``optparse`` to
  ``argparse``.
* Fixed a bug in ``mllp_send --quiet`` -- thanks `Spencer Vecile <https://github.com/svecile>`_!
* Switched formatting and linting from black/isort and flake8 to ``ruff``.
* Fixed timezone formatting when ``parse_datetime`` created ``_UTCOffset`` with a
  float value.
* Added an optional ``timeout`` to :py:class:`hl7.client.MLLPClient` and a
  ``--timeout`` option to ``mllp_send``, so the client no longer waits
  forever on a server that never replies. `python-hl7#18 <https://github.com/johnpaulett/python-hl7/issues/18>`_,
  `python-hl7#89 <https://github.com/johnpaulett/python-hl7/pull/89>`_.
  Thanks `Tom O'Sullivan <https://github.com/tlo1216>`_!
* Use ``socket.sendall`` to flush the MLLP buffer. `python-hl7#41 <https://github.com/johnpaulett/python-hl7/issues/41>`_.
  Thanks `Feenes <https://github.com/feenes>`_ for reporting and
  `Niklas Meinzer <https://github.com/NiklasMM>`_ for the fix!
* :py:func:`hl7.parse` skips empty and whitespace-only segment lines. A doubled
  ``\r`` was parsed as an empty segment, which made segment lookups like
  ``msg.segment("PID")`` raise ``IndexError``. For such input, ``len(msg)`` and
  ``str(msg)`` no longer include those lines.
  `python-hl7#88 <https://github.com/johnpaulett/python-hl7/pull/88>`_.
  Thanks `Tom O'Sullivan <https://github.com/tlo1216>`_!
* :py:meth:`hl7.client.MLLPClient.send` reads until the end of the MLLP
  response (*<EB><CR>*), so a response sent in several pieces is no longer cut
  short. If the server closes the connection before the response is complete,
  :py:exc:`hl7.client.MLLPException` is raised. A server that never sends
  *<EB><CR>* now makes ``send`` wait, so set a ``timeout`` to bound it.
  `python-hl7#44 <https://github.com/johnpaulett/python-hl7/issues/44>`_.
  Thanks `cezio <https://github.com/cezio>`_ for the original fix in
  `python-hl7#49 <https://github.com/johnpaulett/python-hl7/pull/49>`_!
* Improved the MLLP server examples in the documentation. Thanks
  `Johannes Heinzl <https://github.com/jbravo94>`_!
* Added a security policy (``SECURITY.md``) for reporting vulnerabilities
  privately. Thanks `Tom O'Sullivan <https://github.com/tlo1216>`_!
* Fixed the build status badge in the README. Thanks
  `Benson Muite <https://github.com/bkmgit>`_!


0.4.5 - March 2022
---------------------

* Better support for :py:class:`HL7StreamProtocol` in Python 3.7, which lacks
  `_reject_connection`

Thanks `Joseph Wortmann <https://github.com/joseph-wortmann>`_!


0.4.3 - March 2022
---------------------

* Dropped support for Python 3.5 & 3.6. Python 3.7 - 3.10 now supported.
* Ensure :py:func:`hl7.parse_hl7` allows legitimate occurrences of "MSH" inside
  the message contents

Thanks `Andrew Wason <https://github.com/rectalogic>`_!


0.4.2 - February 2021
---------------------

* Added support for :py:class:`hl7.Batch` and :py:class:`hl7.File`, via
  :py:func:`hl7.parse_hl7` or the more specific :py:func:`hl7.parse_batch`
  and :py:func:`parse_file`.

Thanks `Joseph Wortmann <https://github.com/joseph-wortmann>`_!


0.4.1 - September 2020
----------------------

* Experimental asyncio-based HL7 MLLP support. :doc:`mllp`, via
  :py:func:`hl7.mllp.open_hl7_connection` and
  :py:func:`hl7.mllp.start_hl7_server`

Thanks `Joseph Wortmann <https://github.com/joseph-wortmann>`_!


.. _changelog-0-4-0:

0.4.0 - September 2020
----------------------

* Message now ends with trailing carriage return, to be consistent with Message
  Construction Rules (Section 2.6, v2.8). [`python-hl7#26 <https://github.com/johnpaulett/python-hl7/issues/26>`]
* Handle ASCII characters within :py:meth:`hl7.Message.escape` under Python 3.
* Don't escape MSH-2 so that the control characters are retrievable. [`python-hl7#27 <https://github.com/johnpaulett/python-hl7/issues/27>`]
* Add MSH-9.1.3 to create_ack.
* Dropped support for Python 2.7, 3.3, & 3.4. Python 3.5 - 3.8 now supported.
* Converted code style to use black.

Thanks `Lucas Kahlert <https://github.com/f3anaro>`_ &
`Joseph Wortmann <https://github.com/joseph-wortmann>`_!


0.3.5 - June 2020
-----------------
* Handle ASCII characters within :py:meth:`hl7.Message.escape` under Python 3.

Thanks `Lucas Kahlert <https://github.com/f3anaro>`_!


0.3.4 - June 2016
-----------------
* Fix bug under Python 3 when writing to stdout from `mllp_send`
* Publish as a Python wheel


0.3.3 - June 2015
-----------------
* Expose a Factory that allows control over the container subclasses created
  to construct a message
* Split up single module into more manageable submodules.

Thanks `Andrew Wason <https://github.com/rectalogic>`_!


0.3.2 - September 2014
----------------------
* New :py:func:`hl7.parse_datetime` for parsing HL7 DTM into python
  :py:class:`datetime.datetime`.


0.3.1 - August 2014
-------------------

* Allow HL7 ACK's to be generated from an existing Message via
  :py:meth:`hl7.Message.create_ack`

.. _changelog-0-3-0:

0.3.0 - August 2014
-------------------

.. warning::

  :ref:`0.3.0 <changelog-0-3-0>` breaks backwards compatibility by correcting
  the indexing of the MSH segment and the introducing improved parsing down to
  the repetition and sub-component level.


* Changed the numbering of fields in the MSH segment.
  **This breaks older code.**
* Parse all the elements of the message (i.e. down to sub-component). **The
  inclusion of repetitions will break older code.**
* Implemented a basic escaping mechanism
* New constant 'NULL' which maps to '""'
* New :py:func:`hl7.isfile` and  :py:func:`hl7.split_file` functions to
  identify file (FHS/FTS) wrapped messages
* New mechanism to address message parts via a :doc:`symbolic accessor name
  </accessors>`
* Message (and Message.segments), Field, Repetition and Component can be
  accessed using 1-based indices by using them as a callable.
* Added Python 3 support.  Python 2.6, 2.7, and 3.3 are officially supported.
* :py:func:`hl7.parse` can now decode byte strings, using the ``encoding``
  parameter. :py:class:`hl7.client.MLLPClient` can now encode unicode input
  using the ``encoding`` parameter. To support Python 3, unicode is now
  the primary string type used inside the library. bytestrings are only
  allowed at the edge of the library now, with ``hl7.parse`` and sending
  via ``hl7.client.MLLPClient``.  Refer to :ref:`unicode-vs-byte-strings`.
* Testing via tox and travis CI added.  See :doc:`contribute`.

A massive thanks to `Kevin Gill <https://github.com/kevingill1966>`_ and
`Emilien Klein <https://github.com/e2jk>`_ for the initial code submissions
to add the improved parsing, and to
`Andrew Wason <https://github.com/rectalogic>`_ for rebasing the initial pull
request and providing assistance in the transition.


0.2.5 - March 2012
------------------

* Do not senselessly try to convert to unicode in mllp_send. Allows files to
  contain other encodings.

0.2.4 - February 2012
---------------------

* ``mllp_send --version`` prints version number
* ``mllp_send --loose`` algorithm modified to allow multiple messages per file.
  The algorithm now splits messages based upon the presumed start of a message,
  which must start with ``MSH|^~\&|``

0.2.3 - January 2012
--------------------

* ``mllp_send --loose`` accepts & converts Unix newlines in addition to
  Windows newlines

0.2.2 - December 2011
---------------------

* :ref:`mllp_send <mllp-send>` now takes the ``--loose`` options, which allows
  sending HL7 messages that may not exactly meet the standard (Windows newlines
  separating segments instead of carriage returns).

0.2.1 - August 2011
-------------------

* Added MLLP client (:py:class:`hl7.client.MLLPClient`) and command line tool,
  :ref:`mllp_send <mllp-send>`.

0.2.0 - June 2011
-----------------

* Converted ``hl7.segment`` and ``hl7.segments`` into methods on 
  :py:class:`hl7.Message`.
* Support dict-syntax for getting Segments from a Message (e.g. ``message['OBX']``)
* Use unicode throughout python-hl7 since the HL7 spec allows non-ASCII characters.
  It is up to the caller of :py:func:`hl7.parse` to convert non-ASCII messages
  into unicode.
* Refactored from single hl7.py file into the hl7 module.
* Added Sphinx `documentation <http://python-hl7.readthedocs.org>`_.
  Moved project to `github <http://github.com/johnpaulett/python-hl7>`_.

0.1.1 - June 2009
-----------------

* Apply Python 3 trove classifier

0.1.0 - March 2009
------------------

* Support message-defined separation characters
* Message, Segment, Field classes

0.0.3 - January 2009
--------------------

* Initial release
