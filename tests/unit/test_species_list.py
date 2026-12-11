"""D-060: local species list, classifier input mode, and their config switches (off by default)."""
from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest
from PIL import Image

from vanam.models.api import ClassInput
from vanam.models.species_list import (
    SpeciesListError,
    load_species_list,
    restrict_to_list,
    taxon_path,
)
from vanam.models.stock import StockClassifier

COYOTE = "u1;mammalia;carnivora;canidae;canis;latrans;coyote"
WOLF = "u2;mammalia;carnivora;canidae;canis;lupus;gray wolf"
DOGFAM = "u3;mammalia;carnivora;canidae;;;dog family"
BOBCAT = "u4;mammalia;carnivora;felidae;lynx;rufus;bobcat"
LYNXG = "u5;mammalia;carnivora;felidae;lynx;;lynx species"
EULYNX = "u6;mammalia;carnivora;felidae;lynx;lynx;eurasian lynx"
RODENT = "u7;mammalia;rodentia;;;;rodent"
RAT = "u8;mammalia;rodentia;muridae;rattus;rattus;black rat"
BLANK = "f1856211-cfb7-4a5b-9158-c0f72fd09ee6;;;;;;blank"
ALL = [COYOTE, WOLF, DOGFAM, BOBCAT, LYNXG, EULYNX, RODENT, RAT, BLANK]


def test_taxon_path_cuts_empty_ranks():
    assert taxon_path(DOGFAM) == ("mammalia", "carnivora", "canidae")
    assert taxon_path(BLANK) == ()
    with pytest.raises(SpeciesListError):
        taxon_path("coyote")


def test_scores_go_to_the_deepest_listed_taxon_and_add_to_one():
    out = dict(restrict_to_list([COYOTE, EULYNX, BOBCAT, RAT, WOLF, BLANK, DOGFAM],
                                [0.1, 0.2, 0.3, 0.1, 0.05, 0.2, 0.05],
                                [COYOTE, LYNXG, BOBCAT, RODENT]))
    # bobcat label goes to the bobcat line (deeper), the Eurasian lynx to the genus line;
    # wolf, dog family and blank match no line and are dropped.
    assert out[BOBCAT] == pytest.approx(0.3 / 0.7)
    assert out[LYNXG] == pytest.approx(0.2 / 0.7)
    assert out[COYOTE] == pytest.approx(0.1 / 0.7)
    assert out[RODENT] == pytest.approx(0.1 / 0.7)
    assert sum(out.values()) == pytest.approx(1.0)


def test_nothing_on_the_list_gives_no_answer():
    assert restrict_to_list([BLANK, WOLF], [0.9, 0.1], [BOBCAT]) == []


def test_ranked_highest_first():
    out = restrict_to_list([COYOTE, BOBCAT], [0.2, 0.6], [COYOTE, BOBCAT])
    assert [lab for lab, _ in out] == [BOBCAT, COYOTE]


def test_load_checks_every_line(tmp_path):
    f = tmp_path / "list.txt"
    f.write_text(f"# site checklist\n{COYOTE}\n\n{RODENT}\n", encoding="utf-8")
    assert load_species_list(f, ALL) == [COYOTE, RODENT]
    for bad in (BLANK, "u9;mammalia;carnivora;ursidae;;;bear family", f"{COYOTE}\n{COYOTE}"):
        f.write_text(bad + "\n", encoding="utf-8")
        with pytest.raises(SpeciesListError):
            load_species_list(f, ALL)
    with pytest.raises(SpeciesListError):
        load_species_list(tmp_path / "missing.txt", ALL)


