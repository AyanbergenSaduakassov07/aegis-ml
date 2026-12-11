import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api, call, ENVIRONMENTS, type Environment, type S } from "@/api/client";
import { Badge, Button, Empty, ErrorText, fmtTime, Input, Mono, Section, Table } from "@/components/ui";
import { DeploymentsSection, PredictPanel } from "@/pages/Operate";

/** Invalidate everything under this project plus the audit log after any action, success or denial. */
export function useRefresh(projectId: string): () => Promise<void> {
  const qc = useQueryClient();
  return async () => {
    await Promise.all([
      qc.invalidateQueries({ queryKey: ["project", projectId] }),
      qc.invalidateQueries({ queryKey: ["audit"] }),
    ]);
  };
}

/** Label of the row an action failed on, so a denial reads "release 1a2b… approve production: 403 …". */
function ActionError({ label, error }: { label?: string; error: unknown }) {
  if (!error) return null;
  return (
    <div className="mb-2 space-y-0.5">
      {label && <p className="text-[11px] text-muted">{label}</p>}
      <ErrorText error={error} />
    </div>
  );
}

const short = (id: string) => `${id.slice(0, 8)}…`;

function TrainForm({ projectId }: { projectId: string }) {
  const refresh = useRefresh(projectId);
  const [c, setC] = useState("1.0");
  const [maxIter, setMaxIter] = useState("500");
  const train = useMutation({
    mutationFn: () =>
      call(api.POST("/api/v1/projects/{project_id}/training-runs", {
        params: { path: { project_id: projectId } },
        body: { C: Number(c), max_iter: Number(maxIter) },
      })),
    onSettled: refresh,
  });
  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    train.mutate();
  };
  return (
    <form onSubmit={handleSubmit} className="flex flex-wrap items-center gap-2">
      <label className="flex items-center gap-1 text-xs">
        <span className="text-muted">C</span>
        <Input aria-label="C" className="w-24 font-mono" inputMode="decimal" value={c} onChange={(e) => setC(e.target.value)} />
      </label>
      <label className="flex items-center gap-1 text-xs">
        <span className="text-muted">max_iter</span>
        <Input aria-label="max_iter" className="w-20 font-mono" inputMode="numeric" value={maxIter} onChange={(e) => setMaxIter(e.target.value)} />
      </label>
      <Button type="submit" variant="primary" size="sm" disabled={train.isPending}>
        {train.isPending ? "Training…" : "Train"}
      </Button>
      {train.error && <div className="w-full"><ErrorText error={train.error} /></div>}
    </form>
  );
}

function ModelVersions({ projectId, versions }: { projectId: string; versions: S["ModelVersionOut"][] }) {
  const refresh = useRefresh(projectId);
  const evaluate = useMutation({
    mutationFn: (id: string) =>
      call(api.POST("/api/v1/model-versions/{model_version_id}/evaluations", { params: { path: { model_version_id: id } } })),
    onSettled: refresh,
  });
  return (
    <Section title="Model versions" actions={<TrainForm projectId={projectId} />}>
      <ActionError label={evaluate.variables && `evaluate version ${short(evaluate.variables)}`} error={evaluate.error} />
      {versions.length === 0 && <Empty>No model versions. Train one.</Empty>}
      {versions.length > 0 && (
        <Table head={["Version", "Config", "Artifact digest", "Dataset digest", "MLflow run", "Created", ""]}>
          {versions.map((v) => (
            <tr key={v.id} data-testid="model-version-row">
              <td className="font-mono">{v.mlflow_model_name} v{v.mlflow_version}</td>
              <td className="font-mono text-[11px]">{Object.entries(v.training_config).map(([k, x]) => `${k}=${String(x)}`).join(" ")}</td>
              <td><Mono value={v.artifact_digest} /></td>
              <td><Mono value={v.dataset_digest} /></td>
              <td><Mono value={v.mlflow_run_id} keep={8} /></td>
              <td className="whitespace-nowrap text-muted">{fmtTime(v.created_at)}</td>
              <td className="text-right">
                <Button size="sm" onClick={() => evaluate.mutate(v.id)} disabled={evaluate.isPending}>
                  {evaluate.isPending && evaluate.variables === v.id ? "Evaluating…" : "Evaluate"}
                </Button>
              </td>
            </tr>
          ))}
        </Table>
      )}
    </Section>
  );
}

