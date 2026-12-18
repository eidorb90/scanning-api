import os
from pathlib import Path
import shutil
import cv2

import cv2
from ultralytics import YOLO

model = YOLO("app/scanning/dog-cropper.pt")

FRONT_LEFT = {0: "paw", 1: "knee", 2: "elbow"}
FRONT_RIGHT = {9: "paw", 10: "knee", 11: "elbow"}
REAR_LEFT = {3: "paw", 4: "knee", 5: "elbow"}
REAR_RIGHT = {6: "paw", 7: "knee", 8: "elbow"}
MIN_CONF = 0.5  # skip keypoints the model isn't confident about
PAD_PER = 0.4 # Percentage


def extract(leg, vid_path: str, nth: int | None, output_dir: str | Path | None = None) -> int:
    if leg == "fl":
        leg = FRONT_LEFT
    elif leg == "bl":
        leg = REAR_LEFT
    elif leg == "fr":
        leg = FRONT_RIGHT
    elif leg == "br":
        leg = REAR_RIGHT
    else:
        print(f"ERROR: LEG NOT FOUND {leg}")
        return 0
    
    """
    Extract every nth frame from a video and crop the front-left leg from each.

    Frames go to <output_dir>/frames, crops to <output_dir>/cropped.
    If output_dir is None, uses <video_dir>/out.

    Returns:
        Number of frames that were saved.
    """
    vid_path = str(vid_path)

    if output_dir is None:
        base = Path(os.path.dirname(os.path.abspath(vid_path))) / "out"
    else:
        base = Path(output_dir)

    frames_dir = base / "frames"
    crop_dir = base / "cropped"

    cap = cv2.VideoCapture(vid_path)
    if not cap.isOpened():
        raise FileNotFoundError(f"Could not open video file: {vid_path}")

    if not nth:
        frame_total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        nth = dynamic_nth(frame_total, short_nth=5, long_nth=20)
        print(f"{frame_total} frames in video, saving every {nth}th")

    # Clean previous output, then recreate both folders
    for d in (frames_dir, crop_dir):
        if d.exists():
            shutil.rmtree(d)
            print(f"Removed old files in {d}")
        d.mkdir(parents=True, exist_ok=True)

    frame_count = 0
    saved_count = 0
    crop_count = 0

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        if frame_count % nth == 0:
            frame_name = f"frame_{frame_count:04d}.jpg"
            cv2.imwrite(str(frames_dir / frame_name), frame)

            crop_count += crop_to_ffl(frame, frame_name, frames_dir, leg)
            saved_count += 1

        frame_count += 1

    cap.release()
    print(
        f"Done! Processed {frame_count} frames. Saved {saved_count} frames to {frames_dir} "
        f"and {crop_count} crops to {crop_dir}"
    )
    return saved_count


def dynamic_nth(frame_total: int, min_frames: int = 300, max_frames: int = 3000,
                short_nth: int = 10, long_nth: int = 1) -> int:
    if max_frames == min_frames:
        return short_nth
    t = (frame_total - min_frames) / (max_frames - min_frames)
    t = max(0.0, min(1.0, t))
    return max(1, round(short_nth + t * (long_nth - short_nth)))

def crop_to_ffl(frame, frame_name: str, crop_dir: Path, leg: dict) -> int:
    """
    Crop the requested leg from every detected dog.
    Only saves a crop if ALL 3 keypoints of that leg are present with conf >= MIN_CONF.
    Returns number of crops saved.
    """
    h, w = frame.shape[:2]
    results = model(frame, verbose=False)
    saved = 0

    for r in results:
        if r.keypoints is None or r.keypoints.conf is None:
            continue

        xy = r.keypoints.xy          # (num_dogs, num_kpts, 2)
        conf = r.keypoints.conf      # (num_dogs, num_kpts)

        for dog_idx in range(len(xy)):
            xs, ys = [], []
            missing = []

            # Check every keypoint we care about for this leg
            for kpt_idx, name in leg.items():
                x, y = xy[dog_idx, kpt_idx].tolist()
                c = conf[dog_idx, kpt_idx].item()

                print(f"{frame_name} dog{dog_idx} {name}: ({x:.1f}, {y:.1f}) conf={c:.2f}")

                if c < MIN_CONF or (x == 0.0 and y == 0.0):
                    missing.append(name)
                else:
                    xs.append(x)
                    ys.append(y)

            # Require ALL 3 keypoints
            if missing:
                print(f"  → Aborting dog{dog_idx}: missing {missing}")
                continue

            # All 3 points present → crop
            x_pad = w * PAD_PER
            y_pad = h * PAD_PER

            x1 = max(0, int(min(xs) - x_pad))
            y1 = max(0, int(min(ys) - y_pad))
            x2 = min(w, int(max(xs) + x_pad))
            y2 = min(h, int(max(ys) + y_pad))

            stem = Path(frame_name).stem
            out_file = crop_dir / f"{stem}_dog{dog_idx}.jpg"

            if cv2.imwrite(str(out_file), frame[y1:y2, x1:x2]):
                saved += 1
            else:
                print(f"Warning: failed to write {out_file}")

    return saved