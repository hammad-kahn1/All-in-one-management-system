import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { Link, useSearchParams } from "react-router-dom";
import { z } from "zod";
import { AuthCard } from "@/components/auth/AuthCard";
import { FormField } from "@/components/auth/FormField";
import { Button } from "@/components/ui/button";
import { ApiError, publicRequest, type ApiMessage } from "@/services/authApi";

const schema = z.object({
  new_password: z.string().max(128).refine((value) => value === "" || value.length >= 12, "Use at least 12 characters."),
  confirm_password: z.string(),
}).refine((value) => value.new_password === value.confirm_password, {
  path: ["confirm_password"], message: "Passwords do not match.",
});
type FormValues = z.infer<typeof schema>;

export function AcceptInvitePage() {
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const [accepted, setAccepted] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const form = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: { new_password: "", confirm_password: "" } });

  const onSubmit = form.handleSubmit(async ({ new_password }) => {
    setFormError(null);
    try {
      await publicRequest<ApiMessage>("/auth/accept-invite", {
        method: "POST",
        body: JSON.stringify({ token, new_password: new_password || null }),
      });
      setAccepted(true);
    } catch (error) {
      setFormError(error instanceof ApiError ? error.message : "This invitation could not be accepted.");
    }
  });

  return <AuthCard title={accepted ? "Invitation accepted" : "Join your organization"} description="Your invitation is secure and can only be used once.">
    {accepted ? <div className="space-y-4"><p role="status" className="text-sm text-muted-foreground">You can now sign in to access the organization.</p><Link to="/login" className="text-sm text-primary hover:underline">Continue to sign in</Link></div> : !token ? <p role="alert" className="text-sm text-destructive">This invitation link is missing its token. Ask your organization administrator to send a new invitation.</p> : <form className="space-y-4" onSubmit={onSubmit}>
      {formError && <p role="alert" className="rounded-md bg-destructive/10 p-3 text-sm text-destructive">{formError}</p>}
      <p className="text-xs leading-5 text-muted-foreground">If this is a new BizFlow account, set a password below. If you already have a verified account, leave the password fields blank.</p>
      <FormField label="Create password (new accounts)" type="password" autoComplete="new-password" {...form.register("new_password")} error={form.formState.errors.new_password?.message} />
      <FormField label="Confirm password" type="password" autoComplete="new-password" {...form.register("confirm_password")} error={form.formState.errors.confirm_password?.message} />
      <Button className="w-full" type="submit" disabled={form.formState.isSubmitting}>{form.formState.isSubmitting ? "Accepting…" : "Accept invitation"}</Button>
    </form>}
  </AuthCard>;
}
