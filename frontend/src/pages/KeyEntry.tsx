import { Shield } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Button, ErrorText, Input } from "@/components/ui";

type Props = { onSubmit: (key: string) => void; error: unknown; pending: boolean };

export function KeyEntry({ onSubmit, error, pending }: Props) {
  const [value, setValue] = useState("");
  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (value.trim()) onSubmit(value.trim());
  };
  return (
    <main className="grid min-h-screen place-items-center px-4">
      <form onSubmit={handleSubmit} className="w-full max-w-sm space-y-3 rounded-lg border border-border bg-surface p-5 shadow-sm">
        <h1 className="flex items-center gap-2 text-sm font-semibold">
          <Shield size={16} className="text-accent" aria-hidden /> AEGIS ML console
        </h1>
        <div className="space-y-1">
          <label htmlFor="api-key" className="block text-xs font-medium">
            API key
          </label>
          <Input
            id="api-key"
            type="password"
            autoComplete="off"
            spellCheck={false}
            className="w-full font-mono"
            placeholder="aegis_…"
            value={value}
            onChange={(e) => setValue(e.target.value)}
          />
          <p className="text-[11px] text-muted">
            Kept in this tab's sessionStorage only. Issued by <code className="font-mono">aegis bootstrap</code>.
          </p>
        </div>
        <ErrorText error={error} />
        <Button type="submit" variant="primary" className="w-full" disabled={pending || !value.trim()}>
          {pending ? "Checking…" : "Sign in"}
        </Button>
      </form>
    </main>
  );
}
