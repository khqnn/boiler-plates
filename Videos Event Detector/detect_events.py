#!/usr/bin/env python3
"""
filter_camera_videos_mac.py

A Mac-native video filter for person/motion detection.
Prioritizes models with excellent Apple Silicon (MPS) support.

Primary detector: YOLO-Face-Person-Detector (Ultralytics + MPS)
Optional detector: Florence-2 (Hugging Face + mps-bitsandbytes quantization)

Dependencies:
    pip install opencv-python numpy torch torchvision
    pip install ultralytics huggingface_hub
    pip install mps-bitsandbytes transformers  # For the Florence-2 option
"""

import argparse
import shutil
from pathlib import Path

import cv2
import numpy as np
import torch
from PIL import Image

# ---- Optional Florence-2 imports (only loaded if requested) ----
try:
    from transformers import AutoProcessor, Florence2ForConditionalGeneration, BitsAndBytesConfig
    from mps_bitsandbytes import quantize_model
    HF_AVAILABLE = True
except ImportError:
    HF_AVAILABLE = False


VIDEO_EXTENSIONS = {
    ".mp4", ".avi", ".mov", ".mkv", ".wmv", ".flv",
    ".m4v", ".webm", ".mpg", ".mpeg"
}


def get_device():
    """Return 'mps' if available, else 'cpu'."""
    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def load_yolo_person_model(device="mps"):
    """Loads the YOLO-Face-Person-Detector via Ultralytics."""
    from ultralytics import YOLO
    from huggingface_hub import hf_hub_download

    print("Loading YOLO-Face-Person-Detector...")
    model_path = hf_hub_download(
        repo_id="iitolstykh/YOLO-Face-Person-Detector",
        filename="yolov8x_person_face.pt",
        repo_type="model"
    )
    model = YOLO(model_path)
    model.fuse()
    # Use FP16 on MPS for significant speedup
    if device == "mps":
        model.model = model.model.half()
    model.to(device)
    return model


def load_florence2_model(model_id="florence-community/Florence-2-base", device="mps"):
    """
    Loads Florence-2 with 4-bit quantization for MPS.
    Requires mps-bitsandbytes and transformers.
    """
    if not HF_AVAILABLE:
        raise ImportError(
            "Florence-2 option requires `transformers` and `mps-bitsandbytes`. "
            "Install with: pip install transformers mps-bitsandbytes"
        )

    print(f"Loading Florence-2 ({model_id}) with 4-bit quantization...")
    processor = AutoProcessor.from_pretrained(model_id)

    # Configure 4-bit quantization compatible with mps-bitsandbytes
    quantization_config = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.float16,
    )

    model = Florence2ForConditionalGeneration.from_pretrained(
        model_id,
        torch_dtype=torch.float16,
        device_map=device,
        quantization_config=quantization_config,
    )
    # Apply the MPS-specific quantization
    model = quantize_model(model, quantization_config, device=device)
    model.eval()
    return processor, model


def detect_person_yolo(model, frame, conf=0.4, iou=0.7):
    """Returns True if a person is detected by the YOLO model."""
    # Convert BGR (OpenCV) to RGB
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    pil_img = Image.fromarray(rgb)
    results = model(pil_img, conf=conf, iou=iou, verbose=False)[0]
    if results.boxes is None:
        return False
    # Class 0 is 'person' in this model's label set
    for cls_id in results.boxes.cls.cpu().numpy().astype(int):
        if cls_id == 0:
            return True
    return False


