import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import App from "../App";
import { tokens } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { ADMIN_ME, mockFetch } from "./fetchMock";

function renderApp() {
  return render(
    <MemoryRouter>
      <AuthProvider>
        <App />
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe("sign-in", () => {
  it("signs in with password then one-time code, then opens the dashboard", async () => {
    const { calls } = mockFetch({
      "POST /auth/otp/request/": { body: { detail: "OTP sent successfully." } },
      "POST /auth/otp/verify/": { body: { access: "A", refresh: "R", user: {} } },
      "GET /operations/me/": { body: ADMIN_ME },
      "GET /operations/dashboard/": {
        body: { counts: { requested: 2, assigned: 1, collected: 0, in_transit: 0, in_progress: 1, completed: 4, cancelled: 0, total: 7, needs_attention: 0 }, collections_today: 1, attention: [], generated_at: "2026-12-12T10:00:00Z" },
      },
    });
    const user = userEvent.setup();
    renderApp();

    await user.type(screen.getByLabelText(/email or phone/i), "admin.demo@ulimiconnect.local");
    await user.type(screen.getByLabelText(/^password/i), "secret-pass");
    await user.click(screen.getByRole("button", { name: /continue/i }));
    expect(calls.find((c) => c.path === "/auth/otp/request/")?.body).toEqual({ identifier: "admin.demo@ulimiconnect.local", password: "secret-pass" });

    await user.type(await screen.findByLabelText(/verification code/i), "123456");
    await user.click(screen.getByRole("button", { name: /sign in/i }));

    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(tokens.access).toBe("A");
    expect(screen.getByText("Nothing needs attention right now.")).toBeInTheDocument();
  });

  it("shows the API's message when the password is wrong", async () => {
    mockFetch({ "POST /auth/otp/request/": { status: 401, body: { error: { code: "AUTHENTICATION_REQUIRED", message: "Invalid credentials." } } } });
    const user = userEvent.setup();
    renderApp();
    await user.type(screen.getByLabelText(/email or phone/i), "x@example.com");
    await user.type(screen.getByLabelText(/^password/i), "wrong");
    await user.click(screen.getByRole("button", { name: /continue/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid credentials.");
  });

  it("tells signed-in users without operations access that they have none", async () => {
    tokens.set("A", "R");
    mockFetch({ "GET /operations/me/": { body: { ...ADMIN_ME, access: null, user: { ...ADMIN_ME.user, role: "buyer" } } } });
    renderApp();
    expect(await screen.findByRole("heading", { name: /no access to operations/i })).toBeInTheDocument();
  });

  it("asks for a new password when the account still has a temporary one", async () => {
    tokens.set("A", "R");
    mockFetch({ "GET /operations/me/": { status: 403, body: { error: "password_change_required", message: "Change it." } } });
    renderApp();
    await waitFor(() => expect(screen.getByRole("heading", { name: /set a new password/i })).toBeInTheDocument());
  });
});
