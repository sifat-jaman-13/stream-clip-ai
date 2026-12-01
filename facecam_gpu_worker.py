"""DirectML-only YuNet inference worker for StreamSnip AI.

This is run by the app-private Python 3.14 helper on Python 3.15 hosts, where
onnxruntime-directml does not yet publish a compatible wheel. It deliberately
disables ORT's CPU execution-provider fallback.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np


INPUT_SIZE = 640
STRIDES = (8, 16, 32)
SCORE_THRESHOLD = 0.60
NMS_THRESHOLD = 0.30
OUTPUT_NAMES = tuple(
    f"{kind}_{stride}"
    for kind in ("cls", "obj", "bbox", "kps")
    for stride in STRIDES
)


def _iou(box: np.ndarray, boxes: np.ndarray) -> np.ndarray:
    x1 = np.maximum(box[0], boxes[:, 0])
    y1 = np.maximum(box[1], boxes[:, 1])
    x2 = np.minimum(box[0] + box[2], boxes[:, 0] + boxes[:, 2])
    y2 = np.minimum(box[1] + box[3], boxes[:, 1] + boxes[:, 3])
    inter = np.maximum(0.0, x2 - x1) * np.maximum(0.0, y2 - y1)
    area_a = max(0.0, box[2]) * max(0.0, box[3])
    area_b = np.maximum(0.0, boxes[:, 2]) * np.maximum(0.0, boxes[:, 3])
    return inter / np.maximum(area_a + area_b - inter, 1e-9)


def decode_yunet(output_map: dict[str, np.ndarray]) -> list[list[float]]:
    boxes: list[np.ndarray] = []
    scores: list[np.ndarray] = []
    for stride in STRIDES:
        cls = np.asarray(output_map[f"cls_{stride}"], dtype=np.float32).reshape(-1)
        obj = np.asarray(output_map[f"obj_{stride}"], dtype=np.float32).reshape(-1)
        bbox = np.asarray(output_map[f"bbox_{stride}"], dtype=np.float32).reshape(-1, 4)
        score = np.sqrt(np.clip(cls, 0.0, 1.0) * np.clip(obj, 0.0, 1.0))
        selected = np.flatnonzero(score >= SCORE_THRESHOLD)
        if selected.size == 0:
            continue
        cols = INPUT_SIZE // stride
        grid_x = (selected % cols).astype(np.float32)
        grid_y = (selected // cols).astype(np.float32)
        pred = bbox[selected]
        center_x = (grid_x + pred[:, 0]) * stride
        center_y = (grid_y + pred[:, 1]) * stride
        width = np.exp(np.clip(pred[:, 2], -10.0, 10.0)) * stride
        height = np.exp(np.clip(pred[:, 3], -10.0, 10.0)) * stride
        boxes.append(np.column_stack((center_x - width * 0.5, center_y - height * 0.5, width, height)))
        scores.append(score[selected])

    if not boxes:
        return []
    all_boxes = np.concatenate(boxes).astype(np.float32, copy=False)
    all_scores = np.concatenate(scores).astype(np.float32, copy=False)
    order = np.argsort(all_scores)[::-1][:5000]
    keep: list[int] = []
    while order.size and len(keep) < 100:
        current = int(order[0])
        keep.append(current)
        if order.size == 1:
            break
        rest = order[1:]
        overlap = _iou(all_boxes[current], all_boxes[rest])
        order = rest[overlap <= NMS_THRESHOLD]
    return [
        [
            float(all_boxes[index, 0]),
            float(all_boxes[index, 1]),
            float(all_boxes[index, 2]),
            float(all_boxes[index, 3]),
            float(all_scores[index]),
        ]
        for index in keep
    ]


def create_dml_session(model_path: str):
    import onnxruntime as ort

    if "DmlExecutionProvider" not in ort.get_available_providers():
        raise RuntimeError(
            "DirectML execution provider is unavailable in the facecam GPU runtime."
        )
    options = ort.SessionOptions()
    options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    options.enable_mem_pattern = False
    options.add_session_config_entry("session.disable_cpu_ep_fallback", "1")
    session = ort.InferenceSession(
        model_path,
        sess_options=options,
        providers=[("DmlExecutionProvider", {"device_id": 0})],
    )
    active = session.get_providers()
    if not active or active[0] != "DmlExecutionProvider":
        raise RuntimeError(
            "YuNet did not initialize on DirectML; CPU fallback is disabled."
        )
    return session


def infer(images: np.ndarray, model_path: str) -> list[list[list[float]]]:
    if images.ndim != 4 or images.shape[1:] != (INPUT_SIZE, INPUT_SIZE, 3):
        raise ValueError("GPU worker expects N x 320 x 320 x 3 BGR uint8 images.")
    if images.dtype != np.uint8:
        raise ValueError("GPU worker image tensor must be uint8.")
    session = create_dml_session(model_path)
    input_meta = session.get_inputs()[0]
    if input_meta.shape[1:] != [3, INPUT_SIZE, INPUT_SIZE]:
        raise RuntimeError(f"Unexpected YuNet input shape: {input_meta.shape}")
    output_names = [item.name for item in session.get_outputs()]
    if set(output_names) != set(OUTPUT_NAMES):
        raise RuntimeError(f"Unexpected YuNet outputs: {output_names}")
    result: list[list[list[float]]] = []
    for image in images:
        tensor = image.astype(np.float32).transpose(2, 0, 1)[None, ...]
        values = session.run(output_names, {input_meta.name: tensor})
        output_map = {name: value for name, value in zip(output_names, values)}
        result.append(decode_yunet(output_map))
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--input")
    parser.add_argument("--output")
    parser.add_argument("--probe", action="store_true")
    args = parser.parse_args()
    try:
        if args.probe:
            images = np.zeros((1, INPUT_SIZE, INPUT_SIZE, 3), dtype=np.uint8)
            detections = infer(images, args.model)
            payload = {"ok": True, "provider": "DirectML", "detections": len(detections[0])}
        else:
            if not args.input or not args.output:
                parser.error("--input and --output are required unless --probe is used")
            images = np.load(args.input, allow_pickle=False)
            detections = infer(images, args.model)
            payload = {"ok": True, "provider": "DirectML", "detections": detections}
        serialized = json.dumps(payload, allow_nan=False)
        if args.output:
            Path(args.output).write_text(serialized, encoding="utf-8")
        else:
            print(serialized)
        return 0
    except Exception as exc:
        payload = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        serialized = json.dumps(payload, allow_nan=False)
        if args.output:
            Path(args.output).write_text(serialized, encoding="utf-8")
        else:
            print(serialized)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