def detect_person_florence2(processor, model, frame, device, threshold=0.3):
    """
    Runs Florence-2 object detection with the '<OD>' prompt.
    Returns True if a 'person' is found in the results.
    """
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    pil_img = Image.fromarray(rgb)

    task_prompt = "<OD>"
    inputs = processor(text=task_prompt, images=pil_img, return_tensors="pt").to(device)

    with torch.no_grad():
        generated_ids = model.generate(
            **inputs,
            max_new_tokens=1024,
            num_beams=3,
        )

    generated_text = processor.batch_decode(generated_ids, skip_special_tokens=False)[0]
    parsed_answer = processor.post_process_generation(
        generated_text, task=task_prompt, image_size=pil_img.size
    )

    # parsed_answer['<OD>'] contains 'bboxes' and 'labels'
    od_results = parsed_answer.get("<OD>", {})
    labels = od_results.get("labels", [])
    # The label string for a person is typically "person"
    return any("person" in label.lower() for label in labels)


def video_has_person(
    video_path,
    detector_type,
    model,
    processor,  # Only used for Florence-2
    device,
    sample_interval_sec=0.5,
    detection_threshold=0.4,
):
    """
    Scans a video and returns (has_person, reason).
    """
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return False, "cannot open"

    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    frame_step = max(1, int(round(fps * sample_interval_sec)))
    frame_idx = 0

    while True:
        ret, frame = cap.read()
        if not ret:
            break
        if frame_idx % frame_step != 0:
            frame_idx += 1
            continue

        if detector_type == "yolo":
            found = detect_person_yolo(model, frame, conf=detection_threshold)
        elif detector_type == "florence2":
            found = detect_person_florence2(
                processor, model, frame, device, threshold=detection_threshold
            )
        else:
            raise ValueError(f"Unknown detector: {detector_type}")

        if found:
            cap.release()
            return True, "person"

        frame_idx += 1

    cap.release()
    return False, "none"


def main():
    parser = argparse.ArgumentParser(
        description="Filter camera videos for people using Mac-optimized models."
    )
    parser.add_argument("--input", "-i", required=True, help="Folder with camera videos.")
    parser.add_argument("--output", "-o", required=True, help="Folder for matching clips.")
    parser.add_argument(
        "--detector", choices=["yolo", "florence2"], default="yolo",
        help="Choose 'yolo' (default, fast) or 'florence2' (Hugging Face, quantized)."
    )
    parser.add_argument(
        "--sample-interval", type=float, default=0.5,
        help="Seconds between sampled frames."
    )
    parser.add_argument(
        "--threshold", type=float, default=0.4,
        help="Confidence threshold for detection."
    )
    parser.add_argument("--move", action="store_true", help="Move files instead of copying.")
    args = parser.parse_args()

    input_dir = Path(args.input)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    video_files = sorted(
        p for p in input_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS
    )
    if not video_files:
        print("No video files found.")
        return

    device = get_device()
    print(f"Using device: {device}")

    # ---- Load the selected detector ----
    model, processor = None, None
    if args.detector == "yolo":
        model = load_yolo_person_model(device)
    elif args.detector == "florence2":
        processor, model = load_florence2_model(device=device)

    matched = 0
    for video_path in video_files:
        print(f"Processing: {video_path}")
        try:
            has_person, reason = video_has_person(
                video_path,
                args.detector,
                model,
                processor,
                device,
                sample_interval_sec=args.sample_interval,
                detection_threshold=args.threshold,
            )
        except Exception as exc:
            print(f"  ! Error: {exc}")
            continue

        if not has_person:
            print("  -> no person detected")
            continue

        rel_path = video_path.relative_to(input_dir)
        dest = output_dir / rel_path
        dest.parent.mkdir(parents=True, exist_ok=True)

        if dest.exists():
            counter = 1
            while True:
                candidate = dest.with_name(f"{dest.stem}_{counter}{dest.suffix}")
                if not candidate.exists():
                    dest = candidate
                    break
                counter += 1

        if args.move:
            shutil.move(str(video_path), str(dest))
            action = "moved"
        else:
            shutil.copy2(video_path, dest)
            action = "copied"

        print(f"  -> MATCH ({reason}); {action} to {dest}")
        matched += 1

    print(f"\nDone. {matched} of {len(video_files)} video(s) matched.")


if __name__ == "__main__":
    main()
