"""Authentication API (signup, login, one-click demo access, logout, current user).

Uses stdlib PBKDF2-SHA256 salted password hashing and SQLite-backed opaque
session tokens stored in HttpOnly cookies. Zero secrets are ever returned.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from backend.sustainability.demo_seed import seed_demo_data_if_empty

router = APIRouter(prefix="/api/auth", tags=["auth"])

SESSION_COOKIE_NAME = "ecogen_session"
SESSION_TTL_DAYS = 7
PBKDF2_ITERATIONS = 120_000
DEMO_EMAIL = "demo@ecogen-insight.local"
DEMO_NAME = "Demo Reviewer"
DEMO_ORG = "Allianz (Demo)"
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class SignupRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    organisation: str = Field(default="Allianz", min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=254)
    password: str = Field(..., min_length=6, max_length=128)
    invite_code: str | None = Field(default=None, max_length=128)


def _normalize_org_name(name: str) -> str:
    return " ".join(name.strip().split())


def _normalize_org_key(name: str) -> str:
    """Case-insensitive, whitespace-collapsed key so '  aLLiAnZ ' matches 'Allianz'."""
    return _normalize_org_name(name).lower()


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=254)
    password: str = Field(..., min_length=1, max_length=128)


def _hash_password(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return dk.hex(), salt.hex()


def _verify_password(password: str, expected_hash: str, salt_hex: str) -> bool:
    computed, _ = _hash_password(password, salt_hex)
    return hmac.compare_digest(computed, expected_hash)


def _normalize_email(email: str) -> str:
    norm = email.strip().lower()
    if not _EMAIL_RE.match(norm):
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    return norm


def _public_user(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "user_id": row["user_id"],
        "full_name": row["full_name"],
        "email": row["email"],
        "organisation": row.get("organisation") or "Allianz",
        "is_demo": bool(row["is_demo"]),
        "created_at": row["created_at"],
    }


def require_current_user(request: Request) -> dict[str, Any]:
    """Dependency enforcing authenticated session for organisation-scoped data APIs."""
    token = request.cookies.get(SESSION_COOKIE_NAME)
    user = _get_session_user(request.app.state.db, token)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required. Please sign in or use Try Demo.")
    return user


def _create_session(db, user_id: str, response: Response) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    expires = now + timedelta(days=SESSION_TTL_DAYS)
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO user_sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
            (token, user_id, now.isoformat(), expires.isoformat()),
        )
        conn.commit()
    finally:
        if not db._is_memory:
            conn.close()

    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=SESSION_TTL_DAYS * 24 * 3600,
        path="/",
    )
    return token


def _get_session_user(db, token: str | None) -> dict[str, Any] | None:
    if not token:
        return None
    conn = db.connect()
    try:
        row = conn.execute(
            """
            SELECT u.user_id, u.full_name, u.email, u.organisation, u.is_demo, u.created_at, s.expires_at
            FROM user_sessions s
            JOIN users u ON u.user_id = s.user_id
            WHERE s.token = ?
            """,
            (token,),
        ).fetchone()
        if not row:
            return None
        exp = datetime.fromisoformat(row["expires_at"])
        if datetime.now(timezone.utc) >= exp:
            conn.execute("DELETE FROM user_sessions WHERE token = ?", (token,))
            conn.commit()
            return None
        return _public_user(dict(row))
    finally:
        if not db._is_memory:
            conn.close()


@router.post("/signup")
async def signup(payload: SignupRequest, request: Request, response: Response) -> dict[str, Any]:
    db = request.app.state.db
    full_name = payload.full_name.strip()
    organisation = _normalize_org_name(payload.organisation) or "Allianz"
    org_key = _normalize_org_key(organisation)
    if len(full_name) < 2:
        raise HTTPException(status_code=400, detail="Please enter your full name.")
    if len(organisation) < 2:
        raise HTTPException(status_code=400, detail="Please enter an organisation name.")
    email = _normalize_email(payload.email)
    if len(payload.password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters.")

    pw_hash, pw_salt = _hash_password(payload.password)
    user_id = f"usr_{uuid.uuid4().hex[:12]}"
    created_at = datetime.now(timezone.utc).isoformat()
    created_invite_code: str | None = None

    conn = db.connect()
    try:
        existing_email = conn.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone()
        if existing_email:
            raise HTTPException(status_code=409, detail="An account with this email already exists.")

        # Enforce invite code when joining any existing organisation (case & whitespace insensitive)
        org_row = conn.execute(
            "SELECT org_key, name, invite_code FROM organisations WHERE org_key = ?",
            (org_key,),
        ).fetchone()

        if org_row:
            supplied_code = (payload.invite_code or "").strip()
            if not supplied_code or not hmac.compare_digest(supplied_code, org_row["invite_code"]):
                raise HTTPException(
                    status_code=403,
                    detail="An organisation with this name already exists. A valid invite code is required to join it.",
                )
            canonical_org_name = org_row["name"]
        else:
            # Guard against legacy users created before the organisations table existed
            legacy_users = conn.execute("SELECT organisation FROM users").fetchall()
            if any(_normalize_org_key(r["organisation"] or "") == org_key for r in legacy_users):
                raise HTTPException(
                    status_code=403,
                    detail="An organisation with this name already exists. A valid invite code is required to join it.",
                )
            created_invite_code = secrets.token_urlsafe(9)
            canonical_org_name = organisation
            conn.execute(
                "INSERT INTO organisations (org_key, name, invite_code, created_at) VALUES (?, ?, ?, ?)",
                (org_key, canonical_org_name, created_invite_code, created_at),
            )

        conn.execute(
            """
            INSERT INTO users (user_id, full_name, email, password_hash, password_salt, organisation, is_demo, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (user_id, full_name, email, pw_hash, pw_salt, canonical_org_name, created_at),
        )
        conn.commit()
    finally:
        if not db._is_memory:
            conn.close()

    _create_session(db, user_id, response)
    result: dict[str, Any] = {
        "user": {
            "user_id": user_id,
            "full_name": full_name,
            "email": email,
            "organisation": canonical_org_name,
            "is_demo": False,
            "created_at": created_at,
        },
        "redirect": "/dashboard",
    }
    if created_invite_code:
        result["invite_code"] = created_invite_code
    return result


