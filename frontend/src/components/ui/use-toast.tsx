"use client";

import * as React from "react";

type ToastAction = {
  type: "add" | "remove";
  id?: string;
};

type Toast = {
  id: string;
  title: string;
  description: string | null;
  variant?: "default" | "destructive";
  action?: React.ReactNode;
  status?: "idle" | "pending";
};

const [toasts, setToasts] = React.useState<Toast[]>([]);

function useToast() {
  return {
    toast: (props: Omit<Toast, "id"> & { id?: string }) => {
      const id = props.id || Math.random().toString(36).substr(2, 9);
      const newToast: Toast = {
        id,
        ...props,
        status: "idle",
      };
      setToasts((prev) => {
        if (props.type === "add") {
          return [...prev, newToast];
        }
        return prev.filter((t) => t.id !== id);
      });
    },
    dismiss: (id: string) => setToasts((prev) => prev.filter((t) => t.id !== id)),
    remove: (id: string) => setToasts((prev) => prev.filter((t) => t.id !== id)),
  };
}

export { useToast };