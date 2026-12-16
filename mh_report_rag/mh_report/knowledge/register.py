"""Loads knowledge/sources.toml and enforces its rules."""
import tomllib
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import model_validator

from ..schemas import Reference, Strict

KNOWLEDGE_DIR = Path(__file__).resolve().parents[2] / "knowledge"

Topic = Literal["depression", "anxiety", "bipolar", "schizophrenia", "eeg",
                "ml_screening", "general"]

# Lower number = stronger evidence. Used to order passages that disagree.
TIERS = {
    "clinical guideline": 1,
    "systematic review": 2, "meta-analysis": 2,
    "validation study": 3, "critical review": 3, "narrative review": 3,
    "public education": 4, "self-help guide": 4,
    "preprint": 5, "internal documentation": 5,
}


class SourceRecord(Strict):
    id: str
    title: str
    authors: str
    published: str                 # year, or "" when no date was found
    url: str = ""
    evidence_type: str
    topics: list[Topic]
    limitations: str
    licence: str
    use: Literal["download", "note", "link_only", "internal"]
    file: str = ""                 # file name inside knowledge/documents/
    note: str = ""                 # path inside knowledge/
    skip_sections: list[str] = []
    # Wording for user-facing reports when `limitations` contains numbers.
    public_limitations: str = ''
    # Provenance. "checked" means every statement in our note was found in the
    # original text on `verified_on`. This project's notes are summaries written
    # for it, so a source is never "checked" until that has been done.
    doi: str = ""
    verification: Literal["checked", "partly_checked", "not_checked"] = "not_checked"
    verified_on: str = ""
    verification_method: str = ""
    verification_notes: str = ""
    checked_on: date | str
    review_by: date | str

    @model_validator(mode="after")
    def _rules(self):
        if self.evidence_type not in TIERS:
            raise ValueError(f"{self.id}: unknown evidence type")
        if self.use == "link_only" and (self.file or self.note):
            raise ValueError(f"{self.id}: link_only sources may not store text")
        if self.use == "download" and not self.file:
            raise ValueError(f"{self.id}: download sources need a file name")
        if self.use in ("note", "internal") and not self.note:
            raise ValueError(f"{self.id}: {self.use} sources need a note")
        if self.use != "internal" and not self.url.startswith("https://"):
            raise ValueError(f"{self.id}: needs an https URL")
        if self.verification != "not_checked":
            if not (self.verified_on and self.verification_method and self.verification_notes):
                raise ValueError(f"{self.id}: a checked source needs verified_on, "
                                 "verification_method and verification_notes")
            date.fromisoformat(self.verified_on)
        if self.verification == "checked" and "not recorded" in self.authors.lower():
            raise ValueError(f"{self.id}: cannot be fully checked while authors are unknown")
        return self

    @property
    def fully_checked(self) -> bool:
        return self.verification == "checked"

    @property
    def shown_limitations(self) -> str:
        return self.public_limitations or self.limitations

    @property
    def tier(self) -> int:
        return TIERS[self.evidence_type]

    def is_overdue(self, today: date) -> bool:
        return date.fromisoformat(str(self.review_by)) < today

    def to_reference(self) -> Reference:
        """The shape the Stage 1 report already uses."""
        return Reference(
            id=self.id, authors=self.authors,
            year=int(self.published[:4]) if self.published else None,
            title=self.title, url=self.url, evidence_type=self.evidence_type,
            topic=", ".join(self.topics), limitations=self.limitations)


def load_register(root: Path = KNOWLEDGE_DIR) -> dict[str, SourceRecord]:
    with open(root / "sources.toml", "rb") as f:
        entries = tomllib.load(f)["source"]
    records = {}
    for entry in entries:
        record = SourceRecord.model_validate(entry)
        if record.id in records:
            raise ValueError(f"duplicate source id: {record.id}")
        records[record.id] = record
    return records
