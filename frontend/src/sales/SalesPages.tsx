import { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, FileText, Plus, RefreshCw, Search } from "lucide-react";
import { useAuth } from "@/auth/AuthContext";
import { useWorkspace } from "@/dashboard/WorkspaceContext";
import { EmptyState, PageHeader, Panel, StatusBadge } from "@/dashboard/components/AdminUI";
import { Button } from "@/components/ui/button";

type Kind = "quotations" | "sales-orders" | "invoices" | "payments" | "sales-returns";
type PageKind = "dashboard" | Kind | "quotation-new" | "order-new" | "invoice-new" | "payment-new" | "return-new" | "statements" | "detail";
type SalesRecord = Record<string, any>;

const resource: Record<string, Kind> = {
  quotations: "quotations", orders: "sales-orders", invoices: "invoices", payments: "payments", returns: "sales-returns",
};
const titles: Record<Kind, string> = { quotations: "Quotations", "sales-orders": "Sales orders", invoices: "Invoices", payments: "Payments", "sales-returns": "Sales returns" };
const key = () => crypto.randomUUID();
const money = (amount: unknown, currency = "USD") => `${currency} ${Number(amount ?? 0).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const queryString = (org: string, branch?: string | null) => `organization_id=${encodeURIComponent(org)}${branch ? `&branch_id=${encodeURIComponent(branch)}` : ""}`;

function unwrap(row: SalesRecord): SalesRecord {
  return row.invoice ?? row.payment ?? row.quotation ?? row.order ?? row.return ?? row;
}

export function SalesPage({ page, resource: detailResource }: { page: PageKind; resource?: Kind }) {
  const { request, download } = useAuth();
  const { organizationId, branchId } = useWorkspace();
  const queryClient = useQueryClient();
  const params = useParams();
  const [search, setSearch] = useState("");
  const [message, setMessage] = useState("");
  const [form, setForm] = useState({ customer: "", product: "", quantity: "1", price: "", amount: "", reference: "", invoice: "", item: "", method: "cash" });
  const set = (field: keyof typeof form, value: string) => setForm((current) => ({ ...current, [field]: value }));
  const org = organizationId ?? "";
  const qs = queryString(org, branchId);
  const listKind: Kind | undefined = page in resource ? resource[page] : undefined;
  const detailKind: Kind | undefined = page === "detail" ? (detailResource ?? params.resource as Kind) : undefined;
  const detailId = params.id;

  const dataQuery = useQuery({
    queryKey: ["sales", org, branchId, listKind ?? page, detailId],
    enabled: Boolean(org) && (Boolean(listKind) || page === "dashboard" || page === "statements" || page === "detail"),
    queryFn: async () => {
      if (page === "dashboard") return request<SalesRecord>(`/sales/reports/summary?${qs}`);
      if (page === "statements") return request<SalesRecord>(`/customers/${encodeURIComponent(params.customerId ?? "")}/statement?${qs}`);
      if (page === "detail" && detailKind && detailId) return request<SalesRecord>(`/${detailKind}/${detailId}?${qs}`);
      if (listKind) return request<SalesRecord>(`/${listKind}?${qs}&limit=50&offset=0`);
      return {};
    },
  });

  const mutation = useMutation({
    mutationFn: async (action: { path: string; method?: string; body?: unknown }) => request<SalesRecord>(`${action.path}?${qs}`, { method: action.method ?? "POST", headers: { "Content-Type": "application/json" }, body: action.body === undefined ? undefined : JSON.stringify(action.body) }),
    onSuccess: async () => { setMessage("Saved successfully."); await queryClient.invalidateQueries({ queryKey: ["sales", org] }); },
    onError: (error) => setMessage(error instanceof Error ? error.message : "The request failed."),
  });

  const records: SalesRecord[] = useMemo(() => (dataQuery.data?.items ?? []).map(unwrap), [dataQuery.data]);
  const filtered = records.filter((record) => JSON.stringify(record).toLowerCase().includes(search.toLowerCase()));
  const createKind = page.endsWith("-new") ? page.slice(0, -4) : "";
  const isDocumentForm = ["quotation", "order", "invoice"].includes(createKind);

  function submitCreate(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setMessage("");
    if (isDocumentForm) {
      const document = { customer_id: form.customer, branch_id: branchId, idempotency_key: key(), lines: [{ product_id: form.product, quantity: form.quantity, ...(form.price ? { unit_price: form.price } : {}), discount_type: "none", discount_value: "0" }] };
      const route = createKind === "quotation" ? "/quotations" : createKind === "order" ? "/sales-orders" : "/invoices";
      mutation.mutate({ path: route, body: createKind === "invoice" ? { document } : document });
    } else if (createKind === "payment") {
      mutation.mutate({ path: "/payments", body: { customer_id: form.customer, branch_id: branchId, amount: form.amount, method: form.method, reference: form.reference || null, idempotency_key: key() } });
    } else if (createKind === "return") {
      mutation.mutate({ path: "/sales-returns", body: { invoice_id: form.invoice, branch_id: branchId, reason: "Customer return", idempotency_key: key(), lines: [{ invoice_item_id: form.item, quantity: form.quantity, condition: "damaged", restock_quantity: "0" }] } });
    }
  }

  function runAction(record: SalesRecord, action: string) {
    const id = record.id;
    const path = `/${listKind}/${id}/${action}`;
    if (action === "pdf") { void download(`/invoices/${id}/pdf?${qs}`, `${record.number ?? "invoice"}.pdf`); return; }
    if (action === "confirm" || action === "issue" || action === "cancel" || action === "send" || action === "approve" || action === "receive") mutation.mutate({ path });
  }

  if (page === "dashboard") {
    const summary = dataQuery.data ?? {};
    const metrics = [
      ["Total sales", money(summary.total_sales)], ["Invoiced", money(summary.invoiced_amount)],
      ["Collected", money(summary.collected_payments)], ["Receivables", money(summary.outstanding_receivables)],
      ["Pending quotations", String(summary.pending_quotations ?? 0)],
    ];
    return <><PageHeader eyebrow="Sales" title="Sales overview" description="Recorded orders, invoicing and collections for the selected workspace." actions={<Link className="inline-flex h-9 items-center rounded-md bg-primary px-4 text-sm font-medium text-primary-foreground shadow-sm hover:bg-primary/90" to="/app/sales/quotations/new"><Plus className="mr-2 size-4" />New quotation</Link>} />
      {dataQuery.isError && <p role="alert" className="mb-4 text-sm text-destructive">Sales summary is unavailable. Check the sales reports permission and API connection.</p>}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">{metrics.map(([label, value]) => <Panel key={label} className="p-5"><p className="text-xs text-muted-foreground">{label}</p><p className="mt-2 text-xl font-semibold">{value}</p></Panel>)}</div>
      <div className="mt-6 grid gap-5 xl:grid-cols-2"><Panel title="Recent sales" description="Confirmed sales orders from the database."><DataRows rows={(summary.recent_sales ?? []).map(unwrap)} empty="No confirmed sales orders yet." /></Panel><Panel title="Monthly sales" description="Totals from confirmed sales orders."><DataRows rows={summary.monthly_sales ?? []} empty="No sales trend data yet." /></Panel></div>
      <div className="mt-5 flex flex-wrap gap-2">{[["Quotations", "quotations"], ["Sales orders", "orders"], ["Invoices", "invoices"], ["Payments", "payments"], ["Returns", "returns"]].map(([label, path]) => <Link key={path} className="inline-flex h-9 items-center rounded-md border bg-background px-3 text-sm font-medium hover:bg-muted" to={`/app/sales/${path}`}>{label}<ArrowRight className="ml-2 size-3.5" /></Link>)}</div>
    </>;
  }

  if (page === "statements") return <><PageHeader title="Customer statement" description="Recorded invoices, payment allocations, credits and refunds. The opening balance is zero because no opening balance is configured." actions={params.customerId ? <><Button variant="outline" onClick={() => void download(`/customers/${params.customerId}/statement?${qs}&format=csv`, `statement-${params.customerId}.csv`)}>Download CSV</Button><Button variant="outline" onClick={() => void download(`/customers/${params.customerId}/statement?${qs}&format=pdf`, `statement-${params.customerId}.pdf`)}>Download PDF</Button></> : undefined} />
    <Panel>{dataQuery.isLoading ? <p className="p-5 text-sm text-muted-foreground">Loading statement…</p> : dataQuery.isError ? <p role="alert" className="p-5 text-sm text-destructive">Could not load this statement.</p> : <><div className="border-b p-5 text-xs text-muted-foreground">Opening balance: {money(dataQuery.data?.opening_balance)} · {dataQuery.data?.opening_balance_source}</div>{(dataQuery.data?.items ?? []).length ? <div className="overflow-x-auto"><table className="w-full min-w-[720px] text-left text-xs"><thead className="bg-muted/40 text-muted-foreground"><tr>{["Date", "Type", "Reference", "Debit", "Credit", "Balance"].map((item) => <th key={item} className="px-4 py-3">{item}</th>)}</tr></thead><tbody className="divide-y">{(dataQuery.data?.items ?? []).map((row: SalesRecord, index: number) => <tr key={`${row.number}-${index}`}><td className="px-4 py-3">{row.date}</td><td className="px-4 py-3 capitalize">{row.type?.replaceAll("_", " ")}</td><td className="px-4 py-3">{row.description ?? row.number}</td><td className="px-4 py-3">{money(row.debit, dataQuery.data?.customer?.currency)}</td><td className="px-4 py-3">{money(row.credit, dataQuery.data?.customer?.currency)}</td><td className="px-4 py-3 font-medium">{money(row.balance, dataQuery.data?.customer?.currency)}</td></tr>)}</tbody></table></div> : <EmptyState title="No transactions yet" description="This customer has no posted sales transactions." />}</>}</Panel></>;

  if (page === "detail") {
    const document = unwrap(dataQuery.data ?? {});
    const detailItems: SalesRecord[] = dataQuery.data?.items ?? [];
    const action = (name: string, body?: unknown) => mutation.mutate({ path: `/${detailKind}/${detailId}/${name}`, body });
    const fulfillRemaining = () => {
      if (!window.confirm("Issue the remaining reserved quantities from inventory?")) return;
      action("fulfill", { idempotency_key: key(), items: detailItems.filter((item) => Number(item.quantity) > Number(item.fulfilled_quantity ?? 0)).map((item) => ({ sales_order_item_id: item.id, quantity: String(Number(item.quantity) - Number(item.fulfilled_quantity ?? 0)) })) });
    };
    return <><PageHeader title={`${detailKind ? titles[detailKind] : "Sales record"} details`} description="Review the persisted document snapshot and available workflow actions." actions={<Button variant="outline" onClick={() => void dataQuery.refetch()}><RefreshCw className="mr-2 size-4" />Refresh</Button>} />
      {message && <p role="status" className="mb-3 text-sm text-muted-foreground">{message}</p>}
      <Panel className="mb-5 p-5"><div className="flex flex-wrap items-start justify-between gap-4"><div><p className="text-xs text-muted-foreground">Document reference</p><p className="mt-1 text-lg font-semibold">{document.number ?? document.id ?? "Loading…"}</p></div><StatusBadge value={document.status ?? "loading"} /><div className="flex flex-wrap gap-2">
        {detailKind === "quotations" && document.status === "draft" && <Button size="sm" variant="outline" onClick={() => action("send")}>Send</Button>}
        {detailKind === "quotations" && document.id && <><Button size="sm" variant="outline" onClick={() => action("duplicate", { idempotency_key: key() })}>Duplicate</Button><Button size="sm" variant="outline" onClick={() => void download(`/quotations/${detailId}/pdf?${qs}`, `${document.number ?? "quotation"}.pdf`)}>Print PDF</Button></>}
        {detailKind === "quotations" && document.status === "sent" && <><Button size="sm" onClick={() => action("accept")}>Accept</Button><Button size="sm" variant="outline" onClick={() => action("reject")}>Reject</Button></>}
        {detailKind === "quotations" && document.status === "accepted" && <Button size="sm" onClick={() => action("convert")}>Convert to order</Button>}
        {detailKind === "sales-orders" && document.status === "draft" && <Button size="sm" onClick={() => action("confirm")}>Confirm and reserve</Button>}
        {detailKind === "sales-orders" && ["confirmed", "partially_fulfilled"].includes(document.status) && <Button size="sm" onClick={fulfillRemaining}>Fulfill remaining</Button>}
        {detailKind === "invoices" && document.status === "draft" && <Button size="sm" onClick={() => action("issue")}>Issue invoice</Button>}
        {detailKind === "invoices" && document.number && <Button size="sm" variant="outline" onClick={() => void download(`/invoices/${detailId}/pdf?${qs}`, `${document.number}.pdf`)}>Download PDF</Button>}
        {detailKind === "sales-returns" && document.status === "pending_approval" && <Button size="sm" onClick={() => action("approve")}>Approve and create credit</Button>}
        {detailKind === "sales-returns" && document.status === "approved" && <Button size="sm" onClick={() => action("receive")}>Receive return</Button>}
        {detailKind === "sales-returns" && document.status === "received" && <Button size="sm" onClick={() => action("refund", { idempotency_key: key(), method: "bank_transfer" })}>Record eligible refund</Button>}
      </div></div></Panel>
      {detailKind === "invoices" && dataQuery.data && <div className="mb-5 grid gap-3 sm:grid-cols-3">{[["Paid", dataQuery.data.paid_amount], ["Credited", dataQuery.data.credited_amount], ["Outstanding", dataQuery.data.outstanding_amount]].map(([label, amount]) => <Panel className="p-4" key={String(label)}><p className="text-xs text-muted-foreground">{label}</p><p className="mt-1 font-semibold">{money(amount, document.currency)}</p></Panel>)}</div>}
      <Panel title="Document and line snapshots" description="The server stored these values at transaction time."><pre className="max-h-[60vh] overflow-auto p-5 text-xs leading-6">{JSON.stringify(dataQuery.data, null, 2)}</pre></Panel></>;
  }

  if (createKind) return <><PageHeader eyebrow="Sales" title={`Create ${createKind.replace("-", " ")}`} description="Values are validated and recalculated by the server. Keep the returned document number for follow-up." />
    <Panel className="max-w-3xl p-5"><form onSubmit={submitCreate} className="grid gap-4 sm:grid-cols-2">
      {isDocumentForm && <><Field label="Customer UUID" value={form.customer} onChange={(value) => set("customer", value)} required /><Field label="Product UUID" value={form.product} onChange={(value) => set("product", value)} required /><Field label="Quantity" value={form.quantity} onChange={(value) => set("quantity", value)} type="number" required /><Field label="Unit price override (optional)" value={form.price} onChange={(value) => set("price", value)} type="number" /></>}
      {createKind === "payment" && <><Field label="Customer UUID" value={form.customer} onChange={(value) => set("customer", value)} required /><Field label="Amount" value={form.amount} onChange={(value) => set("amount", value)} type="number" required /><label className="text-xs">Payment method<select className="mt-1 block h-10 w-full rounded-md border bg-background px-3" value={form.method} onChange={(e) => set("method", e.target.value)}>{["cash", "bank_transfer", "card", "cheque", "other"].map((method) => <option key={method}>{method}</option>)}</select></label><Field label="Reference" value={form.reference} onChange={(value) => set("reference", value)} /></>}
      {createKind === "return" && <><Field label="Invoice UUID" value={form.invoice} onChange={(value) => set("invoice", value)} required /><Field label="Invoice item UUID" value={form.item} onChange={(value) => set("item", value)} required /><Field label="Return quantity" value={form.quantity} onChange={(value) => set("quantity", value)} type="number" required /></>}
      {message && <p role="status" className="sm:col-span-2 text-sm text-muted-foreground">{message}</p>}
      <div className="sm:col-span-2"><Button disabled={mutation.isPending}>{mutation.isPending ? "Saving…" : "Save draft"}</Button></div>
    </form></Panel></>;

  const title = listKind ? titles[listKind] : "Sales";
  const createPath = listKind === "quotations" ? "/app/sales/quotations/new" : listKind === "sales-orders" ? "/app/sales/orders/new" : listKind === "invoices" ? "/app/sales/invoices/new" : listKind === "payments" ? "/app/sales/payments/new" : "/app/sales/returns/new";
  return <><PageHeader eyebrow="Sales" title={title} description={`Browse and manage ${title.toLowerCase()} for this organization.`} actions={<Link className="inline-flex h-9 items-center rounded-md bg-primary px-4 text-sm font-medium text-primary-foreground shadow-sm hover:bg-primary/90" to={createPath}><Plus className="mr-2 size-4" />Create</Link>} />
    {message && <p role="status" className="mb-3 text-sm text-muted-foreground">{message}</p>}
    <Panel className="overflow-hidden"><div className="flex flex-col gap-3 border-b p-4 sm:flex-row sm:items-center sm:justify-between"><div className="relative w-full sm:max-w-sm"><Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" /><input aria-label="Search sales records" className="h-10 w-full rounded-md border bg-background pl-9 pr-3 text-sm" placeholder="Search documents…" value={search} onChange={(event) => setSearch(event.target.value)} /></div><span className="text-xs text-muted-foreground">{dataQuery.data?.total ?? filtered.length} records</span></div>
      {dataQuery.isLoading ? <div className="p-8 text-sm text-muted-foreground">Loading {title.toLowerCase()}…</div> : dataQuery.isError ? <div role="alert" className="p-8 text-sm text-destructive">Could not load records. Verify your organization access and API availability.</div> : <div className="overflow-x-auto"><table className="w-full min-w-[760px] text-left text-xs"><thead className="bg-muted/40 text-muted-foreground"><tr>{["Number", "Customer", "Date", "Amount", "Status", "Actions"].map((label) => <th key={label} className="px-4 py-3 font-semibold">{label}</th>)}</tr></thead><tbody className="divide-y">{filtered.map((record) => <tr key={record.id} className="hover:bg-muted/20"><td className="px-4 py-3 font-medium"><Link className="hover:underline" to={`/app/sales/${listKind === "sales-orders" ? "orders" : listKind === "sales-returns" ? "returns" : listKind}/${record.id}`}>{record.number ?? record.id}</Link></td><td className="px-4 py-3">{record.customer_name_snapshot ?? record.customer_id ?? "—"}</td><td className="px-4 py-3">{record.issue_date ?? record.order_date ?? record.payment_date ?? "—"}</td><td className="px-4 py-3">{money(record.grand_total ?? record.amount, record.currency)}</td><td className="px-4 py-3"><StatusBadge value={record.status ?? "unknown"} /></td><td className="px-4 py-3"><div className="flex gap-2">{listKind === "quotations" && record.status === "draft" && <Button size="sm" variant="outline" onClick={() => runAction(record, "send")}>Send</Button>}{listKind === "sales-orders" && record.status === "draft" && <Button size="sm" variant="outline" onClick={() => runAction(record, "confirm")}>Confirm</Button>}{listKind === "invoices" && record.status === "draft" && <Button size="sm" variant="outline" onClick={() => runAction(record, "issue")}>Issue</Button>}{listKind === "invoices" && <Button size="sm" variant="ghost" onClick={() => runAction(record, "pdf")} aria-label="Download invoice PDF"><FileText className="size-4" /></Button>}<Link className="inline-flex items-center text-primary" to={`/app/sales/${listKind === "sales-orders" ? "orders" : listKind === "sales-returns" ? "returns" : listKind}/${record.id}`} aria-label="Open details"><ArrowRight className="size-4" /></Link></div></td></tr>)}</tbody></table>{filtered.length === 0 && <EmptyState title="No records found" description="Create a document or adjust the search." />}</div>}
    </Panel></>;
}

function Field({ label, value, onChange, required = false, type = "text" }: { label: string; value: string; onChange: (value: string) => void; required?: boolean; type?: string }) {
  return <label className="text-xs font-medium">{label}<input className="mt-1 block h-10 w-full rounded-md border bg-background px-3 text-sm font-normal" type={type} min={type === "number" ? "0" : undefined} step={type === "number" ? "any" : undefined} value={value} onChange={(event) => onChange(event.target.value)} required={required} /></label>;
}

function DataRows({ rows, empty }: { rows: SalesRecord[]; empty: string }) {
  if (!rows.length) return <EmptyState title="No data yet" description={empty} />;
  return <div className="divide-y">{rows.slice(0, 8).map((row, index) => <div key={row.id ?? row.month ?? index} className="flex items-center justify-between px-5 py-3 text-xs"><span>{row.number ?? row.month ?? row.customer_name_snapshot ?? "Sales order"}</span><span className="font-medium">{money(row.grand_total ?? row.amount)}</span></div>)}</div>;
}
