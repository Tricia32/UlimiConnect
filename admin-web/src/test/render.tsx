import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "../auth/AuthContext";
import { tokens } from "../api/client";

/** Render inside the real AuthProvider with a signed-in token; /operations/me/ must be mocked. */
export function renderSignedIn(ui: ReactElement, { route = "/", path = "*" }: { route?: string; path?: string } = {}) {
  tokens.set("test-access", "test-refresh");
  return render(
    <MemoryRouter initialEntries={[route]}>
      <AuthProvider>
        <Routes>
          <Route path={path} element={<Gate>{ui}</Gate>} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  );
}

function Gate({ children }: { children: ReactElement }) {
  const { state } = useAuth();
  return state.status === "signed-in" ? children : <p>auth: {state.status}</p>;
}
