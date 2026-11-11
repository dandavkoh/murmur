"""Speaker names: read suggestions + stats, set the real names."""

from fastapi import APIRouter
from pydantic import BaseModel, Field, field_validator
from sqlmodel import Session, col, select

from app.deps import OwnedMeeting, ReadableMeeting, SessionDep
from app.errors import ApiError, error_responses
from app.models import Segment, Speaker
from app.speakers import MAX_NAME_LEN, clean_name

router = APIRouter(prefix="/meetings", tags=["speakers"])

QUOTES = 3
QUOTE_MAX_LEN = 200
MAX_LABEL_LEN = 10


class SpeakerOut(BaseModel):
    label: str = Field(description="Anonymous label (`A`, `B`, …) used in segments and summary")
    name: str | None = Field(description="Name set by the user")
    suggested_name: str | None = Field(description="LLM suggestion, only a suggestion")
    suggestion_reason: str | None
    share: float = Field(description="Share of the total speaking time, 0..1")
    quotes: list[str] = Field(description="Up to 3 example quotes (the longest segments)")


class SpeakerName(BaseModel):
    label: str = Field(max_length=MAX_LABEL_LEN)
    name: str | None = Field(
        description=f"New name (one line, max {MAX_NAME_LEN} chars); null or blank removes it"
    )

    @field_validator("name")
    @classmethod
    def _single_line(cls, value: str | None) -> str | None:
        return clean_name(value)


class SpeakersUpdate(BaseModel):
    speakers: list[SpeakerName]


def _speakers_out(meeting_id: str, db: Session) -> list[SpeakerOut]:
    rows = db.exec(
        select(Speaker).where(Speaker.meeting_id == meeting_id).order_by(col(Speaker.label))
    )
    segments = db.exec(select(Segment).where(Segment.meeting_id == meeting_id)).all()
    total = sum(s.end_s - s.start_s for s in segments) or 1.0
    out = []
    for sp in rows:
        own = [s for s in segments if s.speaker == sp.label]
        longest = sorted(own, key=lambda s: len(s.text), reverse=True)[:QUOTES]
        out.append(
            SpeakerOut(
                label=sp.label,
                name=sp.name,
                suggested_name=sp.suggested_name,
                suggestion_reason=sp.suggestion_reason,
                share=round(sum(s.end_s - s.start_s for s in own) / total, 4),
                quotes=[s.text.strip()[:QUOTE_MAX_LEN] for s in longest],
            )
        )
    return out


@router.get(
    "/{meeting_id}/speakers",
    summary="Speakers with suggestions, speaking share and example quotes",
    response_model=list[SpeakerOut],
    responses=error_responses(401, 404),
)
def get_speakers(meeting: ReadableMeeting, db: SessionDep) -> list[SpeakerOut]:
    return _speakers_out(meeting.id, db)


@router.put(
    "/{meeting_id}/speakers",
    summary="Set speaker names",
    description="Sets `name` for the given labels (others stay unchanged). "
    "Unknown labels yield 422 `unknown_speaker`, repeated labels 422 `duplicate_speaker`.",
    response_model=list[SpeakerOut],
    responses=error_responses(401, 404, 422),
)
def put_speakers(meeting: OwnedMeeting, body: SpeakersUpdate, db: SessionDep) -> list[SpeakerOut]:
    by_label = {
        sp.label: sp for sp in db.exec(select(Speaker).where(Speaker.meeting_id == meeting.id))
    }
    labels = [item.label for item in body.speakers]
    if len(set(labels)) != len(labels):
        raise ApiError("duplicate_speaker", "Ein Sprecher wurde mehrfach angegeben.", 422)
    for item in body.speakers:
        if item.label not in by_label:
            raise ApiError("unknown_speaker", f"Unbekannter Sprecher: {item.label}", 422)
    for item in body.speakers:
        by_label[item.label].name = item.name
        db.add(by_label[item.label])
    db.commit()
    return _speakers_out(meeting.id, db)
