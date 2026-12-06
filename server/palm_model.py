"""Turns a palm image into a 128-number vector (the palm "template").

Two ways, chosen automatically:
  1. The trained ONNX model (made in Colab) when the file  server/models/palm_embed.onnx  exists.
  2. Otherwise a simple baseline (no machine learning):
     grayscale -> 16 x 8 pixels -> remove brightness -> length 1.
"""
import base64, binascii, io, os
import numpy as np
from PIL import Image, UnidentifiedImageError

EMB_DIM = 128                      # size of the vector
IMG_SIZE = 128                     # the model reads 128 x 128 images
MAX_IMAGE_BYTES = 2 * 1024 * 1024  # reject files bigger than 2 MB
MODEL_PATH = os.environ.get(
    "PALMPAY_MODEL_PATH",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "models", "palm_embed.onnx"))

_session = None


class BadImage(ValueError):
    """The uploaded file is missing, too big, or not a usable image."""


def model_loaded():
    return os.path.isfile(MODEL_PATH)


def model_name():
    return "onnx" if model_loaded() else "baseline"


def _get_session():
    global _session
    if _session is None:
        import onnxruntime as ort          # imported only when a model file exists
        _session = ort.InferenceSession(MODEL_PATH, providers=["CPUExecutionProvider"])
    return _session


def embed_baseline(img):
    """Simple baseline, no machine learning."""
    small = img.convert("L").resize((16, 8))
    v = np.asarray(small, dtype=np.float32).flatten()
    v = v - v.mean()                       # remove brightness
    n = float(np.linalg.norm(v))
    if n < 1e-3:
        raise BadImage("Image has no detail (blank or flat image)")
    v = v / n                              # make the length 1
    return [round(float(x), 4) for x in v]


def embed_model(img):
    """Same preprocessing as the Colab notebook: gray, 128x128, CLAHE, scale to -1..1."""
    import cv2
    gray = np.asarray(img.convert("L"), dtype=np.uint8)
    gray = cv2.resize(gray, (IMG_SIZE, IMG_SIZE))
    gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
    x = (gray.astype(np.float32) / 255.0 - 0.5) / 0.5
    sess = _get_session()
    out = sess.run(None, {sess.get_inputs()[0].name: x[None, None]})[0][0].astype(np.float32)
    n = float(np.linalg.norm(out))
    if not np.isfinite(n) or n < 1e-6:
        raise BadImage("The model could not read this image")
    return [round(float(v), 4) for v in (out / n)]


def embed_pixels(img):
    """img: PIL image. Returns a list of 128 numbers."""
    if float(np.asarray(img.convert("L"), dtype=np.float32).std()) < 1.0:
        raise BadImage("Image has no detail (blank or flat image)")
    return embed_model(img) if model_loaded() else embed_baseline(img)


def image_bytes_to_vector(data):
    if not data:
        raise BadImage("No image received")
    if len(data) > MAX_IMAGE_BYTES:
        raise BadImage("Image is larger than 2 MB")
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise BadImage("This file is not a valid image")
    return embed_pixels(img)


def image_b64_to_vector(text):
    """Accepts plain base64 or a data URL (data:image/png;base64,....)."""
    if not isinstance(text, str) or not text:
        raise BadImage("No image received")
    if text.startswith("data:") and "," in text:
        text = text.split(",", 1)[1]
    try:
        data = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        raise BadImage("Image data is not valid base64")
    return image_bytes_to_vector(data)
