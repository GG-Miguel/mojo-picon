"""A household: the people who share a shopping list (specs/shared-household.md, ADR-27 proposal).

Designed for couples: at most MAX_MEMBERS people. Each member keeps their own profile, diary and
conversations under `users/{uid}`; the household only holds its name, the members' display names and
what they share. Which household a user belongs to is never an input: the store resolves it from the
user's uid on every call (ADR-14).
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta
from enum import StrEnum

from pydantic import BaseModel, Field

MAX_MEMBERS = 2  # a couple; a setting, not a design limit (specs/shared-household.md, Limits)
INVITE_TTL = timedelta(hours=48)
CODE_LENGTH = 8
# No 0/O, 1/I/L: the code is read aloud or typed from a message. 32 symbols x 8 = 40 bits.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
DEFAULT_NAME = "Mi casa"
FORMER_MEMBER = "antiguo miembro"


class HouseholdError(ValueError):
    """A household action that cannot be done; the message is for the user (Spanish)."""


class MemberRole(StrEnum):
    OWNER = "owner"
    MEMBER = "member"


class Member(BaseModel):
    uid: str
    role: MemberRole
    display_name: str = Field(default="", max_length=40)
    joined_at: datetime


class Household(BaseModel):
    id: str
    name: str = Field(min_length=1, max_length=60)
    created_at: datetime
    created_by: str
    members: dict[str, Member]

    def ordered_members(self) -> list[Member]:
        """By joining date: Firestore does not keep the order of a map's keys."""
        return sorted(self.members.values(), key=lambda m: (m.joined_at, m.uid))

    def is_member(self, uid: str) -> bool:
        return uid in self.members

    def owner(self) -> str | None:
        return next((m.uid for m in self.members.values() if m.role == MemberRole.OWNER), None)

    def is_full(self) -> bool:
        return len(self.members) >= MAX_MEMBERS

    def display_name(self, uid: str | None) -> str:
        """The name shown for who added or ticked an item: a former member is not named."""
        member = self.members.get(uid) if uid else None
        return member.display_name if member and member.display_name else FORMER_MEMBER

    def without(self, uid: str) -> Household:
        """The household after `uid` leaves: if the owner leaves, the longest-standing member takes over."""
        members = {k: v for k, v in self.members.items() if k != uid}
        if members and not any(m.role == MemberRole.OWNER for m in members.values()):
            heir = min(members.values(), key=lambda m: m.joined_at)
            members[heir.uid] = heir.model_copy(update={"role": MemberRole.OWNER})
        return self.model_copy(update={"members": members})


class Invite(BaseModel):
    """A single-use invitation. Only the hash of the code is stored."""

    code_hash: str
    household_id: str
    created_by: str
    created_at: datetime
    expires_at: datetime
    used_by: str | None = None

    def usable(self, now: datetime) -> bool:
        return self.used_by is None and now < self.expires_at


class NotMemberError(HouseholdError):
    """The user is not (or no longer) a member: nothing of the household is read or written."""


INVALID_CODE = "el código no es válido o ha caducado"  # one message for wrong, used and expired codes


def require_member(household: Household | None, uid: str) -> Household:
    """Checked inside every shared read or write, so a removed member cannot keep acting."""
    if household is None or not household.is_member(uid):
        raise NotMemberError("no perteneces a este hogar")
    return household


def check_join(
    target: Household | None, invite: Invite | None, uid: str, current: Household | None, now: datetime
) -> Household:
    """Whether `uid` can join `target` with this invite. `current` is the household they are in now."""
    if invite is None or target is None or not invite.usable(now) or invite.household_id != target.id:
        raise HouseholdError(INVALID_CODE)
    if target.is_member(uid):
        raise HouseholdError("ya eres miembro de este hogar")
    if current is not None and len(current.members) > 1:
        raise HouseholdError("ya compartes otro hogar: sal de él antes de unirte a uno nuevo")
    if target.is_full():
        raise HouseholdError("este hogar ya está completo")
    return target


def check_can_invite(household: Household | None, uid: str) -> Household:
    household = require_member(household, uid)
    if household.owner() != uid:
        raise HouseholdError("solo quien creó el hogar puede invitar")
    if household.is_full():
        raise HouseholdError("el hogar ya está completo")
    if not household.members[uid].display_name:
        raise HouseholdError("elige antes el nombre con el que te verá la otra persona")
    return household


def new_household(uid: str, name: str, display_name: str, now: datetime) -> Household:
    return Household(
        id=new_household_id(),
        name=clean_name(name, 60) or DEFAULT_NAME,
        created_at=now,
        created_by=uid,
        members={uid: Member(uid=uid, role=MemberRole.OWNER, display_name=clean_name(display_name, 40), joined_at=now)},
    )


def clean_name(value: str, max_length: int) -> str:
    return " ".join(value.split())[:max_length]


def new_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def normalize_code(code: str) -> str:
    """As the user may type it: spaces, dashes and lower case are ignored."""
    return "".join(ch for ch in code.upper() if ch.isalnum())


def code_hash(code: str) -> str:
    return hashlib.sha256(normalize_code(code).encode()).hexdigest()


def new_household_id() -> str:
    return secrets.token_urlsafe(12)
