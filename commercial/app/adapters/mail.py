import os
import httpx

from .. import beta
from .payments import local, return_url
from ..core.errors import DeliveryFailed


def send_mail(user, message, subject, text):
    if local() or beta.enabled():
        return
    text += "\n" + return_url()
    sender, token = os.environ["MAIL_FROM"], os.environ["MAIL_API_KEY"]
    if os.environ["MAIL_PROVIDER"] == "brevo":
        url = "https://api.brevo.com/v3/smtp/email"
        headers = {"api-key": token}
        body = {"sender": {"email": sender}, "to": [{"email": user.email}],
                "textContent": text, "headers": {"IdempotencyKey": message.id}}
    else:
        url = "https://api.resend.com/emails"
        headers = {"Authorization": f"Bearer {token}", "Idempotency-Key": message.id}
        body = {"from": sender, "to": [user.email], "text": text}
    try:
        httpx.post(url, json=dict(body, subject=subject), headers=headers, timeout=8).raise_for_status()
    except httpx.HTTPError as error:
        raise DeliveryFailed from error
