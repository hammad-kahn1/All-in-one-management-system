import { Outlet } from "react-router-dom";
import { Link } from "react-router-dom";
import { useAuth } from "@/auth/AuthContext";
import { Button } from "@/components/ui/button";

export function RootLayout() {
  const { user, isAuthenticated, logout } = useAuth();
  return (
    <div className="min-h-svh bg-background text-foreground">
      <header className="border-b border-border px-6 py-4">
        <div className="mx-auto flex max-w-6xl items-center justify-between">
          <Link to="/" className="text-sm font-semibold tracking-wide">BizFlow ERP</Link>
          <nav className="flex items-center gap-3 text-sm">
            {isAuthenticated ? <>
              <span className="hidden text-muted-foreground sm:inline">{user?.full_name}</span>
              <Link to="/app">Dashboard</Link>
              <Link to="/profile">Profile</Link>
              <Button variant="outline" size="sm" onClick={() => void logout()}>Sign out</Button>
            </> : <>
              <Link to="/login">Sign in</Link>
              <Link to="/register">Create account</Link>
            </>}
          </nav>
        </div>
      </header>
      <main className="mx-auto w-full max-w-6xl px-6 py-10">
        <Outlet />
      </main>
    </div>
  );
}
