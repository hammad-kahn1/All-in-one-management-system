import { Navigate } from "react-router-dom";
import { useAuth } from "@/auth/AuthContext";

export function HomePage() {
  const { user, isLoading, isAuthenticated } = useAuth();
  if (isLoading) return <p className="text-sm text-muted-foreground">Loading your account…</p>;
  if (isAuthenticated && user) return <Navigate to="/app" replace />;
  return (
    <section className="space-y-3">
      <p className="text-sm font-medium text-muted-foreground">Project setup</p>
      <h1 className="text-3xl font-semibold tracking-tight">BizFlow ERP is ready to build.</h1>
      <p className="max-w-2xl text-muted-foreground">
        Sign in to access your organization or create an account to set up a business.
      </p>
    </section>
  );
}
