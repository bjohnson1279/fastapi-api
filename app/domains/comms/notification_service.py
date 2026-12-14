import os
from twilio.rest import Client
from twilio.twiml.voice_response import VoiceResponse, Gather
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from app.domains.comms.opt_out import build_unsubscribe_url, list_unsubscribe_headers


class NotificationService:
    def __init__(self):
        self.twilio_client = Client(
            os.environ.get('TWILIO_ACCOUNT_SID', 'AC_mock'),
            os.environ.get('TWILIO_AUTH_TOKEN', 'mock_token'),
        )
        self.twilio_from = os.environ.get('TWILIO_PHONE_NUMBER', '+1234567890')
        self.smtp_host = os.environ.get('SMTP_HOST', 'localhost')
        self.smtp_port = int(os.environ.get('SMTP_PORT', '1025'))
        self.smtp_user = os.environ.get('SMTP_USER', 'user')
        self.smtp_pass = os.environ.get('SMTP_PASS', 'pass')
        self.smtp_from = os.environ.get('SMTP_FROM', 'noreply@crm.local')

    def send_sms(self, to: str, body: str) -> dict:
        message = self.twilio_client.messages.create(
            body=body,
            from_=self.twilio_from,
            to=to,
        )
        return {"success": True, "messageId": message.sid}

    def send_robocall(self, to: str, message_text: str) -> dict:
        twiml = f"""
        <Response>
          <Gather numDigits="1" action="/api/webhooks/twilio/voice-gather">
            <Say>{message_text}. Press 1 to connect to customer service.</Say>
          </Gather>
          <Say>We didn't receive any input. Goodbye!</Say>
        </Response>
        """
        call = self.twilio_client.calls.create(
            twiml=twiml,
            to=to,
            from_=self.twilio_from,
        )
        return {"success": True, "callId": call.sid}

    def send_email(self, to: str, subject: str, text: str, html: str = None, customer_id=None) -> dict:
        """Sends an email. Pass customer_id for any email to a customer: it adds the
        one-click List-Unsubscribe headers (RFC 8058) and an unsubscribe footer."""
        headers = list_unsubscribe_headers(str(customer_id)) if customer_id else None
        unsubscribe_url = build_unsubscribe_url(str(customer_id)) if customer_id else None
        if unsubscribe_url:
            text = f"{text}\n\n--\nUnsubscribe from these emails: {unsubscribe_url}"
            if html:
                html = f'{html}<p style="font-size:12px;color:#6b7280"><a href="{unsubscribe_url}">Unsubscribe from these emails</a></p>'

        msg = MIMEMultipart('alternative')
        msg['Subject'] = subject
        msg['From'] = f'"Servicing CRM" <{self.smtp_from}>'
        msg['To'] = to
        for name, value in (headers or {}).items():
            msg[name] = value
        msg.attach(MIMEText(text, 'plain'))
        if html:
            msg.attach(MIMEText(html, 'html'))

        with smtplib.SMTP(self.smtp_host, self.smtp_port) as server:
            server.login(self.smtp_user, self.smtp_pass)
            server.sendmail(self.smtp_from, to, msg.as_string())

        return {"success": True}
