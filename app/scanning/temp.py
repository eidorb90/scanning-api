import os
from pathlib import Path
import shutil
import cv2

import cv2
from ultralytics import YOLO


FRONT_LEFT = {0: "paw", 1: "knee", 2: "elbow"}
FRONT_RIGHT = {9: "paw", 10: "knee", 11: "elbow"}
REAR_LEFT = {3: "paw", 4: "knee", 5: "elbow"}
REAR_RIGHT = {6: "paw", 7: "knee", 8: "elbow"}
MIN_CONF = 0.5  # skip keypoints the model isn't confident about
PAD_PER = 0.2 # Percentage


def extract(vid_path: str, nth: int | None, output_dir: str | Path | None = None) -> int:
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

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        if frame_count % nth == 0:
            frame_name = f"frame_{frame_count:04d}.jpg"
            cv2.imwrite(str(frames_dir / frame_name), frame)

            saved_count += 1

        frame_count += 1

    cap.release()
    print(
        f"Done! Processed {frame_count} frames. Saved {saved_count} frames to {frames_dir} "
    )
    return saved_count


def dynamic_nth(frame_total: int, min_frames: int = 300, max_frames: int = 3000,
                short_nth: int = 10, long_nth: int = 1) -> int:
    if max_frames == min_frames:
        return short_nth
    t = (frame_total - min_frames) / (max_frames - min_frames)
    t = max(0.0, min(1.0, t))
    return max(1, round(short_nth + t * (long_nth - short_nth)))

