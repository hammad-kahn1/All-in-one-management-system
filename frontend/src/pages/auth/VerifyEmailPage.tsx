import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useSearchParams } from "react-router-dom";
import { z } from "zod";
import { AuthCard } from "@/components/auth/AuthCard";
import { FormField } from "@/components/auth/FormField";
import { Button } from "@/components/ui/button";
import { ApiError, publicRequest, type ApiMessage } from "@/services/authApi";
import { useToast } from "@/components/ui/use-toast";

const emailSchema = z.object({ email: z.string().trim().email("Enter a valid email address.") });
type EmailValues = z.infer<typeof emailSchema>;

export function VerifyEmailPage() {
  const params = useSearchParams();
  const token = params.get("token") ?? "";
  const email = params.get("email") ?? "";
  const [verified, setVerified] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showResendForm, setShowResendForm] = useState(!token);
  const { register, handleSubmit, formState: { errors, isSubmitting }, watch } = useForm<EmailValues>({
    resolver: zodResolver(emailSchema),
    defaultValues: { email },
  });

  const { toast } = useToast();

  async function handleVerify() {
    setError(null);
    try {
      await publicRequest<ApiMessage>("/auth/verify-email", { method: "POST", body: JSON.stringify({ token }) });
      setVerified(true);
      toast({
        title: "Email verified",
        description: "Your account is now active. You can sign in.",
      });
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "This verification link could not be used.");
      toast({
        title: "Verification failed",
        description: setError,
        variant: "destructive",
      });
    }
  }

  const resend = handleSubmit(async (values) => {
    setError(null);
    setNotice(null);
    try {
      const result = await publicRequest<ApiMessage>("/auth/resend-verification", { method: "POST", body: JSON.stringify(values) });
      setNotice(result.message ?? "Verification email sent.");
      toast({
        title: "Verification email sent",
        description: `A new verification link has been sent to ${values.email}`,
      });
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "We could not process that request right now. Try again later.");
      toast({
        title: "Failed to send verification email",
        description: setError,
        variant: "destructive",
      });
    }
  });

  // If we have a valid token, show verification state
  if (token && token.length > 0) {
    return (
      <AuthCard title={verified ? "Email verified" : "Verify your email"} description="Verification links expire after 24 hours. Account activation links use the same page">
{verified ? (
          <div>
            <p>Your account is active. You can now sign in.</p>
            <Link to="/login" className="text-primary hover:underline">Continue to sign in</Link>
          </div>
        ) : (
          <div>
            {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
            <p className="text-sm text-muted-foreground">If this link expired, request another below.</p>
            <Button onClick={handleVerify} className="w-full">Verify email</Button>
          </div>
        )}
      </AuthCard>
)
  }

// No token: show resend form
  // Determine which form to show
  const isResendForm = showResendForm && !!token;
  const isVerificationPage = !showResendForm && !!token;
  
  return (
    <AuthCard title="Verify your email" description="Verification links expire after 24 hours. Account activation links use the same page">
      {isVerificationPage && (
        <p>We couldn't find a valid verification link. <a href="/login" className="text-primary hover:underline">Continue to sign in</a> or <button onClick={() => setShowResendForm(true)}>resend verification email</button>.</p>
      )}
      {isResendForm && (
        <form onSubmit={resend}>
          {notice && <p role="status" className="text-sm text-muted-foreground">{notice}</p>}
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          <FormField label="Email" type="email" autoComplete="email" {...register("email")} error={errors.email?.message} />
          <Button type="submit" disabled={isSubmitting}>{isSubmitting ? "Sending…" : "Resend verification email"}</Button>
        </form>
      )}
    </AuthCard>
  );
}
