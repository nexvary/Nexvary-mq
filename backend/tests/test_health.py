from unittest import IsolatedAsyncioTestCase

from httpx import ASGITransport, AsyncClient

from nexvary_mq.api import app


class HealthTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = await self.enterAsyncContext(
            AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        )

    async def test_health_exposes_only_liveness(self):
        response = await self.client.get("/healthz")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    async def test_health_is_documented(self):
        response = await self.client.get("/openapi.json")

        self.assertEqual(response.status_code, 200)
        self.assertIn("200", response.json()["paths"]["/healthz"]["get"]["responses"])
