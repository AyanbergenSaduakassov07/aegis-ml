import { execFileSync } from "node:child_process";
import { BACKEND_DIR } from "./env";

/**
 * Deployments spawn `python -m bentoml serve` in their own session, so they outlive uvicorn.
 * Kill only those started from this backend's virtualenv.
 */
export default function globalTeardown(): void {
  try {
    execFileSync("pkill", ["-f", `${BACKEND_DIR}/.venv/bin/python.* -m bentoml serve`]);
  } catch {
    /* pkill exits 1 when nothing matched */
  }
}
