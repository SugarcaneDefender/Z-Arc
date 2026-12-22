"""Pictures for her, made small: any image (PNG, JPEG, WebP...) shrunk to fit her limits, as JPEG
bytes in memory. Nothing is written to disk. Uses OpenCV, installed with her camera."""


def shrink(data: bytes, max_side: int = 768, quality: int = 85):
    """JPEG bytes no larger than max_side on either side, or None if it can't be read as a picture."""
    try:
        import cv2
        import numpy as np
    except Exception:
        return None
    try:
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    except Exception:
        return None
    if img is None:
        return None
    h, w = img.shape[:2]
    if max_side and max(h, w) > max_side:
        scale = max_side / max(h, w)
        img = cv2.resize(img, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
    return buf.tobytes() if ok else None
