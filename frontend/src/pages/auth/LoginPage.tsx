import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useState } from "react";
import { AuthCard } from "@/components/auth/AuthCard";
import { FormField } from "@/components/auth/FormField";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/services/authApi";
import { useAuth } from "@/auth/AuthContext";

const schema = z.object({
  email: z.string().email("Enter a valid email address."),
  password: z.string().min(1, "Enter your password."),
});
type FormValues = z.infer<typeof schema>;

export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({ resolver: zodResolver(schema) });

  const onSubmit = handleSubmit(async (values) => {
    setFormError(null);
    try {
      await login(values);
      const from = (location.state as { from?: string } | null)?.from;
      navigate(from ?? "/app", { replace: true });
    } catch (error) {
      setFormError(error instanceof ApiError ? error.message : "Unable to sign in. Try again.");
    }
  });

  return (
    <AuthCard title="Sign in" description="Use your BizFlow account to continue.">
      <form className="space-y-4" onSubmit={onSubmit}>
        {formError && <p role="alert" className="rounded-md bg-destructive/10 p-3 text-sm text-destructive">{formError}</p>}
        <FormField label="Email" type="email" autoComplete="email" {...register("email")} error={errors.email?.message} />
        <FormField label="Password" type="password" autoComplete="current-password" {...register("password")} error={errors.password?.message} />
        <div className="flex justify-end">
          <Link className="text-sm text-primary underline-offset-4 hover:underline" to="/forgot-password">Forgot password?</Link>
        </div>
        <Button className="w-full" type="submit" disabled={isSubmitting}>
          {isSubmitting ? "Signing in…" : "Sign in"}
        </Button>
      </form>
      <p className="mt-6 text-center text-sm text-muted-foreground">
        New to BizFlow? <Link className="text-primary hover:underline" to="/register">Create an account</Link>
      </p>
    </AuthCard>
  );
}
