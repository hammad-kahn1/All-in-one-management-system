import type { ReactNode } from "react";
import { flexRender, getCoreRowModel, useReactTable } from "@tanstack/react-table";
import type { ColumnDef } from "@tanstack/react-table";

export function PageHeader({
  eyebrow,
  title,
  description,
  actions,
}: {
  eyebrow?: string;
  title: string;
  description: string;
  actions?: ReactNode;
}) {
  return <div className="mb-6 flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
    <div className="min-w-0">
      {eyebrow && <p className="mb-1 text-[11px] font-semibold uppercase tracking-[0.15em] text-primary">{eyebrow}</p>}
      <h1 className="text-2xl font-semibold tracking-tight sm:text-[28px]">{title}</h1>
      <p className="mt-1.5 max-w-2xl text-sm text-muted-foreground">{description}</p>
    </div>
    {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
  </div>;
}

export function Panel({
  title,
  description,
  action,
  children,
  className = "",
}: {
  title?: string;
  description?: string;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return <section className={`rounded-xl border bg-card shadow-sm ${className}`}>
    {(title || description || action) && <div className="flex items-start justify-between gap-4 border-b px-5 py-4">
      <div>{title && <h2 className="text-sm font-semibold">{title}</h2>}{description && <p className="mt-1 text-xs text-muted-foreground">{description}</p>}</div>
      {action}
    </div>}
    {children}
  </section>;
}

export function EmptyState({ title, description, icon }: { title: string; description: string; icon?: ReactNode }) {
  return <div className="flex min-h-40 flex-col items-center justify-center px-5 py-8 text-center">
    {icon && <div className="mb-3 flex size-10 items-center justify-center rounded-xl bg-muted text-muted-foreground">{icon}</div>}
    <p className="text-sm font-medium">{title}</p>
    <p className="mt-1 max-w-sm text-xs leading-5 text-muted-foreground">{description}</p>
  </div>;
}

export function StatusBadge({ value }: { value: string }) {
  const style = value === "active" ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300" : value === "invited" ? "bg-blue-500/10 text-blue-700 dark:text-blue-300" : value === "suspended" || value === "revoked" || value === "inactive" ? "bg-amber-500/10 text-amber-700 dark:text-amber-300" : "bg-muted text-muted-foreground";
  return <span className={`inline-flex items-center rounded-full px-2.5 py-1 text-[10px] font-semibold capitalize ${style}`}>{value}</span>;
}

export function DataTable<TData extends object>({
  columns,
  data,
  emptyTitle = "Nothing here yet",
  emptyDescription = "When records are available, they will appear here.",
}: {
  columns: ColumnDef<TData, any>[];
  data: TData[];
  emptyTitle?: string;
  emptyDescription?: string;
}) {
  const table = useReactTable({ data, columns, getCoreRowModel: getCoreRowModel() });
  if (!data.length) return <EmptyState title={emptyTitle} description={emptyDescription} />;
  return <div className="w-full overflow-x-auto">
    <table className="w-full min-w-[680px] text-left text-xs">
      <thead className="bg-muted/40 text-[10px] uppercase tracking-wider text-muted-foreground">
        {table.getHeaderGroups().map((group) => <tr key={group.id}>{group.headers.map((header) => <th key={header.id} className="px-5 py-3 font-semibold">{header.isPlaceholder ? null : flexRender(header.column.columnDef.header, header.getContext())}</th>)}</tr>)}
      </thead>
      <tbody className="divide-y divide-border">
        {table.getRowModel().rows.map((row) => <tr key={row.id} className="transition-colors hover:bg-muted/25">{row.getVisibleCells().map((cell) => <td key={cell.id} className="px-5 py-3.5 align-middle">{flexRender(cell.column.columnDef.cell, cell.getContext())}</td>)}</tr>)}
      </tbody>
    </table>
  </div>;
}

export function FormError({ children }: { children: ReactNode }) {
  return <p role="alert" className="rounded-lg border border-destructive/20 bg-destructive/5 px-3 py-2.5 text-xs text-destructive">{children}</p>;
}

export function FormLabel({ htmlFor, children }: { htmlFor: string; children: ReactNode }) {
  return <label htmlFor={htmlFor} className="mb-1.5 block text-xs font-medium">{children}</label>;
}
