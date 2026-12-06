import io, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import numpy as np
from PIL import Image
import app, core, palm_model


class FakeInput:
    name = "image"


class FakeSession:
    """Stands in for onnxruntime so the tests do not need a real model file."""
    def __init__(self): self.seen = None
    def get_inputs(self): return [FakeInput()]
    def run(self, _outputs, feed):
        x = feed["image"]; self.seen = x
        return [np.tile(np.linspace(-1, 1, 128, dtype=np.float32), (x.shape[0], 1)) * 3.0]


def texture(seed=1):
    rng = np.random.default_rng(seed)
    return Image.fromarray(rng.integers(0, 255, (128, 128), dtype=np.uint8))


class ModelSwitchTests(unittest.TestCase):
    def setUp(self):
        self.old_path, self.old_get = palm_model.MODEL_PATH, palm_model._get_session
        self.tmp = tempfile.TemporaryDirectory()
    def tearDown(self):
        palm_model.MODEL_PATH, palm_model._get_session = self.old_path, self.old_get
        self.tmp.cleanup()

    def test_baseline_when_no_model_file(self):
        palm_model.MODEL_PATH = os.path.join(self.tmp.name, "missing.onnx")
        self.assertEqual(palm_model.model_name(), "baseline")
        self.assertEqual(len(palm_model.embed_pixels(texture())), 128)

    def test_onnx_path_shape_range_and_length(self):
        path = os.path.join(self.tmp.name, "palm_embed.onnx"); open(path, "wb").write(b"x")
        palm_model.MODEL_PATH = path
        fake = FakeSession(); palm_model._get_session = lambda: fake
        self.assertEqual(palm_model.model_name(), "onnx")
        v = palm_model.embed_pixels(texture())
        self.assertEqual(fake.seen.shape, (1, 1, 128, 128)); self.assertEqual(fake.seen.dtype, np.float32)
        self.assertGreaterEqual(float(fake.seen.min()), -1.0); self.assertLessEqual(float(fake.seen.max()), 1.0)
        self.assertEqual(len(v), 128); self.assertAlmostEqual(sum(x * x for x in v) ** 0.5, 1.0, places=2)

    def test_flat_image_rejected_in_both_modes(self):
        flat = Image.new("L", (128, 128), 100)
        palm_model.MODEL_PATH = os.path.join(self.tmp.name, "missing.onnx")
        with self.assertRaises(palm_model.BadImage): palm_model.embed_pixels(flat)
        path = os.path.join(self.tmp.name, "palm_embed.onnx"); open(path, "wb").write(b"x")
        palm_model.MODEL_PATH = path; palm_model._get_session = lambda: FakeSession()
        with self.assertRaises(palm_model.BadImage): palm_model.embed_pixels(flat)


class CutoffRangeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); core.DB_PATH = os.path.join(self.tmp.name, "db.sqlite"); core.init_db()
        app.app.testing = True; self.c = app.app.test_client()
        r = self.c.post("/api/auth/login", json={"email": "admin@palmpay.com", "password": "Admin@123"}); self.h = {"Authorization": "Bearer " + r.json["token"]}
    def tearDown(self): self.tmp.cleanup()
    def save(self, v): return self.c.post("/api/admin/settings", json={"match_cutoff": v}, headers=self.h)

    def test_cutoff_range(self):
        self.assertEqual(self.save(0.3).status_code, 200)
        self.assertEqual(self.save(0.1).status_code, 200)
        self.assertEqual(self.save(0.05).status_code, 400)
        self.assertEqual(self.save(1.2).status_code, 400)

    def test_health_shows_model(self):
        self.assertIn(self.c.get("/api/health").json["palm_model"], ("baseline", "onnx"))



class EnvDefaultsTests(unittest.TestCase):
    def test_defaults_from_environment(self):
        keep = {k: os.environ.get(k) for k in ("PALMPAY_SCANNER_MODE", "PALMPAY_MATCH_CUTOFF")}
        try:
            os.environ.pop("PALMPAY_SCANNER_MODE", None); os.environ.pop("PALMPAY_MATCH_CUTOFF", None)
            self.assertEqual((core._default_scanner_mode(), core._default_match_cutoff()), ("demo", "0.90"))
            os.environ["PALMPAY_SCANNER_MODE"] = "image"; os.environ["PALMPAY_MATCH_CUTOFF"] = "0.30"
            self.assertEqual((core._default_scanner_mode(), core._default_match_cutoff()), ("image", "0.3"))
            os.environ["PALMPAY_SCANNER_MODE"] = "banana"; os.environ["PALMPAY_MATCH_CUTOFF"] = "5"
            self.assertEqual((core._default_scanner_mode(), core._default_match_cutoff()), ("demo", "0.90"))
        finally:
            for k, v in keep.items():
                if v is None: os.environ.pop(k, None)
                else: os.environ[k] = v

if __name__ == "__main__":
    unittest.main()
