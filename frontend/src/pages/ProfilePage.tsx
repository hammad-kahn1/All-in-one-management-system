import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { AuthCard } from "@/components/auth/AuthCard";
import { FormField } from "@/components/auth/FormField";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/auth/AuthContext";

const passwordSchema = z.object({
  current_password: z.string().min(1, "Enter your current password."),
  new_password: z.string().min(12, "Use at least 12 characters.").max(128),
  confirm_password: z.string(),
}).refine((value) => value.new_password === value.confirm_password, {
  path: ["confirm_password"], message: "Passwords do not match.",
});
type PasswordForm = z.infer<typeof passwordSchema>;

export function ProfilePage() {
  const { user, request, logout } = useAuth();
  const [notice, setNotice] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const { register, handleSubmit, reset, formState: { errors, isSubmitting } } = useForm<PasswordForm>({ resolver: zodResolver(passwordSchema) });

  const changePassword = handleSubmit(async ({ current_password, new_password }) => {
    setNotice(null);
    setFormError(null);
    try {
      await request("/auth/change-password", {
        method: "POST",
        body: JSON.stringify({ current_password, new_password }),
      });
      reset();
      setNotice("Password updated. Sign in again with your new password.");
      await logout().catch(() => undefined);
    } catch {
      setFormError("We could not change your password. Check your current password and try again.");
    }
  });

  return <AuthCard title="Your profile" description="Account details associated with your BizFlow sign in.">
    <dl className="space-y-3 text-sm">
      <div><dt className="font-medium">Name</dt><dd>{user?.full_name}</dd></div>
      <div><dt className="font-medium">Email</dt><dd>{user?.email}</dd></div>
      <div><dt className="font-medium">Email verified</dt><dd>{user?.is_verified ? "Yes" : "No"}</dd></div>
    </dl>
    <form className="mt-8 space-y-4 border-t pt-6" onSubmit={changePassword}>
      <h2 className="font-semibold">Change password</h2>
      {notice && <p role="status" className="text-sm text-muted-foreground">{notice}</p>}
      {formError && <p role="alert" className="text-sm text-destructive">{formError}</p>}
      <FormField label="Current password" type="password" autoComplete="current-password" {...register("current_password")} error={errors.current_password?.message} />
      <FormField label="New password" type="password" autoComplete="new-password" {...register("new_password")} error={errors.new_password?.message} />
      <FormField label="Confirm new password" type="password" autoComplete="new-password" {...register("confirm_password")} error={errors.confirm_password?.message} />
      <Button type="submit" variant="outline" disabled={isSubmitting}>{isSubmitting ? "Updating…" : "Update password"}</Button>
    </form>
  </AuthCard>;
}