@router.post("/login")
async def login(payload: LoginRequest, request: Request, response: Response) -> dict[str, Any]:
    db = request.app.state.db
    email = _normalize_email(payload.email)

    conn = db.connect()
    try:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    finally:
        if not db._is_memory:
            conn.close()

    if not row or not _verify_password(payload.password, row["password_hash"], row["password_salt"]):
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    user = dict(row)
    _create_session(db, user["user_id"], response)
    return {"user": _public_user(user), "redirect": "/dashboard"}


@router.post("/demo")
async def demo_login(request: Request, response: Response) -> dict[str, Any]:
    """One-click demo access without account creation (for reviewers / HR)."""
    state = request.app.state
    db = state.db
    conn = db.connect()
    try:
        org_key = _normalize_org_key(DEMO_ORG)
        conn.execute(
            "INSERT OR IGNORE INTO organisations (org_key, name, invite_code, created_at) VALUES (?, ?, ?, ?)",
            (org_key, DEMO_ORG, secrets.token_urlsafe(24), datetime.now(timezone.utc).isoformat()),
        )
        row = conn.execute("SELECT * FROM users WHERE email = ?", (DEMO_EMAIL,)).fetchone()
        if not row:
            user_id = "usr_demo_reviewer"
            created_at = datetime.now(timezone.utc).isoformat()
            # Unusable random password so demo account can only be entered via /api/auth/demo
            pw_hash, pw_salt = _hash_password(secrets.token_urlsafe(32))
            conn.execute(
                """
                INSERT INTO users (user_id, full_name, email, password_hash, password_salt, organisation, is_demo, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (user_id, DEMO_NAME, DEMO_EMAIL, pw_hash, pw_salt, DEMO_ORG, created_at),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        else:
            conn.commit()
        user = dict(row)
    finally:
        if not db._is_memory:
            conn.close()

    seeded = seed_demo_data_if_empty(
        db=db,
        repo=state.repo,
        settings=state.settings,
        organisation=user["organisation"],
    )
    _create_session(db, user["user_id"], response)
    return {"user": _public_user(user), "demo_sample_seeded": seeded, "redirect": "/dashboard"}


@router.post("/logout")
async def logout(request: Request, response: Response) -> dict[str, str]:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if token:
        db = request.app.state.db
        conn = db.connect()
        try:
            conn.execute("DELETE FROM user_sessions WHERE token = ?", (token,))
            conn.commit()
        finally:
            if not db._is_memory:
                conn.close()
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"status": "signed_out"}


@router.get("/me")
async def get_current_user(request: Request) -> dict[str, Any]:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    user = _get_session_user(request.app.state.db, token)
    if not user:
        raise HTTPException(status_code=401, detail="Not authenticated.")
    return {"user": user}
