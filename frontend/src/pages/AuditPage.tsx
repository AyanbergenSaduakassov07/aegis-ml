import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, call } from "@/api/client";
import { Badge, Empty, ErrorText, fmtTime, Mono, Section, statusTone, Table } from "@/components/ui";

const OUTCOMES = ["all", "success", "denied", "failed"] as const;
const LIMIT = 500;

export function AuditPage() {
  const [outcome, setOutcome] = useState<(typeof OUTCOMES)[number]>("all");
  const events = useQuery({
    queryKey: ["audit"],
    queryFn: () => call(api.GET("/api/v1/audit-events", { params: { query: { limit: LIMIT } } })),
  });
  // shortcut: the API has no outcome filter, so this filters the latest LIMIT rows client-side; add a query param when the log grows.
  const rows = (events.data ?? []).filter((e) => outcome === "all" || e.outcome === outcome);

  return (
    <div className="space-y-4">
      <h1 className="text-base font-semibold">Audit log</h1>
      <Section
        title={`Events (latest ${LIMIT})`}
        actions={
          <label className="flex items-center gap-1.5 text-xs">
            <span className="text-muted">Outcome</span>
            <select
              className="h-6 rounded-md border border-border bg-surface px-1 text-xs"
              value={outcome}
              onChange={(e) => setOutcome(e.target.value as (typeof OUTCOMES)[number])}
            >
              {OUTCOMES.map((o) => <option key={o} value={o}>{o}</option>)}
            </select>
          </label>
        }
      >
        <ErrorText error={events.error} />
        {events.data && rows.length === 0 && <Empty>No events match.</Empty>}
        {rows.length > 0 && (
          <Table head={["#", "Time", "Action", "Outcome", "Subject", "Actor", "Data"]}>
            {rows.map((e) => (
              <tr key={e.id}>
                <td className="font-mono text-muted">{e.id}</td>
                <td className="whitespace-nowrap text-muted">{fmtTime(e.created_at)}</td>
                <td className="font-mono">{e.action}</td>
                <td><Badge tone={statusTone(e.outcome)}>{e.outcome}</Badge></td>
                <td>
                  <span className="text-muted">{e.subject_type} </span>
                  <Mono value={e.subject_id} keep={8} />
                </td>
                <td>{e.actor_id ? <Mono value={e.actor_id} keep={8} /> : <span className="text-muted">system</span>}</td>
                <td className="max-w-md font-mono text-[11px] break-all text-muted">{JSON.stringify(e.data)}</td>
              </tr>
            ))}
          </Table>
        )}
      </Section>
    </div>
  );
}
