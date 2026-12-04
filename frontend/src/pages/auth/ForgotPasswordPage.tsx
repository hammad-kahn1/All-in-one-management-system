import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link } from "react-router-dom";
import { z } from "zod";
import { AuthCard } from "@/components/auth/AuthCard";
import { FormField } from "@/components/auth/FormField";
import { Button } from "@/components/ui/button";
import { ApiError, publicRequest, type ApiMessage } from "@/services/authApi";

const schema = z.object({ email: z.string().trim().email("Enter a valid email address.") });
type FormValues = z.infer<typeof schema>;

export function ForgotPasswordPage() {
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<FormValues>({ resolver: zodResolver(schema) });

  const onSubmit = handleSubmit(async (values) => {
    setError(null);
    try {
      await publicRequest<ApiMessage>("/auth/forgot-password", { method: "POST", body: JSON.stringify(values) });
      setSent(true);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "We could not process that request right now. Try again later.");
    }
  });

  return (
    <AuthCard title="Reset your password" description="Enter your account email. If it matches an account, we’ll send reset instructions.">
      {sent ? (
        <p role="status" className="rounded-md bg-muted p-4 text-sm">If an account matches that address, password reset instructions will be sent.</p>
      ) : (
        <form className="space-y-4" onSubmit={onSubmit}>
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          <FormField label="Email" type="email" autoComplete="email" {...register("email")} error={errors.email?.message} />
          <Button className="w-full" type="submit" disabled={isSubmitting}>{isSubmitting ? "Sending…" : "Send reset instructions"}</Button>
        </form>
      )}
      <p className="mt-6 text-center text-sm"><Link to="/login" className="text-primary hover:underline">Back to sign in</Link></p>
    </AuthCard>
  );
}
