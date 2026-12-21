import { AuthProvider, useAuth } from "./auth/AuthContext";
import { Dashboard } from "./components/Dashboard";
import { LoginForm } from "./components/LoginForm";

function Gate() {
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div className="login-wrap">
        <p className="note">Caricamento sessione…</p>
      </div>
    );
  }
  return user ? <Dashboard /> : <LoginForm />;
}

export function App() {
  return (
    <AuthProvider>
      <Gate />
    </AuthProvider>
  );
}
