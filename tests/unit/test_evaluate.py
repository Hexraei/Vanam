"""vanam eval: scoring, label map, empty-frame logic, resume, CSV and report (stub models)."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from vanam.evaluate import (
    EvalError,
    PhotoFacts,
    build_report,
    calibration_table,
    evaluate_chunk,
    label_key,
    load_species_map,
    read_manifest,
    read_results,
    run_eval,
    score_label,
    score_photo,
    select_rows,
    write_report,
)
from vanam.models.api import ClassifyResult, ClassInput, Cls, ComponentInfo, Det, DetectResult

SP = load_species_map()
CHITAL = "u1;mammalia;artiodactyla;cervidae;axis;axis;chital"
INFO = ComponentInfo("x", "stub", "v0", None, [], "none", None, None)


def lab(*ranks: str, common: str = "thing") -> str:
    return ";".join(["uuid", *(list(ranks) + [""] * 5)[:5], common])


def test_map_covers_manifest_and_is_consistent() -> None:
    manifest = Path(__file__).parents[2] / "eval" / "MANIFEST.csv"
    slugs = {r["species_slug"] for r in read_manifest(manifest)}
    assert slugs - {"empty"} <= set(SP)
    for s in SP.values():
        assert s.cls and s.order and s.family and s.genus
        assert s.in_model == bool(s.exact)
        for k in s.exact:
            assert k.split(";")[:4] == list(s.lineage)


def test_label_key_strips_uuid_and_common_name() -> None:
    assert label_key(CHITAL) == "mammalia;artiodactyla;cervidae;axis;axis"
    assert label_key("mammalia;artiodactyla;cervidae;axis;axis") == label_key(CHITAL)


@pytest.mark.parametrize("truth,top1,expect", [
    ("chital", CHITAL, "exact"),
    ("chital", lab("mammalia", "artiodactyla", "cervidae", "axis"), "rolled_up"),
    ("chital", lab("mammalia", "artiodactyla", "cervidae"), "rolled_up"),
    ("chital", lab("mammalia", "artiodactyla"), "rolled_up"),
    ("chital", lab("mammalia"), "rolled_up"),
    ("chital", lab("mammalia", "artiodactyla", "cervidae", "rusa", "unicolor"), "wrong"),
    ("chital", lab("aves"), "wrong"),
    ("chital", lab("mammalia", "carnivora"), "wrong"),
    ("chital", lab(common="blank"), "blank"),
    ("chital", lab("mammalia", "primates", "hominidae", "homo", "sapiens"), "wrong"),
    ("grey_langur", lab("mammalia", "primates", "cercopithecidae", "semnopithecus", "dussumieri"),
     "exact"),
    ("wild_boar", lab("mammalia", "artiodactyla", "suidae", "sus", "scrofa scrofa"), "wrong"),
    ("indian_hare", lab("mammalia", "lagomorpha", "leporidae", "lepus"), "rolled_up"),
    ("indian_hare", lab("mammalia", "lagomorpha", "leporidae", "lepus", "europaeus"), "wrong"),
    ("leopard", lab("mammalia", "carnivora", "felidae", "panthera", "tigris"), "wrong"),
    ("leopard", lab("mammalia", "carnivora", "felidae", "panthera"), "rolled_up"),
])
def test_score_label(truth: str, top1: str, expect: str) -> None:
    assert score_label(SP[truth], top1) == expect


def test_vehicle_label_is_wrong_and_blank_is_blank() -> None:
    assert score_label(SP["chital"], lab(common="vehicle")) == "wrong"
    assert score_label(SP["chital"], lab(common="blank")) == "blank"


def facts(animal: float = 0.0, person: float = 0.0, vehicle: float = 0.0, boxes: int = 0,
          top: tuple = (), error: str | None = None) -> PhotoFacts:
    return PhotoFacts(boxes, animal, person, vehicle, top, error)


def test_empty_frame_false_alarm_threshold() -> None:
    assert score_photo("empty", SP, facts(animal=0.49)) == "correct_empty"
    assert score_photo("empty", SP, facts(animal=0.50)) == "false_alarm"
    assert score_photo("empty", SP, facts(person=0.9)) == "correct_empty"


def test_animal_outcomes() -> None:
    assert score_photo("chital", SP, facts(animal=0.05)) == "no_detection"
    assert score_photo("chital", SP, facts(0.9, boxes=1, top=((CHITAL, 0.9),))) == "exact"
    assert score_photo("chital", SP, facts(error="boom")) == "error"
    with pytest.raises(EvalError):
        score_photo("unicorn", SP, facts(0.9, boxes=1, top=((CHITAL, 0.9),)))


class StubDetector:
    def __init__(self, dets: dict[str, list[Det]]) -> None:
        self.dets = dets
        self.device = "cpu"

    def info(self) -> ComponentInfo:
        return INFO

    def detect(self, image_paths):
        return [DetectResult(p, self.dets.get(Path(p).name, [])) for p in image_paths]


class StubClassifier:
    def __init__(self, answers: dict[str, str]) -> None:
        self.answers = answers
        self.calls: list[tuple[list[ClassInput], str]] = []

    def info(self) -> ComponentInfo:
        return INFO

    def classify(self, items, *, country: str = "IND", admin1=None):
        self.calls.append((list(items), country))
        return [ClassifyResult(i.path, i.box, [Cls(self.answers[Path(i.path).name], 0.8),
                                               Cls(lab(common="blank"), 0.1)]) for i in items]


def test_variants_use_crops_without_filter_and_frame_with_filter(tmp_path: Path) -> None:
    dets = {"a.jpg": [Det("animal", 0.9, 0.1, 0.1, 0.3, 0.3),
                      Det("animal", 0.4, 0.5, 0.5, 0.2, 0.2)]}
    paths = [str(tmp_path / "a.jpg"), str(tmp_path / "b.jpg")]
    cls = StubClassifier({"a.jpg": CHITAL})
    base = evaluate_chunk(StubDetector(dets), cls, paths, variant="baseline", country="IND",
                          floor=0.1)
    items, country = cls.calls[-1]
    assert country == "" and len(items) == 2 and all(i.box is not None for i in items)
    fixed = evaluate_chunk(StubDetector(dets), cls, paths, variant="fixed", country="IND",
                           floor=0.1)
    items, country = cls.calls[-1]
    assert country == "IND" and len(items) == 1 and items[0].box is None
    for f in (base[0], fixed[0]):
        assert f.n_animal_boxes == 2 and f.top[0][0] == CHITAL
    assert base[1].n_animal_boxes == 0 and not base[1].top


def write_manifest(path: Path, files: list[tuple[str, str, str, str]]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write("# comment line\n")
        w = csv.writer(f)
        w.writerow(["file", "species_slug", "split", "source_type", "source", "licence", "country"])
        for fn, slug, split, st in files:
            w.writerow([fn, slug, split, st, "SRC", "CC0", "IN"])


def test_run_resume_and_report(tmp_path: Path) -> None:
    images = tmp_path / "img"
    images.mkdir()
    names = ["a.jpg", "b.jpg", "c.jpg", "e.jpg", "gone.jpg"]
    for n in names[:-1]:
        (images / n).write_bytes(b"x")
    man = tmp_path / "m.csv"
    write_manifest(man, [("a.jpg", "chital", "tune", "field_photo"),
                         ("b.jpg", "chital", "test", "field_photo"),
                         ("c.jpg", "sambar", "test", "camera_trap"),
                         ("e.jpg", "empty", "test", "camera_trap"),
                         ("gone.jpg", "chital", "test", "field_photo")])
    rows = read_manifest(man)
    assert len(select_rows(rows, split="test", limit_per_species=None)) == 4
    assert len(select_rows(rows, split="all", limit_per_species=1)) == 3
    dets = {"a.jpg": [Det("animal", 0.9, 0, 0, 0.5, 0.5)],
            "b.jpg": [Det("animal", 0.9, 0, 0, 0.5, 0.5)],
            "c.jpg": [Det("animal", 0.9, 0, 0, 0.5, 0.5)],
            "e.jpg": [Det("animal", 0.7, 0, 0, 0.5, 0.5), Det("person", 0.8, 0, 0, 0.1, 0.1)]}
    answers = {"a.jpg": CHITAL, "b.jpg": lab("mammalia", "artiodactyla"),
               "c.jpg": CHITAL, "e.jpg": CHITAL}
    out = tmp_path / "out"
    first = run_eval(rows[:2], images_root=images, det=StubDetector(dets),
                     cls=StubClassifier(answers), variant="fixed", out_dir=out, chunk=1)
    assert first.done == 2
    again = run_eval(rows, images_root=images, det=StubDetector(dets),
                     cls=StubClassifier(answers), variant="fixed", out_dir=out, chunk=2)
    assert again.skipped == 2 and again.done == 3
    res = {r["file"]: r for r in read_results(out / "results.csv")}
    assert len(res) == 5
    assert [res[k]["outcome"] for k in ("a.jpg", "b.jpg", "c.jpg", "e.jpg", "gone.jpg")] == [
        "exact", "rolled_up", "wrong", "false_alarm", "error"]
    assert res["e.jpg"]["max_person_conf"] == "0.8000" and res["a.jpg"]["top1_score"] == "0.8000"
    with pytest.raises(EvalError):
        run_eval(rows, images_root=images, det=StubDetector(dets), cls=StubClassifier(answers),
                 variant="baseline", out_dir=out)
    report = write_report(out).read_text("ascii")
    assert "NOT validation" in report and "Chital" in report
    assert "Split `test`, camera traps" in report and "Split `tune`, field photos" in report
    assert "Animal false alarms" in report
    assert "headline" in report
    report.encode("ascii")


def test_calibration_bins_count_only_scored_animal_rows() -> None:
    rows = [{"truth": "chital", "top1_score": s, "outcome": o}
            for s, o in (("0.97", "exact"), ("0.96", "wrong"), ("0.60", "exact"),
                         ("", "no_detection"), ("0.99", "blank"))]
    rows.append({"truth": "empty", "top1_score": "0.9", "outcome": "false_alarm"})
    text = "\n".join(calibration_table(rows))
    assert "| 0.95 to 1.00 | 2 | 1 | 50.0% |" in text
    assert "| 0.50 to 0.70 | 1 | 1 | 100.0% |" in text


def test_build_report_handles_empty_rows() -> None:
    assert "variant" in build_report([], {"variant": "fixed"}, SP)


def test_empty_stats_split_person_vehicle_and_named_alarms() -> None:
    from vanam.evaluate import empty_stats
    rows = [
        {"truth": "empty", "outcome": "false_alarm", "top1_label": CHITAL,
         "max_person_conf": "0.1", "max_vehicle_conf": "0"},
        {"truth": "empty", "outcome": "false_alarm", "top1_label": lab(common="blank"),
         "max_person_conf": "0.6", "max_vehicle_conf": "0"},
        {"truth": "empty", "outcome": "correct_empty", "top1_label": "",
         "max_person_conf": "0", "max_vehicle_conf": "0.7"}]
    assert empty_stats(rows) == {"n": 3, "animal": 2, "animal_named": 1, "person": 1,
                                 "vehicle": 1, "error": 0}


# ---- exclusions and --rescore ----------------------------------------------------------------

def _results_file(folder: Path) -> Path:
    from vanam.evaluate import RESULT_FIELDS
    folder.mkdir()
    rows = [("a.jpg", "chital", "exact"), ("b.jpg", "chital", "wrong"),
            ("c.jpg", "chital", "exact"), ("e.jpg", "empty", "correct_empty")]
    path = folder / "results.csv"
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=RESULT_FIELDS, lineterminator="\n")
        w.writeheader()
        for fn, truth, outcome in rows:
            w.writerow({"file": fn, "truth": truth, "split": "test", "source_type": "field_photo",
                        "source": "S", "licence": "CC0", "country": "IN", "top1_score": "0.9000",
                        "outcome": outcome, "max_person_conf": "0", "max_vehicle_conf": "0",
                        "seconds": "0.1"})
    (folder / "run_meta.json").write_text('{"variant": "fixed"}', "utf-8")
    return path


def _excluded_file(path: Path, rows: list[tuple[str, str]]) -> Path:
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["file", "species_slug", "reason", "note"])
        for fn, reason in rows:
            w.writerow([fn, "chital", reason, "n"])
    return path


def test_read_and_apply_exclusions(tmp_path: Path) -> None:
    from vanam.evaluate import apply_exclusions, read_exclusions
    ex = read_exclusions(_excluded_file(tmp_path / "x.csv", [("b.jpg", "dead_animal"),
                                                              ("zzz.jpg", "tiny_or_partial")]))
    assert ex == {"b.jpg": "dead_animal", "zzz.jpg": "tiny_or_partial"}
    rows = [{"file": "a.jpg"}, {"file": "b.jpg"}]
    kept, removed = apply_exclusions(rows, ex)
    assert kept == [{"file": "a.jpg"}] and dict(removed) == {"dead_animal": 1}
    assert len(rows) == 2


def test_exclusion_file_errors(tmp_path: Path) -> None:
    from vanam.evaluate import read_exclusions
    with pytest.raises(EvalError, match="not found"):
        read_exclusions(tmp_path / "nope.csv")
    with pytest.raises(EvalError, match="unknown reason"):
        read_exclusions(_excluded_file(tmp_path / "x.csv", [("a.jpg", "because")]))
    (tmp_path / "y.csv").write_text("a,b\n1,2\n", "utf-8")
    with pytest.raises(EvalError, match="not an exclusion list"):
        read_exclusions(tmp_path / "y.csv")


def test_rescore_without_and_with_exclusions(tmp_path: Path) -> None:
    from vanam.evaluate import rescore
    src = _results_file(tmp_path / "run")
    before = src.read_bytes()
    plain = rescore(src, tmp_path / "plain", species=load_species_map()).read_text("ascii")
    assert "Exclusions: NOT applied" in plain and "Animal photos 3: exact 66.7%" in plain
    ex = _excluded_file(tmp_path / "x.csv", [("b.jpg", "dead_animal")])
    cut = rescore(src, tmp_path / "cut", ex, load_species_map()).read_text("ascii")
    assert "Exclusions: APPLIED" in cut and "1 of 4 rows removed (dead_animal 1)" in cut
    assert "Animal photos 2: exact 100.0%" in cut and "one reviewer" in cut
    assert src.read_bytes() == before                       # source results untouched
    assert (tmp_path / "cut" / "run_meta.json").is_file()
    assert (tmp_path / "cut" / "results.csv").read_bytes() == before   # copy stays whole


def test_rescore_refuses_same_folder_and_missing_file(tmp_path: Path) -> None:
    from vanam.evaluate import rescore
    src = _results_file(tmp_path / "run")
    with pytest.raises(EvalError, match="different folder"):
        rescore(src, tmp_path / "run")
    with pytest.raises(EvalError, match="not found"):
        rescore(tmp_path / "none.csv", tmp_path / "o")


def test_write_report_exclusion_is_not_sticky(tmp_path: Path) -> None:
    src = _results_file(tmp_path / "run")
    ex = _excluded_file(tmp_path / "x.csv", [("b.jpg", "dead_animal")])
    assert "APPLIED" in write_report(src.parent, exclude=ex).read_text("ascii")
    assert "NOT applied" in write_report(src.parent).read_text("ascii")
