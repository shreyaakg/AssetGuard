# AssetGuard AI Model Notes

## AI development tools and representative prompts

Available project-session evidence identifies the Copilot SDK assistant in
VS Code as the AI coding aid. The prompts below are representative excerpts
from the project work requests:

- “Complete the existing AssetGuard ML prediction module using a simple
  scikit-learn Random Forest classifier.”
- “Complete the existing AssetGuard Remaining Useful Life (RUL) estimation
  and maintenance recommendation functionality. Reuse the existing ML engine.”
- “Connect the existing AssetGuard sensor, prediction, alert and work order
  modules” and “Do not retrain the model.”
- “Perform a final mandatory requirement compliance audit” and implement the
  remaining submission fixes.

The application performs prediction locally with scikit-learn. No paid or
external AI inference service is required. The prompts are evidence of
development instructions, not a claim that the assistant generated or
independently validated the model.

## Model selection

AssetGuard uses a scikit-learn `RandomForestClassifier` inside a preprocessing
pipeline. The implementation uses 200 trees, maximum depth 8, minimum leaf size
2, balanced class weights and `random_state=42`.

This is a simple local baseline for tabular sensor features: it can represent
nonlinear feature interactions, exposes model feature importances for a
plain-language explanation, and needs no external inference endpoint. Feature
importance is an association used for explanation, not evidence that a sensor
measurement caused a failure.

## Input features and preprocessing

The six ordered sensor features are:

1. Temperature
2. Vibration
3. Pressure
4. Current
5. Power consumption
6. Operating hours

Prediction input must be an object. Present values must parse as finite numbers;
blank or missing values become missing features. A prediction needs at least
two observed measurements. The pipeline imputes missing feature values with
the median learned from the training split. No feature scaling is applied.

For labeled database training, the code maps `normal` and `warning` readings to
class 0 and `critical` readings to class 1. It uses database examples only when
there are at least 20 usable labeled rows and at least four rows in each class;
otherwise it uses the synthetic dataset.

## Training and prediction workflow

Training builds the dataset, makes a stratified 75/25 train/holdout split with
fixed random state 42, fits the imputer/classifier pipeline, measures holdout
accuracy, records sample counts and feature importances, and saves the pipeline
and metadata with joblib under `MODEL_DIR`.

If sufficient real labeled readings are unavailable, the code generates 600
deterministic synthetic examples. Classes are generated from different sensor
distributions. The model metadata labels their source as `synthetic`; the
training UI/report documentation also distinguishes synthetic evaluation.

At prediction time the saved pipeline returns the class probabilities. Asset
prediction automation stores the failure-probability prediction and feature
snapshot with the asset, then applies the result to the latest reading only.
The displayed explanation names up to three available features with the
largest learned feature importances. This describes model associations, not
causal drivers.

## Health score and failure probability

The classifier probability for the critical/failure class is reported as
estimated failure probability, between 0 and 1. The health score is:

```text
health_score = round((1 - failure_probability) * 100)
```

The score is an inverse transform of this classifier output, not a separately
measured physical health quantity. The reported confidence is the larger of the
two class probabilities.

## Early warning and automation

Automation classifies probabilities as:

- Below 0.40: normal prediction condition.
- 0.40 to below 0.75: warning condition.
- 0.75 or higher: critical condition.

The higher of the sensor reading's labeled condition and model-derived
condition is used. A warning creates a high-severity warning alert. A critical
condition creates a critical alert and an urgent work order, unless an active
matching alert/work order already exists. Repeated alert events are attached
to the existing alert as occurrences. Resolved alerts and completed/cancelled
work orders do not count as active duplicates.

Only the latest reading can update asset status or trigger the current-status
automation. Older readings do not overwrite a newer status. Insufficient
measurements or a missing saved model do not fabricate an ML result; the saved
reading is retained and the automation returns a warning.

## Remaining Useful Life and recommendations

RUL is a transparent heuristic because the project does not have equipment
lifetime labels. Given a valid failure probability and at least three finite
sensor measurements, it computes:

```text
estimated_rul_days = round(365 * (1 - failure_probability), 1)
```

The recommendation thresholds in the implementation are:

- 30 days or less: urgent maintenance within 7 days.
- 31–90 days: schedule preventive maintenance within 30 days.
- More than 90 days: continue routine monitoring and review at planned
  maintenance.

With fewer than three valid measurements, the application reports that an RUL
estimate is unavailable and requests more sensor data. This estimate is not a
learned time-to-failure forecast or a guarantee of safe operation.

## Synthetic dataset evaluation

The deterministic synthetic run recorded for this project used **450 training
samples** and **150 holdout samples**, with **100.0% synthetic holdout
accuracy**. The full synthetic dataset contains 600 labeled examples; the
holdout partition is separate from the training partition.

This number measures only performance on the generated synthetic distributions.
It is **not real-world equipment validation**, and must not be presented as
field accuracy or a production performance guarantee. A clean run can reproduce
the evaluation with:

```powershell
.\venv\Scripts\python.exe -m app.ml.train_model
```

The code will use eligible labeled database readings instead when sufficient
examples are present, so the actual source and metric for a later run may
differ. Use the trainer's emitted metadata for that run; do not assume the
synthetic score applies to real sensor data.

## Limitations and future real-world validation

- Synthetic labels encode generated class distributions and may make the
  classification problem much easier than actual equipment failure prediction.
- There is no independent field dataset, external validation, probability
  calibration study or per-asset-type performance report in this implementation.
- Missing values are median-imputed; unusual sensor faults and unit conversion
  are not modeled by the ML pipeline itself.
- Feature importance is not causal explanation, and the health score inherits
  the model's training-data limitations.
- RUL is an explicit probability-based heuristic, not learned from maintenance
  histories or censored lifetime observations.

For real-world validation, collect appropriately consented and governed
time-series sensor data with verified failure/maintenance outcomes, keep
asset/site/time-separated holdouts to reduce leakage, compare against simple
baselines, report class-sensitive metrics and calibration, and review alert
false positives/negatives with maintenance specialists. Do not use the
synthetic accuracy as a substitute for that process.
