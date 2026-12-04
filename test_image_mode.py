import io, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import numpy as np
from PIL import Image, ImageFilter, ImageOps
import app, core, palm_model


def fake_palm(seed, noise=0.0):
    """A smooth random picture. Same seed = same 'palm'. noise = scan noise."""
    rng = np.random.default_rng(seed)
    img = Image.fromarray(rng.integers(0, 255, (128, 128), dtype=np.uint8)).filter(ImageFilter.GaussianBlur(12))
    arr = np.asarray(ImageOps.autocontrast(img), dtype=np.float32)
    if noise:
        arr = arr + np.random.default_rng(seed + 1000).normal(0, noise, arr.shape)
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def png_bytes(img):
    buf = io.BytesIO(); img.save(buf, format="PNG"); return buf.getvalue()


class PalmModelUnitTests(unittest.TestCase):
    def test_vector_shape_and_length(self):
        v = palm_model.image_bytes_to_vector(png_bytes(fake_palm(1)))
        self.assertEqual(len(v), 128)
        self.assertAlmostEqual(sum(x * x for x in v) ** 0.5, 1.0, places=2)

    def test_same_palm_close_other_palm_far(self):
        a = palm_model.image_bytes_to_vector(png_bytes(fake_palm(1)))
        a2 = palm_model.image_bytes_to_vector(png_bytes(fake_palm(1, noise=10)))
        b = palm_model.image_bytes_to_vector(png_bytes(fake_palm(2)))
        self.assertGreater(core.cosine_similarity(a, a2), 0.9)
        self.assertLess(core.cosine_similarity(a, b), 0.5)

    def test_bad_inputs(self):
        for bad in (b"", b"hello", png_bytes(Image.new("L", (64, 64), 120)), b"x" * (palm_model.MAX_IMAGE_BYTES + 1)):
            with self.assertRaises(palm_model.BadImage):
                palm_model.image_bytes_to_vector(bad)
        with self.assertRaises(palm_model.BadImage):
            palm_model.image_b64_to_vector("not base64 !!!")


class ImageModeApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); core.DB_PATH = os.path.join(self.tmp.name, "db.sqlite"); core.init_db()
        app.app.testing = True; self.c = app.app.test_client(); self.tokens = {}
        for role, email, pw in [("customer", "rahim@palmpay.com", "Rahim@123"), ("merchant", "shop@palmpay.com", "Shop@123"), ("admin", "admin@palmpay.com", "Admin@123")]:
            r = self.c.post("/api/auth/login", json={"email": email, "password": pw}); self.assertEqual(r.status_code, 200); self.tokens[role] = r.json["token"]
    def tearDown(self): self.tmp.cleanup()
    def h(self, role): return {"Authorization": "Bearer " + self.tokens[role]}
    def req(self, role, method, path, data=None): return self.c.open(path, method=method, json=data, headers=self.h(role))
    def embed(self, role, content):
        data = {} if content is None else {"image": (io.BytesIO(content), "palm.png")}
        return self.c.post("/api/palm/embed", data=data, content_type="multipart/form-data", headers=self.h(role))
    def pay(self, img, key, mode="image_scan"):
        import base64
        body = {"amount": 500, "customer_id": 3, "mode": mode, "idempotency_key": key}
        if img is not None: body["image_b64"] = base64.b64encode(png_bytes(img)).decode()
        return self.req("merchant", "POST", "/api/payments/process", body)
    def enroll_with_images(self, seed):
        samples = [self.embed("customer", png_bytes(fake_palm(seed, noise=n))).json["vector"] for n in (5, 8, 11)]
        return self.req("customer", "POST", "/api/palm/enroll", {"samples": samples})

    def test_embed_endpoint(self):
        r = self.embed("customer", png_bytes(fake_palm(1))); self.assertEqual(r.status_code, 200); self.assertEqual(r.json["dim"], 128)
        self.assertEqual(self.embed("customer", None).status_code, 400)
        self.assertEqual(self.embed("customer", b"hello").status_code, 400)
        self.assertIn(self.c.post("/api/palm/embed").status_code, (401, 403))
        self.assertEqual(self.embed("admin", png_bytes(fake_palm(1))).status_code, 403)

    def test_image_payment_flow(self):
        self.req("customer", "PUT", "/api/customer/verification", {"enabled": False})
        self.assertEqual(self.enroll_with_images(7).status_code, 200)
        self.assertEqual(self.pay(fake_palm(7, noise=6), "img-before-enable1").status_code, 503)   # still demo mode
        self.assertEqual(self.req("admin", "POST", "/api/admin/settings", {"scanner_mode": "image"}).status_code, 200)
        ok = self.pay(fake_palm(7, noise=6), "img-same-palm-001"); self.assertEqual(ok.status_code, 200); self.assertEqual(ok.json["status"], "success")
        wrong = self.pay(fake_palm(8), "img-other-palm-01"); self.assertEqual(wrong.status_code, 400); self.assertIn("not recognized", wrong.json["error"])
        self.assertEqual(self.pay(None, "img-missing-0001").status_code, 400)
        self.assertEqual(self.pay(fake_palm(7), "img-demo-mode-001", mode="success").status_code, 503)

    def test_admin_can_enable_image_mode_only_with_valid_value(self):
        self.assertEqual(self.req("admin", "POST", "/api/admin/settings", {"scanner_mode": "image"}).status_code, 200)
        self.assertEqual(self.req("admin", "POST", "/api/admin/settings", {"scanner_mode": "banana"}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
