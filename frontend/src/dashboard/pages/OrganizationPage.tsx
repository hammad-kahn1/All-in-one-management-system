import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { zodResolver } from "@hookform/resolvers/zod";
import { Building2, CheckCircle2, Globe2, Save } from "lucide-react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/auth/FormField";
import { FormError, PageHeader, Panel } from "@/dashboard/components/AdminUI";
import { useAuth } from "@/auth/AuthContext";
import { useWorkspace } from "@/dashboard/WorkspaceContext";
import type { Organization } from "@/services/adminApi";

const schema = z.object({
  name: z.string().trim().min(2).max(200),
  email: z.union([z.string().trim().email(), z.literal("")]),
  phone: z.string().max(40),
  address: z.string().max(500),
  logo_url: z.union([z.string().trim().url("Enter a valid https URL."), z.literal("")]),
  currency: z.string().trim().length(3, "Use a 3-letter currency code."),
  timezone: z.string().trim().min(1).max(64),
});
type FormValues = z.infer<typeof schema>;

export function OrganizationPage() {
  const { request } = useAuth();
  const { organizationId } = useWorkspace();
  const queryClient = useQueryClient();
  const [saved, setSaved] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const organization = useQuery({
    queryKey: ["organization", organizationId, "settings"],
    queryFn: () => request<Organization>(`/organizations/${organizationId}/settings`),
    enabled: Boolean(organizationId),
  });
  const form = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: { name: "", email: "", phone: "", address: "", logo_url: "", currency: "USD", timezone: "UTC" } });
  useEffect(() => {
    if (organization.data) form.reset({
      name: organization.data.name,
      email: organization.data.email ?? "",
      phone: organization.data.phone ?? "",
      address: organization.data.address ?? "",
      logo_url: organization.data.logo_url ?? "",
      currency: organization.data.currency,
      timezone: organization.data.timezone,
    });
  }, [form, organization.data]);

  const save = useMutation({
    mutationFn: (values: FormValues) => request<Organization>(`/organizations/${organizationId}/settings`, {
      method: "PATCH",
      body: JSON.stringify({ ...values, email: values.email || null, phone: values.phone || null, address: values.address || null, logo_url: values.logo_url || null, currency: values.currency.toUpperCase() }),
    }),
    onSuccess: async (value) => {
      queryClient.setQueryData(["organization", organizationId, "settings"], value);
      await queryClient.invalidateQueries({ queryKey: ["auth", "me"] });
      setSaved(true);
      setFormError(null);
      window.setTimeout(() => setSaved(false), 2400);
    },
    onError: (error) => setFormError(error instanceof Error ? error.message : "Organization details could not be saved."),
  });

  if (organization.isLoading) return <div className="h-64 animate-pulse rounded-xl border bg-card" />;
  if (organization.error || !organization.data) return <FormError>{organization.error instanceof Error ? organization.error.message : "Organization could not be loaded."}</FormError>;

  return <div className="space-y-6">
    <PageHeader eyebrow="Settings" title="Organization profile" description="Manage the identity and contact details shown across your workspace." actions={<span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-500/10 px-3 py-1.5 text-[10px] font-semibold text-emerald-700 dark:text-emerald-300"><CheckCircle2 className="size-3.5" />{organization.data.is_active ? "Active organization" : "Inactive organization"}</span>} />
    <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_300px]">
      <Panel title="Business details" description="Your organization slug is fixed after registration.">
        <form className="space-y-5 p-5" onSubmit={form.handleSubmit((values) => { setFormError(null); save.mutate(values); })}>
          {formError && <FormError>{formError}</FormError>}
          <div className="grid gap-4 sm:grid-cols-2">
            <FormField label="Organization name" {...form.register("name")} error={form.formState.errors.name?.message} />
            <div><label className="mb-1.5 block text-xs font-medium">Organization slug</label><div className="flex h-10 items-center rounded-lg border bg-muted/40 px-3 text-xs text-muted-foreground">{organization.data.slug}</div></div>
            <FormField label="Business email" type="email" autoComplete="email" {...form.register("email")} error={form.formState.errors.email?.message} />
            <FormField label="Phone" type="tel" autoComplete="tel" {...form.register("phone")} error={form.formState.errors.phone?.message} />
          </div>
          <div><label htmlFor="org-address" className="mb-1.5 block text-xs font-medium">Business address</label><textarea id="org-address" rows={3} maxLength={500} className="w-full rounded-lg border bg-background px-3 py-2 text-xs outline-none focus-visible:ring-2 focus-visible:ring-ring" {...form.register("address")} /></div>
          <FormField label="Logo image URL" type="url" placeholder="https://example.com/logo.png" {...form.register("logo_url")} error={form.formState.errors.logo_url?.message} />
          <p className="-mt-3 text-[10px] text-muted-foreground">Upload storage is not configured. Provide a publicly accessible HTTPS image URL.</p>
          <div className="grid gap-4 sm:grid-cols-2">
            <FormField label="Currency code" maxLength={3} className="uppercase" {...form.register("currency")} error={form.formState.errors.currency?.message} />
            <FormField label="IANA time zone" placeholder="Asia/Karachi" {...form.register("timezone")} error={form.formState.errors.timezone?.message} />
          </div>
          <div className="flex items-center justify-between border-t pt-4"><p className="text-[10px] text-muted-foreground">Created {new Date(organization.data.created_at).toLocaleDateString()}</p><Button type="submit" disabled={save.isPending}><Save className="size-4" />{save.isPending ? "Saving…" : saved ? "Saved" : "Save changes"}</Button></div>
        </form>
      </Panel>
      <div className="space-y-4">
        <Panel className="overflow-hidden">
          <div className="flex min-h-48 flex-col items-center justify-center bg-gradient-to-br from-primary/10 via-card to-accent/60 p-6 text-center">
            {organization.data.logo_url ? <img src={organization.data.logo_url} alt={`${organization.data.name} logo`} className="mb-4 size-16 rounded-2xl border bg-card object-contain p-2" onError={(event) => { event.currentTarget.style.display = "none"; }} /> : <span className="mb-4 flex size-16 items-center justify-center rounded-2xl bg-primary text-primary-foreground shadow-lg"><Building2 className="size-8" /></span>}
            <p className="max-w-full truncate text-sm font-semibold">{organization.data.name}</p>
            <p className="mt-1 text-[10px] text-muted-foreground">{organization.data.slug}</p>
          </div>
        </Panel>
        <div className="rounded-xl border bg-card p-4 shadow-sm"><div className="flex items-center gap-2 text-primary"><Globe2 className="size-4" /><p className="text-xs font-semibold">Regional defaults</p></div><p className="mt-3 text-xs text-muted-foreground">{organization.data.currency} · {organization.data.timezone}</p><p className="mt-2 text-[10px] leading-4 text-muted-foreground">Currency and time zone are stored as organization preferences. Financial conversions are not active.</p></div>
      </div>
    </div>
  </div>;
}
