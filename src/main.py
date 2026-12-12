import os
import glob
import json
import cv2
import joblib
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision

MODEL_PATH = os.path.join("models", "pose_landmarker_lite.task")
RULES_PATH = "sprint_100m_rules.xlsx"
SCORE_MODEL_PATH = os.path.join("trained_models", "sprint_score_model.pkl")
INJURY_MODEL_PATH = os.path.join("trained_models", "sprint_injury_model.pkl")
VALIDITY_MODEL_PATH = os.path.join("trained_models", "sprint_validity_model.pkl")

FEATURE_COLS = [
    "mean_trunk_lean", "min_hip_flexion", "max_knee_ext", "mean_elbow_angle",
    "symmetry_score", "mean_velocity", "velocity_smoothness", "max_frame_jump", "mean_visibility"
]

L_SHOULDER, R_SHOULDER = 11, 12
L_ELBOW, R_ELBOW = 13, 14
L_WRIST, R_WRIST = 15, 16
L_HIP, R_HIP = 23, 24
L_KNEE, R_KNEE = 25, 26
L_ANKLE, R_ANKLE = 27, 28

SKELETON_CONNECTIONS = [
    (11, 12), (11, 13), (13, 15), (12, 14), (14, 16),
    (11, 23), (12, 24), (23, 24), (23, 25), (25, 27), (24, 26), (26, 28)
]


def calculate_angle(a, b, c):
    a, b, c = np.array(a[:2]), np.array(b[:2]), np.array(c[:2])
    ba = a - b
    bc = c - b
    denom = (np.linalg.norm(ba) * np.linalg.norm(bc)) + 1e-8
    cosine = np.clip(np.dot(ba, bc) / denom, -1.0, 1.0)
    return float(np.degrees(np.arccos(cosine)))


def calculate_vertical_lean(shoulder, hip):
    dx = shoulder[0] - hip[0]
    dy = hip[1] - shoulder[1]
    return float(np.degrees(np.arctan2(abs(dx), abs(dy) + 1e-8)))


def generate_xai_feedback(features, rules_df):
    feedback = []
    if features["mean_trunk_lean"] > 28.0:
        feedback.append(f"Excessive forward trunk lean ({features['mean_trunk_lean']} deg). Maintain upright posture (8-18 deg) at top speed.")
    elif features["mean_trunk_lean"] < 8.0:
        feedback.append(f"Torso too upright/leaning back ({features['mean_trunk_lean']} deg). Increases hamstring strain risk.")

    if features["min_hip_flexion"] > 80.0:
        feedback.append(f"Low knee drive (min hip angle {features['min_hip_flexion']} deg vs Olympic ideal 55-75 deg). Drive knees higher.")

    if features["max_knee_ext"] < 162.0:
        feedback.append(f"Incomplete rear-leg push-off extension ({features['max_knee_ext']} deg vs ideal 165-178 deg).")

    if not (78.0 <= features["mean_elbow_angle"] <= 102.0):
        feedback.append(f"Arm swing angle ({features['mean_elbow_angle']} deg) deviates from optimal ~90 deg drive.")

    if features["symmetry_score"] < 88.0:
        feedback.append(f"Left-right stride asymmetry detected ({features['symmetry_score']}% symmetry). Elevated hamstring/groin risk.")

    if not feedback:
        feedback.append("Biomechanics align closely with Olympic 100m sprint reference standards.")
    return feedback


