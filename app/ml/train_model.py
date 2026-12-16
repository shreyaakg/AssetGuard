"""Train the sensor failure classifier and report its holdout accuracy.

Run from the repository root with:
    .\\venv\\Scripts\\python.exe -m app.ml.train_model
"""
import os

import pandas as pd

from app import create_app
from app.ml.engine import _MODEL_PATH, train
from app.models.sensor import SensorReading


def main() -> None:
    app = create_app("development")
    with app.app_context():
        readings = SensorReading.query.order_by(SensorReading.timestamp.asc()).all()
        data = pd.DataFrame([{
            "temperature": reading.temperature,
            "vibration": reading.vibration,
            "pressure": reading.pressure,
            "current": reading.current,
            "power_consumption": reading.power_consumption,
            "operating_hours": reading.operating_hours,
            "condition": reading.condition,
        } for reading in readings])
        summary = train(data)

    print("Training data:", summary["source_description"])
    print("Training samples:", summary["training_samples"])
    print("Holdout test samples:", summary["test_samples"])
    print("Holdout test accuracy: {:.1%}".format(summary["test_accuracy"]))
    print("Saved model:", os.path.abspath(_MODEL_PATH))


if __name__ == "__main__":
    main()
