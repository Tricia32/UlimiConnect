import { describe, expect, it } from "vitest";
import { api, ApiError, tokens } from "../api/client";
import { mockFetch } from "./fetchMock";

describe("API client", () => {
  it("sends the bearer token and parses JSON", async () => {
    tokens.set("access-1", "refresh-1");
    const { calls } = mockFetch({ "GET /operations/me/": { body: { access: "admin" } } });
    await expect(api.get("/operations/me/")).resolves.toEqual({ access: "admin" });
    expect(calls[0].headers.Authorization).toBe("Bearer access-1");
  });

  it("turns the API error envelope into an ApiError with field errors", async () => {
    mockFetch({
      "POST /operations/deliveries/": {
        status: 400,
        body: { error: { code: "VALIDATION_ERROR", message: "Validation failed", details: { quantity: ["Ensure this value is greater than or equal to 0.01."] }, request_id: "req-9" } },
      },
    });
    const error = (await api.post("/operations/deliveries/", {}).catch((e: unknown) => e)) as ApiError;
    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(400);
    expect(error.requestId).toBe("req-9");
    expect(error.fieldErrors.quantity).toMatch(/greater than/);
  });

  it("reads the flat password-change error", async () => {
    tokens.set("a", "r");
    mockFetch({ "GET /operations/me/": { status: 403, body: { error: "password_change_required", message: "You must change your password before continuing." } } });
    const error = (await api.get("/operations/me/").catch((e: unknown) => e)) as ApiError;
    expect(error.code).toBe("password_change_required");
  });

  it("refreshes an expired access token once and retries", async () => {
    tokens.set("old", "refresh-1");
    let first = true;
    const { calls } = mockFetch({
      "GET /operations/dashboard/": () => {
        if (first) {
          first = false;
          return { status: 401, body: { error: { code: "AUTHENTICATION_REQUIRED", message: "expired" } } };
        }
        return { body: { ok: true } };
      },
      "POST /auth/token/refresh/": { body: { access: "new", refresh: "refresh-2" } },
    });
    await expect(api.get("/operations/dashboard/")).resolves.toEqual({ ok: true });
    expect(tokens.access).toBe("new");
    expect(tokens.refresh).toBe("refresh-2");
    expect(calls[calls.length - 1].headers.Authorization).toBe("Bearer new");
  });

  it("clears tokens when refresh fails", async () => {
    tokens.set("old", "bad");
    mockFetch({
      "GET /operations/dashboard/": { status: 401, body: { error: { code: "AUTHENTICATION_REQUIRED", message: "expired" } } },
      "POST /auth/token/refresh/": { status: 401, body: { detail: "Token is invalid" } },
    });
    await expect(api.get("/operations/dashboard/")).rejects.toMatchObject({ status: 401 });
    expect(tokens.access).toBeNull();
  });

  it("reports a network failure plainly", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    await expect(api.get("/operations/me/")).rejects.toMatchObject({ status: 0, message: expect.stringMatching(/Cannot reach the server/) });
  });
});
