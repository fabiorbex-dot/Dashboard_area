import { useState, type FormEvent } from "react";
import { useAuth } from "../auth/AuthContext";

export function LoginForm() {
  const { login, sessionMessage } = useAuth();
  const [email, setEmail] = useState("admin@example.local");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(email, password);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Accesso non riuscito");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login-wrap">
      <form className="login-card" onSubmit={onSubmit}>
        <h1>Territorio Comunale</h1>
        <p>SAAS predittivo · caso studio Nardò (LE). Accedi per avviare un’analisi.</p>
        {sessionMessage ? <p className="error">{sessionMessage}</p> : null}
        <label htmlFor="email">Email</label>
        <input
          id="email"
          type="email"
          autoComplete="username"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          required
        />
        <label htmlFor="password">Password</label>
        <input
          id="password"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
          minLength={8}
        />
        {error ? <p className="error">{error}</p> : null}
        <button className="btn btn-primary btn-block" type="submit" disabled={busy}>
          {busy ? "Accesso…" : "Entra"}
        </button>
        <p className="note" style={{ marginTop: 12 }}>
          Usa le credenziali bootstrap locali (`BOOTSTRAP_ADMIN_*`). Non inserire segreti in chat.
        </p>
      </form>
    </div>
  );
}
