from __future__ import annotations

import io

import pytest
from httpx import AsyncClient
from PIL import Image

from app.services.email import get_dev_outbox
from tests.conftest import grant_role, register_and_login


def _make_png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color=(120, 200, 100)).save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.asyncio
async def test_health_endpoints(client: AsyncClient):
    live = await client.get("/health/live")
    assert live.status_code == 200
    assert live.json()["data"]["status"] == "alive"
    ready = await client.get("/health/ready")
    assert ready.status_code == 200
    db_info = ready.json()["data"]["database"]
    assert db_info["engine"] == "sqlite3"
    assert db_info["connected"] is True
    assert db_info["journal_mode"] == "wal"
    assert db_info["foreign_keys"] is True


@pytest.mark.asyncio
async def test_admin_dashboard_page_is_served(client: AsyncClient):
    response = await client.get("/admin")
    assert response.status_code == 200
    assert "NutriMigo Admin" in response.text


@pytest.mark.asyncio
async def test_full_auth_lifecycle_and_token_rotation(client: AsyncClient):
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "alice@example.com", "password": "StrongPassword1!", "country": "us"},
    )
    assert reg.status_code == 201
    outbox = get_dev_outbox()
    assert outbox and outbox[-1].token_hint

    verify = await client.post("/api/v1/auth/verify-email", json={"token": outbox[-1].token_hint})
    assert verify.status_code == 200

    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "StrongPassword1!"},
    )
    assert login.status_code == 200
    tokens = login.json()["data"]
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    me = await client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["data"]["is_email_verified"] is True

    # Refresh rotation
    refreshed = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert refreshed.status_code == 200
    new_refresh = refreshed.json()["data"]["refresh_token"]
    assert new_refresh != tokens["refresh_token"]

    # Reusing revoked token must fail
    reused = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert reused.status_code == 401

    # Forgot password non-enumeration
    fp1 = await client.post("/api/v1/auth/forgot-password", json={"email": "alice@example.com"})
    fp2 = await client.post("/api/v1/auth/forgot-password", json={"email": "nobody@example.com"})
    assert fp1.status_code == 200 and fp2.status_code == 200
    assert fp1.json()["data"]["message"] == fp2.json()["data"]["message"]
    reset_token = get_dev_outbox()[-1].token_hint
    assert reset_token

    reset = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": reset_token, "new_password": "NewStrongPassword2!"},
    )
    assert reset.status_code == 200
    reused_reset = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": reset_token, "new_password": "AnotherStrongPassword3!"},
    )
    assert reused_reset.status_code == 400
    old_password_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "StrongPassword1!"},
    )
    new_password_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "NewStrongPassword2!"},
    )
    assert old_password_login.status_code == 401
    assert new_password_login.status_code == 200
    revoked_refresh = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": new_refresh},
    )
    assert revoked_refresh.status_code == 401


