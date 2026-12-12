import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth/AuthContext";
import Layout from "./components/Layout";
import { Spinner } from "./components/ui";
import LoginPage from "./pages/LoginPage";
import DashboardPage from "./pages/DashboardPage";
import DeliveriesPage from "./pages/DeliveriesPage";

// Less-used screens load on demand to keep the first download small.
const DeliveryDetailPage = lazy(() => import("./pages/DeliveryDetailPage"));
const NewDeliveryPage = lazy(() => import("./pages/NewDeliveryPage"));
const FarmersPage = lazy(() => import("./pages/FarmersPage"));
const BuyersPage = lazy(() => import("./pages/BuyersPage"));
const TransportersPage = lazy(() => import("./pages/TransportersPage"));
const DriversPage = lazy(() => import("./pages/DriversPage"));
const OfficersPage = lazy(() => import("./pages/OfficersPage"));
const IntegrationStatusPage = lazy(() => import("./pages/IntegrationStatusPage"));

export default function App() {
  const { state } = useAuth();
  if (state.status === "loading") return <main className="centered"><Spinner label="Checking your session" /></main>;
  if (state.status !== "signed-in") return <LoginPage />;
  if (!state.me.access) return <NoAccess />;

  const admin = state.me.access === "admin";
  return (
    <Layout>
      <Suspense fallback={<Spinner />}>
        <Routes>
          <Route path="/" element={<DashboardPage />} />
          <Route path="/deliveries" element={<DeliveriesPage />} />
          <Route path="/deliveries/new" element={<NewDeliveryPage />} />
          <Route path="/deliveries/:id" element={<DeliveryDetailPage />} />
          <Route path="/farmers" element={<FarmersPage />} />
          <Route path="/buyers" element={<BuyersPage />} />
          <Route path="/transporters" element={<TransportersPage />} />
          <Route path="/drivers" element={<DriversPage />} />
          {admin && <Route path="/officers" element={<OfficersPage />} />}
          <Route path="/integration-status" element={<IntegrationStatusPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
    </Layout>
  );
}

function NoAccess() {
  const { signOut, state } = useAuth();
  const name = state.status === "signed-in" ? state.me.user.full_name : "";
  return (
    <main className="centered">
      <div className="card narrow">
        <img src="/logo.svg" alt="Ulimi Connect" className="login-logo" />
        <h1>No access to operations</h1>
        <p>
          {name}, your account is signed in but is not authorised for the operations workspace. System administrators have access;
          extension officers need an administrator to grant it.
        </p>
        <button type="button" className="btn btn-primary" onClick={() => void signOut()}>Sign out</button>
      </div>
    </main>
  );
}
