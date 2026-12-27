# ruff: noqa: E501
"""Local species suggestions (D-200): mapping file, containment, ordering by the raw top-5,
cap, and that mode off / the model's own answer are untouched. Stub-based: no weights."""

import sys
from types import ModuleType, SimpleNamespace

import pytest
from PIL import Image

from vanam.models import local_species as ls
from vanam.models.api import ClassInput, Cls
from vanam.models.stock import StockClassifier

CSV = """# test list
slug,common_name,scientific_name,class,order,family,genus,priority,label_keys,hint_keys
chital,Chital,Axis axis,mammalia,artiodactyla,cervidae,axis,1,mammalia;artiodactyla;cervidae;axis;axis,mammalia;artiodactyla;cervidae;odocoileus;virginianus
sambar,Sambar,Rusa unicolor,mammalia,artiodactyla,cervidae,rusa,3,mammalia;artiodactyla;cervidae;rusa;unicolor,mammalia;artiodactyla;cervidae;cervus;elaphus
muntjac,Muntjac,Muntiacus muntjak,mammalia,artiodactyla,cervidae,muntiacus,11,mammalia;artiodactyla;cervidae;muntiacus;muntjak,
hog_deer,Hog deer,Axis porcinus,mammalia,artiodactyla,cervidae,axis,101,,mammalia;artiodactyla;cervidae;odocoileus;virginianus
nilgai,Nilgai,Boselaphus tragocamelus,mammalia,artiodactyla,bovidae,boselaphus,10,mammalia;artiodactyla;bovidae;boselaphus;tragocamelus,
tiger,Tiger,Panthera tigris,mammalia,carnivora,felidae,panthera,18,mammalia;carnivora;felidae;panthera;tigris,
jungle_cat,Jungle cat,Felis chaus,mammalia,carnivora,felidae,felis,12,mammalia;carnivora;felidae;felis;chaus,
"""
CERV = "uuid;mammalia;artiodactyla;cervidae;;;cervidae family"
FELI = "uuid;mammalia;carnivora;felidae;;;cat family"


@pytest.fixture
def table():
    return ls.parse_table(CSV)


def _raw(*pairs):
    return [Cls(label, score) for label, score in pairs]


def _slugs(sugg):
    return [s.slug for s in sugg]


def test_parse_rejects_bad_files():
    with pytest.raises(ls.LocalSpeciesError):
        ls.parse_table("a,b\n1,2\n")
    with pytest.raises(ls.LocalSpeciesError):
        ls.parse_table(CSV + CSV.splitlines()[2] + "\n")             # duplicate slug
    bad = CSV.replace(",1,mammalia;artiodactyla;cervidae;axis;axis", ",x,mammalia")
    with pytest.raises(ls.LocalSpeciesError):
        ls.parse_table(bad)


def test_packaged_india_list_loads_and_covers_priority_species():
    t = ls.load_table("ind")
    assert t is not None and ls.load_table("XXX") is None
    slugs = {s.slug for s in t.species}
    for want in ("chital", "sambar", "muntjac", "hog_deer", "swamp_deer", "tiger", "leopard",
                 "jungle_cat", "leopard_cat", "rusty_spotted_cat", "fishing_cat",
                 "clouded_leopard", "nilgai", "blackbuck", "chinkara", "golden_jackal",
                 "indian_fox"):
        assert want in slugs


def test_packaged_label_keys_are_real_speciesnet_labels_when_taxonomy_present():
    import os
    from pathlib import Path
    d = os.environ.get("VANAM_STOCK_CLASSIFIER_DIR")
    tax = Path(d) / "taxonomy_release.20260609.txt" if d else None
    if tax is None or not tax.is_file():
        pytest.skip("SpeciesNet taxonomy file not available")
    known = {ls.label_key(line) for line in tax.read_text("utf-8").splitlines()}
    t = ls.load_table("IND")
    assert t is not None
    for s in t.species:
        for k in s.label_keys | s.hint_keys:
            assert k in known, (s.slug, k)


def test_containment_family_genus_order_class_and_species(table):
    assert _slugs(table.suggest(CERV, [])) == ["chital", "sambar", "muntjac", "hog_deer"]
    assert set(_slugs(table.suggest("uuid;mammalia;artiodactyla;cervidae;axis;;axis species", []))
               ) == {"chital", "hog_deer"}
    assert len(table.suggest("uuid;mammalia;artiodactyla;;;;artiodactyla order", [])) == 5
    assert len(table.suggest("uuid;mammalia;;;;;mammal", [])) == 7
    # a species label, blank, the root animal label and an unknown family give nothing
    assert table.suggest("uuid;mammalia;artiodactyla;cervidae;axis;axis;chital", []) == []
    assert table.suggest("uuid;;;;;;blank", []) == []
    assert table.suggest("uuid;;;;;;animal", []) == []
    assert table.suggest("uuid;mammalia;rodentia;muridae;;;rat family", []) == []
    assert table.suggest("mammal", []) == []                         # not a full label


def test_ordering_raw_then_hint_then_taxon_then_priority(table):
    raw = _raw(("uuid;mammalia;artiodactyla;cervidae;odocoileus;virginianus;white-tailed deer",
                0.6),
               ("uuid;mammalia;artiodactyla;cervidae;rusa;unicolor;sambar", 0.2),
               ("uuid;mammalia;artiodactyla;cervidae;muntiacus;;muntiacus species", 0.1))
    got = table.suggest(CERV, raw)
    assert [(s.slug, s.kind, s.score) for s in got] == [
        ("sambar", "raw", 0.2),          # its own label beats a hint, whatever the scores
        ("chital", "hint", 0.6), ("hog_deer", "hint", 0.6),     # tie on score: priority order
        ("muntjac", "taxon", 0.1)]


