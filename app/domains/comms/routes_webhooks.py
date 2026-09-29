from fastapi import APIRouter, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from fastapi import Depends
from app.core.database import get_db
from app.models.all_models import CustomerPhone, Customer, User, ContactLog
from twilio.twiml.messaging_response import MessagingResponse
from twilio.twiml.voice_response import VoiceResponse
import os

router = APIRouter()


@router.post("/twilio/sms")
async def handle_inbound_sms(request: Request, db: AsyncSession = Depends(get_db)):
    form = await request.form()
    from_number = form.get("From", "")
    body = form.get("Body", "")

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
                await db.commit()

                from app.domains.comms.event_bus import event_bus
                await event_bus.broadcast('sms_received', {
                    'customer_id': str(customer.id),
                    'phone_number': from_number,
                    'body': body
                })

    twiml = MessagingResponse()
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
