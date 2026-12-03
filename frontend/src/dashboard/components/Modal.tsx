import { useEffect, useRef } from "react";
import type { PropsWithChildren, ReactNode } from "react";
import { X } from "lucide-react";
import { Button } from "@/components/ui/button";

export function Modal({
  open,
  onClose,
  title,
  description,
  children,
  footer,
}: PropsWithChildren<{
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  footer?: ReactNode;
}>) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const node = dialog.current;
    if (!node) return;
    if (open && !node.open) node.showModal();
    if (!open && node.open) node.close();
  }, [open]);

  return <dialog
    ref={dialog}
    aria-labelledby="modal-title"
    aria-describedby={description ? "modal-description" : undefined}
    onClose={onClose}
    onClick={(event) => { if (event.target === event.currentTarget) onClose(); }}
    className="m-auto w-[min(92vw,560px)] rounded-2xl border bg-card p-0 text-card-foreground shadow-2xl backdrop:bg-black/45"
  >
    <div className="flex items-start justify-between gap-5 border-b px-6 py-5">
      <div><h2 id="modal-title" className="text-lg font-semibold tracking-tight">{title}</h2>{description && <p id="modal-description" className="mt-1 text-xs leading-5 text-muted-foreground">{description}</p>}</div>
      <Button variant="ghost" size="icon" className="-mr-2 -mt-1 size-8 shrink-0" onClick={onClose} aria-label="Close dialog"><X className="size-4" /></Button>
    </div>
    <div className="max-h-[70vh] overflow-y-auto px-6 py-5">{children}</div>
    {footer && <div className="flex justify-end gap-2 border-t bg-muted/20 px-6 py-4">{footer}</div>}
  </dialog>;
}
