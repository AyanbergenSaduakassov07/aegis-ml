// shadcn/ui-style primitives (cva + tailwind-merge), trimmed to what the console uses.
import { cva, type VariantProps } from "class-variance-authority";
import { clsx, type ClassValue } from "clsx";
import { Check, Copy } from "lucide-react";
import { useState, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode } from "react";
import { twMerge } from "tailwind-merge";
import { ApiError } from "@/api/client";

export const cn = (...c: ClassValue[]): string => twMerge(clsx(c));

const buttonVariants = cva(
  "inline-flex items-center justify-center gap-1.5 rounded-md text-xs font-medium whitespace-nowrap transition-colors disabled:pointer-events-none disabled:opacity-50",
  {
    variants: {
      variant: {
        primary: "bg-accent text-accent-fg hover:opacity-90 active:opacity-80",
        outline: "border border-border bg-surface hover:bg-surface-2 active:bg-border",
        ghost: "hover:bg-surface-2 text-muted hover:text-fg",
      },
      size: { sm: "h-6 px-2", md: "h-7 px-3", icon: "h-6 w-6" },
    },
    defaultVariants: { variant: "outline", size: "md" },
  },
);

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & VariantProps<typeof buttonVariants>;

export function Button({ className, variant, size, type = "button", ...props }: ButtonProps) {
  return <button type={type} className={cn(buttonVariants({ variant, size }), className)} {...props} />;
}

export function Input({ className, ...props }: InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      className={cn(
        "h-7 rounded-md border border-border bg-surface px-2 text-xs placeholder:text-muted",
        className,
      )}
      {...props}
    />
  );
}

const badgeVariants = cva("inline-flex items-center rounded px-1.5 py-px text-[11px] font-medium", {
  variants: {
    tone: {
      ok: "bg-ok-bg text-ok",
      bad: "bg-bad-bg text-bad",
      warn: "bg-warn-bg text-warn",
      neutral: "bg-surface-2 text-muted",
    },
  },
  defaultVariants: { tone: "neutral" },
});

export function Badge({ tone, children }: VariantProps<typeof badgeVariants> & { children: ReactNode }) {
  return <span className={badgeVariants({ tone })}>{children}</span>;
}

export function statusTone(s: string): "ok" | "bad" | "warn" | "neutral" {
  if (s === "ready" || s === "success" || s === "passed") return "ok";
  if (s === "failed" || s === "denied") return "bad";
  if (s === "pending") return "warn";
  return "neutral";
}

/** Truncated monospace value; full value on hover (title) and via copy button. */
export function Mono({ value, keep = 12 }: { value: string; keep?: number }) {
  const [copied, setCopied] = useState(false);
  const short = value.length > keep + 1 ? `${value.slice(0, keep)}…` : value;
  const copy = () =>
    navigator.clipboard.writeText(value).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1200);
    });
  return (
    <span className="inline-flex items-center gap-1 font-mono text-[11px]">
      <span title={value}>{short}</span>
      <button
        type="button"
        onClick={copy}
        aria-label={`Copy ${value}`}
        className="rounded p-0.5 text-muted hover:bg-surface-2 hover:text-fg"
      >
        {copied ? <Check size={11} /> : <Copy size={11} />}
      </button>
    </span>
  );
}

/** Shows an API failure with HTTP status and the server `detail` verbatim. */
export function ErrorText({ error }: { error: unknown }) {
  if (!error) return null;
  const status = error instanceof ApiError ? error.status : undefined;
  const msg = error instanceof Error ? error.message : String(error);
  return (
    <p role="alert" className="rounded-md border border-bad/30 bg-bad-bg px-2 py-1 text-xs text-bad">
      {status !== undefined && <span className="mr-1.5 font-mono font-semibold">{status}</span>}
      {msg}
    </p>
  );
}

export function Section({ title, actions, children }: { title: string; actions?: ReactNode; children: ReactNode }) {
  const id = `sec-${title.toLowerCase().replace(/\W+/g, "-")}`;
  return (
    <section aria-labelledby={id} className="rounded-lg border border-border bg-surface">
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-3 py-2">
        <h2 id={id} className="text-xs font-semibold tracking-wide text-muted uppercase">
          {title}
        </h2>
        {actions}
      </header>
      <div className="p-3">{children}</div>
    </section>
  );
}

export function Table({ head, children }: { head: string[]; children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-xs">
        <thead>
          <tr className="text-left text-muted">
            {head.map((h) => (
              <th key={h} scope="col" className="border-b border-border px-2 py-1.5 font-medium">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="[&_td]:border-b [&_td]:border-border [&_td]:px-2 [&_td]:py-1.5 [&_td]:align-top [&_tr:last-child_td]:border-0">
          {children}
        </tbody>
      </table>
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="py-2 text-xs text-muted">{children}</p>;
}

export const fmtTime = (iso: string): string => new Date(iso).toLocaleString();
