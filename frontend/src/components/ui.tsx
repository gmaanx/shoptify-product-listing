import React from "react";
import { clsx } from "clsx";
import { twMerge } from "tailwind-merge";
import { AlertCircle, CheckCircle2, Info, Loader2, TriangleAlert } from "lucide-react";

export function cn(...inputs: (string | undefined | null | false)[]) {
  return twMerge(clsx(inputs));
}

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "outline" | "danger" | "ghost" | "success";
  size?: "sm" | "md" | "lg";
  loading?: boolean;
}

export function Button({
  variant = "primary",
  size = "md",
  loading = false,
  disabled,
  className,
  children,
  ...props
}: ButtonProps) {
  const variants: Record<string, string> = {
    primary:
      "bg-blue-700 text-white hover:bg-blue-800 active:bg-blue-900 border border-blue-700",
    secondary:
      "bg-slate-900 text-white hover:bg-slate-800 active:bg-slate-950 border border-slate-900",
    outline:
      "bg-white text-slate-800 border border-slate-300 hover:bg-slate-50 active:bg-slate-100",
    danger:
      "bg-red-700 text-white hover:bg-red-800 active:bg-red-900 border border-red-700",
    success:
      "bg-emerald-700 text-white hover:bg-emerald-800 active:bg-emerald-900 border border-emerald-700",
    ghost:
      "bg-transparent text-slate-700 hover:bg-slate-100 active:bg-slate-200 border border-transparent",
  };

  const sizes: Record<string, string> = {
    sm: "px-2.5 py-1.5 text-xs font-medium rounded-md gap-1.5",
    md: "px-3.5 py-2 text-sm font-medium rounded-lg gap-2",
    lg: "px-4 py-2.5 text-sm font-semibold rounded-lg gap-2",
  };

  return (
    <button
      disabled={disabled || loading}
      className={cn(
        "inline-flex items-center justify-center transition-colors duration-150 disabled:opacity-50 disabled:cursor-not-allowed select-none",
        variants[variant],
        sizes[size],
        className
      )}
      {...props}
    >
      {loading && <Loader2 className="w-4 h-4 animate-spin shrink-0" />}
      {children}
    </button>
  );
}

const STATUS_MAP: Record<string, { label: string; classes: string }> = {
  draft: { label: "Draft", classes: "bg-slate-100 text-slate-700 border-slate-300" },
  uploaded: { label: "Uploaded", classes: "bg-sky-50 text-sky-800 border-sky-200" },
  processing_images: { label: "Processing Images", classes: "bg-blue-50 text-blue-800 border-blue-200" },
  identifying_product: { label: "Identifying Product", classes: "bg-indigo-50 text-indigo-800 border-indigo-200" },
  generating_content: { label: "Generating Content", classes: "bg-indigo-50 text-indigo-800 border-indigo-200" },
  needs_review: { label: "Needs Review", classes: "bg-amber-50 text-amber-900 border-amber-300" },
  ready_for_submission: { label: "Approved / Ready", classes: "bg-emerald-50 text-emerald-800 border-emerald-300" },
  submitting: { label: "Submitting", classes: "bg-blue-50 text-blue-800 border-blue-200" },
  submitted: { label: "Submitted", classes: "bg-emerald-100 text-emerald-900 border-emerald-300" },
  failed: { label: "Failed", classes: "bg-red-50 text-red-800 border-red-300" },
  cancelled: { label: "Cancelled", classes: "bg-slate-100 text-slate-600 border-slate-300" },
  queued: { label: "Queued", classes: "bg-slate-100 text-slate-700 border-slate-300" },
  running: { label: "Running", classes: "bg-blue-50 text-blue-800 border-blue-200" },
  completed: { label: "Completed", classes: "bg-emerald-50 text-emerald-800 border-emerald-300" },
};

export function StatusPill({ status }: { status: string }) {
  const cfg = STATUS_MAP[status] || {
    label: status.replace(/_/g, " "),
    classes: "bg-slate-100 text-slate-700 border-slate-300",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium border capitalize whitespace-nowrap",
        cfg.classes
      )}
    >
      {cfg.label}
    </span>
  );
}

export function AlertBanner({
  tone = "info",
  title,
  children,
  action,
}: {
  tone?: "info" | "warning" | "error" | "success";
  title: string;
  children?: React.ReactNode;
  action?: React.ReactNode;
}) {
  const tones = {
    info: {
      box: "bg-blue-50/80 border-blue-200 text-blue-950",
      Icon: Info,
      iconClass: "text-blue-700",
    },
    warning: {
      box: "bg-amber-50/90 border-amber-300 text-amber-950",
      Icon: TriangleAlert,
      iconClass: "text-amber-700",
    },
    error: {
      box: "bg-red-50 border-red-300 text-red-950",
      Icon: AlertCircle,
      iconClass: "text-red-700",
    },
    success: {
      box: "bg-emerald-50 border-emerald-300 text-emerald-950",
      Icon: CheckCircle2,
      iconClass: "text-emerald-700",
    },
  }[tone];

  const Icon = tones.Icon;
  return (
    <div
      role={tone === "error" ? "alert" : "status"}
      className={cn("rounded-xl border p-3.5 flex items-start justify-between gap-3", tones.box)}
    >
      <div className="flex items-start gap-2.5">
        <Icon className={cn("w-4 h-4 mt-0.5 shrink-0", tones.iconClass)} />
        <div className="text-sm">
          <p className="font-semibold">{title}</p>
          {children && <div className="mt-0.5 text-xs opacity-90 leading-relaxed">{children}</div>}
        </div>
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-lg bg-slate-200/80", className)} />;
}
