import sys
from types import SimpleNamespace

from PIL import Image

from vanam.models.api import ClassInput
from vanam.models.stock import StockClassifier


def test_full_image_speciesnet_does_not_ignore_detection_crop(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "speciesnet.utils", SimpleNamespace(BBox=object))
    path = tmp_path / 'two.jpg'
    Image.new('RGB', (100, 80), 'green').save(path)
    sizes = []

    class Fake:
        model_info = SimpleNamespace(type_='full_image')

        def preprocess(self, img, boxes):
            sizes.append(img.size)
            assert boxes is None
            return [img]

        def batch_predict(self, *args, **kwargs):
            return [{'classifications_list': [{'classes': ['deer'], 'scores': [0.8]}]}]

    classifier = object.__new__(StockClassifier)
    classifier._model = Fake()
    classifier._geofence = lambda top_k, country, admin1: top_k    # filter tested elsewhere
    result = classifier.classify([ClassInput(str(path), (0.1, 0.2, 0.5, 0.5))])
    assert sizes == [(50, 40)]
    assert result[0].error is None
