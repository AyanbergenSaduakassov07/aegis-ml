"""MLflow + scikit-learn integration for the Phase 1 reference workload.

Workload: Wisconsin breast-cancer classification (bundled with scikit-learn, no download).
Fixed split seed, so the evaluation dataset digest is stable across runs and baselines
are comparable.
"""

import os
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from importlib.metadata import version
from pathlib import Path
from typing import Any

os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")

import mlflow
import mlflow.artifacts
import mlflow.sklearn
import numpy as np
from mlflow.models import infer_signature
from sklearn.datasets import load_breast_cancer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from aegis.config import get_settings
from aegis.integrity import arrays_digest, directory_digest

DATASET_NAME = "sklearn.breast_cancer"
SPLIT_SEED = 20261211
N_FEATURES = 30


@dataclass(frozen=True)
class Dataset:
    x_train: np.ndarray
    x_eval: np.ndarray
    y_train: np.ndarray
    y_eval: np.ndarray

    @property
    def train_digest(self) -> str:
        return arrays_digest(self.x_train, self.y_train)

    @property
    def eval_digest(self) -> str:
        return arrays_digest(self.x_eval, self.y_eval)


@dataclass(frozen=True)
class TrainResult:
    model_name: str
    version: str
    run_id: str
    model_uri: str
    dataset_digest: str


@lru_cache
def load_dataset() -> Dataset:
    x, y = load_breast_cancer(return_X_y=True)
    x_tr, x_ev, y_tr, y_ev = train_test_split(
        x, y, test_size=0.25, random_state=SPLIT_SEED, stratify=y
    )
    return Dataset(x_tr, x_ev, y_tr, y_ev)


def _configure() -> None:
    s = get_settings()
    s.data_dir.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(s.mlflow_tracking_uri)
    mlflow.set_registry_uri(s.mlflow_tracking_uri)


def registered_model_name(project_id: object) -> str:
    """Deterministic, tenant-unique registry name (project UUIDs are globally unique)."""
    return f"aegis-{project_id}"


def train(project_id: object, config: dict[str, Any]) -> TrainResult:
    _configure()
    s = get_settings()
    ds = load_dataset()
    experiment = f"aegis/{project_id}"
    if mlflow.get_experiment_by_name(experiment) is None:
        mlflow.create_experiment(experiment, artifact_location=s.mlflow_artifact_root)
    mlflow.set_experiment(experiment)

    model = make_pipeline(
        StandardScaler(),
        # sklearn 1.10 deprecates C; alpha = 1/C is the documented equivalent.
        LogisticRegression(alpha=1.0 / config["C"], max_iter=config["max_iter"]),
    )
    model.fit(ds.x_train, ds.y_train)
    name = registered_model_name(project_id)
    with mlflow.start_run() as run:
        mlflow.log_params({**config, "dataset": DATASET_NAME, "split_seed": SPLIT_SEED})
        mlflow.log_metric(
            "train_accuracy", accuracy_score(ds.y_train, model.predict(ds.x_train))
        )
        mlflow.set_tag("aegis.dataset_digest", ds.train_digest)
        info = mlflow.sklearn.log_model(
            model,
            name="model",
            registered_model_name=name,
            signature=infer_signature(ds.x_train, model.predict(ds.x_train)),
            # skops: loading does not execute arbitrary code (pickle/cloudpickle would).
            serialization_format="skops",
            # Pin only what the model needs; default export would capture all 150+ project deps.
            pip_requirements=[
                f"scikit-learn=={version('scikit-learn')}",
                f"skops=={version('skops')}",
            ],
        )
    return TrainResult(
        model_name=name,
        version=str(info.registered_model_version),
        run_id=run.info.run_id,
        model_uri=f"models:/{name}/{info.registered_model_version}",
        dataset_digest=ds.train_digest,
    )


def download_model(model_uri: str, dest: Path) -> Path:
    _configure()
    return Path(
        mlflow.artifacts.download_artifacts(artifact_uri=model_uri, dst_path=str(dest))
    )


def artifact_digest(model_uri: str) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        return directory_digest(download_model(model_uri, Path(tmp)))


def evaluate(model_dir: Path) -> dict[str, float]:
    """Load the verified local copy (not the registry URI) so we score the bytes we hashed."""
    ds = load_dataset()
    model = mlflow.sklearn.load_model(str(model_dir))
    pred = model.predict(ds.x_eval)
    proba = model.predict_proba(ds.x_eval)[:, 1]
    return {
        "accuracy": float(accuracy_score(ds.y_eval, pred)),
        "f1": float(f1_score(ds.y_eval, pred)),
        "roc_auc": float(roc_auc_score(ds.y_eval, proba)),
        "n_eval": len(ds.y_eval),
    }
