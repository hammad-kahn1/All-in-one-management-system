import { useEffect } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { zodResolver } from "@hookform/resolvers/zod";
import { ArrowLeft, Save } from "lucide-react";
import { useForm } from "react-hook-form";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/auth/FormField";
import { FormError, FormLabel, PageHeader, Panel } from "@/dashboard/components/AdminUI";
import { useAuth } from "@/auth/AuthContext";
import { useWorkspace } from "@/dashboard/WorkspaceContext";
import type { CRMCategory, CRMKind, CRMRecord } from "@/services/crmApi";
import { customerProfileSchema, supplierProfileSchema, type CRMProfileFormValues } from "@/crm/validation";
type FormValues = CRMProfileFormValues;
const blank: FormValues = { customer_type: "company", full_name: "", company_name: "", contact_person: "", email: "", phone: "", alternative_phone: "", tax_identification_number: "", website: "", category_id: "", credit_limit: "0", currency: "USD", payment_terms: "", status: "active", notes: "" };

export function CRMFormPage({ kind }: { kind: CRMKind }) {
  const { recordId } = useParams();
  const { request } = useAuth();
  const { organizationId } = useWorkspace();
  const navigate = useNavigate();
  const client = useQueryClient();
  const base = `/${kind}`;
  const categoryQuery = useQuery({ queryKey: ["crm", kind, "categories", organizationId], queryFn: () => request<CRMCategory[]>(`${base}/categories?organization_id=${organizationId}`), enabled: Boolean(organizationId) });
  const recordQuery = useQuery({ queryKey: ["crm", kind, organizationId, recordId], queryFn: () => request<CRMRecord>(`${base}/${recordId}?organization_id=${organizationId}`), enabled: Boolean(organizationId && recordId) });
  const form = useForm<FormValues>({ resolver: zodResolver(kind === "customers" ? customerProfileSchema : supplierProfileSchema), defaultValues: blank });
  useEffect(() => {
    if (!recordQuery.data) return;
    const record = recordQuery.data;
    form.reset({ ...blank, customer_type: record.customer_type ?? "company", full_name: record.full_name ?? "", company_name: record.company_name ?? "", contact_person: record.contact_person ?? "", email: record.email ?? "", phone: record.phone ?? "", alternative_phone: record.alternative_phone ?? "", tax_identification_number: record.tax_identification_number ?? "", website: record.website ?? "", category_id: record.category_id ?? "", credit_limit: String(record.credit_limit ?? 0), currency: record.currency, payment_terms: record.payment_terms ?? "", status: record.status, notes: record.notes ?? "" });
  }, [form, recordQuery.data]);
  const mutation = useMutation({
    mutationFn: (values: FormValues) => {
      const body = {
        ...(kind === "customers" ? { customer_type: values.customer_type, full_name: values.customer_type === "individual" ? values.full_name.trim() : null, company_name: values.customer_type === "company" ? values.company_name.trim() : null, credit_limit: Number(values.credit_limit) } : { company_name: values.company_name.trim(), contact_person: values.contact_person.trim() || null }),
        email: values.email || null, phone: values.phone || null, alternative_phone: values.alternative_phone || null,
        tax_identification_number: values.tax_identification_number || null, website: values.website || null,
        category_id: values.category_id || null, currency: values.currency.toUpperCase(), payment_terms: values.payment_terms || null,
        status: values.status, notes: values.notes || null,
      };
      return request<CRMRecord>(`${base}${recordId ? `/${recordId}` : ""}?organization_id=${organizationId}`, { method: recordId ? "PUT" : "POST", body: JSON.stringify(body) });
    },
    onSuccess: async (record) => { await client.invalidateQueries({ queryKey: ["crm", kind, organizationId] }); navigate(`/app/${kind}/${record.id}`, { replace: true }); },
  });
  const title = kind === "customers" ? "customer" : "supplier";
  if (recordId && recordQuery.isLoading) return <div className="h-64 animate-pulse rounded-xl border bg-card" />;
  if (recordQuery.error) return <FormError>{recordQuery.error instanceof Error ? recordQuery.error.message : "Record could not be loaded."}</FormError>;
  return <div className="space-y-6">
    <Link to={`/app/${kind}`} className="inline-flex items-center gap-2 text-xs text-muted-foreground hover:text-foreground"><ArrowLeft className="size-4" />Back to {kind}</Link>
    <PageHeader eyebrow="Business relationships" title={`${recordId ? "Edit" : "Add"} ${title}`} description="Keep profile information accurate so future sales and purchasing workflows can use it." />
    <form className="space-y-4" onSubmit={form.handleSubmit((values) => mutation.mutate(values))}>
      {mutation.error && <FormError>{mutation.error instanceof Error ? mutation.error.message : "The record could not be saved."}</FormError>}
      <Panel title="Profile" description="Basic identity and contact information.">
        <div className="grid gap-4 p-5 sm:grid-cols-2 xl:grid-cols-3">
          {kind === "customers" && <div><FormLabel htmlFor="crm-customer-type">Customer type</FormLabel><select id="crm-customer-type" className="h-10 w-full rounded-lg border bg-background px-3 text-xs" {...form.register("customer_type")}><option value="company">Company</option><option value="individual">Individual</option></select></div>}
          {kind === "customers" && form.watch("customer_type") === "individual" ? <FormField label="Full name" {...form.register("full_name")} error={form.formState.errors.full_name?.message} /> : <FormField label="Company name" {...form.register("company_name")} error={form.formState.errors.company_name?.message} />}
          {kind === "suppliers" && <FormField label="Primary contact person" {...form.register("contact_person")} error={form.formState.errors.contact_person?.message} />}
          <FormField label="Email" type="email" autoComplete="email" {...form.register("email")} error={form.formState.errors.email?.message} />
          <FormField label="Phone" type="tel" {...form.register("phone")} error={form.formState.errors.phone?.message} />
          <FormField label="Alternative phone" type="tel" {...form.register("alternative_phone")} error={form.formState.errors.alternative_phone?.message} />
          <FormField label="Tax identification number" {...form.register("tax_identification_number")} error={form.formState.errors.tax_identification_number?.message} />
          <FormField label="Website" type="url" placeholder="https://example.com" {...form.register("website")} error={form.formState.errors.website?.message} />
          <div><FormLabel htmlFor="crm-category">Category</FormLabel><select id="crm-category" className="h-10 w-full rounded-lg border bg-background px-3 text-xs" {...form.register("category_id")}><option value="">No category</option>{categoryQuery.data?.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}</select></div>
          <div><FormLabel htmlFor="crm-status">Status</FormLabel><select id="crm-status" className="h-10 w-full rounded-lg border bg-background px-3 text-xs" {...form.register("status")}><option value="active">Active</option><option value="inactive">Inactive</option></select></div>
        </div>
      </Panel>
      <Panel title="Commercial details" description="These values are profile settings; balances are not calculated until transactions exist.">
        <div className="grid gap-4 p-5 sm:grid-cols-2 xl:grid-cols-3">
          {kind === "customers" && <FormField label="Credit limit" type="number" min="0" step="0.01" {...form.register("credit_limit")} error={form.formState.errors.credit_limit?.message} />}
          <FormField label="Currency" maxLength={3} className="uppercase" {...form.register("currency")} error={form.formState.errors.currency?.message} />
          <FormField label="Payment terms" placeholder="e.g. Net 30" {...form.register("payment_terms")} error={form.formState.errors.payment_terms?.message} />
        </div>
      </Panel>
      <Panel title="Internal notes" description="Visible to authorized members of this organization.">
        <div className="p-5"><textarea rows={4} maxLength={10000} aria-label="Internal notes" className="w-full rounded-lg border bg-background px-3 py-2 text-xs outline-none focus-visible:ring-2 focus-visible:ring-ring" {...form.register("notes")} /></div>
      </Panel>
      <div className="flex justify-end gap-2"><Button type="button" variant="outline" onClick={() => navigate(recordId ? `/app/${kind}/${recordId}` : `/app/${kind}`)}>Cancel</Button><Button type="submit" disabled={mutation.isPending}><Save className="size-4" />{mutation.isPending ? "Saving…" : "Save profile"}</Button></div>
    </form>
  </div>;
}
