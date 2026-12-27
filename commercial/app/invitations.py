"""Authenticated pilot requests and owner-only management."""
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import auth, beta
from .adapters.pilot import PilotStore
from .composition import get_db, now
from .core.invitations import Invitations
from .http_errors import Key

router = APIRouter()
State = Literal["owner", "discovery", "pending", "active", "expired", "suspended"]


class Registration(BaseModel):
    status: State


class Member(Registration):
    id: str
    email: str
    joined: int
    requested: int | None
    valid_until: int
    revision: int
    remaining: int


class Dashboard(BaseModel):
    readers: list[Member]
    active: int
    limit: int
    books: int
    characters: int
    estimated_eur: float


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["approve", "suspend", "resume", "balance", "extend"]
    revision: int = Field(ge=0)
    remaining: int | None = Field(default=None, ge=0, le=400_000)
    previous: int | None = Field(default=None, ge=0)
    days: int | None = Field(default=None, ge=1, le=90)

    @model_validator(mode="after")
    def validate_action(self):
        if ((self.days is not None) != (self.action == "extend") or
                (self.remaining is not None) != (self.action == "balance") or
                (self.previous is not None) != (self.action == "balance")):
            raise ValueError("Champs incompatibles avec la décision.")
        return self


def pilot(db=Depends(get_db)):
    if not beta.enabled():
        raise HTTPException(404, "Bêta indisponible.")
    return Invitations(PilotStore(db), beta.owner(), now())


def applicant(credentials=Depends(auth.bearer)):
    return auth.identity(credentials)[0]


def administrator(service=Depends(pilot), uid=Depends(applicant)):
    if uid != service.owner:
        raise HTTPException(403, "Accès réservé au propriétaire.")
    return service


@router.get("/beta/request")
def registration(service=Depends(pilot), uid=Depends(applicant)) -> Registration:
    return Registration(status=service.request(uid, False))


@router.post("/beta/request")
def apply(service=Depends(pilot), uid=Depends(applicant)) -> Registration:
    return Registration(status=service.request(uid, True))


@router.get("/admin/beta")
def dashboard(service=Depends(administrator)) -> Dashboard:
    return Dashboard(**service.dashboard())


@router.post("/admin/beta/{uid}", status_code=204)
def decide(uid: UUID, decision: Decision, key: Key, service=Depends(administrator)):
    service.change(str(uid), key, decision.model_dump(exclude_none=True))