@pytest.mark.asyncio
async def test_profile_health_foods_meals_diet_assistant_reports_privacy(client: AsyncClient):
    auth_a = await register_and_login(client, "usera@example.com")
    auth_b = await register_and_login(client, "userb@example.com")
    h_a = {"Authorization": f"Bearer {auth_a['access_token']}"}
    h_b = {"Authorization": f"Bearer {auth_b['access_token']}"}

    # Profile & goals
    up = await client.put(
        "/api/v1/profile",
        headers=h_a,
        json={"birth_year": 1990, "sex": "male", "height_cm": 178, "weight_kg": 82, "activity_level": "lightly_active"},
    )
    assert up.status_code == 200
    tgt = await client.get("/api/v1/nutrition/targets", headers=h_a)
    assert tgt.status_code == 200
    assert tgt.json()["data"]["complete"] is True

    # Conditions & allergies
    cond = await client.post(
        "/api/v1/conditions",
        headers=h_a,
        json={"condition_code": "type2_diabetes", "display_name": "Type 2 Diabetes"},
    )
    assert cond.status_code == 201
    cond_id = cond.json()["data"]["id"]

    # Cross-user isolation: User B cannot delete User A's condition
    bad_del = await client.delete(f"/api/v1/conditions/{cond_id}", headers=h_b)
    assert bad_del.status_code == 404

    alg = await client.post(
        "/api/v1/allergies",
        headers=h_a,
        json={"allergen": "peanut", "severity": "severe"},
    )
    assert alg.status_code == 201

    # Foods & deterministic calculation (token required)
    assert (await client.get("/api/v1/foods")).status_code == 401
    assert (await client.get("/api/v1/foods/search?q=Oats")).status_code == 401
    assert (await client.get("/api/v1/foods/categories")).status_code == 401
    assert (await client.get("/api/v1/recipes")).status_code == 401
    assert (await client.get("/api/v1/subscriptions/products")).status_code == 401
    assert (await client.post("/api/v1/nutrition/calculate", json={"items": []})).status_code == 401

    foods = (await client.get("/api/v1/foods/search?q=Oats", headers=h_a)).json()["data"]
    assert len(foods) >= 1
    oats_id = foods[0]["id"]
    calc = await client.post(
        "/api/v1/nutrition/calculate",
        headers=h_a,
        json={"items": [{"food_id": oats_id, "weight_g": 50}]},
    )
    assert calc.status_code == 200
    assert calc.json()["data"]["totals"]["calories_kcal"] == 194.5

    # Upload valid image, reject invalid file
    bad_up = await client.post(
        "/api/v1/uploads",
        headers=h_a,
        files={"file": ("evil.txt", b"not an image", "text/plain")},
    )
    assert bad_up.status_code == 400

    good_up = await client.post(
        "/api/v1/uploads",
        headers=h_a,
        files={"file": ("meal.png", _make_png_bytes(), "image/png")},
    )
    assert good_up.status_code == 201
    img_id = good_up.json()["data"]["image_id"]

    # AI meal scan honestly returns 503 when OpenRouter is not configured
    scan = await client.post("/api/v1/meals/analyze", headers=h_a, json={"image_id": img_id})
    assert scan.status_code == 503
    assert scan.json()["error"]["code"] == "INTEGRATION_NOT_CONFIGURED"

    # Meal diary CRUD & snapshot
    meal = await client.post(
        "/api/v1/meals",
        headers=h_a,
        json={
            "meal_type": "breakfast",
            "title": "Morning Oats",
            "items": [{"food_id": oats_id, "custom_name": "Oats", "quantity_g": 60}],
        },
    )
    assert meal.status_code == 201
    meal_id = meal.json()["data"]["id"]
    assert meal.json()["data"]["nutrition_totals"]["calories_kcal"] == 233.4

    # Cross-user isolation on meal
    assert (await client.get(f"/api/v1/meals/{meal_id}", headers=h_b)).status_code == 404

    # Diet planner respects peanut allergy
    plan = await client.post("/api/v1/diet/generate", headers=h_a, json={"days": 7})
    assert plan.status_code == 201
    titles = {i["title"] for i in plan.json()["data"]["items"]}
    assert "Test Peanut Butter" not in titles
    plan_id = plan.json()["data"]["id"]
    sl = await client.get(f"/api/v1/diet/shopping-list/{plan_id}", headers=h_a)
    assert sl.status_code == 200

    # Assistant urgent safety escalation works deterministically even without OpenRouter key
    conv = await client.post("/api/v1/assistant/conversations", headers=h_a, json={"title": "Help"})
    conv_id = conv.json()["data"]["id"]
    urgent = await client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=h_a,
        json={"content": "I am having chest pain and fainting"},
    )
    assert urgent.status_code == 201
    assert urgent.json()["data"]["safety_escalation"] is True

    # Normal assistant message honestly returns 503 when OpenRouter is not configured
    normal = await client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=h_a,
        json={"content": "Suggest a high-fiber dinner"},
    )
    assert normal.status_code == 503

    # Health records & reports
    glu = await client.post(
        "/api/v1/health/glucose",
        headers=h_a,
        json={"value": 108, "unit": "mg/dL", "context": "fasting"},
    )
    assert glu.status_code == 201
    w = await client.post("/api/v1/health/weight", headers=h_a, json={"weight_kg": 81.5})
    assert w.status_code == 201
    rep = await client.get("/api/v1/reports/weekly", headers=h_a)
    assert rep.status_code == 200
    assert rep.json()["data"]["recorded_meals"] >= 1

    # Subscriptions: verify honestly returns 503 when Google Play is not configured
    ver = await client.post(
        "/api/v1/subscriptions/verify",
        headers=h_a,
        json={"product_id": "premium_monthly", "purchase_token": "fake-token-123456"},
    )
    assert ver.status_code == 503

    # Spoofed RTDN webhook rejected
    bad_wh = await client.post(
        "/api/v1/subscriptions/webhooks/google-play/rtdn",
        headers={"X-RTDN-Token": "wrong-token"},
        json={"message": {"data": "e30=", "messageId": "m1"}},
    )
    assert bad_wh.status_code == 401

    # Data export & deletion request
    exp = await client.get("/api/v1/account/export", headers=h_a)
    assert exp.status_code == 200
    assert exp.json()["data"]["user"]["email"] == "usera@example.com"
    dreq = await client.post("/api/v1/account/deletion-request", headers=h_a, json={"reason": "test"})
    assert dreq.status_code == 202


