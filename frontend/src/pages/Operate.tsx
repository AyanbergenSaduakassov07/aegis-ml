import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api, call, ENVIRONMENTS, type Environment, type S } from "@/api/client";
import { Badge, Button, Empty, ErrorText, fmtTime, Mono, Section, statusTone, Table } from "@/components/ui";

function Revisions({ projectId, deploymentId }: { projectId: string; deploymentId: string }) {
  const revs = useQuery({
    queryKey: ["project", projectId, "revisions", deploymentId],
    queryFn: () => call(api.GET("/api/v1/deployments/{deployment_id}/revisions", { params: { path: { deployment_id: deploymentId } } })),
  });
  if (revs.error) return <ErrorText error={revs.error} />;
  return (
    <ol className="space-y-0.5" aria-label="Revision history">
      {(revs.data ?? []).map((r) => (
        <li key={r.revision} className="flex flex-wrap items-center gap-1.5 text-[11px]">
          <span className="font-mono text-muted">r{r.revision}</span>
          <Badge tone={statusTone(r.status)}>{r.status}</Badge>
          <Mono value={r.release_id} keep={8} />
          <span className="text-muted">{fmtTime(r.created_at)}</span>
          {r.message && <span className="text-muted">{r.message}</span>}
        </li>
      ))}
    </ol>
  );
}

export function DeploymentsSection({ projectId }: { projectId: string }) {
  const deps = useQuery({
    // Keys under ["project", projectId] so every release action refreshes them.
    queryKey: ["project", projectId, "deployments"],
    queryFn: () => call(api.GET("/api/v1/projects/{project_id}/deployments", { params: { path: { project_id: projectId } } })),
  });
  const rows: S["DeploymentOut"][] = deps.data ?? [];
  return (
    <Section title="Deployments">
      <ErrorText error={deps.error} />
      {deps.data && rows.length === 0 && <Empty>Nothing deployed.</Empty>}
      {rows.length > 0 && (
        <Table head={["Environment", "Status", "Revision", "Desired release", "Observed release", "Endpoint", "Updated", "History"]}>
          {rows.map((d) => (
            <tr key={d.id} data-testid={`deployment-${d.environment}`}>
              <td className="font-medium">{d.environment}</td>
              <td>
                <Badge tone={statusTone(d.status)}>{d.status}</Badge>
                {d.message && <div className="mt-0.5 max-w-xs text-[11px] text-muted">{d.message}</div>}
              </td>
              <td className="font-mono">r{d.revision}</td>
              <td><Mono value={d.desired_release_id} keep={8} /></td>
              <td>{d.observed_release_id ? <Mono value={d.observed_release_id} keep={8} /> : <span className="text-muted">none</span>}</td>
              <td className="font-mono text-[11px]">{d.endpoint_url ?? <span className="text-muted">none</span>}</td>
              <td className="whitespace-nowrap text-muted">{fmtTime(d.updated_at)}</td>
              <td><Revisions projectId={projectId} deploymentId={d.id} /></td>
            </tr>
          ))}
        </Table>
      )}
    </Section>
  );
}

/** Parse pasted JSON into rows of numbers; returns an error string instead of throwing. */
export function parseRows(text: string): number[][] | string {
  let v: unknown;
  try {
    v = JSON.parse(text);
  } catch (e) {
    return `invalid JSON: ${(e as Error).message}`;
  }
  const ok = Array.isArray(v) && v.length > 0 && v.every((r) => Array.isArray(r) && r.every((x) => typeof x === "number"));
  return ok ? (v as number[][]) : "expected a non-empty JSON array of number arrays, e.g. [[1.0, 2.0, …]]";
}

export function PredictPanel({ projectId }: { projectId: string }) {
  const [env, setEnv] = useState<Environment>("staging");
  const [text, setText] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);
  const predict = useMutation({
    mutationFn: (rows: number[][]) =>
      call(api.POST("/api/v1/projects/{project_id}/environments/{environment}/predict", {
        params: { path: { project_id: projectId, environment: env } },
        body: { instances: rows },
      })),
  });
  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const rows = parseRows(text);
    setLocalError(typeof rows === "string" ? rows : null);
    if (typeof rows !== "string") predict.mutate(rows);
  };

  return (
    <Section title="Predict">
      <form onSubmit={handleSubmit} className="space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <label className="flex items-center gap-1.5 text-xs">
            <span className="text-muted">Environment</span>
            <select className="h-7 rounded-md border border-border bg-surface px-1 text-xs" value={env} onChange={(e) => setEnv(e.target.value as Environment)}>
              {ENVIRONMENTS.map((x) => <option key={x} value={x}>{x}</option>)}
            </select>
          </label>
          <Button type="submit" variant="primary" size="sm" disabled={predict.isPending}>
            {predict.isPending ? "Sending…" : "Send"}
          </Button>
        </div>
        <label htmlFor="predict-rows" className="block text-[11px] text-muted">
          Rows (JSON array of feature arrays; the reference model takes 30 features per row)
        </label>
        <textarea
          id="predict-rows"
          rows={5}
          spellCheck={false}
          className="w-full rounded-md border border-border bg-surface p-2 font-mono text-[11px]"
          placeholder="[[17.99, 10.38, …], […]]"
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
      </form>
      {localError && <ErrorText error={new Error(localError)} />}
      <ErrorText error={predict.error} />
      {predict.data && (
        <dl className="mt-2 grid grid-cols-[max-content_1fr] gap-x-3 gap-y-1 text-xs" data-testid="predict-result">
          <dt className="text-muted">Predictions</dt>
          <dd className="font-mono">{JSON.stringify(predict.data.predictions)}</dd>
          <dt className="text-muted">Release</dt>
          <dd><Mono value={predict.data.release_id} keep={8} /></dd>
          <dt className="text-muted">Latency</dt>
          <dd className="font-mono">{predict.data.latency_ms.toFixed(1)} ms</dd>
        </dl>
      )}
    </Section>
  );
}
