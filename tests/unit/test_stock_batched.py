"""Batched, decode-once classifier path (model.classify_batch, D-059).

Needs torch and torchvision (the stock extra). The parity test also needs speciesnet, and
checks our crops against SpeciesNet's own preprocess pixel for pixel."""

import sys
from types import SimpleNamespace

import pytest
from PIL import Image

torch = pytest.importorskip("torch")
pytest.importorskip("torchvision")
np = pytest.importorskip("numpy")

from vanam.models import stock  # noqa: E402
from vanam.models.api import ClassInput  # noqa: E402
from vanam.models.stock import StockClassifier  # noqa: E402

_PIL_OPEN = Image.open


@pytest.fixture(autouse=True)
def _restore_pil_open():
    """Importing speciesnet pulls in ultralytics, which replaces PIL.Image.open for the whole
    process (HEIF support). Put the original back so other tests see plain Pillow."""
    yield
    Image.open = _PIL_OPEN


LABELS = {0: "deer", 1: "boar", 2: "tiger", 3: "langur", 4: "blank", 5: "human"}


class TinyNet(torch.nn.Module):
    """Stands in for SpeciesNet: NHWC float input in [0, 1], 6 logits out."""

    def __init__(self):
        super().__init__()
        torch.manual_seed(0)
        self.lin = torch.nn.Linear(3, len(LABELS))

    def forward(self, x):
        return self.lin(x.mean(dim=(1, 2)) * 10.0)


def _fake_speciesnet(type_):
    net = TinyNet().eval().requires_grad_(False)   # as SpeciesNetClassifier does

    class Fake:
        IMG_SIZE = 480
        MAX_CROP_RATIO = 0.3
        MAX_CROP_SIZE = 400
        model_info = SimpleNamespace(type_=type_)
        labels = LABELS
        model = net
        device = "cpu"

        def preprocess(self, img, bboxes=None, resize=True):
            from speciesnet.classifier import SpeciesNetClassifier
            return SpeciesNetClassifier.preprocess(self, img, bboxes, resize)

        def batch_predict(self, filepaths, imgs_list, num_classes=5):
            from speciesnet.classifier import SpeciesNetClassifier
            return SpeciesNetClassifier.batch_predict(self, filepaths, imgs_list, num_classes)

    return Fake()


def _classifier(type_, batch_size):
    c = object.__new__(StockClassifier)
    c._model = _fake_speciesnet(type_)
    c.device = "cpu"
    c.batch_size = batch_size
    c.fp16 = False
    return c


def _photos(tmp_path, n):
    rng = np.random.default_rng(0)
    paths = []
    for i in range(n):
        arr = rng.integers(0, 255, size=(300 + 17 * i, 410 + 23 * i, 3), dtype=np.uint8)
        p = tmp_path / f"p{i}.jpg"
        Image.fromarray(arr).save(p, quality=90)
        paths.append(str(p))
    return paths


BOXES = [(0.1, 0.2, 0.5, 0.5), (0.0, 0.0, 1.0, 1.0), (0.33, 0.41, 0.07, 0.09), None,
         (0.6, 0.05, 0.39, 0.9)]


def _items(paths):
    return [ClassInput(p, b) for p in paths for b in BOXES]


@pytest.mark.parametrize("type_", ["full_image", "always_crop"])
def test_crops_match_speciesnet_preprocess_pixel_for_pixel(tmp_path, type_):
    pytest.importorskip("speciesnet.classifier")
    from speciesnet.utils import BBox

    [path] = _photos(tmp_path, 1)
    c = _classifier(type_, 4)
    with Image.open(path) as im:
        img = im.convert("RGB")
    full = torch.from_numpy(np.asarray(img).copy()).permute(2, 0, 1)
    for box in BOXES:
        ours = c._crop(full, box)
        if type_ == "always_crop":
            b = box or (0.0, 0.0, 1.0, 1.0)
            [ref] = c._model.preprocess(img, [BBox(*b)])
        elif box is None:
            [ref] = c._model.preprocess(img, None)
        else:
            w, h = img.size
            left, top = int(box[0] * w), int(box[1] * h)
            right = max(left + 1, min(w, int((box[0] + box[2]) * w)))
            bottom = max(top + 1, min(h, int((box[1] + box[3]) * h)))
            [ref] = c._model.preprocess(img.crop((left, top, right, bottom)), None)
        assert ours.dtype == np.uint8 and ours.shape == (480, 480, 3)
        assert np.array_equal(ours, ref.arr), box


