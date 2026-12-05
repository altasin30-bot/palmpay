"""Turns a palm image into a 128-number vector (the palm "template").

Today this is a simple baseline (no machine learning):
  grayscale -> 16 x 8 pixels -> remove brightness -> length 1.
Later the trained model replaces embed_pixels() and nothing else has to change.
"""
import base64, binascii, io
import numpy as np
from PIL import Image, UnidentifiedImageError

EMB_DIM = 128                      # 16 x 8 pixels
MAX_IMAGE_BYTES = 2 * 1024 * 1024  # reject files bigger than 2 MB


class BadImage(ValueError):
    """The uploaded file is missing, too big, or not a usable image."""


def embed_pixels(img):
    """img: PIL image. Returns a list of 128 numbers."""
    small = img.convert("L").resize((16, 8))
    v = np.asarray(small, dtype=np.float32).flatten()
    v = v - v.mean()                       # remove brightness
    n = float(np.linalg.norm(v))
    if n < 1e-3:
        raise BadImage("Image has no detail (blank or flat image)")
    v = v / n                              # make the length 1
    return [round(float(x), 4) for x in v]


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