class FakeModel:
    def __init__(self, type_, scores):
        self.model_info = SimpleNamespace(type_=type_, version="4.0.3x")
        self.labels = dict(enumerate(ALL))
        self.scores = scores
        self.seen = []

    def preprocess(self, img, boxes):
        self.seen.append((img.size, boxes))
        return [img]

    def batch_predict(self, paths, crops, num_classes=5):
        self.num_classes = num_classes
        pairs = sorted(self.scores.items(), key=lambda kv: -kv[1])
        if num_classes is not None:
            pairs = pairs[:num_classes]
        return [{"classifications_list": [{"classes": [k for k, _ in pairs],
                                           "scores": [v for _, v in pairs]}]}]


def make(tmp_path, monkeypatch, type_, scores, input_mode="crop", species_list=None):
    monkeypatch.setitem(sys.modules, "speciesnet.utils",
                        SimpleNamespace(BBox=lambda **kw: tuple(kw.values())))
    c = object.__new__(StockClassifier)
    c._model = FakeModel(type_, scores)
    c._input_mode = input_mode
    c._species_list = species_list
    path = tmp_path / "f.jpg"
    Image.new("RGB", (100, 80), "green").save(path)
    return c, ClassInput(str(path), (0.1, 0.2, 0.5, 0.5))


def test_default_is_unchanged_crop_and_top5(tmp_path, monkeypatch):
    c, item = make(tmp_path, monkeypatch, "full_image", {COYOTE: 0.5, BLANK: 0.4, WOLF: 0.1})
    res = c.classify([item])[0]
    assert c._model.seen == [((50, 40), None)]        # D-051 crop
    assert c._model.num_classes == 5
    assert res.top_k[0].label == COYOTE
    assert c._version() == "4.0.3x+vanam-crop-v1"


def test_frame_mode_classifies_the_whole_frame(tmp_path, monkeypatch):
    c, item = make(tmp_path, monkeypatch, "full_image", {COYOTE: 1.0}, input_mode="frame")
    c.classify([item])
    assert c._model.seen == [((100, 80), None)]
    assert c._version() == "4.0.3x+vanam-frame-v1"
    c, item = make(tmp_path, monkeypatch, "always_crop", {COYOTE: 1.0}, input_mode="frame")
    c.classify([item])
    assert c._model.seen == [((100, 80), [(0.0, 0.0, 1.0, 1.0)])]


def test_always_crop_uses_the_box(tmp_path, monkeypatch):
    c, item = make(tmp_path, monkeypatch, "always_crop", {COYOTE: 1.0})
    c.classify([item])
    assert c._model.seen == [((100, 80), [(0.1, 0.2, 0.5, 0.5)])]
    assert c._version() == "4.0.3x"


def test_species_list_reads_all_scores_and_answers_from_the_list(tmp_path, monkeypatch):
    scores = {BLANK: 0.5, EULYNX: 0.2, BOBCAT: 0.2, COYOTE: 0.05, WOLF: 0.05}
    c, item = make(tmp_path, monkeypatch, "always_crop", scores,
                   species_list=[COYOTE, LYNXG])
    res = c.classify([item])[0]
    assert c._model.num_classes is None               # every label, not only the top 5
    assert [t.label for t in res.top_k] == [LYNXG, COYOTE]
    assert res.top_k[0].score == pytest.approx(0.4 / 0.45)
    assert c._version().startswith("4.0.3x+list-")


def test_config_switches_default_off_and_are_checked(tmp_path):
    from vanam.config import ConfigError, load_config, render_default_config

    def cfg(extra: str = ""):
        text = render_default_config("X").replace("[model]\n", "[model]\n" + extra, 1)
        (tmp_path / "vanam.toml").write_text(text, encoding="utf-8")
        return load_config(tmp_path)

    base = cfg()
    assert base.stock_classifier_input == "crop" and base.species_list is None
    on = cfg('stock_classifier_input = "frame"\nspecies_list = "species_list.txt"\n')
    assert on.stock_classifier_input == "frame" and on.species_list == "species_list.txt"
    with pytest.raises(ConfigError):
        cfg('stock_classifier_input = "both"\n')
    with pytest.raises(ConfigError):
        cfg("species_list = 3\n")
