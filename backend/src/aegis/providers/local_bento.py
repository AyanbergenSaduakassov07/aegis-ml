"""Local process provider: one `bentoml serve` process per release on 127.0.0.1.

Profile 1/2 only (native dev, compose). Kubernetes and Azure Container Apps providers
implement the same contract in later phases.
"""

import logging
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx

from aegis.config import get_settings
from aegis.errors import ProviderError
from aegis.providers.base import DeploymentSpec, ObservedDeployment

log = logging.getLogger(__name__)

_READY_POLL_S = 0.5
_ENV_ALLOWLIST = {
    "PATH",
    "HOME",
    "LANG",
    "LC_ALL",
    "TMPDIR",
    "VIRTUAL_ENV",
    "PYTHONPATH",
}


def _bentoml_env() -> dict[str, str]:
    s = get_settings()
    # Allowlist: model servers must not inherit AEGIS_DATABASE_URL or other secrets.
    passthrough = {k: v for k, v in os.environ.items() if k in _ENV_ALLOWLIST}
    return {
        **passthrough,
        "BENTOML_HOME": str(s.bentoml_home),
        "BENTOML_DO_NOT_TRACK": "true",
    }


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _ready(url: str) -> bool:
    try:
        return httpx.get(f"{url}/readyz", timeout=2).status_code == 200
    except httpx.HTTPError:
        return False


class LocalBentoProvider:
    name = "local-bentoml"

    def _import_model(self, spec: DeploymentSpec) -> str:
        """Import the just-verified bytes; a store copy from an earlier import is replaced, never trusted."""
        tag = f"{spec.name}:{spec.manifest_digest[7:23]}"
        code = (
            "import sys, bentoml, bentoml.mlflow as bm\n"
            "try:\n    bentoml.models.delete(sys.argv[1])\n"
            "except bentoml.exceptions.NotFound:\n    pass\n"
            "bm.import_model(sys.argv[1], sys.argv[2])\n"
        )
        # Subprocess so BENTOML_HOME applies (BentoML reads it at import time).
        proc = subprocess.run(
            [sys.executable, "-c", code, tag, str(spec.model_dir)],
            env=_bentoml_env(),
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if proc.returncode != 0:
            raise ProviderError(f"bentoml import failed: {proc.stderr[-1000:]}")
        return tag

    def apply(
        self, spec: DeploymentSpec, previous: dict[str, Any] | None
    ) -> ObservedDeployment:
        if previous and previous.get("name") == spec.name:
            current = self.observe(previous)
            if current.ready:
                return current  # idempotent: same release already running and healthy
        tag = self._import_model(spec)
        port = _free_port()
        s = get_settings()
        log_path = s.data_dir / "logs" / f"{spec.name}.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("ab") as log_file:
            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "bentoml",
                    "serve",
                    spec.entrypoint,
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                ],
                env={**_bentoml_env(), "AEGIS_MODEL_TAG": tag},
                stdout=log_file,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                cwd=Path(__file__).resolve().parents[2],
            )
        ref = {
            "name": spec.name,
            "pid": proc.pid,
            "port": port,
            "model_tag": tag,
            "log": str(log_path),
        }
        url = f"http://127.0.0.1:{port}"
        deadline = time.monotonic() + s.serve_start_timeout_s
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                return ObservedDeployment(
                    False,
                    None,
                    ref,
                    f"server exited with {proc.returncode}; see {log_path}",
                )
            if _ready(url):
                if previous and previous.get("pid") != proc.pid:
                    self.delete(previous)  # only after the new revision is ready
                return ObservedDeployment(True, url, ref)
            time.sleep(_READY_POLL_S)
        self.delete(ref)
        return ObservedDeployment(
            False, None, ref, f"not ready within {s.serve_start_timeout_s}s"
        )

    def observe(self, provider_ref: dict[str, Any]) -> ObservedDeployment:
        pid, port = provider_ref.get("pid"), provider_ref.get("port")
        if not pid or not _alive(pid):
            return ObservedDeployment(False, None, provider_ref, "process not running")
        url = f"http://127.0.0.1:{port}"
        return ObservedDeployment(_ready(url), url, provider_ref)

    def delete(self, provider_ref: dict[str, Any]) -> None:
        # shortcut: pid may be reused by the OS after a host reboot; k8s provider (Phase 3) has real identity.
        pid = provider_ref.get("pid")
        if pid and _alive(pid):
            try:
                os.killpg(pid, signal.SIGTERM)
            except ProcessLookupError:
                log.info("process group %s already gone", pid)


class HttpInferenceClient:
    def predict(
        self, endpoint_url: str, payload: dict[str, Any], timeout_s: float
    ) -> dict[str, Any]:
        try:
            resp = httpx.post(
                f"{endpoint_url}/predict", json=payload, timeout=timeout_s
            )
        except httpx.TimeoutException as e:
            raise ProviderError("inference timed out") from e
        except httpx.HTTPError as e:
            raise ProviderError(f"inference endpoint unreachable: {e}") from e
        if resp.status_code >= 400:
            raise ProviderError(
                f"inference failed ({resp.status_code}): {resp.text[:500]}"
            )
        return resp.json()