function Evaluations({ projectId, evaluations, versions }: { projectId: string; evaluations: S["EvaluationOut"][]; versions: S["ModelVersionOut"][] }) {
  const refresh = useRefresh(projectId);
  const release = useMutation({
    mutationFn: (evaluationId: string) =>
      call(api.POST("/api/v1/projects/{project_id}/releases", {
        params: { path: { project_id: projectId } },
        body: { evaluation_id: evaluationId },
      })),
    onSettled: refresh,
  });
  const versionLabel = (id: string) => {
    const v = versions.find((x) => x.id === id);
    return v ? `v${v.mlflow_version}` : short(id);
  };
  return (
    <Section title="Evaluations">
      <ActionError label={release.variables && `release from evaluation ${short(release.variables)}`} error={release.error} />
      {evaluations.length === 0 && <Empty>No evaluations yet.</Empty>}
      {evaluations.length > 0 && (
        <Table head={["Evaluation", "Model", "Result", "Metrics", "Gates", "Policy", "Created", ""]}>
          {evaluations.map((e) => (
            <tr key={e.id} data-testid="evaluation-row">
              <td><Mono value={e.id} keep={8} /></td>
              <td className="font-mono">{versionLabel(e.model_version_id)}</td>
              <td><Badge tone={e.passed ? "ok" : "bad"}>{e.passed ? "gates passed" : "gates failed"}</Badge></td>
              <td className="font-mono text-[11px]">
                {Object.entries(e.metrics).map(([k, x]) => (
                  <div key={k}>{k} <span className="font-semibold">{typeof x === "number" && !Number.isInteger(x) ? x.toFixed(4) : JSON.stringify(x)}</span></div>
                ))}
              </td>
              <td className="space-y-0.5">
                {Object.entries(e.gates as Record<string, { passed: boolean; detail?: string }>).map(([name, g]) => (
                  <div key={name} className="flex items-start gap-1.5">
                    <Badge tone={g.passed ? "ok" : "bad"}>{g.passed ? "pass" : "fail"}</Badge>
                    <span className="font-mono text-[11px]">{name}</span>
                    {g.detail && <span className="text-[11px] text-muted">{g.detail}</span>}
                  </div>
                ))}
              </td>
              <td className="font-mono text-[11px]">{e.policy_version}</td>
              <td className="whitespace-nowrap text-muted">{fmtTime(e.created_at)}</td>
              <td className="text-right">
                {/* Offered on failed evaluations too: the server's 409 is the authoritative answer. */}
                <Button size="sm" onClick={() => release.mutate(e.id)} disabled={release.isPending}>
                  Create release
                </Button>
              </td>
            </tr>
          ))}
        </Table>
      )}
    </Section>
  );
}

type ReleaseAction = { kind: "approve" | "deploy"; releaseId: string; env: Environment };