def test_hint_orders_by_score_and_unevidenced_species_follow_by_priority(table):
    raw = _raw(("uuid;mammalia;artiodactyla;cervidae;cervus;elaphus;red deer", 0.5),
               ("uuid;mammalia;artiodactyla;cervidae;odocoileus;virginianus;x", 0.3))
    got = table.suggest(CERV, raw)
    assert _slugs(got) == ["sambar", "chital", "hog_deer", "muntjac"]
    assert [s.kind for s in got] == ["hint", "hint", "hint", "listed"]
    assert got[-1].score == 0.0


def test_family_level_raw_label_is_no_species_evidence(table):
    got = table.suggest(CERV, _raw((CERV, 0.9)))
    assert {s.kind for s in got} == {"listed"}


def test_cap_keeps_the_best_first(table):
    raw = _raw(("uuid;mammalia;artiodactyla;cervidae;rusa;unicolor;sambar", 0.2))
    assert _slugs(table.suggest(CERV, raw, cap=3)) == ["sambar", "chital", "muntjac"]
    assert len(table.suggest(CERV, raw, cap=10)) == 4


# ---- the classifier adapter ----

RED = "u4;mammalia;artiodactyla;cervidae;cervus;elaphus;red deer"
WTD = "u1;mammalia;artiodactyla;cervidae;odocoileus;virginianus;white-tailed deer"
CHITAL = "u2;mammalia;artiodactyla;cervidae;axis;axis;chital"


@pytest.fixture
def fake_speciesnet(monkeypatch):
    def blocked(label, country, admin1, geofence_map, enable):
        return label in (WTD, RED) and country == "IND"

    def geofence(*, labels, scores, country, admin1_region, taxonomy_map, geofence_map,
                 enable_geofence):
        for label, score in zip(labels, scores, strict=True):
            if not blocked(label, country, admin1_region, geofence_map, enable_geofence):
                return label, score, "classifier"
        return CERV, sum(scores), "classifier+rollup"

    pkg = ModuleType("speciesnet")
    ens = ModuleType("speciesnet.ensemble")
    ens.SpeciesNetEnsemble = lambda model_name, geofence: SimpleNamespace(
        taxonomy_map={}, geofence_map={})
    geo = ModuleType("speciesnet.geofence_utils")
    geo.geofence_animal_classification = geofence
    geo.should_geofence_animal_classification = blocked
    utils = ModuleType("speciesnet.utils")
    utils.BBox = lambda **kw: SimpleNamespace(**kw)
    for name, mod in (("speciesnet", pkg), ("speciesnet.ensemble", ens),
                      ("speciesnet.geofence_utils", geo), ("speciesnet.utils", utils)):
        monkeypatch.setitem(sys.modules, name, mod)


class FakeModel:
    def __init__(self, classes):
        self.model_info = SimpleNamespace(type_="full_image", version="4.0.3b",
                                          classifier="x", classifier_labels="y")
        self.classes = classes

    def preprocess(self, img, boxes):
        return [img]

    def batch_predict(self, paths, crops, num_classes=5):
        return [{"classifications_list": [{"classes": [c for c, _ in self.classes],
                                           "scores": [s for _, s in self.classes]}]}
                for _ in paths]


def _clf(mode, classes):
    c = object.__new__(StockClassifier)
    c._model = FakeModel(classes)
    c.classify_input = "frame"
    c._dir = "unused"
    c.local_species = mode
    return c


def _photo(tmp_path):
    p = tmp_path / "a.jpg"
    Image.new("RGB", (40, 30), "green").save(p)
    return str(p)


RAW = [(WTD, 0.7), (RED, 0.2)]


def test_off_is_identical_and_has_no_suggestions(tmp_path, fake_speciesnet):
    path = _photo(tmp_path)
    [off] = _clf("off", RAW).classify([ClassInput(path, None)], country="IND")
    [default] = _clf("off", RAW).classify([ClassInput(path, None)], country="IND")
    assert off == default and off.suggestions is None
    legacy = object.__new__(StockClassifier)            # as built before this feature
    legacy._model, legacy.classify_input, legacy._dir = FakeModel(RAW), "frame", "x"
    [old] = legacy.classify([ClassInput(path, None)], country="IND")
    assert old == off


def test_suggest_adds_suggestions_and_never_changes_label_or_scores(tmp_path, fake_speciesnet):
    path = _photo(tmp_path)
    [off] = _clf("off", RAW).classify([ClassInput(path, None)], country="IND")
    [on] = _clf("suggest", RAW).classify([ClassInput(path, None)], country="IND")
    assert on.top_k == off.top_k and on.path == off.path and on.box == off.box
    assert on.top_k[0].label == CERV
    got = on.suggestions
    assert got is not None
    kinds = {s.slug: s.kind for s in got}          # the packaged India list
    assert got[0].slug == "chital" and got[0].kind == "hint" and got[0].score == 0.7
    assert kinds["sambar"] == "hint" and kinds["swamp_deer"] == "hint"
    assert kinds["muntjac"] == "hint" and "tiger" not in kinds


def test_suggest_is_empty_for_a_named_species_and_without_a_country_list(tmp_path,
                                                                          fake_speciesnet):
    path = _photo(tmp_path)
    [named] = _clf("suggest", [(CHITAL, 0.9)]).classify([ClassInput(path, None)],
                                                        country="IND")
    assert named.top_k[0].label == CHITAL and named.suggestions == ()
    [nolist] = _clf("suggest", RAW).classify([ClassInput(path, None)], country="BRA")
    assert nolist.suggestions == ()
    [nocountry] = _clf("suggest", RAW).classify([ClassInput(path, None)], country="")
    assert nocountry.suggestions == ()


def test_unknown_mode_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        StockClassifier(tmp_path, local_species="always")
