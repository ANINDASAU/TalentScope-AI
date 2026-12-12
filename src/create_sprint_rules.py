import pandas as pd

rules_data = [
    {"Phase": "Acceleration (0-30m)", "Metric": "Trunk Lean Angle (deg)", "Ideal_Min": 40.0, "Ideal_Max": 55.0, "Weight": 0.30, "Injury_Warning": "Excessive upright rise early reduces drive power and strains hip flexors."},
    {"Phase": "Max Velocity (30-100m)", "Metric": "Trunk Lean Angle (deg)", "Ideal_Min": 8.0, "Ideal_Max": 18.0, "Weight": 0.30, "Injury_Warning": "Backward torso lean increases hamstring overstretch risk."},
    {"Phase": "Swing Phase", "Metric": "Peak Hip Flexion / Knee Drive (deg)", "Ideal_Min": 55.0, "Ideal_Max": 75.0, "Weight": 0.25, "Injury_Warning": "Low knee lift causes over-striding and braking forces."},
    {"Phase": "Toe-Off / Propulsion", "Metric": "Rear Knee Extension (deg)", "Ideal_Min": 165.0, "Ideal_Max": 178.0, "Weight": 0.15, "Injury_Warning": "Incomplete extension reduces stride length."},
    {"Phase": "Upper Body Drive", "Metric": "Elbow Swing Angle (deg)", "Ideal_Min": 80.0, "Ideal_Max": 100.0, "Weight": 0.10, "Injury_Warning": "Cross-body or stiff arm swing causes torso rotation."},
    {"Phase": "Bilateral Balance", "Metric": "Left-Right Symmetry (%)", "Ideal_Min": 90.0, "Ideal_Max": 100.0, "Weight": 0.20, "Injury_Warning": "Asymmetry below 85% strongly correlates with hamstring/groin strain."}
]

df = pd.DataFrame(rules_data)
df.to_excel("sprint_100m_rules.xlsx", index=False)
print("[OK] Created sprint_100m_rules.xlsx")