function Releases({ projectId, releases }: { projectId: string; releases: S["ReleaseOut"][] }) {
  const refresh = useRefresh(projectId);
  const act = useMutation({
    mutationFn: ({ kind, releaseId, env }: ReleaseAction): Promise<unknown> =>
      kind === "approve"
        ? call(api.POST("/api/v1/releases/{release_id}/approvals", { params: { path: { release_id: releaseId } }, body: { environment: env } }))
        : call(api.POST("/api/v1/projects/{project_id}/deployments", {
            params: { path: { project_id: projectId } },
            body: { release_id: releaseId, environment: env },
          })),
    onSettled: refresh,
  });
  const busy = (a: ReleaseAction) =>
    act.isPending && act.variables?.kind === a.kind && act.variables.releaseId === a.releaseId && act.variables.env === a.env;
  const v = act.variables;

  return (
    <Section title="Releases">
      <ActionError label={v && `${v.kind} release ${short(v.releaseId)} → ${v.env}`} error={act.error} />
      {act.isPending && act.variables?.kind === "deploy" && (
        <p className="mb-2 text-[11px] text-muted" role="status">Deploying: starts and health-checks a serving process; this can take a minute.</p>
      )}
      {releases.length === 0 && <Empty>No releases. Create one from a passing evaluation.</Empty>}
      {releases.length > 0 && (
        <Table head={["Release", "Manifest digest", "Created", ...ENVIRONMENTS.map((e) => e)]}>
          {releases.map((r) => (
            <tr key={r.id} data-testid="release-row">
              <td>
                <Mono value={r.id} keep={8} />
                <details className="mt-1">
                  <summary className="cursor-pointer text-[11px] text-muted">manifest</summary>
                  <pre className="mt-1 max-h-64 max-w-md overflow-auto rounded bg-surface-2 p-2 font-mono text-[10px]">{JSON.stringify(r.manifest, null, 2)}</pre>
                </details>
              </td>
              <td><Mono value={r.manifest_digest} keep={16} /></td>
              <td className="whitespace-nowrap text-muted">
                {fmtTime(r.created_at)}
                <div>by <Mono value={r.created_by} keep={8} /></div>
              </td>
              {ENVIRONMENTS.map((env) => {
                const approval = r.approvals?.find((a) => a.environment === env);
                return (
                  <td key={env} data-testid={`release-${env}`}>
                    <div className="flex flex-col items-start gap-1">
                      {approval ? (
                        <span title={`approved by ${approval.approver_id} under policy ${approval.policy_version} for ${approval.manifest_digest}`}>
                          <Badge tone="ok">approved</Badge>
                        </span>
                      ) : (
                        <Badge tone="neutral">not approved</Badge>
                      )}
                      <div className="flex gap-1">
                        {!approval && (
                          <Button size="sm" onClick={() => act.mutate({ kind: "approve", releaseId: r.id, env })} disabled={act.isPending}>
                            {busy({ kind: "approve", releaseId: r.id, env }) ? "Approving…" : "Approve"}
                          </Button>
                        )}
                        <Button size="sm" variant="primary" onClick={() => act.mutate({ kind: "deploy", releaseId: r.id, env })} disabled={act.isPending}>
                          {busy({ kind: "deploy", releaseId: r.id, env }) ? "Deploying…" : `Deploy ${env}`}
                        </Button>
                      </div>
                    </div>
                  </td>
                );
              })}
            </tr>
          ))}
        </Table>
      )}
    </Section>
  );
}

export function ProjectPage({ projectId }: { projectId: string }) {
  const path = { params: { path: { project_id: projectId } } };
  const projects = useQuery({ queryKey: ["projects"], queryFn: () => call(api.GET("/api/v1/projects")) });
  const versions = useQuery({ queryKey: ["project", projectId, "versions"], queryFn: () => call(api.GET("/api/v1/projects/{project_id}/model-versions", path)) });
  const evaluations = useQuery({ queryKey: ["project", projectId, "evaluations"], queryFn: () => call(api.GET("/api/v1/projects/{project_id}/evaluations", path)) });
  const releases = useQuery({ queryKey: ["project", projectId, "releases"], queryFn: () => call(api.GET("/api/v1/projects/{project_id}/releases", path)) });
  const project = projects.data?.find((p) => p.id === projectId);
  const error = versions.error ?? evaluations.error ?? releases.error;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-baseline gap-2">
        <a href="#/projects" className="text-xs text-muted hover:text-fg">Projects /</a>
        <h1 className="text-base font-semibold">{project?.name ?? "Project"}</h1>
        {project && <span className="font-mono text-xs text-muted">{project.slug}</span>}
        <Mono value={projectId} keep={8} />
      </div>
      <ErrorText error={error} />
      <ModelVersions projectId={projectId} versions={versions.data ?? []} />
      <Evaluations projectId={projectId} evaluations={evaluations.data ?? []} versions={versions.data ?? []} />
      <Releases projectId={projectId} releases={releases.data ?? []} />
      <DeploymentsSection projectId={projectId} />
      <PredictPanel projectId={projectId} />
    </div>
  );
}
