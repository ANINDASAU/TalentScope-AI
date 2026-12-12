import json
import os
import sys
import joblib
import pandas as pd

sys.path.insert(0, os.path.abspath("src"))
from running800_rules import evaluate_running800_rules


def test_good_form_passes_olympic_rules():
    result = evaluate_running800_rules(torso_lean=9.0, knee_angle=108.0, overstriding=0)
    assert result["valid_running_form"] is True
    assert len(result["rule_violations"]) == 0


def test_overstriding_flags_violation():
    result = evaluate_running800_rules(torso_lean=20.0, knee_angle=135.0, overstriding=1)
    assert result["valid_running_form"] is False
    assert len(result["rule_violations"]) > 0


def test_running800_ml_model_predicts_valid_risk():
    model_path = "models/running800_risk_model.pkl"
    assert os.path.exists(model_path), "Trained 800m model file is missing!"

    model = joblib.load(model_path)
    low_risk_sample = pd.DataFrame(
        [[9.0, 108.0, 0]],
        columns=["torso_lean", "knee_angle", "overstriding"]
    )
    high_risk_sample = pd.DataFrame(
        [[22.0, 140.0, 1]],
        columns=["torso_lean", "knee_angle", "overstriding"]
    )

    assert model.predict(low_risk_sample)[0] == "Low"
    assert model.predict(high_risk_sample)[0] == "High"


def test_analysis_report_valid():
    report_path = "outputs/results/running800_analysis.json"
    if os.path.exists(report_path):
        with open(report_path, "r") as f:
            report = json.load(f)

        assert 0.0 <= report["performance_score"] <= 100.0
        assert report["injury_risk"] in ["Low", "Medium", "High"]
        assert "avg_torso_lean_deg" in report["metrics"]
        assert "min_knee_angle_deg" in report["metrics"]
        assert "overstriding" in report["metrics"]