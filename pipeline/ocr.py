"""Local OCR with RapidOCR (ONNX runtime; free, no upload, cross-platform). Drop-in for the original
macOS Vision reader (kept in ocr_vision_macos.py): same return shape, so plan_ocr.py is unchanged.

Returns [(text, cx, cy, height, confidence)] with x, y in 0..1 of the whole image, from the top-left,
height in 0..1 of the image, confidence in 0..1.

Floor plans print room sizes in tiny, faint type. Two things make them readable:
  - the detector is told not to shrink the page (det_limit_side_len high, dilation on, low thresholds);
  - small images are upscaled, then everything is read in overlapping tiles near the detector's own size.
Benchmarked against the macOS Vision results that built Gurugram: the smallest bedroom agreed within 1 ft
on ~87% of plans. One RapidOCR engine is built per process, lazily.
"""
import numpy as np
from PIL import Image

TILE = 1400
UPSCALE_TARGET = 1900  # upscale small plans so the long side reaches this before tiling
MAX_UPSCALE = 4.0

_engine = None


def _get_engine():
    global _engine
    if _engine is None:
        from rapidocr_onnxruntime import RapidOCR
        # det_model_path=None is required so the det_* overrides below are accepted (v1.2.3 quirk).
        _engine = RapidOCR(det_model_path=None, det_limit_side_len=1600, det_limit_type="max",
                           det_db_thresh=0.2, det_db_box_thresh=0.3, det_db_unclip_ratio=1.8,
                           det_use_dilation=True)
    return _engine


def _read(arr):
    """arr: HxWx3 uint8 RGB. Yield (text, cx, cy, height, confidence) in 0..1 of this array."""
    h, w = arr.shape[:2]
    result, _ = _get_engine()(arr)
    for box, text, conf in (result or []):
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        cx = (min(xs) + max(xs)) / 2 / w
        cy = (min(ys) + max(ys)) / 2 / h
        bh = (max(ys) - min(ys)) / h
        try:
            c = float(conf)
        except (TypeError, ValueError):
            c = 0.0
        yield str(text), cx, cy, bh, c


def ocr(path):
    """[(text, cx, cy, height, confidence)] with x, y in 0..1 of the whole image, from the top-left."""
    img = Image.open(path).convert("RGB")
    W, H = img.size
    scale = max(1.0, min(MAX_UPSCALE, UPSCALE_TARGET / max(W, H)))
    if scale > 1.0:
        img = img.resize((int(W * scale), int(H * scale)), Image.LANCZOS)
    W, H = img.size
    arr = np.asarray(img)
    if W <= TILE * 1.25 and H <= TILE * 1.25:
        return list(_read(arr))
    out, step = [], int(TILE * 0.8)
    for y0 in range(0, max(1, H - TILE // 5), step):
        for x0 in range(0, max(1, W - TILE // 5), step):
            w, h = min(TILE, W - x0), min(TILE, H - y0)
            tile = arr[y0:y0 + h, x0:x0 + w]
            for t, cx, cy, bh, conf in _read(tile):
                X, Y = (x0 + cx * w) / W, (y0 + cy * h) / H
                # the same words seen in two overlapping tiles: keep one
                if any(o[0] == t and abs(o[1] - X) < 0.01 and abs(o[2] - Y) < 0.01 for o in out):
                    continue
                out.append((t, X, Y, bh * h / H, conf))
    return out


if __name__ == "__main__":
    import sys
    for t in ocr(sys.argv[1]):
        print(f"{t[1]:.3f} {t[2]:.3f} {t[0]}")