@pytest.mark.parametrize("type_", ["full_image", "always_crop"])
def test_batched_path_gives_the_same_top5_as_one_by_one(tmp_path, monkeypatch, type_):
    pytest.importorskip("speciesnet.classifier")
    paths = _photos(tmp_path, 3)
    items = _items(paths)
    slow = _classifier(type_, None).classify(items)
    fast = _classifier(type_, 4).classify(items)
    assert len(slow) == len(fast) == len(items)
    for s, f in zip(slow, fast, strict=True):
        assert (s.path, s.box, s.error) == (f.path, f.box, f.error)
        assert [c.label for c in s.top_k] == [c.label for c in f.top_k]
        assert max(abs(a.score - b.score) for a, b in zip(s.top_k, f.top_k, strict=True)) < 1e-5


def test_each_photo_is_decoded_once_and_batches_are_capped(tmp_path, monkeypatch):
    paths = _photos(tmp_path, 3)
    items = _items(paths)
    opened, batch_sizes = [], []
    real_open = Image.open

    def counting_open(p, *a, **k):
        opened.append(str(p))
        return real_open(p, *a, **k)

    monkeypatch.setattr(Image, "open", counting_open)
    c = _classifier("full_image", 4)
    real_forward = StockClassifier._forward

    def spy(self, arrays):
        batch_sizes.append(len(arrays))
        return real_forward(self, arrays)

    monkeypatch.setattr(StockClassifier, "_forward", spy)
    out = c.classify(items)
    assert sorted(opened) == sorted(paths)                    # one decode per photo
    assert max(batch_sizes) == 4 and sum(batch_sizes) == len(items)
    assert all(r.error is None and len(r.top_k) == 5 for r in out)
    assert [r.path for r in out] == [i.path for i in items]   # input order kept


def test_bad_photo_bad_box_and_model_error_stay_per_item(tmp_path, monkeypatch):
    paths = _photos(tmp_path, 2)
    bad = tmp_path / "bad.jpg"
    bad.write_bytes(b"not a jpeg")
    items = [ClassInput(paths[0], (0.1, 0.1, 0.2, 0.2)),
             ClassInput(str(bad), None),
             ClassInput(paths[1], (0.9, 0.9, 0.5, 0.5)),      # runs off the image
             ClassInput(paths[1], (0.2, 0.2, 0.3, 0.3))]
    c = _classifier("full_image", 8)
    real_forward = StockClassifier._forward

    def flaky(self, arrays):
        # The whole batch fails once; one crop (all zeros) keeps failing on retry.
        if len(arrays) > 1 or not arrays[0].any():
            raise RuntimeError("boom")
        return real_forward(self, arrays)

    monkeypatch.setattr(StockClassifier, "_forward", flaky)
    monkeypatch.setattr(StockClassifier, "_crop",
                        lambda self, full, box: np.zeros((480, 480, 3), np.uint8)
                        if box == (0.2, 0.2, 0.3, 0.3)
                        else np.full((480, 480, 3), 9, np.uint8))
    out = c.classify(items)
    assert out[0].error is None and out[0].top_k
    assert out[1].error and not out[1].top_k
    assert "outside the image" in out[2].error
    assert out[3].error == "boom"


def test_default_keeps_the_one_by_one_path(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "speciesnet.utils", SimpleNamespace(BBox=object))
    c = _classifier("full_image", None)
    called = []
    monkeypatch.setattr(StockClassifier, "_classify_batched",
                        lambda self, items: called.append(1) or [])
    monkeypatch.setattr(c._model, "preprocess", lambda img, b: [img], raising=False)
    c._model.batch_predict = lambda *a, **k: [
        {"classifications_list": [{"classes": ["deer"], "scores": [0.8]}]}]
    [path] = _photos(tmp_path, 1)
    out = c.classify([ClassInput(path, None)])
    assert not called and out[0].top_k[0].label == "deer"


def test_fp16_is_cuda_only_and_marks_the_version():
    c = _classifier("full_image", 4)
    c._model.model_info = SimpleNamespace(type_="full_image", version="4.0.3b",
                                          classifier=__file__)
    assert "+fp16" not in c.info().version
    c.fp16 = True
    assert c.info().version.endswith("+fp16")
    assert stock.StockClassifier.__init__.__defaults__[-1] is False   # off by default


def test_registry_passes_the_classifier_speed_options(tmp_path, monkeypatch):
    from vanam.models import registry

    seen = {}

    class Recorder:
        def __init__(self, model_dir, device="cpu", batch_size=None, fp16=False):
            seen.update(device=device, batch_size=batch_size, fp16=fp16)

    monkeypatch.setattr(stock, "StockClassifier", Recorder)

    class Conn:
        def execute(self, *a):
            return SimpleNamespace(fetchone=lambda: None)

    cfg = SimpleNamespace(stock_detector_weights=None, stock_classifier_dir="w", device="cpu",
                          classify_batch=16, classifier_fp16=True)
    project = SimpleNamespace(config=cfg, root=tmp_path, conn=Conn())
    registry.load_classifier("stock", project)
    assert seen == {"device": "cpu", "batch_size": 16, "fp16": True}
