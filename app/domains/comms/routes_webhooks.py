from fastapi import APIRouter, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from fastapi import Depends
from app.core.database import get_db
from app.models.all_models import CustomerPhone, Customer, User, ContactLog
from app.models._generated import NotificationPreference
from twilio.twiml.messaging_response import MessagingResponse
from twilio.twiml.voice_response import VoiceResponse
from datetime import datetime
import os

router = APIRouter()
STOP_KEYWORDS = {"STOP", "STOPALL", "UNSUBSCRIBE", "CANCEL", "END", "QUIT"}


@router.post("/twilio/sms")
async def handle_inbound_sms(request: Request, db: AsyncSession = Depends(get_db)):
    form = await request.form()
    from_number = form.get("From", "")
    body = form.get("Body", "")
    is_stop = str(body or "").strip().upper() in STOP_KEYWORDS
    twiml = MessagingResponse()

    result = await db.execute(
        select(CustomerPhone).where(CustomerPhone.phone_number == from_number).options()
    )
    phone = result.scalars().first()

    if phone:
        # Look up customer -> user -> tenantId
        cust_result = await db.execute(
            select(Customer).where(Customer.id == phone.customer_id)
        )
        customer = cust_result.scalars().first()
        if customer:
            user_result = await db.execute(select(User).where(User.id == customer.user_id))
            user = user_result.scalars().first()
            if user:
                log = ContactLog(
                    tenant_id=user.tenant_id,
                    customer_id=customer.id,
                    channel='SMS',
                    direction='INBOUND',
                    summary=f"Received SMS: {body}",
                )
                db.add(log)

                if is_stop:
                    pref_result = await db.execute(
                        select(NotificationPreference).where(
                            NotificationPreference.customer_id == customer.id
                        )
                    )
                    pref = pref_result.scalars().first()
                    now = datetime.utcnow()
                    if pref is not None:
                        pref.sms_enabled = False
                        pref.opt_out_timestamp = now
                        pref.updated_at = now
                    else:
                        db.add(NotificationPreference(
                            customer_id=customer.id,
                            sms_enabled=False,
                            opt_out_timestamp=now,
                        ))
                    twiml.message("You have been unsubscribed from SMS notifications.")

                await db.commit()

                from app.domains.comms.event_bus import event_bus
                await event_bus.broadcast('sms_received', {
                    'customer_id': str(customer.id),
                    'phone_number': from_number,
                    'body': body
                })

    return Response(content=str(twiml), media_type="text/xml")


@router.post("/twilio/voice-gather")
async def handle_voice_gather(request: Request):
    form = await request.form()
    digits = form.get("Digits", "")

    twiml = VoiceResponse()
    if digits == "1":
        twiml.say("Connecting you to customer service.")
        twiml.dial(os.environ.get("CUSTOMER_SERVICE_NUMBER", "+18005550199"))
    else:
        twiml.say("Invalid input. Goodbye.")

    return Response(content=str(twiml), media_type="text/xml")
