import os
import glob
import cv2
import numpy as np
import pandas as pd
import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision

MODEL_PATH = os.path.join("models", "pose_landmarker_lite.task")
OUTPUT_CSV = os.path.join("data", "sprint_100m_features.csv")

L_SHOULDER, R_SHOULDER = 11, 12
L_ELBOW, R_ELBOW = 13, 14
L_WRIST, R_WRIST = 15, 16
L_HIP, R_HIP = 23, 24
L_KNEE, R_KNEE = 25, 26
L_ANKLE, R_ANKLE = 27, 28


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


def create_detector():
    base_options = python.BaseOptions(model_asset_path=MODEL_PATH)
    options = vision.PoseLandmarkerOptions(base_options=base_options, running_mode=vision.RunningMode.VIDEO)
    return vision.PoseLandmarker.create_from_options(options)


def process_video(video_path, category_label):
    detector = create_detector()
    cap = cv2.VideoCapture(video_path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    if fps <= 0:
        fps = 30.0
    dt = 1.0 / fps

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

        if not result.pose_landmarks:
            continue

        lm = result.pose_landmarks[0]
        pts = [(p.x, p.y, p.z) for p in lm]
        visibilities.append(float(np.mean([p.visibility for p in lm])))

        shoulder_mid = [(pts[L_SHOULDER][0] + pts[R_SHOULDER][0]) / 2, (pts[L_SHOULDER][1] + pts[R_SHOULDER][1]) / 2]
        hip_mid = [(pts[L_HIP][0] + pts[R_HIP][0]) / 2, (pts[L_HIP][1] + pts[R_HIP][1]) / 2]

        trunk_leans.append(calculate_vertical_lean(shoulder_mid, hip_mid))
        l_hip_angles.append(calculate_angle(pts[L_SHOULDER], pts[L_HIP], pts[L_KNEE]))
        r_hip_angles.append(calculate_angle(pts[R_SHOULDER], pts[R_HIP], pts[R_KNEE]))
        l_knee_angles.append(calculate_angle(pts[L_HIP], pts[L_KNEE], pts[L_ANKLE]))
        r_knee_angles.append(calculate_angle(pts[R_HIP], pts[R_KNEE], pts[R_ANKLE]))
        l_elbow_angles.append(calculate_angle(pts[L_SHOULDER], pts[L_ELBOW], pts[L_WRIST]))
        r_elbow_angles.append(calculate_angle(pts[R_SHOULDER], pts[R_ELBOW], pts[R_WRIST]))

        hip_x_positions.append(hip_mid[0])
        if prev_hip_center is not None:
            frame_jumps.append(float(np.linalg.norm(np.array(hip_mid) - np.array(prev_hip_center))))
        prev_hip_center = hip_mid

    cap.release()
    detector.close()

    if len(trunk_leans) < 10:
        return None

    mean_trunk_lean = float(np.mean(trunk_leans))
    min_hip_flexion = float(min(np.min(l_hip_angles), np.min(r_hip_angles)))
    max_knee_ext = float(max(np.max(l_knee_angles), np.max(r_knee_angles)))
    mean_elbow_angle = float(np.mean(l_elbow_angles + r_elbow_angles))

    l_range = np.ptp(l_knee_angles) + 1e-5
    r_range = np.ptp(r_knee_angles) + 1e-5
    symmetry_score = float((min(l_range, r_range) / max(l_range, r_range)) * 100.0)

    velocities = np.abs(np.diff(hip_x_positions)) / dt if len(hip_x_positions) > 1 else [0.0]
    mean_velocity = float(np.mean(velocities))
    velocity_smoothness = float(1.0 / (1.0 + np.std(velocities)))
    max_frame_jump = float(np.max(frame_jumps)) if frame_jumps else 0.0
    mean_visibility = float(np.mean(visibilities))

    posture_err = abs(mean_trunk_lean - 22.0) * 0.8
    knee_drive_err = max(0.0, min_hip_flexion - 65.0) * 0.6
    elbow_err = abs(mean_elbow_angle - 90.0) * 0.4
    sym_err = max(0.0, 100.0 - symmetry_score) * 0.5
    smooth_err = (1.0 - velocity_smoothness) * 20.0

    raw_score = 100.0 - (0.30 * posture_err + 0.25 * knee_drive_err + 0.20 * smooth_err + 0.15 * elbow_err + 0.10 * sym_err)
    if category_label == "amateur_flawed":
        raw_score = min(raw_score, 74.0)
    perf_score = float(np.clip(raw_score, 25.0, 99.0))

    if symmetry_score < 80.0 or min_hip_flexion > 110.0:
        injury_risk = "High"
    elif symmetry_score < 90.0 or posture_err > 15.0:
        injury_risk = "Medium"
    else:
        injury_risk = "Low"

    return {
        "video_name": os.path.basename(video_path),
        "category": category_label,
        "mean_trunk_lean": round(mean_trunk_lean, 2),
        "min_hip_flexion": round(min_hip_flexion, 2),
        "max_knee_ext": round(max_knee_ext, 2),
        "mean_elbow_angle": round(mean_elbow_angle, 2),
        "symmetry_score": round(symmetry_score, 2),
        "mean_velocity": round(mean_velocity, 4),
        "velocity_smoothness": round(velocity_smoothness, 4),
        "max_frame_jump": round(max_frame_jump, 4),
        "mean_visibility": round(mean_visibility, 4),
        "performance_score": round(perf_score, 2),
        "injury_risk": injury_risk,
        "validity_flag": "Authentic"
    }


def generate_augmented_dataset(real_rows, target_total=240):
    rng = np.random.default_rng(42)
    df_real = pd.DataFrame(real_rows) if real_rows else pd.DataFrame()
    synthetic_rows = []

    while len(df_real) + len(synthetic_rows) < target_total:
        mode = rng.choice(["elite", "moderate", "high_risk", "tampered"], p=[0.30, 0.30, 0.20, 0.20])
        if mode == "elite":
            vals = (rng.uniform(15, 28), rng.uniform(55, 75), rng.uniform(165, 178), rng.uniform(82, 98),
                    rng.uniform(91, 99.5), rng.uniform(0.35, 0.65), rng.uniform(0.82, 0.96),
                    rng.uniform(0.01, 0.04), rng.uniform(0.88, 0.99), rng.uniform(86, 98), "Low", "Authentic")
        elif mode == "moderate":
            vals = (rng.uniform(8, 38), rng.uniform(76, 98), rng.uniform(150, 166), rng.uniform(65, 118),
                    rng.uniform(81, 89.9), rng.uniform(0.20, 0.40), rng.uniform(0.65, 0.82),
                    rng.uniform(0.02, 0.06), rng.uniform(0.80, 0.95), rng.uniform(65, 84), "Medium", "Authentic")
        elif mode == "high_risk":
            vals = (rng.uniform(2, 48), rng.uniform(99, 125), rng.uniform(135, 152), rng.uniform(45, 140),
                    rng.uniform(60, 79.5), rng.uniform(0.12, 0.32), rng.uniform(0.45, 0.68),
                    rng.uniform(0.03, 0.08), rng.uniform(0.75, 0.92), rng.uniform(40, 64), "High", "Authentic")
        else:
            vals = (rng.uniform(10, 40), rng.uniform(60, 110), rng.uniform(145, 175), rng.uniform(70, 120),
                    rng.uniform(70, 95), rng.uniform(0.05, 1.20), rng.uniform(0.15, 0.45),
                    rng.uniform(0.18, 0.55), rng.uniform(0.35, 0.68), rng.uniform(50, 85),
                    rng.choice(["Low", "Medium", "High"]), "Tampered")

        synthetic_rows.append({
            "video_name": f"synth_{mode}_{len(synthetic_rows)}.mp4",
            "category": mode,
            "mean_trunk_lean": round(float(vals[0]), 2),
            "min_hip_flexion": round(float(vals[1]), 2),
            "max_knee_ext": round(float(vals[2]), 2),
            "mean_elbow_angle": round(float(vals[3]), 2),
            "symmetry_score": round(float(vals[4]), 2),
            "mean_velocity": round(float(vals[5]), 4),
            "velocity_smoothness": round(float(vals[6]), 4),
            "max_frame_jump": round(float(vals[7]), 4),
            "mean_visibility": round(float(vals[8]), 4),
            "performance_score": round(float(vals[9]), 2),
            "injury_risk": vals[10],
            "validity_flag": vals[11]
        })

    return pd.concat([df_real, pd.DataFrame(synthetic_rows)], ignore_index=True)


def main():
    real_rows = []
    for label in ["elite_good", "amateur_flawed"]:
        folder = os.path.join("data", "sprint_100m", label)
        videos = glob.glob(os.path.join(folder, "*.mp4")) + glob.glob(os.path.join(folder, "*.avi"))
        for v_path in videos:
            print(f"Processing {v_path}...")
            row = process_video(v_path, label)
            if row:
                real_rows.append(row)

    df_final = generate_augmented_dataset(real_rows, target_total=240)
    df_final.to_csv(OUTPUT_CSV, index=False)
    print(f"[OK] Saved {len(df_final)} rows ({len(real_rows)} real videos) to {OUTPUT_CSV}")


if __name__ == "__main__":
    main()
