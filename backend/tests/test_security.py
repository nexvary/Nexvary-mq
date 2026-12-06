from hashlib import sha256
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient

from nexvary_mq.api import VERSION, create_app
from nexvary_mq.security import MAX_ATTEMPTS, SESSION_AGE, SecurityConfig

ORIGIN = "https://mq.example.test"
TOKEN = "test_" + "a" * 43
DIGEST = sha256(TOKEN.encode()).hexdigest()


class ConfigurationTests(TestCase):
    def test_rejects_partial_credentials_and_invalid_origins(self):
        for origin in ("https://mq.example.test/path", "http://mq.example.test", "https://mq.example.test:443"):
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                SecurityConfig(origin, DIGEST)
        with self.assertRaises(ValueError):
            SecurityConfig(ORIGIN)
        with self.assertRaises(ValueError):
            SecurityConfig("http://mq.example.test", DIGEST, local_http=True)


class SecurityTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = await self.enterAsyncContext(
            AsyncClient(
                transport=ASGITransport(app=create_app(SecurityConfig(ORIGIN, DIGEST))),
                base_url=ORIGIN,
            )
        )

    async def login(self, token=TOKEN, origin=ORIGIN):
        headers = {"Authorization": f"Bearer {token}"}
        if origin is not None:
            headers["Origin"] = origin
        return await self.client.post("/api/session", headers=headers)

    async def test_public_runtime_is_minimal_and_protected_route_requires_session(self):
        response = await self.client.get("/api/runtime")
        self.assertEqual(response.json(), {
            "version": VERSION, "api_status": "ok", "operator_access": "configured",
        })
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertIn("frame-ancestors 'none'", response.headers["content-security-policy"])
        self.assertEqual((await self.client.get("/api/operator/runtime")).status_code, 401)
        forged = await self.client.get("/api/session", headers={"Cookie": "__Host-nexvary-session=invalid"})
        self.assertEqual(forged.status_code, 401)

    async def test_cookie_is_secure_and_revoked_on_logout(self):
        response = await self.login()
        self.assertEqual(response.status_code, 204)
        cookie = response.headers["set-cookie"]
        for attribute in ("__Host-nexvary-session=", "HttpOnly", "Secure", "SameSite=strict", "Path=/", "Max-Age=3600"):
            self.assertIn(attribute, cookie)
        self.assertNotIn("Domain", cookie)
        self.assertEqual((await self.client.get("/api/session")).json(), {"role": "operator"})
        self.assertEqual((await self.client.get("/api/operator/runtime")).json(), {"storage": "memory"})
        self.assertEqual((await self.client.delete("/api/session", headers={"Origin": "https://other.test"})).status_code, 403)
        self.assertEqual((await self.client.get("/api/session")).status_code, 200)
        self.assertEqual((await self.client.delete("/api/session", headers={"Origin": ORIGIN})).status_code, 204)
        replay = await self.client.get("/api/session", headers={"Cookie": cookie.split(";")[0]})
        self.assertEqual(replay.status_code, 401)

    async def test_session_rotation_and_expiry(self):
        with patch("nexvary_mq.security.monotonic", return_value=100):
            original = (await self.login()).headers["set-cookie"].split(";")[0]
            self.assertEqual((await self.login()).status_code, 204)
            self.assertEqual((await self.client.get("/api/session", headers={"Cookie": original})).status_code, 401)
        with patch("nexvary_mq.security.monotonic", return_value=100 + SESSION_AGE):
            self.assertEqual((await self.client.get("/api/session")).status_code, 401)

    async def test_login_checks_origin_and_rate_limit(self):
        self.assertEqual((await self.login(origin=None)).status_code, 403)
        self.assertEqual((await self.login(origin="https://other.test")).status_code, 403)
        self.assertEqual((await self.client.get("/api/runtime", headers={"Host": "other.test"})).status_code, 400)
        for _ in range(MAX_ATTEMPTS):
            self.assertEqual((await self.login(token="invalid")).status_code, 401)
        self.assertEqual((await self.login()).status_code, 429)

    async def test_unconfigured_service_has_no_operator_session(self):
        async with AsyncClient(
            transport=ASGITransport(app=create_app(SecurityConfig())),
            base_url=ORIGIN,
        ) as client:
            self.assertEqual((await client.get("/api/runtime")).json()["operator_access"], "unavailable")
            self.assertEqual((await client.post("/api/session")).status_code, 503)
            self.assertEqual((await client.get("/api/operator/runtime")).status_code, 401)
