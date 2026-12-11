import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api, call } from "@/api/client";
import { Button, Empty, ErrorText, fmtTime, Input, Mono, Section, Table } from "@/components/ui";

export function ProjectsPage({ isAdmin }: { isAdmin: boolean }) {
  const qc = useQueryClient();
  const [slug, setSlug] = useState("");
  const [name, setName] = useState("");
  const projects = useQuery({ queryKey: ["projects"], queryFn: () => call(api.GET("/api/v1/projects")) });
  const create = useMutation({
    mutationFn: () => call(api.POST("/api/v1/projects", { body: { slug, name } })),
    onSuccess: () => {
      setSlug("");
      setName("");
      return qc.invalidateQueries({ queryKey: ["projects"] });
    },
  });
  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate();
  };

  return (
    <div className="space-y-4">
      <h1 className="text-base font-semibold">Projects</h1>
      <Section title="Create project">
        {/* Shown to every role: the server decides, and a 403 is rendered as-is. */}
        <form onSubmit={handleSubmit} className="flex flex-wrap items-end gap-2">
          <div className="space-y-1">
            <label htmlFor="p-slug" className="block text-[11px] text-muted">Slug</label>
            <Input id="p-slug" required className="font-mono" placeholder="fraud-scoring" value={slug} onChange={(e) => setSlug(e.target.value)} />
          </div>
          <div className="space-y-1">
            <label htmlFor="p-name" className="block text-[11px] text-muted">Name</label>
            <Input id="p-name" required placeholder="Fraud scoring" value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <Button type="submit" variant="primary" disabled={create.isPending}>
            {create.isPending ? "Creating…" : "Create"}
          </Button>
          {!isAdmin && <span className="text-[11px] text-muted">Requires the admin role.</span>}
        </form>
        <div className="mt-2"><ErrorText error={create.error} /></div>
      </Section>
      <Section title="All projects">
        <ErrorText error={projects.error} />
        {projects.data?.length === 0 && <Empty>No projects yet.</Empty>}
        {!!projects.data?.length && (
          <Table head={["Name", "Slug", "ID", "Created"]}>
            {projects.data.map((p) => (
              <tr key={p.id}>
                <td><a className="font-medium text-accent hover:underline" href={`#/projects/${p.id}`}>{p.name}</a></td>
                <td className="font-mono">{p.slug}</td>
                <td><Mono value={p.id} keep={8} /></td>
                <td className="text-muted">{fmtTime(p.created_at)}</td>
              </tr>
            ))}
          </Table>
        )}
      </Section>
    </div>
  );
}
