import { useState, type FormEvent } from "react";
import { ApiError } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { ErrorMessage, TextInput } from "../components/ui";

/** Staff sign-in: password, then the one-time code the API sends (by email for staff). */
export default function LoginPage() {
  const { state, requestCode, verifyCode, changePassword } = useAuth();
  const [step, setStep] = useState<"password" | "code">("password");
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [otp, setOtp] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error>();

  if (state.status === "password-change") return <ChangePassword onSubmit={changePassword} />;

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      if (step === "password") {
        await requestCode(identifier.trim(), password);
        setStep("code");
      } else {
        await verifyCode(identifier.trim(), otp.trim());
      }
    } catch (err) {
      setError(err as Error);
    } finally {
      setBusy(false);
    }
  }

  const notice = state.status === "signed-out" ? state.notice : undefined;
  return (
    <main className="auth">
      <section className="auth-brand" aria-hidden="true">
        <img src="/logo-on-dark.svg" alt="" className="auth-brand-logo" width={210} height={57} />
        <div className="auth-brand-copy">
          <p className="auth-brand-eyebrow">Operations workspace</p>
          <p className="auth-brand-title">From the field to the market, on time and kept cool.</p>
          <p className="auth-brand-sub">Coordinate collections, drivers and cold-chain deliveries for farmers across Zambia.</p>
        </div>
      </section>
      <div className="auth-panel">
      <form className="auth-form" onSubmit={submit} noValidate>
        <img src="/logo.svg" alt="Ulimi Connect" className="login-logo" width={200} height={48} />
        <h1>Operations sign-in</h1>
        <p className="muted">For system administrators and authorised extension officers.</p>
        {notice && !error && <div className="notice notice-info" role="status">{notice}</div>}
        <ErrorMessage error={error} />
        {step === "password" ? (
          <>
            <TextInput
              label="Email or phone number"
              autoComplete="username"
              value={identifier}
              onChange={(e) => setIdentifier(e.target.value)}
              required
            />
            <TextInput
              label="Password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
            <button className="btn btn-primary" type="submit" disabled={busy || !identifier || !password}>
              {busy ? "Checking…" : "Continue"}
            </button>
          </>
        ) : (
          <>
            <div className="notice notice-info" role="status">
              We sent a 6-digit code to the email or phone registered for {identifier}.
            </div>
            <TextInput
              autoFocus
              label="Verification code"
              inputMode="numeric"
              autoComplete="one-time-code"
              pattern="[0-9]{6}"
              maxLength={6}
              value={otp}
              onChange={(e) => setOtp(e.target.value.replace(/\D/g, ""))}
              required
            />
            <div className="actions">
              <button className="btn btn-primary" type="submit" disabled={busy || otp.length !== 6}>
                {busy ? "Verifying…" : "Sign in"}
              </button>
              <button type="button" className="btn btn-ghost" onClick={() => { setStep("password"); setOtp(""); setError(undefined); }}>
                Back
              </button>
            </div>
          </>
        )}
      </form>
      </div>
    </main>
  );
}

function ChangePassword({ onSubmit }: { onSubmit: (current: string, next: string, confirm: string) => Promise<void> }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error>();
  const fieldErrors = error instanceof ApiError ? error.fieldErrors : {};

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      await onSubmit(current, next, confirm);
    } catch (err) {
      setError(err as Error);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="centered">
      <form className="card narrow" onSubmit={submit} noValidate>
        <h1>Set a new password</h1>
        <p>Your account was created with a temporary password. Choose your own before continuing.</p>
        <ErrorMessage error={error} />
        <TextInput label="Temporary password" type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} error={fieldErrors.current_password} required />
        <TextInput label="New password" type="password" autoComplete="new-password" hint="At least 8 characters, not only numbers." value={next} onChange={(e) => setNext(e.target.value)} error={fieldErrors.new_password} required />
        <TextInput label="Confirm new password" type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} error={fieldErrors.confirm_password} required />
        <button className="btn btn-primary" type="submit" disabled={busy || !current || !next || !confirm}>
          {busy ? "Saving…" : "Save password"}
        </button>
      </form>
    </main>
  );
}
