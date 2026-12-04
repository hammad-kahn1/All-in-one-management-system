import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useSearchParams } from "react-router-dom";
import { z } from "zod";
import { AuthCard } from "@/components/auth/AuthCard";
import { FormField } from "@/components/auth/FormField";
import { Button } from "@/components/ui/button";
import { ApiError, publicRequest, type ApiMessage } from "@/services/authApi";

const emailSchema = z.object({ email: z.string().trim().email("Enter a valid email address.") });
type EmailValues = z.infer<typeof emailSchema>;

export function VerifyEmailPage() {
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const [verified, setVerified] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<EmailValues>({
    resolver: zodResolver(emailSchema),
    defaultValues: { email: params.get("email") ?? "" },
  });

  async function verify() {
    setError(null);
    try {
      await publicRequest<ApiMessage>("/auth/verify-email", { method: "POST", body: JSON.stringify({ token }) });
      setVerified(true);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "This verification link could not be used.");
    }
  }

  const resend = handleSubmit(async (values) => {
    setError(null);
    setNotice(null);
    try {
      const result = await publicRequest<ApiMessage>("/auth/resend-verification", { method: "POST", body: JSON.stringify(values) });
      setNotice(result.message);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "We could not process that request right now. Try again later.");
    }
  });

  return (
    <AuthCard title={verified ? "Email verified" : "Verify your email"} description="Verification links expire after 24 hours. Account activation links use the same page.">
      {verified ? (
        <div role="status" className="space-y-4"><p>Your account is active. You can now sign in.</p><Link to="/login" className="text-primary hover:underline">Continue to sign in</Link></div>
      ) : token ? (
        <div className="space-y-4">
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          <Button className="w-full" onClick={() => void verify()}>Verify email</Button>
          <p className="text-sm text-muted-foreground">If this link expired, request another below.</p>
          <form className="space-y-3 border-t pt-4" onSubmit={resend}>
            <FormField label="Email" type="email" autoComplete="email" {...register("email")} error={errors.email?.message} />
            <Button variant="outline" type="submit" disabled={isSubmitting}>{isSubmitting ? "Sending…" : "Resend verification email"}</Button>
            {notice && <p role="status" className="text-sm text-muted-foreground">{notice}</p>}
          </form>
        </div>
      ) : (
        <form className="space-y-4" onSubmit={resend}>
          {notice && <p role="status" className="text-sm text-muted-foreground">{notice}</p>}
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          <FormField label="Email" type="email" autoComplete="email" {...register("email")} error={errors.email?.message} />
          <Button className="w-full" type="submit" disabled={isSubmitting}>{isSubmitting ? "Sending…" : "Send verification email"}</Button>
        </form>
      )}
    </AuthCard>
  );
}
