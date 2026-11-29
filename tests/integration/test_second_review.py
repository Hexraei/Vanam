import pytest
from test_datasets import allow, labelled  # noqa: F401
from test_splits import sproject  # noqa: F401

from vanam.datasets import export_dataset
from vanam.review import ReviewError
from vanam.second_review import record_second_review, sample_reviews
from vanam.users import add_user


def test_second_reviewer_cannot_be_first(labelled):  # noqa: F811
    p, eid, aid, uid = labelled
    with pytest.raises(ReviewError, match='independent'):
        record_second_review(p, eid, user_id=uid, labels=['elephant'])


def test_disagreement_invalidates_existing_dataset(labelled, tmp_path):  # noqa: F811
    p, eid, aid, uid = labelled
    allow(p)
    export_dataset(p, tmp_path / 'out')
    other = add_user(p, name='other', password='test-password-456', role='ranger')
    assert sample_reviews(p, size=3, seed=42) == [eid]
    assert record_second_review(p, eid, user_id=other, labels=['deer']) is False
    row = p.conn.execute('SELECT reason FROM dataset_item_invalidation').fetchone()
    assert row[0] == 'second_reviewer_disagrees'
