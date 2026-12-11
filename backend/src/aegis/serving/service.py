"""BentoML service for Aegis-released classifiers. Started by a DeploymentProvider with
AEGIS_MODEL_TAG naming a model already imported (and digest-verified) into the store."""

import os

import bentoml
import numpy as np

MAX_ROWS = 1000


@bentoml.service(name="aegis-classifier", traffic={"timeout": 10})
class Classifier:
    def __init__(self) -> None:
        self.tag = os.environ["AEGIS_MODEL_TAG"]
        self.model = bentoml.mlflow.load_model(self.tag)

    @bentoml.api
    def predict(self, instances: list[list[float]]) -> dict:
        if not 0 < len(instances) <= MAX_ROWS:
            raise bentoml.exceptions.InvalidArgument(f"1..{MAX_ROWS} rows required")
        preds = self.model.predict(np.asarray(instances, dtype=np.float64))
        return {"predictions": np.asarray(preds).tolist(), "model_tag": self.tag}
