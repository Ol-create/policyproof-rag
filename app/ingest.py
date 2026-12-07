"""Load policy Markdown files and split them into one chunk per numbered ## section."""
import re
from dataclasses import dataclass
from pathlib import Path

H1 = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)
# "## 4. Accommodation" -> ("4", "Accommodation"). "###" headings don't match,
# so subsections stay inside their parent section.
H2 = re.compile(r"^##\s+(\d+)\.?\s*(.*?)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class Chunk:
    doc_id: str         # file name without .md, e.g. "04_business_travel_policy"
    title: str          # document title, e.g. "Business Travel Policy"
    section: str        # top-level section number as a string, e.g. "4"
    section_title: str  # e.g. "Accommodation"
    text: str           # the section, heading included

    @property
    def embed_text(self) -> str:
        # The document title gives a short section its context
        # ("2. Approval" alone could belong to any policy).
        return f"{self.title}\n{self.text}"


def split_document(doc_id: str, markdown: str) -> list[Chunk]:
    h1 = H1.search(markdown)
    title = h1.group(1) if h1 else doc_id
    heads = list(H2.finditer(markdown))
    if not heads:
        raise ValueError(f"{doc_id}: no numbered '## N. Title' sections found")

    chunks = []
    for i, h in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(markdown)
        chunks.append(Chunk(doc_id, title, h.group(1), h.group(2), markdown[h.start():end].strip()))
    return chunks


def load_policies(policy_dir: Path) -> list[Chunk]:
    files = sorted(Path(policy_dir).glob("*.md"))
    if not files:
        raise FileNotFoundError(f"No .md files in {policy_dir}")
    chunks = []
    for path in files:
        chunks.extend(split_document(path.stem, path.read_text(encoding="utf-8")))
    return chunks
