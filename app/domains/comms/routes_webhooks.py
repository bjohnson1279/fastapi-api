from fastapi import APIRouter, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from fastapi import Depends
from app.core.database import get_db
from app.models.all_models import CustomerPhone, Customer, User, ContactLog
from twilio.twiml.messaging_response import MessagingResponse
from twilio.twiml.voice_response import VoiceResponse
from twilio.request_validator import RequestValidator
from app.domains.comms.opt_out import classify_sms_keyword
from app.domains.comms.consent_service import apply_sms_keyword
import os

router = APIRouter()


def is_valid_twilio_request(request: Request, form) -> bool:
    """Twilio webhooks are public, so they must prove they came from Twilio.
    Validation runs whenever TWILIO_AUTH_TOKEN is configured. Set
    TWILIO_WEBHOOK_BASE_URL to the public origin Twilio calls when the API sits
    behind a proxy, because the signature covers the exact URL."""
    auth_token = os.environ.get("TWILIO_AUTH_TOKEN")
    if not auth_token:
        return True
    signature = request.headers.get("x-twilio-signature")
    if not signature:
        return False
    base = os.environ.get("TWILIO_WEBHOOK_BASE_URL") or f"{request.url.scheme}://{request.url.netloc}"
    path = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    return RequestValidator(auth_token).validate(f"{base.rstrip('/')}{path}", dict(form), signature)


@router.post("/twilio/sms")
async def handle_inbound_sms(request: Request, db: AsyncSession = Depends(get_db)):
    form = await request.form()
    if not is_valid_twilio_request(request, form):
        return Response(content="Invalid Twilio signature", status_code=403)
    from_number = form.get("From", "")
    body = form.get("Body", "")

    keyword_action = classify_sms_keyword(body)
    if keyword_action and from_number:
        # STOP / START are consent changes, logged per customer by the consent service.
        await apply_sms_keyword(db, from_number, keyword_action, body.strip())
        return Response(content=str(MessagingResponse()), media_type="text/xml")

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
    if not is_valid_twilio_request(request, form):
        return Response(content="Invalid Twilio signature", status_code=403)
    digits = form.get("Digits", "")

    twiml = VoiceResponse()
    if digits == "1":
        twiml.say("Connecting you to customer service.")
        twiml.dial(os.environ.get("CUSTOMER_SERVICE_NUMBER", "+18005550199"))
    else:
        twiml.say("Invalid input. Goodbye.")

    return Response(content=str(twiml), media_type="text/xml")
