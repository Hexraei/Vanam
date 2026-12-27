"""The suggestion-hit-rate section of `vanam eval` (D-200): scored from a sidecar file, the
existing report numbers are not touched."""

import csv
import json
from types import SimpleNamespace

import pytest

from vanam import evaluate as ev
from vanam.models.api import Cls, Det, DetectResult, Suggestion

SP = ev.load_species_map()
CERV = "u;mammalia;artiodactyla;cervidae;;;cervidae family"
CAT = "u;mammalia;carnivora;felidae;;;cat family"
CHITAL = "u;mammalia;artiodactyla;cervidae;axis;axis;chital"


def _row(file, truth, label, sugg, split="tune"):
    return {"file": file, "truth": truth, "split": split, "source_type": "field_photo",
            "top1_label": label, "top1_score": "0.9", "suggestions": sugg, "error": ""}


ROWS = [
    _row("a", "chital", CERV, "sambar:hint:0.2|chital:hint:0.2|muntjac:listed:0.0|"
         "hog_deer:listed:0.0"),                                   # hit at 2, within 3
    _row("b", "chital", CERV, "sambar:raw:0.3|muntjac:listed:0|hog_deer:listed:0|chital:listed:0"),
    _row("c", "sambar", CERV, ""),                                 # rolled-up, empty list
    _row("d", "leopard", CAT, "leopard:raw:0.5|tiger:listed:0"),
    _row("e", "chital", CHITAL, ""),                               # exact: not counted
    _row("f", "empty", CERV, "chital:listed:0"),                   # empty truth: not counted
    _row("g", "tiger", "u;mammalia;carnivora;felidae;;;cat family", "leopard:raw:0.5"),  # miss
    _row("h", "chital", CERV, "chital:hint:0.5", split="test"),
]


def test_encode_decode_round_trip():
    s = [Suggestion("chital", "Chital", "Axis axis", "hint", 0.25),
         Suggestion("sambar", "Sambar", "Rusa unicolor", "listed", 0.0)]
    assert ev.decode_suggestions(ev.encode_suggestions(s)) == [
        ("chital", "hint", 0.25), ("sambar", "listed", 0.0)]
    assert ev.decode_suggestions("") == []


def test_stats_count_rolled_up_photos_hits_lengths_and_caps():
    st = ev.suggestion_stats([r for r in ROWS if r["split"] == "tune"], SP)
    a = st["ALL"]
    assert a["n"] == 5                      # a, b, c, d, g
    assert a["hit"] == 3                    # a, b, d
    assert a["hit3"] == 2 and a["hit5"] == 3     # b's hit is 4th in its list
    assert a["len"] == 4 + 4 + 0 + 2 + 1 and a["no_list"] == 1
    assert a["len3"] == 3 + 3 + 0 + 2 + 1 and a["len5"] == a["len"]
    assert st["chital"]["n"] == 2 and st["chital"]["hit"] == 2 and st["chital"]["hit3"] == 1
    assert st["sambar"]["hit"] == 0 and st["tiger"]["hit"] == 0
    assert "empty" not in st


def test_section_has_tune_and_test_and_says_no_accuracy_claim():
    text = "\n".join(ev.suggestion_section(ROWS, SP, {"country": "IND"}))
    assert "### Split `tune`" in text and "### Split `test`" in text
    assert "| Chital | 2 | 2 | 100.0% | 4.0 |" in text
    assert "no accuracy claim" in text and "not reviewed by a wildlife expert" in text


def test_write_section_appends_applies_exclusions_and_records_mode(tmp_path):
    out = tmp_path
    (out / "report.md").write_text("# report\n\nold numbers\n", "utf-8")
    (out / "run_meta.json").write_text(json.dumps({"variant": "fixed"}), "utf-8")
    with open(out / "suggestions.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=ev.SUGGEST_FIELDS, lineterminator="\n")
        w.writeheader()
        for r in ROWS:
            w.writerow(r)
    excl = tmp_path / "x.csv"
    excl.write_text("file,species_slug,reason,note\nc,sambar,mislabelled,x\n", "utf-8")
    report = ev.write_suggestion_section(out, SP, excl)
    first = report.read_text("utf-8")
    assert first.startswith("# report\n\nold numbers\n") and "## Local species" in first
    assert "| all rolled-up photos (pooled; mix depends on the set) | 4 |" in first
    ev.write_suggestion_section(out, SP)                      # again: replaced, not duplicated
    assert report.read_text("utf-8").count("## Local species suggestions") == 1
    assert json.loads((out / "run_meta.json").read_text("utf-8")) == {
        "variant": "fixed", "local_species": "suggest"}


class _Det:
    def detect(self, paths):
        return [DetectResult(p, [Det("animal", 0.9, 0.1, 0.1, 0.5, 0.5)]
                             if "blank" not in p else []) for p in paths]


class _Cls:
    local_species = "suggest"

    def classify(self, items, *, country="IND", admin1=None):
        return [SimpleNamespace(top_k=[Cls(CERV, 0.8)], error=None, suggestions=(
            Suggestion("chital", "Chital", "Axis axis", "hint", 0.7),)) for _ in items]


def test_pass_skips_empty_truth_and_no_animal_box_and_is_resumable(tmp_path):
    imgs = tmp_path / "imgs"
    imgs.mkdir()
    for n in ("a.jpg", "blank.jpg", "e.jpg"):
        (imgs / n).write_bytes(b"x")
    rows = [{"file": "a.jpg", "species_slug": "chital", "split": "tune",
             "source_type": "field_photo"},
            {"file": "blank.jpg", "species_slug": "chital", "split": "tune",
             "source_type": "field_photo"},
            {"file": "e.jpg", "species_slug": "empty", "split": "tune",
             "source_type": "camera_trap"}]
    out = tmp_path / "out"
    p = ev.run_suggestion_pass(rows, images_root=imgs, det=_Det(), cls=_Cls(), out_dir=out)
    got = ev.read_results(p)
    assert [r["file"] for r in got] == ["a.jpg"] and got[0]["suggestions"] == "chital:hint:0.7000"
    ev.run_suggestion_pass(rows, images_root=imgs, det=_Det(), cls=_Cls(), out_dir=out)
    assert len(ev.read_results(p)) == 1


def test_pass_needs_suggest_mode(tmp_path):
    cls = SimpleNamespace(local_species="off")
    with pytest.raises(ev.EvalError):
        ev.run_suggestion_pass([], images_root=tmp_path, det=_Det(), cls=cls, out_dir=tmp_path)
