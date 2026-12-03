import { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, RefreshCw, Search } from "lucide-react";
import { useAuth } from "@/auth/AuthContext";
import { useWorkspace } from "@/dashboard/WorkspaceContext";
import { EmptyState, PageHeader, Panel, StatusBadge } from "@/dashboard/components/AdminUI";
import { Button } from "@/components/ui/button";

type Kind = "requisitions" | "purchase-orders" | "goods-receipts" | "supplier-bills" | "supplier-payments" | "purchase-returns";
type PageKind = "dashboard" | Kind | "requisition-new" | "order-new" | "bill-new" | "payment-new" | "return-new" | "supplier-performance" | "detail";
type RecordRow = Record<string, any>;

const titles: Record<Kind, string> = { requisitions: "Purchase requisitions", "purchase-orders": "Purchase orders", "goods-receipts": "Goods receipts", "supplier-bills": "Supplier bills", "supplier-payments": "Supplier payments", "purchase-returns": "Purchase returns" };
const key = () => crypto.randomUUID();
const money = (v: unknown, currency = "USD") => `${currency} ${Number(v ?? 0).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const qs = (org: string, branch?: string | null) => `organization_id=${encodeURIComponent(org)}${branch ? `&branch_id=${encodeURIComponent(branch)}` : ""}`;
const unwrap = (r: RecordRow) => r.purchase_order ?? r.requisition ?? r.bill ?? r.payment ?? r.purchase_return ?? r.receipt ?? r;

export function PurchasingPage({ page, resource }: { page: PageKind; resource?: string }) {
  const { request } = useAuth();
  const { organizationId, branchId } = useWorkspace();
  const qc = useQueryClient();
  const params = useParams();
  const org = organizationId ?? "";
  const q = qs(org, branchId);
  const [search, setSearch] = useState(""); const [msg, setMsg] = useState("");
  const [f, setF] = useState({ supplier: "", warehouse: "", product: "", quantity: "1", unitPrice: "0", amount: "0", bill: "", po: "", poItem: "", grnItem: "", notes: "", invoice: "", method: "bank_transfer", creditNote: "" });
  const set = (k: keyof typeof f, v: string) => setF((c) => ({ ...c, [k]: v }));
  const listKind = (["requisitions","purchase-orders","goods-receipts","supplier-bills","supplier-payments","purchase-returns"] as Kind[]).includes(page as Kind) ? page as Kind : undefined;
  const detailKind = page === "detail" ? (resource ?? "") : undefined;
  const id = params.id;

  const data = useQuery({
    queryKey: ["purchasing", org, branchId, page, detailKind, id, params.supplierId],
    enabled: Boolean(org) && (Boolean(listKind) || ["dashboard","detail","supplier-performance"].includes(page)),
    queryFn: async () => {
      if (page === "dashboard") return request<RecordRow>(`/purchasing/dashboard?${q}`);
      if (page === "supplier-performance") return request<RecordRow>(`/purchasing/reports/supplier-performance?${q}&supplier_id=${encodeURIComponent(params.supplierId ?? "")}`);
      if (page === "detail" && detailKind && id) return request<RecordRow>(`/${detailKind}/${id}?${q}`);
      if (listKind) return request<RecordRow>(`/${listKind}?${q}&limit=50&offset=0`);
      return {};
    },
  });
  const products = useQuery({ queryKey: ["products", org], enabled: Boolean(org) && page.endsWith("-new"), queryFn: () => request<RecordRow>(`/products?organization_id=${encodeURIComponent(org)}&limit=100`) });
  const suppliers = useQuery({ queryKey: ["suppliers", org], enabled: Boolean(org) && page.endsWith("-new"), queryFn: () => request<RecordRow>(`/suppliers?organization_id=${encodeURIComponent(org)}&limit=100`) });
  const warehouses = useQuery({ queryKey: ["warehouses", org], enabled: Boolean(org) && page.endsWith("-new"), queryFn: () => request<RecordRow[]>(`/warehouses?organization_id=${encodeURIComponent(org)}`) });

  const mutate = useMutation({
    mutationFn: (action: { path: string; method?: string; body?: unknown }) => request<RecordRow>(`${action.path}?${q}`, { method: action.method ?? "POST", headers: { "Content-Type": "application/json" }, body: action.body === undefined ? undefined : JSON.stringify(action.body) }),
    onSuccess: async (res) => { setMsg("Saved."); await qc.invalidateQueries({ queryKey: ["purchasing", org] }); if (res?.purchase_order?.id) setF((c)=>({...c, po: res.purchase_order.id})); },
    onError: (e) => setMsg(e instanceof Error ? e.message : "Request failed."),
  });

  const rows: RecordRow[] = useMemo(() => (data.data?.items ?? []).map(unwrap), [data.data]);
  const filtered = rows.filter((r) => JSON.stringify(r).toLowerCase().includes(search.toLowerCase()));

  if (page === "dashboard") {
    const d = data.data ?? {};
    const cards = [["Purchase orders", d.purchase_orders], ["Open POs", d.open_purchase_orders], ["Pending requisitions", d.pending_requisitions], ["Outstanding payables", money(d.outstanding_payables)]];
    return <><PageHeader eyebrow="Purchasing" title="Purchasing overview" description="Procurement activity and payable exposure for the selected workspace." actions={<Link className="inline-flex h-9 items-center rounded-md bg-primary px-4 text-sm font-medium text-primary-foreground" to="/app/purchasing/orders/new"><Plus className="mr-2 size-4"/>New PO</Link>} />
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">{cards.map(([l,v]) => <Panel key={String(l)} className="p-5"><p className="text-xs text-muted-foreground">{l}</p><p className="mt-2 text-xl font-semibold">{String(v ?? "—")}</p></Panel>)}</div>
      <div className="mt-5 flex flex-wrap gap-2">{[["Requisitions","requisitions"],["Purchase orders","orders"],["Receipts","receipts"],["Bills","bills"],["Payments","payments"],["Returns","returns"]].map(([l,p]) => <Link key={p} className="inline-flex h-9 items-center rounded-md border px-3 text-sm" to={`/app/purchasing/${p}`}>{l}</Link>)}</div></>;
  }

  if (page === "supplier-performance") {
    const item = (data.data?.items ?? [])[0];
    return <><PageHeader eyebrow="Purchasing" title="Supplier performance" description="Metrics are derived from recorded purchase orders, receipts, bills and returns." />
      <Panel className="p-5">{item ? <pre className="overflow-auto text-xs">{JSON.stringify(item, null, 2)}</pre> : <EmptyState title="No performance data" description="No purchasing records found for this supplier." />}</Panel></>;
  }

  if (page === "detail") {
    const doc = unwrap(data.data ?? {});
    const action = (name: string, body?: unknown) => mutate.mutate({ path: `/${detailKind}/${id}/${name}`, body });
    return <><PageHeader title={`${titles[(detailKind as Kind)] ?? "Purchasing"} detail`} description="Persisted purchasing document and workflow actions." actions={<Button variant="outline" onClick={() => void data.refetch()}><RefreshCw className="mr-2 size-4"/>Refresh</Button>} />
      {msg && <p role="status" className="mb-3 text-sm text-muted-foreground">{msg}</p>}
      <Panel className="mb-5 p-5"><div className="flex flex-wrap items-start justify-between gap-4"><div><p className="text-xs text-muted-foreground">Number</p><p className="mt-1 text-lg font-semibold">{doc.number ?? id}</p></div><StatusBadge value={doc.status ?? "loading"} /><div className="flex flex-wrap gap-2">
        {detailKind === "purchase-requisitions" && doc.status === "draft" && <Button size="sm" onClick={() => action("submit")}>Submit</Button>}
        {detailKind === "purchase-requisitions" && doc.status === "submitted" && <><Button size="sm" onClick={() => action("approve")}>Approve</Button><Button size="sm" variant="outline" onClick={() => action("reject", { reason: "Rejected in UI" })}>Reject</Button></>}
        {detailKind === "purchase-requisitions" && doc.status === "approved" && <Button size="sm" onClick={() => mutate.mutate({ path: `/purchase-requisitions/${id}/create-po`, body: { supplier_id: f.supplier, warehouse_id: f.warehouse, idempotency_key: key(), unit_prices: {} } })}>Create PO</Button>}
        {detailKind === "purchase-orders" && doc.status === "draft" && <Button size="sm" onClick={() => action("submit")}>Submit</Button>}
        {detailKind === "purchase-orders" && doc.status === "pending_approval" && <Button size="sm" onClick={() => action("approve")}>Approve</Button>}
        {detailKind === "purchase-orders" && doc.status === "approved" && <Button size="sm" onClick={() => action("send")}>Mark sent</Button>}
        {detailKind === "supplier-bills" && doc.status === "draft" && <Button size="sm" onClick={() => action("post", { confirm_duplicate: false })}>Post bill</Button>}
      </div></div></Panel>
      {detailKind === "purchase-requisitions" && doc.status === "approved" && <Panel className="mb-5 p-5 grid gap-3 sm:grid-cols-2"><Field label="Supplier UUID" value={f.supplier} onChange={(v)=>set("supplier",v)} /><Field label="Warehouse UUID" value={f.warehouse} onChange={(v)=>set("warehouse",v)} /></Panel>}
      <Panel title="Document snapshot" description="Server-persisted purchasing record."><pre className="max-h-[60vh] overflow-auto p-5 text-xs leading-6">{JSON.stringify(data.data, null, 2)}</pre></Panel></>;
  }

  if (page.endsWith("-new")) {
    const createKind = page.replace("-new", "");
    const submit = (e: React.FormEvent) => {
      e.preventDefault(); setMsg("");
      if (createKind === "requisition") mutate.mutate({ path: "/purchase-requisitions", body: { branch_id: branchId, idempotency_key: key(), items: [{ product_id: f.product, quantity: f.quantity }] } });
      if (createKind === "order") mutate.mutate({ path: "/purchase-orders", body: { supplier_id: f.supplier, warehouse_id: f.warehouse, branch_id: branchId, idempotency_key: key(), items: [{ product_id: f.product, quantity: f.quantity, unit_price: f.unitPrice, discount_type: "none", discount_value: "0", tax_rate: "0" }] } });
      if (createKind === "bill") mutate.mutate({ path: "/supplier-bills", body: { purchase_order_id: f.po || undefined, supplier_id: f.supplier || undefined, branch_id: branchId, supplier_invoice_number: f.invoice, supplier_invoice_date: new Date().toISOString().slice(0,10), idempotency_key: key(), items: f.po ? undefined : [{ product_id: f.product, description: "Manual line", quantity: f.quantity, unit_price: f.unitPrice, discount_amount: "0", tax_rate: "0" }] } });
      if (createKind === "payment") mutate.mutate({ path: "/supplier-payments", body: { supplier_id: f.supplier, branch_id: branchId, amount: f.amount, payment_method: f.method, idempotency_key: key(), allocations: [{ supplier_bill_id: f.bill, amount: f.amount }] } });
      if (createKind === "return") mutate.mutate({ path: "/purchase-returns", body: { purchase_order_id: f.po, branch_id: branchId, credit_note_number: f.creditNote || null, idempotency_key: key(), items: [{ purchase_order_item_id: f.poItem, goods_receipt_item_id: f.grnItem || undefined, quantity: f.quantity }] } });
    };
    return <><PageHeader eyebrow="Purchasing" title={`Create ${createKind.replace("-", " ")}`} description="Server recalculates totals and validates stock/accounting side effects." />
      <Panel className="max-w-3xl p-5"><form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
        {["requisition","order","bill"].includes(createKind) && <Field label="Product UUID" value={f.product} onChange={(v)=>set("product",v)} required={createKind!=="bill" || !f.po} />}
        {["requisition","order","bill","return"].includes(createKind) && <Field label="Quantity" value={f.quantity} onChange={(v)=>set("quantity",v)} type="number" required />}
        {["order","bill"].includes(createKind) && <Field label="Unit price" value={f.unitPrice} onChange={(v)=>set("unitPrice",v)} type="number" required={createKind==="order" || !f.po} />}
        {["order","payment"].includes(createKind) && <Field label="Supplier UUID" value={f.supplier} onChange={(v)=>set("supplier",v)} required />}
        {["order"].includes(createKind) && <Field label="Warehouse UUID" value={f.warehouse} onChange={(v)=>set("warehouse",v)} required />}
        {["bill","return"].includes(createKind) && <Field label="Purchase order UUID (optional for bill)" value={f.po} onChange={(v)=>set("po",v)} required={createKind==="return"} />}
        {createKind === "bill" && <Field label="Supplier invoice number" value={f.invoice} onChange={(v)=>set("invoice",v)} required />}
        {createKind === "payment" && <><Field label="Amount" value={f.amount} onChange={(v)=>set("amount",v)} type="number" required /><Field label="Supplier bill UUID" value={f.bill} onChange={(v)=>set("bill",v)} required /><label className="text-xs">Method<select className="mt-1 block h-10 w-full rounded-md border bg-background px-3" value={f.method} onChange={(e)=>set("method",e.target.value)}>{["bank_transfer","cash","card","cheque","other"].map(m=><option key={m}>{m}</option>)}</select></label></>}
        {createKind === "return" && <><Field label="PO item UUID" value={f.poItem} onChange={(v)=>set("poItem",v)} required /><Field label="GRN item UUID (optional)" value={f.grnItem} onChange={(v)=>set("grnItem",v)} /><Field label="Credit note number" value={f.creditNote} onChange={(v)=>set("creditNote",v)} /></>}
        <datalist id="product-ids">{(products.data?.items ?? []).map((p: RecordRow) => <option key={p.id} value={p.id}>{p.sku} {p.name}</option>)}</datalist>
        <datalist id="supplier-ids">{(suppliers.data?.items ?? []).map((s: RecordRow) => <option key={s.id} value={s.id}>{s.company_name}</option>)}</datalist>
        <datalist id="warehouse-ids">{(warehouses.data ?? []).map((w: RecordRow) => <option key={w.id} value={w.id}>{w.name}</option>)}</datalist>
        {msg && <p role="status" className="sm:col-span-2 text-sm text-muted-foreground">{msg}</p>}
        <div className="sm:col-span-2"><Button disabled={mutate.isPending}>{mutate.isPending ? "Saving…" : "Save"}</Button></div>
      </form></Panel></>;
  }

  const title = listKind ? titles[listKind] : "Purchasing";
  const createPath = listKind === "requisitions" ? "/app/purchasing/requisitions/new" : listKind === "purchase-orders" ? "/app/purchasing/orders/new" : listKind === "supplier-bills" ? "/app/purchasing/bills/new" : listKind === "supplier-payments" ? "/app/purchasing/payments/new" : listKind === "purchase-returns" ? "/app/purchasing/returns/new" : undefined;
  return <><PageHeader eyebrow="Purchasing" title={title} description={`Manage ${title.toLowerCase()} for this organization.`} actions={createPath ? <Link className="inline-flex h-9 items-center rounded-md bg-primary px-4 text-sm font-medium text-primary-foreground" to={createPath}><Plus className="mr-2 size-4"/>Create</Link> : undefined} />
    {msg && <p role="status" className="mb-3 text-sm text-muted-foreground">{msg}</p>}
    <Panel className="overflow-hidden"><div className="flex flex-col gap-3 border-b p-4 sm:flex-row sm:items-center sm:justify-between"><div className="relative w-full sm:max-w-sm"><Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" /><input aria-label="Search purchasing records" className="h-10 w-full rounded-md border bg-background pl-9 pr-3 text-sm" value={search} onChange={(e)=>setSearch(e.target.value)} placeholder="Search documents…" /></div><span className="text-xs text-muted-foreground">{data.data?.total ?? filtered.length} records</span></div>
      {data.isLoading ? <div className="p-8 text-sm text-muted-foreground">Loading…</div> : data.isError ? <div role="alert" className="p-8 text-sm text-destructive">Could not load records.</div> : <div className="overflow-x-auto"><table className="w-full min-w-[760px] text-left text-xs"><thead className="bg-muted/40 text-muted-foreground"><tr>{["Number","Party","Date","Amount","Status","Open"].map(h=><th key={h} className="px-4 py-3 font-semibold">{h}</th>)}</tr></thead><tbody className="divide-y">{filtered.map((r) => { const detailPath = listKind === "requisitions" ? `/app/purchasing/requisitions/${r.id}` : listKind === "purchase-orders" ? `/app/purchasing/orders/${r.id}` : listKind === "supplier-bills" ? `/app/purchasing/bills/${r.id}` : listKind === "supplier-payments" ? `/app/purchasing/payments/${r.id}` : listKind === "purchase-returns" ? `/app/purchasing/returns/${r.id}` : `/app/purchasing/receipts/${r.id}`; return <tr key={r.id} className="hover:bg-muted/20"><td className="px-4 py-3 font-medium">{r.number ?? r.id}</td><td className="px-4 py-3">{r.supplier_name_snapshot ?? r.supplier_id ?? "—"}</td><td className="px-4 py-3">{r.order_date ?? r.payment_date ?? r.supplier_invoice_date ?? r.return_date ?? r.received_at ?? "—"}</td><td className="px-4 py-3">{money(r.grand_total ?? r.amount ?? r.total_amount, r.currency)}</td><td className="px-4 py-3"><StatusBadge value={r.status ?? "posted"} /></td><td className="px-4 py-3">{listKind !== "goods-receipts" ? <Link className="text-primary hover:underline" to={detailPath}>Open</Link> : "—"}</td></tr>; })}</tbody></table>{filtered.length === 0 && <EmptyState title="No records found" description="Create a document or adjust search." />}</div>}
    </Panel></>;
}

function Field({ label, value, onChange, required = false, type = "text" }: { label: string; value: string; onChange: (v: string) => void; required?: boolean; type?: string }) {
  return <label className="text-xs font-medium">{label}<input className="mt-1 block h-10 w-full rounded-md border bg-background px-3 text-sm font-normal" type={type} value={value} onChange={(e)=>onChange(e.target.value)} required={required} min={type==="number"?"0":undefined} step={type==="number"?"any":undefined} /></label>;
}
