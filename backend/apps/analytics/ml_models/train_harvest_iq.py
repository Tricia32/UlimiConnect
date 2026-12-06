"""Train the HarvestIQ XGBoost model on synthetic Zambian crop data."""

from __future__ import annotations

from pathlib import Path

import joblib
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error
from sklearn.model_selection import StratifiedKFold, cross_validate, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OrdinalEncoder, StandardScaler
from xgboost import XGBRegressor

from generate_training_data import generate_training_data


def main() -> None:
    base_dir = Path(__file__).resolve().parent
    csv_path = base_dir / "harvest_iq_training_data.csv"
    model_path = base_dir / "model.pkl"

    if not csv_path.exists():
        generate_training_data()

    df = pd.read_csv(csv_path)

    feature_columns = [
        "province",
        "district",
        "crop_type",
        "farm_size_ha",
        "planting_month",
        "seasonal_rainfall_mm",
        "historical_avg_yield_kg",
        "ndvi_score",
        "input_support",
    ]
    target_column = "yield_kg_per_hectare"

    categorical_columns = ["province", "district", "crop_type"]
    numerical_columns = [
        "farm_size_ha",
        "planting_month",
        "seasonal_rainfall_mm",
        "historical_avg_yield_kg",
        "ndvi_score",
        "input_support",
    ]

    X = df[feature_columns]
    y = df[target_column]
    crop_labels = df["crop_type"]

    X_train, X_test, y_train, y_test, crop_train, crop_test = train_test_split(
        X,
        y,
        crop_labels,
        test_size=0.2,
        random_state=42,
        stratify=crop_labels,
    )

    preprocessor = ColumnTransformer(
        transformers=[
            (
                "categorical",
                OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1),
                categorical_columns,
            ),
            ("numerical", StandardScaler(), numerical_columns),
        ]
    )

    pipeline = Pipeline(
        steps=[
            ("preprocessor", preprocessor),
            (
                "regressor",
                XGBRegressor(
                    n_estimators=200,
                    max_depth=6,
                    learning_rate=0.05,
                    n_jobs=-1,
                    random_state=42,
                    objective="reg:squarederror",
                ),
            ),
        ]
    )

    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    cv_results = cross_validate(
        pipeline,
        X_train,
        y_train,
        cv=cv.split(X_train, crop_train),
        scoring={"rmse": "neg_root_mean_squared_error", "r2": "r2"},
        n_jobs=1,
    )
    mean_rmse = float((-cv_results["test_rmse"]).mean())
    mean_r2 = float(cv_results["test_r2"].mean())

    print(f"CV Mean RMSE: {mean_rmse:.2f}")
    print(f"CV Mean R²: {mean_r2:.4f}")

    pipeline.fit(X_train, y_train)
    predictions = pipeline.predict(X_test)

    rmse = float(root_mean_squared_error(y_test, predictions))
    mae = float(mean_absolute_error(y_test, predictions))
    r2 = float(r2_score(y_test, predictions))

    print(f"Test RMSE: {rmse:.2f}")
    print(f"Test MAE: {mae:.2f}")
    print(f"Test R²: {r2:.4f}")

    per_crop_df = X_test[["crop_type"]].copy()
    per_crop_df["actual"] = y_test.values
    per_crop_df["predicted"] = predictions
    for crop_type, crop_slice in per_crop_df.groupby("crop_type"):
        crop_rmse = float(root_mean_squared_error(crop_slice["actual"], crop_slice["predicted"]))
        print(f"{crop_type} RMSE: {crop_rmse:.2f}")

    assert r2 >= 0.75, f"Expected test R² >= 0.75, got {r2:.4f}"

    joblib.dump(pipeline, model_path)
    print("Model saved to apps/analytics/ml_models/model.pkl")


if __name__ == "__main__":
    main()