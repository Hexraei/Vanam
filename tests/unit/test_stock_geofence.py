"""The stock classifier applies SpeciesNet's country filter and classifies whole frames
(D-180). The geofence functions are replaced by a faithful small stand-in so these run
without the speciesnet package; tests/contract/test_stock_geofence_weights.py runs the real
tables when the weights are present."""

import sys
from types import ModuleType, SimpleNamespace

import pytest
from PIL import Image

from vanam.config import ConfigError, load_config
from vanam.models import stock
from vanam.models.api import ClassInput, Cls
from vanam.models.stock import StockClassifier

BLOCKED = {"IND": {"jaguar", "white-tailed deer"}}


def _blocked(label, country, admin1, geofence_map, enable):
    return label in BLOCKED.get(country, set())


def _geofence(*, labels, scores, country, admin1_region, taxonomy_map, geofence_map,
              enable_geofence):
    for label, score in zip(labels, scores, strict=True):
        if not _blocked(label, country, admin1_region, geofence_map, enable_geofence):
            return label, score, "classifier"
    return "mammal", 0.5, "classifier+rollup"


@pytest.fixture
def fake_speciesnet(monkeypatch):
    seen = []
    pkg = ModuleType("speciesnet")
    ens = ModuleType("speciesnet.ensemble")
    ens.SpeciesNetEnsemble = lambda model_name, geofence: SimpleNamespace(
        taxonomy_map={}, geofence_map={})
    geo = ModuleType("speciesnet.geofence_utils")

    def geofence_animal_classification(**kw):
        seen.append(kw)
        return _geofence(**kw)
    geo.geofence_animal_classification = geofence_animal_classification
    geo.should_geofence_animal_classification = _blocked
    utils = ModuleType("speciesnet.utils")
    utils.BBox = lambda **kw: SimpleNamespace(**kw)
    for name, mod in (("speciesnet", pkg), ("speciesnet.ensemble", ens),
                      ("speciesnet.geofence_utils", geo), ("speciesnet.utils", utils)):
        monkeypatch.setitem(sys.modules, name, mod)
    return seen


class FakeModel:
    def __init__(self, classes, type_="full_image"):
        self.model_info = SimpleNamespace(type_=type_, version="4.0.3b",
                                          classifier="x", classifier_labels="y")
        self.classes = classes
        self.predict_calls = []
        self.sizes = []

    def preprocess(self, img, boxes):
        self.sizes.append(img.size)
        return [img]

    def batch_predict(self, paths, crops, num_classes=5):
        self.predict_calls.append(list(paths))
        return [{"classifications_list": [{"classes": [c for c, _ in self.classes],
                                           "scores": [s for _, s in self.classes]}]}
                for _ in paths]


JAGUAR_FIRST = [("jaguar", 0.6), ("leopard", 0.3), ("ocelot", 0.05)]


def _classifier(model, mode="frame"):
    c = object.__new__(StockClassifier)
    c._model = model
    c.classify_input = mode
    c._dir = "unused"
    return c


def _photo(tmp_path, name="a.jpg", size=(100, 80)):
    p = tmp_path / name
    Image.new("RGB", size, "green").save(p)
    return str(p)


def test_jaguar_is_dropped_for_india_and_kept_for_brazil(tmp_path, fake_speciesnet):
    path = _photo(tmp_path)
    c = _classifier(FakeModel(JAGUAR_FIRST))
    [ind] = c.classify([ClassInput(path, None)], country="IND")
    assert [x.label for x in ind.top_k] == ["leopard", "ocelot"]
    [bra] = c.classify([ClassInput(path, None)], country="BRA")
    assert [x.label for x in bra.top_k] == ["jaguar", "leopard", "ocelot"]


def test_admin1_reaches_the_filter_and_no_country_means_no_filter(tmp_path, fake_speciesnet):
    path = _photo(tmp_path)
    c = _classifier(FakeModel(JAGUAR_FIRST))
    c.classify([ClassInput(path, None)], country="IND", admin1="TN")
    assert fake_speciesnet[0]["admin1_region"] == "TN"
    [res] = c.classify([ClassInput(path, None)], country="")
    assert [x.label for x in res.top_k][0] == "jaguar"


