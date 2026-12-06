import { createHash, randomBytes } from "node:crypto";
import { defineConfig } from "@playwright/test";

const origin = "http://127.0.0.1:3819";
process.env.MQ_E2E_TOKEN ??= randomBytes(32).toString("base64url");

export default defineConfig({
  testDir: "./tests",
  workers: 1,
  reporter: "list",
  use: {
    baseURL: origin,
    launchOptions: { executablePath: process.env.MQ_CHROMIUM_PATH },
  },
  webServer: {
    cwd: "..",
    command: "uv run --locked uvicorn nexvary_mq.api:app --host 127.0.0.1 --port 3819",
    url: `${origin}/healthz`,
    env: {
      NEXVARY_ORIGIN: origin,
      NEXVARY_LOCAL_HTTP: "1",
      NEXVARY_OPERATOR_TOKEN_SHA256: createHash("sha256").update(process.env.MQ_E2E_TOKEN).digest("hex"),
    },
  },
});
