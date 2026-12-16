from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.user import User


def test_register_login_profile_logout_and_password_reset(client: TestClient, db_session: Session):
    # Register
    reg = client.post(
        "/api/auth/register",
        json={
            "username": "alice_dev",
            "email": "alice@example.com",
            "password": "SecurePassword#2026",
            "full_name": "Alice Engineer",
            "store_source_code": False,
        },
    )
    assert reg.status_code == 201
    data = reg.json()
    token = data["access_token"]
    assert data["user"]["username"] == "alice_dev"

    # Password must NOT be stored in plain text
    db_user = db_session.query(User).filter(User.username == "alice_dev").first()
    assert db_user is not None
    assert db_user.password_hash != "SecurePassword#2026"
    assert db_user.password_hash.startswith("$argon2")

    # Protected route rejects unauthenticated access
    assert client.get("/api/auth/me").status_code == 401

    # Profile read & update
    headers = {"Authorization": f"Bearer {token}"}
    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["store_source_code"] is False

    patch_res = client.patch(
        "/api/auth/me",
        headers=headers,
        json={"store_source_code": True, "preferred_ai_provider": "gemini"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["store_source_code"] is True
    assert patch_res.json()["preferred_ai_provider"] == "gemini"

    # Logout must revoke current token
    out = client.post("/api/auth/logout", headers=headers)
    assert out.status_code == 200
    assert client.get("/api/auth/me", headers=headers).status_code == 401

    # Password reset request & confirmation
    reset_req = client.post("/api/auth/password-reset/request", json={"email": "alice@example.com"})
    assert reset_req.status_code == 200
    preview_token = reset_req.json()["reset_token_preview"]
    assert preview_token

    reset_confirm = client.post(
        "/api/auth/password-reset/confirm",
        json={"token": preview_token, "new_password": "BrandNewPassword#2026"},
    )
    assert reset_confirm.status_code == 200

    # Old password fails, new password succeeds
    bad_login = client.post(
        "/api/auth/login",
        json={"identifier": "alice_dev", "password": "SecurePassword#2026"},
    )
    assert bad_login.status_code == 401

    good_login = client.post(
        "/api/auth/login",
        json={"identifier": "alice@example.com", "password": "BrandNewPassword#2026"},
    )
    assert good_login.status_code == 200
