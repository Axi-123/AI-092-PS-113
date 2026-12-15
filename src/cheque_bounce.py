"""BR-10 events are visible from notification, with reversal effective at presentation."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .payments import Payment

BOUNCE_CHARGE = Decimal("500")


@dataclass(frozen=True)
class ChequeBounce:
    event_id: str
    payment_id: str
    notified_on: date


def effective_payments(payments, bounces, as_of):
    originals: dict[str, Payment] = {}
    for payment in payments:
        payment.validate()
        if payment.payment_date <= as_of:
            if payment.payment_id in originals:
                raise ValueError("Duplicate payment ID")
            originals[payment.payment_id] = payment
    seen = set(originals)
    reversed_payments = {}
    for event in bounces:
        if type(event.notified_on) is not date:
            raise ValueError("Expected cheque notification date")
        if event.notified_on > as_of:
            continue
        if not isinstance(event.event_id, str) or not event.event_id.strip() or event.event_id in seen:
            raise ValueError("Invalid or duplicate event ID")
        payment = originals.get(event.payment_id)
        if payment is None or payment.method != "CHEQUE":
            raise ValueError("Bounce requires an original cheque")
        if payment.payment_date > event.notified_on or event.payment_id in reversed_payments:
            raise ValueError("Premature or repeated cheque reversal")
        seen.add(event.event_id)
        reversed_payments[event.payment_id] = (payment, event)
    return ([p for key, p in originals.items() if key not in reversed_payments],
            tuple(reversed_payments.values()))
