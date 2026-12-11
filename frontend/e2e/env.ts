import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

export const BACKEND_DIR = fileURLToPath(new URL("../../backend", import.meta.url));
export const KEYS_FILE = fileURLToPath(new URL("../e2e-output/keys.json", import.meta.url));

export const E2E_DATABASE_URL =
  process.env.AEGIS_E2E_DATABASE_URL ?? "postgresql+psycopg://aegis:aegis-dev-only@127.0.0.1:55432/aegis_console_e2e";

export type Keys = { admin: string; member: string; approver: string };

export const readKeys = (): Keys & { org: string } => JSON.parse(readFileSync(KEYS_FILE, "utf8"));
