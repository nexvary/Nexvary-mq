export type Runtime = { version: string; api_status: "ok"; operator_access: "configured" | "unavailable" };

export class ApiError extends Error {
  constructor(readonly status: number) {
    super(`HTTP ${status}`);
  }
}

export async function request(path: string, options?: RequestInit, timeoutMs = 6000) {
  const response = await fetch(path, {
    ...options,
    credentials: "same-origin",
    cache: "no-store",
    signal: AbortSignal.timeout(timeoutMs),
  });
  if (!response.ok) throw new ApiError(response.status);
  return response;
}

export async function getRuntime(): Promise<Runtime> {
  const response = await request("/api/runtime");
  const data = await response.json();
  if (
    typeof data?.version !== "string" || data.api_status !== "ok" ||
    !["configured", "unavailable"].includes(data.operator_access)
  ) throw new Error("Invalid runtime response");
  return data;
}
