import hashlib
from datetime import UTC, datetime

from ..narration.domain import PRICES, TOPUPS, voice_budget
from .errors import Failure
from .ports import LedgerStore


def report(store: LedgerStore, ts: int, *, admin: bool):
    if not admin:
        raise Failure("forbidden", "Accès réservé.")
    month = datetime.fromtimestamp(ts, UTC).replace(day=1, hour=0, minute=0, second=0)
    start = int(month.timestamp())
    active, opening, extras = store.activity(start, ts)
    churn = len(opening - active)
    packs = [cents for product, cents in extras if product in TOPUPS]
    azure = [cents for product, cents in extras if product == "azure"]
    records = {row["user_id"]: row for row in store.usage(start)}
    users = []
    voice = 0.0
    for uid in sorted(active | records.keys()):
        row = records.get(uid, {})
        chars = row.get("characters", 0)
        cost = row.get("cost_eur")
        estimate = cost is None
        if estimate:
            cost = voice_budget(uid in active, chars, row.get("azure_characters", 0))
        voice += cost
        users.append(dict(id=hashlib.sha256(uid.encode()).hexdigest()[:12],
                          characters=chars, bytes=row.get("bytes", 0),
                          voice_eur=round(cost, 2), estimated=estimate))
    count = len(active)
    mrr = count * PRICES["essential"] / 100
    sales = mrr + (sum(packs) + sum(azure)) / 100
    stripe_fee = sales * .022 + (count + len(packs) + len(azure)) * .25
    social = sales * .26
    infra = count * .50
    incidents = count * .30
    fixed = 33
    costs = voice + stripe_fee + social + infra + incidents + fixed
    net = sales - costs
    budget = net - count * 6
    return dict(
        month=month.strftime("%Y-%m"), active=count, mrr_eur=mrr,
        churn=churn, churn_rate=churn / len(opening) if opening else 0,
        recharges=len(packs), recharges_eur=sum(packs) / 100,
        azure_sales=len(azure), azure_eur=sum(azure) / 100,
        characters=sum(u["characters"] for u in users), bytes=sum(u["bytes"] for u in users),
        voice_eur=round(voice, 2), stripe_eur=round(stripe_fee, 2),
        social_eur=round(social, 2), fixed_eur=fixed, infra_eur=infra,
        incidents_eur=round(incidents, 2), costs_eur=round(costs, 2),
        net_eur=round(net, 2), margin_eur=round(net / count, 2) if count else 0,
        budget_eur=round(budget, 2), alert=budget < 0, users=users)
