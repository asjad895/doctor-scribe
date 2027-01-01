import React from "react";
import { cn } from "../../lib/utils";

const VARIANTS = {
  default: "bg-[var(--surface-subtle)] text-[var(--text)] border-[var(--border)]",
  secondary: "bg-[var(--primary-soft)] text-[var(--primary)] border-[var(--primary-border)]",
  success: "bg-[var(--kind-mcp-bg)] text-[var(--kind-mcp-fg)] border-[var(--kind-mcp-border)]",
  warning: "bg-[var(--warn-bg)] text-[var(--warn-border)] border-[var(--warn-border)]/40",
  info: "bg-[var(--kind-external-bg)] text-[var(--kind-external-fg)] border-[var(--kind-external-border)]",
  violet: "bg-[var(--kind-embedding-bg)] text-[var(--kind-embedding-fg)] border-[var(--kind-embedding-border)]",
  native: "bg-[var(--kind-native-bg)] text-[var(--kind-native-fg)] border-[var(--kind-native-border)]",
  outline: "bg-transparent text-[var(--muted)] border-[var(--border)]",
};

export function Badge({ className, variant = "default", ...props }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[0.72rem] font-semibold leading-tight whitespace-nowrap",
        VARIANTS[variant] || VARIANTS.default,
        className
      )}
      {...props}
    />
  );
}
