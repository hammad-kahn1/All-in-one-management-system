import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Building2, Clock3, Mail, MapPin, Pencil, Phone, Plus, UserRound } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { FormError, PageHeader, Panel, StatusBadge } from "@/dashboard/components/AdminUI";
import { Modal } from "@/dashboard/components/Modal";
import { useAuth } from "@/auth/AuthContext";
import { useWorkspace } from "@/dashboard/WorkspaceContext";
import type { AuditEntry, AuditPage } from "@/services/adminApi";
import type { CRMAddress, CRMCategory, CRMContact, CRMKind, CRMNote, CRMRecord } from "@/services/crmApi";

type Tab = "Overview" | "Contacts" | "Addresses" | "Notes" | "Activity" | "Transactions";

export function CRMDetailPage({ kind }: { kind: CRMKind }) {
  const { recordId } = useParams();
  const { request, hasPermission } = useAuth();
  const { organizationId } = useWorkspace();
  const client = useQueryClient();
  const [tab, setTab] = useState<Tab>("Overview");
  const [addOpen, setAddOpen] = useState(false);
  const [draft, setDraft] = useState<Record<string, string | boolean>>({});
  const base = `/${kind}`;
  const singular = kind === "customers" ? "customer" : "supplier";
  const updatePermission = `${kind === "customers" ? "customers" : "suppliers"}.update`;
  const recordQuery = useQuery({ queryKey: ["crm", kind, organizationId, recordId], queryFn: () => request<CRMRecord>(`${base}/${recordId}?organization_id=${organizationId}`), enabled: Boolean(organizationId && recordId) });
  const categoryQuery = useQuery({ queryKey: ["crm", kind, "categories", organizationId], queryFn: () => request<CRMCategory[]>(`${base}/categories?organization_id=${organizationId}`), enabled: Boolean(organizationId) });
  const addressesQuery = useQuery({ queryKey: ["crm", kind, recordId, "addresses"], queryFn: () => request<CRMAddress[]>(`${base}/${recordId}/addresses?organization_id=${organizationId}`), enabled: Boolean(recordId && tab === "Addresses") });
  const contactsQuery = useQuery({ queryKey: ["crm", kind, recordId, "contacts"], queryFn: () => request<CRMContact[]>(`${base}/${recordId}/contacts?organization_id=${organizationId}`), enabled: Boolean(recordId && tab === "Contacts") });
  const notesQuery = useQuery({ queryKey: ["crm", kind, recordId, "notes"], queryFn: () => request<CRMNote[]>(`${base}/${recordId}/notes?organization_id=${organizationId}`), enabled: Boolean(recordId && tab === "Notes") });
  const activityQuery = useQuery({ queryKey: ["crm", kind, recordId, "activity"], queryFn: () => request<AuditPage>(`${base}/${recordId}/activity?organization_id=${organizationId}`), enabled: Boolean(recordId && tab === "Activity") });
  const saveRelated = useMutation({
    mutationFn: () => request(`${base}/${recordId}/${tab.toLowerCase()}?organization_id=${organizationId}`, { method: "POST", body: JSON.stringify(draft) }),
    onSuccess: async () => { setAddOpen(false); setDraft({}); await client.invalidateQueries({ queryKey: ["crm", kind, recordId, tab.toLowerCase()] }); await client.invalidateQueries({ queryKey: ["crm", kind, organizationId, recordId] }); },
  });
  const record = recordQuery.data;
  const tabs: Tab[] = ["Overview", "Contacts", "Addresses", "Notes", "Activity", "Transactions"];
  if (recordQuery.isLoading) return <div className="h-72 animate-pulse rounded-xl border bg-card" />;
  if (!record || recordQuery.error) return <FormError>{recordQuery.error instanceof Error ? recordQuery.error.message : "Record could not be found."}</FormError>;
  const displayName = record.customer_type === "individual" ? record.full_name : record.company_name;
  const canUpdate = hasPermission(updatePermission, organizationId ?? undefined);
  return <div className="space-y-6">
    <Link to={`/app/${kind}`} className="inline-flex items-center gap-2 text-xs text-muted-foreground hover:text-foreground"><ArrowLeft className="size-4" />Back to {kind}</Link>
    <PageHeader eyebrow={`${record.code} · ${kind === "customers" ? "Customer profile" : "Supplier profile"}`} title={displayName || record.code} description={`${record.email ?? "No email address"} · Added ${new Date(record.created_at).toLocaleDateString()}`} actions={<div className="flex gap-2"><StatusBadge value={record.archived_at ? "archived" : record.status} />{kind === "customers" && organizationId && hasPermission("sales.reports.read", organizationId) && <Link to={`/app/sales/statements/${record.id}`}><Button variant="outline">Statement</Button></Link>}{canUpdate && <Link to={`/app/${kind}/${record.id}/edit`}><Button variant="outline"><Pencil className="size-4" />Edit</Button></Link>}</div>} />
    <div className="flex gap-1 overflow-x-auto border-b">{tabs.map((item) => <button key={item} className={`shrink-0 border-b-2 px-4 py-3 text-xs font-medium ${tab === item ? "border-primary text-primary" : "border-transparent text-muted-foreground hover:text-foreground"}`} onClick={() => setTab(item)}>{item === "Transactions" && kind === "suppliers" ? "Purchase history" : item}</button>)}</div>
    {tab === "Overview" && <div className="grid gap-4 xl:grid-cols-[1.6fr_1fr]">
      <Panel title="Profile details" description="Organization-owned CRM record.">
        <dl className="grid gap-x-8 gap-y-5 p-5 sm:grid-cols-2">{[
          ["Code", record.code], ["Type", kind === "customers" ? record.customer_type : "Supplier"], ["Primary contact", record.contact_person], ["Email", record.email], ["Phone", record.phone], ["Alternative phone", record.alternative_phone], ["Tax ID", record.tax_identification_number], ["Website", record.website], ["Category", categoryQuery.data?.find((item) => item.id === record.category_id)?.name], ["Currency", record.currency], ["Payment terms", record.payment_terms], ["Credit limit", kind === "customers" ? `${record.currency} ${Number(record.credit_limit ?? 0).toLocaleString()}` : null], ["Status", record.status], ["Created", new Date(record.created_at).toLocaleString()],
        ].filter((item) => item[1]).map(([label, value]) => <div key={label as string}><dt className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">{label}</dt><dd className="mt-1 break-words text-xs font-medium">{value as string}</dd></div>)}</dl>
      </Panel>
      <div className="space-y-4"><Panel title="Internal notes"><p className="whitespace-pre-wrap p-5 text-xs leading-5 text-muted-foreground">{record.notes || "No profile notes have been added."}</p></Panel><Panel title="Balances"><div className="p-5"><p className="text-sm font-semibold">Not available</p><p className="mt-1 text-xs text-muted-foreground">{kind === "customers" ? "Outstanding balances require real invoices and payments." : "Purchase totals require posted purchasing documents."}</p></div></Panel></div>
    </div>}
    {tab === "Contacts" && <Panel title="Contacts" description="People to contact at this organization." action={canUpdate && <Button size="sm" onClick={() => { setDraft({ full_name: "", job_title: "", email: "", phone: "", department: "", is_primary: false }); setAddOpen(true); }}><Plus className="size-4" />Add contact</Button>}>
      {contactsQuery.isLoading ? <LoadingLines /> : contactsQuery.data?.length ? <div className="grid gap-3 p-4 md:grid-cols-2">{contactsQuery.data.map((contact) => <article key={contact.id} className="rounded-xl border p-4"><div className="flex items-start gap-3"><span className="flex size-9 items-center justify-center rounded-lg bg-primary/10 text-primary"><UserRound className="size-4" /></span><div className="min-w-0 flex-1"><p className="text-sm font-semibold">{contact.full_name}{contact.is_primary && <span className="ml-2 rounded-full bg-primary/10 px-2 py-1 text-[9px] text-primary">Primary</span>}</p><p className="mt-1 text-xs text-muted-foreground">{[contact.job_title, contact.department].filter(Boolean).join(" · ") || "Contact"}</p>{contact.email && <p className="mt-3 flex items-center gap-2 text-xs"><Mail className="size-3.5 text-muted-foreground" />{contact.email}</p>}{contact.phone && <p className="mt-2 flex items-center gap-2 text-xs"><Phone className="size-3.5 text-muted-foreground" />{contact.phone}</p>}</div></div></article>)}</div> : <EmptyBox title="No contacts yet" text="Add contact people to keep company relationships clear." />}
    </Panel>}
    {tab === "Addresses" && <Panel title="Addresses" description="Billing, shipping, and other business locations." action={canUpdate && <Button size="sm" onClick={() => { setDraft({ address_type: "other", street: "", city: "", state: "", postal_code: "", country: "", is_default_billing: false, is_default_shipping: false }); setAddOpen(true); }}><Plus className="size-4" />Add address</Button>}>
      {addressesQuery.isLoading ? <LoadingLines /> : addressesQuery.data?.length ? <div className="grid gap-3 p-4 md:grid-cols-2">{addressesQuery.data.map((address) => <article key={address.id} className="rounded-xl border p-4"><div className="flex gap-3"><MapPin className="mt-0.5 size-4 text-primary" /><div><div className="flex flex-wrap gap-2"><p className="text-xs font-semibold capitalize">{address.address_type} address</p>{address.is_default_billing && <StatusBadge value="Default billing" />}{address.is_default_shipping && <StatusBadge value="Default shipping" />}</div><p className="mt-2 text-xs leading-5">{address.street}<br />{[address.city, address.state, address.postal_code].filter(Boolean).join(", ")}<br />{address.country}</p></div></div></article>)}</div> : <EmptyBox title="No addresses yet" text="Add billing or shipping addresses to this profile." />}
    </Panel>}
    {tab === "Notes" && <Panel title="Notes" description="Append-only notes recorded by your organization." action={canUpdate && <Button size="sm" onClick={() => { setDraft({ body: "" }); setAddOpen(true); }}><Plus className="size-4" />Add note</Button>}>
      {notesQuery.isLoading ? <LoadingLines /> : notesQuery.data?.length ? <ul className="divide-y">{notesQuery.data.map((note) => <li className="p-4" key={note.id}><p className="whitespace-pre-wrap text-xs leading-5">{note.body}</p><time className="mt-2 block text-[10px] text-muted-foreground">{new Date(note.created_at).toLocaleString()}</time></li>)}</ul> : <EmptyBox title="No notes yet" text="Add an internal note to keep important context close to the profile." />}
    </Panel>}
    {tab === "Activity" && <Panel title="Activity" description="Recorded changes to this profile and its related data.">{activityQuery.isLoading ? <LoadingLines /> : activityQuery.data?.items.length ? <ul className="divide-y">{activityQuery.data.items.map((event: AuditEntry) => <li className="flex gap-3 p-4" key={event.id}><span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-muted"><Clock3 className="size-4" /></span><div><p className="text-xs font-medium capitalize">{event.action.replaceAll(".", " ")}</p><p className="mt-1 text-[10px] text-muted-foreground">{event.user_name ?? "System"} · {new Date(event.created_at).toLocaleString()}</p></div></li>)}</ul> : <EmptyBox title="No activity recorded" text="Profile updates, notes, contacts, and addresses will show here." />}</Panel>}
    {tab === "Transactions" && <Panel title={kind === "customers" ? "Transactions" : "Purchase history"} description="Financial history will appear when the related module is connected."><EmptyBox title="No transaction data available" text={kind === "customers" ? "Sales and invoice records are not part of this phase. No balances or invoices are generated." : "Purchase history is available in the Purchasing module after bills and receipts are posted."} /></Panel>}
    <Modal open={addOpen} onClose={() => setAddOpen(false)} title={`Add ${tab === "Contacts" ? "contact" : tab === "Addresses" ? "address" : "note"}`} description={`Add ${singular} information for ${displayName}.`}>
      <div className="space-y-3">
        {saveRelated.error && <FormError>{saveRelated.error instanceof Error ? saveRelated.error.message : "Could not save this item."}</FormError>}
        {tab === "Contacts" && <><Input label="Full name" name="full_name" draft={draft} setDraft={setDraft} /><Input label="Job title" name="job_title" draft={draft} setDraft={setDraft} /><Input label="Email" name="email" draft={draft} setDraft={setDraft} /><Input label="Phone" name="phone" draft={draft} setDraft={setDraft} /><Input label="Department" name="department" draft={draft} setDraft={setDraft} /><label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={Boolean(draft.is_primary)} onChange={(event) => setDraft({ ...draft, is_primary: event.target.checked })} />Primary contact</label></>}
        {tab === "Addresses" && <><label className="block text-xs">Address type<select className="mt-1 h-9 w-full rounded-lg border bg-background px-2" value={String(draft.address_type)} onChange={(event) => setDraft({ ...draft, address_type: event.target.value })}><option value="billing">Billing</option><option value="shipping">Shipping</option><option value="other">Other</option></select></label><Input label="Street" name="street" draft={draft} setDraft={setDraft} /><Input label="City" name="city" draft={draft} setDraft={setDraft} /><Input label="State / Province" name="state" draft={draft} setDraft={setDraft} /><Input label="Postal code" name="postal_code" draft={draft} setDraft={setDraft} /><Input label="Country code (2 letters)" name="country" draft={draft} setDraft={setDraft} /><label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={Boolean(draft.is_default_billing)} onChange={(event) => setDraft({ ...draft, is_default_billing: event.target.checked })} />Default billing</label><label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={Boolean(draft.is_default_shipping)} onChange={(event) => setDraft({ ...draft, is_default_shipping: event.target.checked })} />Default shipping</label></>}
        {tab === "Notes" && <label className="block text-xs">Note<textarea rows={5} className="mt-1 w-full rounded-lg border bg-background p-3" value={String(draft.body ?? "")} onChange={(event) => setDraft({ body: event.target.value })} /></label>}
        <div className="flex justify-end gap-2 pt-2"><Button variant="outline" onClick={() => setAddOpen(false)}>Cancel</Button><Button disabled={saveRelated.isPending} onClick={() => saveRelated.mutate()}>{saveRelated.isPending ? "Saving…" : "Save"}</Button></div>
      </div>
    </Modal>
  </div>;
}

function Input({ label, name, draft, setDraft }: { label: string; name: string; draft: Record<string, string | boolean>; setDraft: (value: Record<string, string | boolean>) => void }) {
  return <label className="block text-xs">{label}<input className="mt-1 h-9 w-full rounded-lg border bg-background px-3" value={String(draft[name] ?? "")} onChange={(event) => setDraft({ ...draft, [name]: event.target.value })} /></label>;
}
function LoadingLines() { return <div className="space-y-3 p-5">{[1, 2, 3].map((item) => <div key={item} className="h-12 animate-pulse rounded-lg bg-muted" />)}</div>; }
function EmptyBox({ title, text }: { title: string; text: string }) { return <div className="flex min-h-40 flex-col items-center justify-center p-8 text-center"><Building2 className="size-5 text-muted-foreground" /><p className="mt-3 text-sm font-medium">{title}</p><p className="mt-1 max-w-sm text-xs leading-5 text-muted-foreground">{text}</p></div>; }
