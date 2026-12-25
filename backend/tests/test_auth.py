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
    assert data["redirect"] == "/dashboard"

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["is_demo"] is True
