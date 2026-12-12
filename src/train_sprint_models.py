import os
import joblib
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from sklearn.model_selection import train_test_split
from sklearn.ensemble import RandomForestRegressor, RandomForestClassifier
from sklearn.svm import SVC
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.metrics import mean_squared_error, accuracy_score, classification_report

DATA_CSV = os.path.join("data", "sprint_100m_features.csv")
MODEL_DIR = "trained_models"
os.makedirs(MODEL_DIR, exist_ok=True)

FEATURE_COLS = [
    "mean_trunk_lean", "min_hip_flexion", "max_knee_ext", "mean_elbow_angle",
    "symmetry_score", "mean_velocity", "velocity_smoothness", "max_frame_jump", "mean_visibility"
]


def main():
    df = pd.read_csv(DATA_CSV)
    X = df[FEATURE_COLS]

    # Model 1: Performance Score Regressor (0-100)
    X_tr, X_te, y_tr, y_te = train_test_split(X, df["performance_score"], test_size=0.2, random_state=42)
    score_model = RandomForestRegressor(n_estimators=150, random_state=42).fit(X_tr, y_tr)
    rmse = np.sqrt(mean_squared_error(y_te, score_model.predict(X_te)))
    print(f"[Model 1 - Performance Score] RMSE: {rmse:.2f}")
    joblib.dump(score_model, os.path.join(MODEL_DIR, "sprint_score_model.pkl"))

    # Model 2: Injury Risk Classifier (Low / Medium / High)
    X_tr, X_te, y_tr, y_te = train_test_split(X, df["injury_risk"], test_size=0.2, random_state=42, stratify=df["injury_risk"])
    rf_risk = RandomForestClassifier(n_estimators=150, random_state=42).fit(X_tr, y_tr)
    svm_risk = make_pipeline(StandardScaler(), SVC(kernel="rbf", probability=True, random_state=42)).fit(X_tr, y_tr)
    best_risk = rf_risk if accuracy_score(y_te, rf_risk.predict(X_te)) >= accuracy_score(y_te, svm_risk.predict(X_te)) else svm_risk
    print(f"\n[Model 2 - Injury Risk] Accuracy: {accuracy_score(y_te, best_risk.predict(X_te)):.4f}")
    print(classification_report(y_te, best_risk.predict(X_te)))
    joblib.dump(best_risk, os.path.join(MODEL_DIR, "sprint_injury_model.pkl"))

    # Model 3: Validity Flag / Cheat Detector (Authentic / Tampered)
    X_tr, X_te, y_tr, y_te = train_test_split(X, df["validity_flag"], test_size=0.2, random_state=42, stratify=df["validity_flag"])
    validity_model = RandomForestClassifier(n_estimators=150, random_state=42).fit(X_tr, y_tr)
    print(f"[Model 3 - Validity Flag] Accuracy: {accuracy_score(y_te, validity_model.predict(X_te)):.4f}")
    print(classification_report(y_te, validity_model.predict(X_te)))
    joblib.dump(validity_model, os.path.join(MODEL_DIR, "sprint_validity_model.pkl"))

    # Explainable AI (XAI) Feature Importance Chart
    importances = pd.Series(rf_risk.feature_importances_, index=FEATURE_COLS)
    plt.figure(figsize=(8, 4))
    importances.sort_values().plot(kind="barh", color="#0f766e")
    plt.title("100m Sprint - Biomechanical Feature Importance (XAI)")
    plt.xlabel("Importance Weight")
    plt.tight_layout()
    plt.savefig(os.path.join("outputs", "graphs", "sprint_feature_importance.png"))
    print(f"[OK] Saved all 3 models to '{MODEL_DIR}/' and XAI graph to 'outputs/graphs/'")


if __name__ == "__main__":
    main()
