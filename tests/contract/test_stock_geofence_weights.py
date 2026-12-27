"""Weights-gated: the real SpeciesNet geofence tables through StockClassifier (D-180).
Skips unless VANAM_STOCK_CLASSIFIER_DIR points at a SpeciesNet model folder."""

import pytest

from vanam.models.api import Cls
from vanam.models.stock import StockClassifier, stock_weights_from_env

pytest.importorskip("speciesnet")
_, CLS_DIR = stock_weights_from_env()
pytestmark = pytest.mark.skipif(CLS_DIR is None or not CLS_DIR.is_dir(),
                                reason="VANAM_STOCK_CLASSIFIER_DIR is not set")


@pytest.fixture(scope="module")
def classifier():
    c = object.__new__(StockClassifier)
    c._dir = CLS_DIR
    c._geo_tables = None
    return c


def _labels(classifier, labels, country, admin1=None):
    top = [Cls(label, 0.6 / (i + 1)) for i, label in enumerate(labels)]
    return [c.label for c in classifier._geofence(top, country, admin1)]


def _real_label(classifier, name):
    taxonomy, _ = classifier._tables()
    return next(v for k, v in taxonomy.items() if str(v).endswith(";" + name))


def test_jaguar_is_not_returned_for_india_but_is_for_brazil(classifier):
    jaguar, leopard = (_real_label(classifier, n) for n in ("jaguar", "leopard"))
    ind = _labels(classifier, [jaguar, leopard], "IND")
    # SpeciesNet rolls a blocked jaguar up to the cat family rather than guessing leopard.
    assert jaguar not in ind and "felidae" in ind[0]
    assert _labels(classifier, [jaguar, leopard], "BRA")[0] == jaguar


def test_bad_admin1_is_refused_by_speciesnet(classifier):
    jaguar = _real_label(classifier, "jaguar")
    with pytest.raises(ValueError):
        _labels(classifier, [jaguar], "IND", "TNN")
