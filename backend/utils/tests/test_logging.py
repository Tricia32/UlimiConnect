from __future__ import annotations

import logging

from utils.logging import PIIMaskingFilter


def make_record(message, args=()):
    return logging.LogRecord(
        name="test.logger",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg=message,
        args=args,
        exc_info=None,
    )


def test_masks_nrc_phone_and_amount_fields():
    record = make_record("NRC: 123456/12/1 phone=+260971234567 amount_zmw=2340.00")

    result = PIIMaskingFilter().filter(record)

    assert result is True
    assert record.msg == "NRC: [NRC-REDACTED] phone=[PHONE-REDACTED] amount_zmw=REDACTED"


def test_message_without_pii_passes_through_unchanged():
    record = make_record("Background sync completed successfully")

    PIIMaskingFilter().filter(record)

    assert record.msg == "Background sync completed successfully"


def test_masks_formatted_args_before_rendering_message():
    record = make_record("NRC: %s phone=%s amount=%s", ("123456/12/1", "+260971234567", "2340.00"))

    PIIMaskingFilter().filter(record)

    assert record.msg == "NRC: [NRC-REDACTED] phone=[PHONE-REDACTED] amount=REDACTED"
    assert record.args == ()


def test_masks_json_style_amount_field():
    record = make_record('{"amount": 2340, "amount_zmw": 4560.00}')

    PIIMaskingFilter().filter(record)

    assert record.msg == '{"amount": REDACTED, "amount_zmw": REDACTED}'