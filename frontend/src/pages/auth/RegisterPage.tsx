import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate } from "react-router-dom";
import { z } from "zod";
import { AuthCard } from "@/components/auth/AuthCard";
import { FormField } from "@/components/auth/FormField";
import { Button } from "@/components/ui/button";
import { ApiError, publicRequest, type ApiMessage } from "@/services/authApi";

const schema = z
  .object({
    full_name: z.string().trim().min(1, "Enter your name.").max(200),
    email: z.string().trim().email("Enter a valid email address."),
    password: z.string().min(12, "Use at least 12 characters.").max(128),
    confirm_password: z.string(),
    organization_name: z.string().trim().min(2).max(200),
    organization_slug: z.string().trim().toLowerCase().regex(/^[a-z0-9]+(?:-[a-z0-9]+)*$/, "Use lowercase letters, numbers, and single hyphens."),
    branch_name: z.string().trim().min(2).max(200),
    branch_code: z.string().trim().regex(/^[A-Za-z0-9_-]{2,40}$/, "Use at least two letters, numbers, underscores, or hyphens."),
  })
  .refine((value) => value.password === value.confirm_password, {
    path: ["confirm_password"],
    message: "Passwords do not match.",
  });
type FormValues = z.infer<typeof schema>;

export function RegisterPage() {
  const navigate = useNavigate();
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { branch_name: "Head Office", branch_code: "HQ" },
  });

  const onSubmit = handleSubmit(async (values) => {
    setFormError(null);
    try {
      await publicRequest<ApiMessage>("/auth/register", {
        method: "POST",
        body: JSON.stringify({
          full_name: values.full_name,
          email: values.email,
          password: values.password,
          organization_name: values.organization_name,
          organization_slug: values.organization_slug,
          branch_name: values.branch_name,
          branch_code: values.branch_code,
        }),
      });
      navigate(`/verify-email?email=${encodeURIComponent(values.email)}`, { replace: true });
    } catch (error) {
      setFormError(error instanceof ApiError ? error.message : "Unable to create your account. Try again.");
    }
  });

  return (
    <AuthCard title="Create your BizFlow account" description="Set up your owner account and first organization. Email verification is required before sign in.">
      <form className="space-y-4" onSubmit={onSubmit}>
        {formError && <p role="alert" className="rounded-md bg-destructive/10 p-3 text-sm text-destructive">{formError}</p>}
        <FormField label="Your name" autoComplete="name" {...register("full_name")} error={errors.full_name?.message} />
        <FormField label="Work email" type="email" autoComplete="email" {...register("email")} error={errors.email?.message} />
        <FormField label="Password" type="password" autoComplete="new-password" {...register("password")} error={errors.password?.message} />
        <FormField label="Confirm password" type="password" autoComplete="new-password" {...register("confirm_password")} error={errors.confirm_password?.message} />
        <div className="border-t pt-4">
          <h2 className="mb-4 text-base font-medium">Organization</h2>
          <div className="space-y-4">
            <FormField label="Organization name" {...register("organization_name")} error={errors.organization_name?.message} />
            <FormField label="Organization URL slug" autoComplete="organization" {...register("organization_slug")} error={errors.organization_slug?.message} />
            <div className="grid gap-4 sm:grid-cols-2">
              <FormField label="First branch" {...register("branch_name")} error={errors.branch_name?.message} />
              <FormField label="Branch code" {...register("branch_code")} error={errors.branch_code?.message} />
            </div>
          </div>
        </div>
        <Button className="w-full" type="submit" disabled={isSubmitting}>
          {isSubmitting ? "Creating account…" : "Create account"}
        </Button>
      </form>
      <p className="mt-6 text-center text-sm text-muted-foreground">
        Already registered? <Link className="text-primary hover:underline" to="/login">Sign in</Link>
      </p>
    </AuthCard>
  );
}
