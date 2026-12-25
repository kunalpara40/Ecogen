"""Tests for authentication: signup, duplicate rejection, login, demo access, logout, and page routes."""

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app


def _make_client() -> TestClient:
    settings = Settings(
        database_path=":memory:",
        demo_mode=True,
        ollama_enabled=False,
        grok_api_key="",
        gemini_api_key="",
    )
    return TestClient(create_app(settings))


def test_auth_pages_served():
    client = _make_client()
    r_login = client.get("/login")
    assert r_login.status_code == 200
    assert "Sign in to your account" in r_login.text
    assert "Try Demo" in r_login.text

    r_signup = client.get("/signup")
    assert r_signup.status_code == 200
    assert "Create your account" in r_signup.text

    r_home = client.get("/")
    assert r_home.status_code == 200
    assert "Try Demo" in r_home.text
    assert "/login" in r_home.text
    assert "/signup" in r_home.text


def test_signup_login_me_logout_flow():
    client = _make_client()

    # Initially unauthenticated
    assert client.get("/api/auth/me").status_code == 401

    # Invalid email rejected
    bad_email = client.post(
        "/api/auth/signup",
        json={"full_name": "Alex", "email": "not-an-email", "password": "password123"},
    )
    assert bad_email.status_code == 400

    # Successful signup
    signup = client.post(
        "/api/auth/signup",
        json={"full_name": "Alex Morgan", "email": "alex@example.com", "password": "password123"},
    )
    assert signup.status_code == 200
    body = signup.json()
    assert body["user"]["email"] == "alex@example.com"
    assert "password_hash" not in body["user"]
    assert body["redirect"] == "/dashboard"

    # Authenticated session works
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["full_name"] == "Alex Morgan"

    # Duplicate email rejected
    dup = client.post(
        "/api/auth/signup",
        json={"full_name": "Alex Two", "email": "ALEX@example.com", "password": "password456"},
    )
    assert dup.status_code == 409

    # Logout clears session
    out = client.post("/api/auth/logout")
    assert out.status_code == 200
    assert client.get("/api/auth/me").status_code == 401

    # Wrong password rejected
    wrong_pw = client.post(
        "/api/auth/login",
        json={"email": "alex@example.com", "password": "wrongpassword"},
    )
    assert wrong_pw.status_code == 401

    # Unknown email rejected
    unknown = client.post(
        "/api/auth/login",
        json={"email": "nobody@example.com", "password": "password123"},
    )
    assert unknown.status_code == 401

    # Correct credentials succeed
    ok_login = client.post(
        "/api/auth/login",
        json={"email": "alex@example.com", "password": "password123"},
    )
    assert ok_login.status_code == 200
    assert ok_login.json()["user"]["email"] == "alex@example.com"
    assert client.get("/api/auth/me").status_code == 200


def test_one_click_demo_login():
    client = _make_client()
    r = client.post("/api/auth/demo")
    assert r.status_code == 200
    data = r.json()
    assert data["user"]["is_demo"] is True
    assert data["demo_sample_seeded"] is True
    assert data["redirect"] == "/dashboard"

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["is_demo"] is True

    # Sample data is clearly labeled as sample / estimated
    summary = client.get("/api/analytics/summary").json()
    assert summary["total_requests"] >= 5
    assert summary["simulated_requests"] == summary["total_requests"]
    reqs = client.get("/api/requests?limit=10").json()["records"]
    assert all("sample" in r["data_quality"].lower() for r in reqs)
    asmts = client.get("/api/assessments").json()["assessments"]
    assert len(asmts) >= 2
    assert all("[Sample]" in a["app_name"] for a in asmts)


def test_signup_requires_invite_code_for_existing_organisation():
    app = create_app(
        Settings(
            database_path=":memory:",
            demo_mode=True,
            ollama_enabled=False,
            grok_api_key="",
            gemini_api_key="",
        )
    )
    owner = TestClient(app)
    intruder = TestClient(app)
    teammate = TestClient(app)

    # Creator creates a new organisation and receives an invite code
    created = owner.post(
        "/api/auth/signup",
        json={
            "full_name": "Org Owner",
            "organisation": "Allianz",
            "email": "owner@allianz.example",
            "password": "password123",
        },
    )
    assert created.status_code == 200
    invite_code = created.json().get("invite_code")
    assert invite_code

    # Cannot join with different capitals or extra spaces and NO invite code
    no_code = intruder.post(
        "/api/auth/signup",
        json={
            "full_name": "Intruder",
            "organisation": "  aLLiAnZ   ",
            "email": "intruder@example.com",
            "password": "password123",
        },
    )
    assert no_code.status_code == 403

    # Cannot join with a wrong invite code
    wrong_code = intruder.post(
        "/api/auth/signup",
        json={
            "full_name": "Intruder",
            "organisation": "allianz",
            "email": "intruder2@example.com",
            "password": "password123",
            "invite_code": "wrong-code",
        },
    )
    assert wrong_code.status_code == 403

    # Can join with the valid invite code (even with casing/spaces)
    ok_join = teammate.post(
        "/api/auth/signup",
        json={
            "full_name": "Teammate",
            "organisation": "  ALLIANZ ",
            "email": "teammate@allianz.example",
            "password": "password123",
            "invite_code": invite_code,
        },
    )
    assert ok_join.status_code == 200
    assert ok_join.json()["user"]["organisation"] == "Allianz"
