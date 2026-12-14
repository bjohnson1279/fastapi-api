"""Feature #19: records SMS keyword and email unsubscribe consent changes.

Every change is written to notification_preferences (what the senders check)
and to contact_logs (the dated record of who revoked or gave consent, and how).
"""
from datetime import datetime
from typing import List

from sqlalchemy import select

from app.domains.comms.opt_out import OPT_IN
from app.models._generated import NotificationPreference
from app.models.all_models import ContactLog, Customer, CustomerPhone, User


async def _tenant_for_customer(db, customer_id):
    customer = (await db.execute(select(Customer).where(Customer.id == customer_id))).scalars().first()
    if not customer:
        return None
    user = (await db.execute(select(User).where(User.id == customer.user_id))).scalars().first()
    return getattr(user, "tenant_id", None) if user else None


async def _preferences(db, customer_id):
    return (
        await db.execute(select(NotificationPreference).where(NotificationPreference.customer_id == customer_id))
    ).scalars().first()


async def apply_sms_keyword(db, phone_number: str, action: str, keyword: str) -> List:
    """Applies STOP / START from an inbound SMS to every customer that uses the
    sending number, across tenants: a STOP to a shared Twilio number revokes
    consent for that number everywhere. Returns the affected customer ids."""
    phones = (await db.execute(select(CustomerPhone).where(CustomerPhone.phone_number == phone_number))).scalars().all()
    now = datetime.utcnow()
    opt_in = action == OPT_IN
    affected = []

    for phone in phones:
        tenant_id = await _tenant_for_customer(db, phone.customer_id)
        if not tenant_id:
            continue

        prefs = await _preferences(db, phone.customer_id)
        if prefs is None:
            prefs = NotificationPreference(customer_id=phone.customer_id)
            db.add(prefs)
        prefs.sms_enabled = opt_in
        if opt_in:
            prefs.tcpa_consent_date = now
        else:
            prefs.opt_out_timestamp = now
        prefs.updated_at = now
        phone.receives_sms = opt_in

        verb = "opt-in" if opt_in else "opt-out"
        db.add(ContactLog(
            tenant_id=tenant_id,
            customer_id=phone.customer_id,
            channel="SMS",
            direction="INBOUND",
            summary=f'SMS {verb}: customer replied "{keyword}" from {phone_number}',
        ))
        affected.append(phone.customer_id)

    await db.commit()
    return affected


async def unsubscribe_email(db, customer_id) -> bool:
    """Turns off email for a customer. Idempotent: a repeat click changes nothing."""
    tenant_id = await _tenant_for_customer(db, customer_id)
    if not tenant_id:
        return False

    prefs = await _preferences(db, customer_id)
    if prefs is not None and prefs.email_enabled is False:
        return True

    now = datetime.utcnow()
    if prefs is None:
        prefs = NotificationPreference(customer_id=customer_id)
        db.add(prefs)
    prefs.email_enabled = False
    prefs.opt_out_timestamp = now
    prefs.updated_at = now
    db.add(ContactLog(
        tenant_id=tenant_id,
        customer_id=customer_id,
        channel="EMAIL",
        direction="INBOUND",
        summary="Email opt-out: customer used the one-click unsubscribe link",
    ))
    await db.commit()
    return True


async def channel_allowed(db, customer_id, channel: str) -> bool:
    """Whether a customer accepts a channel. SMS and email default on, voice
    (prerecorded calls) defaults off, as in notification_preferences."""
    prefs = await _preferences(db, customer_id) if customer_id else None
    if channel == "SMS":
        value, default = getattr(prefs, "sms_enabled", None), True
    elif channel == "EMAIL":
        value, default = getattr(prefs, "email_enabled", None), True
    elif channel == "VOICE":
        value, default = getattr(prefs, "voice_enabled", None), False
    else:
        return True
    return default if value is None else bool(value)