def run_sprint_analysis(video_path):
    os.makedirs(os.path.join("outputs", "videos"), exist_ok=True)
    os.makedirs(os.path.join("outputs", "graphs"), exist_ok=True)
    os.makedirs(os.path.join("outputs", "results"), exist_ok=True)

    score_model = joblib.load(SCORE_MODEL_PATH)
    injury_model = joblib.load(INJURY_MODEL_PATH)
    validity_model = joblib.load(VALIDITY_MODEL_PATH)
    rules_df = pd.read_excel(RULES_PATH) if os.path.exists(RULES_PATH) else pd.DataFrame()

    base_options = python.BaseOptions(model_asset_path=MODEL_PATH)
    options = vision.PoseLandmarkerOptions(base_options=base_options, running_mode=vision.RunningMode.VIDEO)
    detector = vision.PoseLandmarker.create_from_options(options)

    cap = cv2.VideoCapture(video_path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    if fps <= 0:
        fps = 30.0
    dt = 1.0 / fps
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    out_video_path = os.path.join("outputs", "videos", "sprint_annotated.mp4")
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(out_video_path, fourcc, fps, (width, height))

    trunk_leans, l_hip_angles, r_hip_angles = [], [], []
    l_knee_angles, r_knee_angles, l_elbow_angles, r_elbow_angles = [], [], [], []
    hip_x_positions, frame_jumps, visibilities = [], [], []
    prev_hip_center = None
    frame_idx = 0
    last_ts = -1

    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break

        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_frame)
        ts_ms = int(frame_idx * dt * 1000)
        if ts_ms <= last_ts:
            ts_ms = last_ts + 1
        last_ts = ts_ms

        result = detector.detect_for_video(mp_image, ts_ms)
        frame_idx += 1

        if result.pose_landmarks:
            lm = result.pose_landmarks[0]
            pts = [(p.x, p.y, p.z) for p in lm]
            visibilities.append(float(np.mean([p.visibility for p in lm])))

            shoulder_mid = [(pts[L_SHOULDER][0] + pts[R_SHOULDER][0]) / 2, (pts[L_SHOULDER][1] + pts[R_SHOULDER][1]) / 2]
            hip_mid = [(pts[L_HIP][0] + pts[R_HIP][0]) / 2, (pts[L_HIP][1] + pts[R_HIP][1]) / 2]

            lean = calculate_vertical_lean(shoulder_mid, hip_mid)
            l_hip = calculate_angle(pts[L_SHOULDER], pts[L_HIP], pts[L_KNEE])
            r_hip = calculate_angle(pts[R_SHOULDER], pts[R_HIP], pts[R_KNEE])
            l_knee = calculate_angle(pts[L_HIP], pts[L_KNEE], pts[L_ANKLE])
            r_knee = calculate_angle(pts[R_HIP], pts[R_KNEE], pts[R_ANKLE])
            l_elbow = calculate_angle(pts[L_SHOULDER], pts[L_ELBOW], pts[L_WRIST])
            r_elbow = calculate_angle(pts[R_SHOULDER], pts[R_ELBOW], pts[R_WRIST])

            trunk_leans.append(lean)
            l_hip_angles.append(l_hip)
            r_hip_angles.append(r_hip)
            l_knee_angles.append(l_knee)
            r_knee_angles.append(r_knee)
            l_elbow_angles.append(l_elbow)
            r_elbow_angles.append(r_elbow)

            hip_x_positions.append(hip_mid[0])
            if prev_hip_center is not None:
                frame_jumps.append(float(np.linalg.norm(np.array(hip_mid) - np.array(prev_hip_center))))
            prev_hip_center = hip_mid

            # Draw skeleton overlay
            for i, j in SKELETON_CONNECTIONS:
                p1 = (int(pts[i][0] * width), int(pts[i][1] * height))
                p2 = (int(pts[j][0] * width), int(pts[j][1] * height))
                cv2.line(frame, p1, p2, (20, 184, 166), 2)
            for idx in [11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28]:
                cx, cy = int(pts[idx][0] * width), int(pts[idx][1] * height)
                cv2.circle(frame, (cx, cy), 4, (245, 158, 11), -1)

            cv2.putText(frame, f"Trunk Lean: {lean:.1f} deg | Knee: {min(l_knee, r_knee):.1f} deg",
                        (20, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)

        writer.write(frame)

    cap.release()
    writer.release()
    detector.close()

    l_range = np.ptp(l_knee_angles) + 1e-5
    r_range = np.ptp(r_knee_angles) + 1e-5
    velocities = np.abs(np.diff(hip_x_positions)) / dt if len(hip_x_positions) > 1 else [0.0]

    features = {
        "mean_trunk_lean": round(float(np.mean(trunk_leans)), 2),
        "min_hip_flexion": round(float(min(np.min(l_hip_angles), np.min(r_hip_angles))), 2),
        "max_knee_ext": round(float(max(np.max(l_knee_angles), np.max(r_knee_angles))), 2),
        "mean_elbow_angle": round(float(np.mean(l_elbow_angles + r_elbow_angles)), 2),
        "symmetry_score": round(float((min(l_range, r_range) / max(l_range, r_range)) * 100.0), 2),
        "mean_velocity": round(float(np.mean(velocities)), 4),
        "velocity_smoothness": round(float(1.0 / (1.0 + np.std(velocities))), 4),
        "max_frame_jump": round(float(np.max(frame_jumps)) if frame_jumps else 0.0, 4),
        "mean_visibility": round(float(np.mean(visibilities)), 4),
    }

    X_input = pd.DataFrame([[features[c] for c in FEATURE_COLS]], columns=FEATURE_COLS)

    pred_score = round(float(np.clip(score_model.predict(X_input)[0], 0, 100)), 2)
    pred_risk = str(injury_model.predict(X_input)[0])
    risk_probs = dict(zip(injury_model.classes_, np.round(injury_model.predict_proba(X_input)[0], 3)))
    pred_validity = str(validity_model.predict(X_input)[0])
    xai_feedback = generate_xai_feedback(features, rules_df)

    # Save biomechanical graphs
    fig, axes = plt.subplots(2, 1, figsize=(10, 6))
    axes[0].plot(l_knee_angles, label="Left Knee Angle", color="#0284c7")
    axes[0].plot(r_knee_angles, label="Right Knee Angle", color="#f97316")
    axes[0].set_title("100m Sprint - Bilateral Knee Angle Cycle")
    axes[0].set_ylabel("Angle (deg)")
    axes[0].legend()

    axes[1].plot(trunk_leans, label="Trunk Lean Angle", color="#0f766e")
    axes[1].axhspan(8, 18, color="#10b981", alpha=0.15, label="Olympic Max-Velocity Zone (8-18 deg)")
    axes[1].set_title("100m Sprint - Trunk Lean Progression")
    axes[1].set_xlabel("Frame")
    axes[1].set_ylabel("Angle (deg)")
    axes[1].legend()
    plt.tight_layout()
    graph_path = os.path.join("outputs", "graphs", "sprint_analysis_graphs.png")
    plt.savefig(graph_path)
    plt.close()

    report = {
        "sport": "100m Sprint",
        "video_analyzed": os.path.basename(video_path),
        "performance_score": pred_score,
        "injury_risk": pred_risk,
        "injury_risk_probabilities": risk_probs,
        "validity_flag": pred_validity,
        "biomechanical_features": features,
        "explainable_ai_feedback": xai_feedback
    }

    json_path = os.path.join("outputs", "results", "sprint_analysis.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=4)

    print("\n=== 100m SPRINT ASSESSMENT REPORT ===")
    print(json.dumps(report, indent=4))
    print(f"\n[OK] Annotated video saved to: {out_video_path}")
    print(f"[OK] Graphs saved to: {graph_path}")
    print(f"[OK] JSON report saved to: {json_path}")


if __name__ == "__main__":
    test_videos = glob.glob(os.path.join("data", "videos", "*.mp4")) + glob.glob(os.path.join("data", "sprint_100m", "elite_good", "*.mp4"))
    if not test_videos:
        raise FileNotFoundError("Place at least one .mp4 sprint video in data/videos/ or data/sprint_100m/elite_good/.")
    run_sprint_analysis(test_videos[0])
