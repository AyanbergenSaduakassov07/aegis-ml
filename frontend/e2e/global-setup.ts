import { execFileSync } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";
import { BACKEND_DIR, E2E_DATABASE_URL, KEYS_FILE, type Keys } from "./env";

const ROLES = ["admin", "member", "approver"] as const;

// Own database so e2e runs never touch (or depend on the migration head of) the shared `aegis` DB.
const CREATE_DB = `
import sys, psycopg
from psycopg import sql
url = sys.argv[1].replace("postgresql+psycopg://", "postgresql://")
base, name = url.rsplit("/", 1)
with psycopg.connect(base + "/postgres", autocommit=True) as c:
    if not c.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone():
        c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
`;

/** Create + migrate the e2e DB, then a fresh org with one user per role. */
export default function globalSetup(): void {
  const uv = (args: string[]) =>
    execFileSync("uv", ["run", ...args], {
      cwd: BACKEND_DIR,
      encoding: "utf8",
      env: { ...process.env, AEGIS_DATABASE_URL: E2E_DATABASE_URL },
    });
  uv(["python", "-c", CREATE_DB, E2E_DATABASE_URL]);
  uv(["alembic", "upgrade", "head"]);
  const org = `e2e-${Date.now()}`;
  const keys = Object.fromEntries(
    ROLES.map((role) => {
      const out = uv(["aegis", "bootstrap", "--org", org, "--email", `${role}@${org}.test`, "--role", role]);
      return [role, out.trim().split("\n").at(-1) ?? ""];
    }),
  ) as Keys;
  mkdirSync(dirname(KEYS_FILE), { recursive: true });
  writeFileSync(KEYS_FILE, JSON.stringify({ org, ...keys }));
}
