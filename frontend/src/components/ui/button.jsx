import React from "react";
import { cn } from "../../lib/utils";

const VARIANTS = {
  default:
    "bg-[var(--primary)] text-white hover:bg-[var(--primary-hover)] shadow-sm border border-transparent",
  secondary:
    "bg-[var(--surface-subtle)] text-[var(--text)] hover:bg-[var(--surface-tint)] border border-[var(--border)]",
  outline:
    "bg-transparent text-[var(--text)] border border-[var(--border-strong)] hover:bg-[var(--surface-tint)]",
  ghost:
    "bg-transparent text-[var(--text)] border border-transparent hover:bg-[var(--surface-tint)]",
  destructive:
    "bg-[var(--danger)] text-white hover:bg-[var(--danger-hover)] border border-transparent",
};

const SIZES = {
  default: "px-4 py-2 text-sm rounded-lg",
  sm: "px-2.5 py-1.5 text-xs rounded-lg",
  lg: "px-5 py-2.5 text-base rounded-xl",
  icon: "h-8 w-8 p-0 rounded-lg",
};

export const Button = React.forwardRef(function Button(
  { className, variant = "default", size = "default", type = "button", ...props },
  ref
) {
  return (
    <button
      ref={ref}
      type={type}
      className={cn(
        "inline-flex items-center justify-center gap-1.5 font-semibold whitespace-nowrap transition-colors cursor-pointer disabled:opacity-50 disabled:pointer-events-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--primary)]",
        VARIANTS[variant] || VARIANTS.default,
        SIZES[size] || SIZES.default,
        className
      )}
      {...props}
    />
  );
});
