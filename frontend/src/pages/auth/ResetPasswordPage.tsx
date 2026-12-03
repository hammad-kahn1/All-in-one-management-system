import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useSearchParams } from "react-router-dom";
import { z } from "zod";
import { AuthCard } from "@/components/auth/AuthCard";
import { FormField } from "@/components/auth/FormField";
import { Button } from "@/components/ui/button";
import { ApiError, publicRequest, type ApiMessage } from "@/services/authApi";

const schema = z.object({
  password: z.string().min(12, "Use at least 12 characters.").max(128),
  confirm_password: z.string(),
}).refine((value) => value.password === value.confirm_password, {
  path: ["confirm_password"], message: "Passwords do not match.",
});
type FormValues = z.infer<typeof schema>;

export function ResetPasswordPage() {
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const [done, setDone] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<FormValues>({ resolver: zodResolver(schema) });

  const onSubmit = handleSubmit(async ({ password }) => {
    setFormError(null);
    try {
      await publicRequest<ApiMessage>("/auth/reset-password", {
        method: "POST",
        body: JSON.stringify({ token, new_password: password }),
      });
      setDone(true);
    } catch (error) {
      setFormError(error instanceof ApiError ? error.message : "The reset link could not be used.");
    }
  });

  return (
    <AuthCard title="Choose a new password" description="Reset links expire after 30 minutes and can only be used once.">
      {done ? (
        <div role="status" className="space-y-4"><p>Password updated. Sign in with your new password.</p><Link to="/login" className="text-primary hover:underline">Go to sign in</Link></div>
      ) : !token ? (
        <p role="alert" className="text-sm text-destructive">This reset link is missing its token. Request a new link.</p>
      ) : (
        <form className="space-y-4" onSubmit={onSubmit}>
          {formError && <p role="alert" className="text-sm text-destructive">{formError}</p>}
          <FormField label="New password" type="password" autoComplete="new-password" {...register("password")} error={errors.password?.message} />
          <FormField label="Confirm new password" type="password" autoComplete="new-password" {...register("confirm_password")} error={errors.confirm_password?.message} />
          <Button className="w-full" type="submit" disabled={isSubmitting}>{isSubmitting ? "Updating…" : "Reset password"}</Button>
        </form>
      )}
    </AuthCard>
  );
}
