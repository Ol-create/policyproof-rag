from app.config import POLICY_DIR
from app.ingest import load_policies, split_document

DOC = """> FICTIONAL DOCUMENT

# Leave Policy
**Policy HR-01 · Version 3.2**

## 1. Entitlement
Employees receive **20 working days** per year.

### Carry-over
Up to 5 days.

## 2. Requesting leave
Use PeopleHub.
"""


def test_splits_numbered_sections_and_keeps_h3_inside():
    chunks = split_document("01_leave", DOC)
    assert [(c.section, c.section_title) for c in chunks] == [("1", "Entitlement"), ("2", "Requesting leave")]
    assert "Carry-over" in chunks[0].text
    assert "FICTIONAL" not in chunks[0].text  # preamble is skipped
    assert all(c.title == "Leave Policy" and c.doc_id == "01_leave" for c in chunks)


def test_real_policies_load():
    chunks = load_policies(POLICY_DIR)
    assert len(chunks) == 48
    assert len({c.doc_id for c in chunks}) == 10
    assert all(c.section.isdigit() and c.text for c in chunks)
    assert not any(c.doc_id.endswith(".md") for c in chunks)
