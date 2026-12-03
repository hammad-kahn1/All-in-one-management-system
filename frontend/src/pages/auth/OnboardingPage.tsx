import { Link } from "react-router-dom";
import { AuthCard } from "@/components/auth/AuthCard";

export function OnboardingPage() {
  return <AuthCard title="Set up your organization" description="Create your owner account and first branch to begin onboarding.">
    <p className="text-sm text-muted-foreground">Organization setup is part of account registration.</p>
    <Link className="mt-5 inline-block text-sm text-primary hover:underline" to="/register">Continue to registration</Link>
  </AuthCard>;
}
