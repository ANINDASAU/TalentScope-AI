import os
import sys
import joblib
import pandas as pd

# Allow importing from src/
sys.path.insert(0, os.path.abspath("src"))
from shotput_rules import evaluate_shotput_rules


def test_good_throw_passes_olympic_rules():
    result = evaluate_shotput_rules(release_angle=40.0, knee_angle=115.0, elbow_dropped=0)
    assert result["valid_putting_action"] is True
    assert len(result["rule_violations"]) == 0


def test_elbow_drop_flags_violation():
    result = evaluate_shotput_rules(release_angle=25.0, knee_angle=150.0, elbow_dropped=1)
    assert result["valid_putting_action"] is False
    assert len(result["rule_violations"]) > 0


def test_shotput_ml_model_predicts_valid_risk():
    model_path = "models/shotput_risk_model.pkl"
    assert os.path.exists(model_path), "Trained model file is missing!"

    model = joblib.load(model_path)
    sample = pd.DataFrame(
        [[40.0, 115.0, 0]],
        columns=["release_angle", "knee_angle", "elbow_dropped"]
    )
    prediction = model.predict(sample)[0]
    assert prediction in ["Low", "Medium", "High"]