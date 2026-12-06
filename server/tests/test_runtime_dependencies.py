"""Regression tests for runtime dependency boundaries.

* Committed intent artifacts must unpickle under the pinned scikit-learn without a version
  mismatch (a mismatch "might lead to breaking code or invalid results").
* PDF ingestion uses pypdf directly; LangChain's sunset community loader is no longer imported.
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import joblib
import pytest
from sklearn.exceptions import InconsistentVersionWarning

SERVER_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = SERVER_ROOT.parent
sys.path.insert(0, str(SERVER_ROOT))

from modules import document_loaders  # noqa: E402


@pytest.mark.parametrize(
    "artifact", sorted((SERVER_ROOT / "models").glob("*.joblib")), ids=lambda path: path.name
)
def test_committed_intent_artifacts_load_without_a_scikit_learn_version_mismatch(artifact):
    with warnings.catch_warnings():
        warnings.simplefilter("error", InconsistentVersionWarning)
        joblib.load(artifact)


def test_pdf_loader_returns_one_stripped_record_per_page_numbered_from_one():
    pdf = REPO_ROOT / "data" / "suggested_programs" / "sources" / "dsa-suggested-course-plan_3.pdf"
    records = document_loaders.load_pdf(str(pdf))

    assert records
    assert [record["metadata"]["page"] for record in records] == list(range(1, len(records) + 1))
    assert all(record["metadata"]["source"] == pdf.name for record in records)
    assert all(record["metadata"]["document_type"] == "pdf" for record in records)
    assert all(record["text"] == record["text"].strip() for record in records)
    assert "DSA" in " ".join(record["text"] for record in records)


def test_pdf_loader_does_not_import_the_sunset_langchain_community_package():
    source = Path(document_loaders.__file__).read_text(encoding="utf-8")
    assert "langchain_community" not in source
