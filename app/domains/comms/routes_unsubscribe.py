"""Feature #19: public one-click email unsubscribe (RFC 8058).

GET only shows a confirmation page, so link scanners that prefetch URLs can't
unsubscribe anyone. POST does the unsubscribe; mail clients send it with the
body "List-Unsubscribe=One-Click".
"""
import uuid
from html import escape
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.domains.comms.consent_service import unsubscribe_email
from app.domains.comms.opt_out import verify_unsubscribe_token

router = APIRouter()

_STYLE = (
    "body{font-family:system-ui,sans-serif;max-width:32rem;margin:4rem auto;padding:0 1rem;color:#1f2937}"
    "button{font:inherit;padding:.6rem 1.2rem;border:0;border-radius:.4rem;background:#1d4ed8;color:#fff;cursor:pointer}"
)


def _page(title: str, body: str, status_code: int = 200) -> HTMLResponse:
    html = (
        f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width, initial-scale=1"><title>{escape(title)}</title>'
        f"<style>{_STYLE}</style></head><body><h1>{escape(title)}</h1>{body}</body></html>"
    )
    return HTMLResponse(html, status_code=status_code, headers={"Cache-Control": "no-store"})


def _customer_id(token):
    customer_id = verify_unsubscribe_token(token)
    if not customer_id:
        return None
    try:
        return uuid.UUID(customer_id)
    except ValueError:
        return None


@router.get("/unsubscribe")
async def show_unsubscribe_page(token: str = ""):
    if not _customer_id(token):
        return _page("Link not valid", "<p>This unsubscribe link is invalid or incomplete. Reply to any of our emails and we will remove you.</p>", 400)
    return _page(
        "Unsubscribe from emails",
        "<p>Click below to stop receiving emails from us. Appointment and billing texts are not affected.</p>"
        f'<form method="post" action="?token={quote(token, safe="")}"><button type="submit">Unsubscribe</button></form>',
    )


@router.post("/unsubscribe")
async def unsubscribe(request: Request, db: AsyncSession = Depends(get_db)):
    token = request.query_params.get("token")
    if not token:
        form = await request.form()
        token = form.get("token")
    customer_id = _customer_id(token)
    if not customer_id:
        return _page("Link not valid", "<p>This unsubscribe link is invalid or incomplete.</p>", 400)
    try:
        found = await unsubscribe_email(db, customer_id)
    except Exception as exc:
        print(f"Error processing unsubscribe: {exc}")
        return _page("Something went wrong", "<p>Please try again in a few minutes.</p>", 500)
    if not found:
        return _page("Not found", "<p>We could not find this subscription. It may already have been removed.</p>", 404)
    return _page("You are unsubscribed", "<p>You will no longer receive emails from us. You can turn them back on any time from your customer portal.</p>")
