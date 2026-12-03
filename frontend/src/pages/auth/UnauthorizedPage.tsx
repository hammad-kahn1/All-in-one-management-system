import { Link } from "react-router-dom";
import { AuthCard } from "@/components/auth/AuthCard";

export function UnauthorizedPage() {
  return <AuthCard title="Access unavailable" description="Your account does not have permission to open this page.">
    <Link className="text-sm text-primary hover:underline" to="/">Return to home</Link>
  </AuthCard>;
}