@pytest.mark.asyncio
async def test_admin_rbac_enforcement(client: AsyncClient):
    normal_auth = await register_and_login(client, "regular@example.com")
    admin_auth = await register_and_login(client, "admin@example.com")
    await grant_role("admin@example.com", "super_admin")

    h_user = {"Authorization": f"Bearer {normal_auth['access_token']}"}
    h_admin = {"Authorization": f"Bearer {admin_auth['access_token']}"}

    # Regular user blocked from admin endpoints
    assert (await client.get("/api/v1/admin/users", headers=h_user)).status_code == 403
    assert (await client.get("/api/v1/admin/ai-providers", headers=h_user)).status_code == 403

    # Super admin allowed
    assert (await client.get("/api/v1/admin/users", headers=h_admin)).status_code == 200
    assert (await client.get("/api/v1/admin/foods", headers=h_admin)).status_code == 200
    assert (await client.get("/api/v1/admin/recipes", headers=h_admin)).status_code == 200
    dashboard_login = await client.post(
        "/api/v1/admin/dashboard/login",
        json={"username": "admin", "password": "StrongPass123!"},
    )
    assert dashboard_login.status_code == 200
    assert "super_admin" in dashboard_login.json()["data"]["user"]["roles"]
    captured_before_admin_reset = len(get_dev_outbox())
    admin_forgot_password = await client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "admin@example.com"},
    )
    assert admin_forgot_password.status_code == 200
    assert len(get_dev_outbox()) == captured_before_admin_reset
    rule = await client.post(
        "/api/v1/admin/nutrition-rules",
        headers=h_admin,
        json={
            "rule_code": "t2d_fiber_min",
            "condition_scope": "type2_diabetes",
            "title": "Minimum fiber target",
            "description": "Encourage high-fiber carbohydrate sources.",
            "rule_definition": {"min_fiber_g": 30},
            "evidence_source": "ADA Standards of Care (draft)",
        },
    )
    assert rule.status_code == 201
    rule_id = rule.json()["data"]["id"]
    assert (await client.post(f"/api/v1/admin/nutrition-rules/{rule_id}/submit-review", headers=h_admin)).status_code == 200
    assert (await client.post(f"/api/v1/admin/nutrition-rules/{rule_id}/approve", headers=h_admin, json={"notes": "Reviewed"})).status_code == 200


def test_no_unintended_public_endpoints():
    """Fail closed: every API route MUST require a Bearer token except auth bootstrap, RTDN webhook, and health probes."""
    from app.main import app

    allowlist = {
        ("GET", "/health/live"),
        ("GET", "/health/ready"),
        ("POST", "/api/v1/auth/register"),
        ("POST", "/api/v1/auth/verify-email"),
        ("POST", "/api/v1/auth/resend-verification"),
        ("POST", "/api/v1/auth/login"),
        ("POST", "/api/v1/auth/refresh"),
        ("POST", "/api/v1/auth/forgot-password"),
        ("POST", "/api/v1/auth/reset-password"),
        ("POST", "/api/v1/admin/dashboard/login"),
        ("POST", "/api/v1/subscriptions/webhooks/google-play/rtdn"),  # protected by X-RTDN-Token
    }
    openapi = app.openapi()
    unprotected = []
    for path, methods in openapi.get("paths", {}).items():
        for method, op in methods.items():
            key = (method.upper(), path)
            if method.lower() not in {"get", "post", "put", "delete", "patch"}:
                continue
            if key in allowlist:
                continue
            if not op.get("security"):
                unprotected.append(key)
    assert unprotected == [], f"Found unintended public endpoints: {unprotected}"

