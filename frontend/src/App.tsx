import { useQuery, useQueryClient } from "@tanstack/react-query";
import { LogOut, Moon, Shield, Sun } from "lucide-react";
import { useState, useSyncExternalStore } from "react";
import { api, call, keyStore } from "@/api/client";
import { Badge, Button, cn, ErrorText, Mono } from "@/components/ui";
import { AuditPage } from "@/pages/AuditPage";
import { KeyEntry } from "@/pages/KeyEntry";
import { ProjectPage } from "@/pages/ProjectPage";
import { ProjectsPage } from "@/pages/ProjectsPage";

// Hash routing: #/projects, #/projects/<id>, #/audit. Enough for three screens.
function useHash(): string {
  return useSyncExternalStore(
    (cb) => {
      window.addEventListener("hashchange", cb);
      return () => window.removeEventListener("hashchange", cb);
    },
    () => window.location.hash.slice(1) || "/projects",
  );
}

function ThemeToggle() {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains("dark"));
  const toggle = () => {
    const next = !dark;
    document.documentElement.classList.toggle("dark", next);
    try {
      localStorage.setItem("aegis.theme", next ? "dark" : "light"); // theme only; never the key
    } catch {
      /* storage blocked: theme just won't persist */
    }
    setDark(next);
  };
  return (
    <Button variant="ghost" size="icon" onClick={toggle} aria-label={dark ? "Switch to light theme" : "Switch to dark theme"}>
      {dark ? <Sun size={14} /> : <Moon size={14} />}
    </Button>
  );
}

export function App() {
  const [key, setKey] = useState(keyStore.get);
  const qc = useQueryClient();
  const route = useHash();
  const me = useQuery({
    queryKey: ["me", key],
    queryFn: () => call(api.GET("/api/v1/me")),
    enabled: !!key,
  });

  const signIn = (k: string) => {
    keyStore.set(k);
    qc.clear();
    setKey(k);
  };
  const signOut = () => {
    keyStore.clear();
    qc.clear();
    setKey(null);
  };

  if (!key || me.isError) {
    return <KeyEntry onSubmit={signIn} error={me.error} pending={me.isFetching} />;
  }

  const projectMatch = /^\/projects\/([0-9a-f-]{36})$/.exec(route);
  const nav = [
    { href: "#/projects", label: "Projects", active: route.startsWith("/projects") },
    { href: "#/audit", label: "Audit log", active: route === "/audit" },
  ];

  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-10 border-b border-border bg-surface/90 backdrop-blur">
        <div className="mx-auto flex h-11 max-w-7xl items-center gap-4 px-4">
          <span className="flex items-center gap-1.5 text-sm font-semibold">
            <Shield size={15} className="text-accent" aria-hidden /> AEGIS ML
          </span>
          <nav aria-label="Main" className="flex gap-1">
            {nav.map((n) => (
              <a
                key={n.href}
                href={n.href}
                aria-current={n.active ? "page" : undefined}
                className={cn(
                  "rounded-md px-2 py-1 text-xs",
                  n.active ? "bg-surface-2 font-medium text-fg" : "text-muted hover:text-fg",
                )}
              >
                {n.label}
              </a>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-2" data-testid="whoami">
            {me.data && (
              <>
                <Badge tone="neutral">{me.data.role}</Badge>
                <span className="hidden text-muted sm:inline">user</span>
                <Mono value={me.data.user_id} keep={8} />
                <span className="hidden text-muted sm:inline">org</span>
                <span className="hidden sm:inline">
                  <Mono value={me.data.org_id} keep={8} />
                </span>
              </>
            )}
            <ThemeToggle />
            <Button variant="ghost" size="sm" onClick={signOut}>
              <LogOut size={13} aria-hidden /> Sign out
            </Button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-4 py-4">
        <ErrorText error={me.error} />
        {route === "/audit" ? (
          <AuditPage />
        ) : projectMatch?.[1] ? (
          <ProjectPage projectId={projectMatch[1]} />
        ) : (
          <ProjectsPage isAdmin={me.data?.role === "admin"} />
        )}
      </main>
    </div>
  );
}
