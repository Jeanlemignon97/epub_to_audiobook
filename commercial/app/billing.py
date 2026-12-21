"""HTTP contracts for accounts, checkout, callbacks and management."""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from . import beta
from .auth import current, is_admin
from .composition import commerce, get_db, management
from .http_errors import Key
from .adapters.payments import decode_event, local
from .narration.domain import Product
from .core.ports import Reader as Account

router = APIRouter()


class TopUp(BaseModel):
    product: str
    characters: int
    cents: int


class Status(BaseModel):
    monthly_allowance: int
    monthly_price_cents: int
    topups: list[TopUp]
    email: str
    admin: bool
    expires_at: int
    azure_available: int
    azure_price_cents: int
    azure_pack: int
    azure_balance: int
    cancel_pending: bool
    monthly: int
    packs: int
    available: int
    prefs: dict
    local: bool


class Purchase(BaseModel):
    product: Product
    request_id: UUID


class Redirect(BaseModel):
    url: str


class PortalAction(BaseModel):
    cancel_pending: bool


class ReaderUsage(BaseModel):
    id: str
    characters: int
    bytes: int
    voice_eur: float
    estimated: bool


class Report(BaseModel):
    month: str
    active: int
    mrr_eur: float
    churn: int
    churn_rate: float
    recharges: int
    recharges_eur: float
    azure_sales: int
    azure_eur: float
    characters: int
    bytes: int
    voice_eur: float
    stripe_eur: float
    social_eur: float
    fixed_eur: float
    infra_eur: float
    incidents_eur: float
    costs_eur: float
    net_eur: float
    margin_eur: float
    budget_eur: float
    alert: bool
    users: list[ReaderUsage]


@router.get("/account")
def account(user: Account = Depends(current), db=Depends(get_db)) -> Status:
    status = commerce(db).account(user, is_admin(user))
    if beta.enabled():
        status.update(topups=[], monthly_price_cents=0)
    return Status(**status)


def require_billing():
    if beta.enabled():
        raise HTTPException(404, "Achats désactivés pendant cet essai.")


@router.post("/checkout")
def checkout(body: Purchase, user: Account = Depends(current), db=Depends(get_db)) -> Redirect:
    require_billing()
    return Redirect(url=commerce(db).checkout(user.id, body.product, str(body.request_id)))


@router.post("/portal")
def portal(body: PortalAction, key: Key, user: Account = Depends(current), db=Depends(get_db)) -> Redirect:
    require_billing()
    return Redirect(url=commerce(db).portal(user.id, key, body.cancel_pending))


@router.post("/webhooks/stripe", include_in_schema=False)
async def webhook(request: Request, db=Depends(get_db)) -> dict[str, bool]:
    require_billing()
    if local():
        raise HTTPException(404)
    try:
        event = decode_event(await request.body(), request.headers.get("stripe-signature", ""))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    if event:
        await run_in_threadpool(commerce(db).receive, event)
    return {"ok": True}


@router.get("/admin")
def admin(user: Account = Depends(current), db=Depends(get_db)) -> Report:
    return Report(**management(db, is_admin(user)))