def test_rolled_up_label_leads_and_scores_stay_sorted(tmp_path, fake_speciesnet):
    path = _photo(tmp_path)
    c = _classifier(FakeModel([("white-tailed deer", 0.9), ("jaguar", 0.05)]))
    [res] = c.classify([ClassInput(path, None)], country="IND")
    assert res.top_k == [Cls("mammal", 0.5)]


def test_frame_mode_ignores_boxes_and_decodes_each_photo_once_in_one_call(
        tmp_path, fake_speciesnet, monkeypatch):
    p1, p2 = _photo(tmp_path, "a.jpg"), _photo(tmp_path, "b.jpg", (60, 40))
    opened = []
    real_open = Image.open
    monkeypatch.setattr(Image, "open", lambda f, *a, **k: (opened.append(f), real_open(f))[1])
    model = FakeModel(JAGUAR_FIRST)
    c = _classifier(model, "frame")
    items = [ClassInput(p1, (0.1, 0.1, 0.2, 0.2)), ClassInput(p1, (0.5, 0.5, 0.2, 0.2)),
             ClassInput(p2, None)]
    results = c.classify(items, country="BRA")
    assert [r.box for r in results] == [i.box for i in items]
    assert model.sizes == [(100, 80), (100, 80), (60, 40)]       # whole frames, never crops
    assert opened == [p1, p2]                                    # one decode per photo
    assert len(model.predict_calls) == 1 and len(model.predict_calls[0]) == 3


def test_crop_mode_still_crops_and_versions_are_distinct(tmp_path, fake_speciesnet):
    path = _photo(tmp_path)
    model = FakeModel(JAGUAR_FIRST)
    c = _classifier(model, "crop")
    c.classify([ClassInput(path, (0.1, 0.2, 0.5, 0.5))], country="BRA")
    assert model.sizes == [(50, 40)]
    stock_sha = stock._sha256
    stock._sha256 = lambda p: "0"
    try:
        crop_version = c.info().version
        c.classify_input = "frame"
        frame_version = c.info().version
    finally:
        stock._sha256 = stock_sha
    assert crop_version == "4.0.3b+vanam-crop-v1"
    assert frame_version == "4.0.3b+vanam-frame-v1"


def test_a_bad_photo_is_a_per_item_error(tmp_path, fake_speciesnet):
    bad = tmp_path / "bad.jpg"
    bad.write_bytes(b"nope")
    good = _photo(tmp_path)
    c = _classifier(FakeModel(JAGUAR_FIRST))
    res = c.classify([ClassInput(str(bad), None), ClassInput(good, None)], country="BRA")
    assert res[0].error and not res[0].top_k
    assert res[1].error is None and res[1].top_k


@pytest.mark.parametrize("admin1", ["TNN", "T", ""])
def test_admin1_must_be_two_characters(tmp_path, admin1):
    from vanam.project import init_project
    root = tmp_path / "p"
    init_project(root, "p")
    toml = root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        'country = "IND"', f'country = "IND"\nadmin1 = "{admin1}"'), encoding="utf-8")
    with pytest.raises(ConfigError, match="admin1 must be exactly 2 characters"):
        load_config(root)


def test_new_projects_classify_whole_frames_and_bad_values_are_refused(tmp_path):
    from vanam.project import init_project
    root = tmp_path / "p"
    init_project(root, "p")
    assert load_config(root).classify_input == "frame"
    toml = root / "vanam.toml"
    text = toml.read_text(encoding="utf-8")
    toml.write_text(text.replace('classify_input = "frame"', 'classify_input = "crop"'),
                    encoding="utf-8")
    assert load_config(root).classify_input == "crop"
    toml.write_text(text.replace('classify_input = "frame"', 'classify_input = "x"'),
                    encoding="utf-8")
    with pytest.raises(ConfigError, match="classify_input"):
        load_config(root)
    toml.write_text(text.replace('classify_input = "frame"\n', ""), encoding="utf-8")
    assert load_config(root).classify_input == "crop"     # projects made before D-180
