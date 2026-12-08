Acknowledgments
===============

.. versionadded:: 0.6.0

   ERR segments, :py:mod:`hl7.ack` constants and :py:meth:`hl7.Message.ack_mode`.

:py:meth:`hl7.Message.create_ack` builds an ACK for a received message. It
copies the routing fields from the message's MSH, swapping sender and receiver,
and sets MSA-1 (the acknowledgment code) and MSA-2 (the message control ID being
acknowledged).

.. testsetup:: *

   import hl7

.. doctest::

    >>> message = hl7.parse(
    ...     'MSH|^~\\&|LAB|LABFAC|EHR|EHRFAC|20260101120000||ORU^R01|MSG00001|P|2.5.1\r'
    ...     'PID|1||555-44-4444\r'
    ... )
    >>> ack = message.create_ack(message_id='ACK00001')
    >>> ack['MSA.1'], ack['MSA.2']
    ('AA', 'MSG00001')

Acknowledgment codes
--------------------

The acknowledgment codes in HL7 Table 0008 are available as
:py:class:`hl7.ack.AckCode`:

* Original mode: ``AA`` (accept), ``AE`` (error) and ``AR`` (reject).
* Enhanced mode commit acknowledgments: ``CA``, ``CE`` and ``CR``.

``AR`` and ``CR`` tell the sender the message was rejected and should not be
sent again as is (for example an unsupported message type). Use ``AE`` or ``CE``
for failures the sender may retry, such as an unexpected error while
processing.

Reporting errors
----------------

Pass one or more :py:class:`hl7.ack.AckError` as ``error`` to add an ERR
segment. Each error has an HL7 Table 0357 code (:py:class:`hl7.ack.ErrorCode`),
a severity (:py:class:`hl7.ack.Severity`), an optional location (an
:py:class:`hl7.Accessor` or accessor key) and optional text.

.. doctest::

    >>> from hl7.ack import AckCode, AckError, ErrorCode
    >>> ack = message.create_ack(
    ...     AckCode.AE,
    ...     message_id='ACK00002',
    ...     error=AckError(
    ...         ErrorCode.REQUIRED_FIELD_MISSING,
    ...         location='PID.5',
    ...         text='Patient name is required',
    ...     ),
    ... )
    >>> print(str(ack.segment('MSA')))
    MSA|AE|MSG00001
    >>> print(str(ack.segment('ERR')))
    ERR||PID^1^5|101^Required field missing^HL70357|E||||Patient name is required

The ERR segment changed in v2.5, so its layout follows the received message's
version in MSH-12:

* **v2.5 and later:** one ERR segment per error, with ERR-2 (error location),
  ERR-3 (error code), ERR-4 (severity) and ERR-8 (user message).
* **v2.3 and v2.4:** one ERR segment, with one repetition of ERR-1
  (``segment^sequence^field^code``) per error. The first error's text, or its
  code's description, goes in MSA-3.

.. doctest::

    >>> old = hl7.parse(
    ...     'MSH|^~\\&|LAB|LABFAC|EHR|EHRFAC|20260101120000||ORU^R01|MSG00003|P|2.3\r'
    ... )
    >>> ack = old.create_ack(
    ...     'AR', error=AckError(ErrorCode.UNSUPPORTED_EVENT_CODE, location='MSH.9')
    ... )
    >>> print(str(ack.segment('MSA')))
    MSA|AR|MSG00003|Unsupported event code
    >>> print(str(ack.segment('ERR')))
    ERR|MSH^1^9^201&Unsupported event code&HL70357

.. warning::

   The error text is sent back to the sender, and usually ends up in its logs
   and error queues. Don't echo message content, such as patient identifiers or
   names, in it. The text is escaped, so HL7 separators in it are safe.

Acknowledgment mode
-------------------

A sender says which acknowledgments it wants in MSH-15 (accept acknowledgment
type) and MSH-16 (application acknowledgment type), using the HL7 Table 0155
values in :py:class:`hl7.ack.AckType` (``AL``, ``NE``, ``ER``, ``SU``).
:py:meth:`hl7.Message.ack_mode` reads them:

.. doctest::

    >>> message.ack_mode().original
    True
    >>> enhanced = hl7.parse(
    ...     'MSH|^~\\&|LAB|LABFAC|EHR|EHRFAC|20260101120000||ORU^R01|MSG00004|P|2.5|||AL|ER\r'
    ... )
    >>> mode = enhanced.ack_mode()
    >>> mode.enhanced
    True
    >>> mode.accept_ack_wanted()  # send a CA/CE/CR commit acknowledgment
    True
    >>> mode.application_ack_wanted()  # application ACK only on error
    False
    >>> mode.application_ack_wanted(error=True)
    True

If both fields are empty the sender uses original mode, and expects one
``AA``/``AE``/``AR`` acknowledgment. In enhanced mode, an empty MSH-15 or MSH-16
is treated as ``AL``.

API
---

.. automodule:: hl7.ack

.. autoclass:: hl7.ack.AckCode
   :members:
   :undoc-members:

.. autoclass:: hl7.ack.ErrorCode
   :members:
   :undoc-members:

.. autoclass:: hl7.ack.Severity
   :members:
   :undoc-members:

.. autoclass:: hl7.ack.AckType
   :members:
   :undoc-members:

.. autoclass:: hl7.ack.AckError
   :members:

.. autoclass:: hl7.ack.AckMode
   :members: accept_ack_type, application_ack_type, enhanced, original, accept_ack_wanted, application_ack_wanted
