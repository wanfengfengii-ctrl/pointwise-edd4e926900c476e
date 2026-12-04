from dataclasses import dataclass
import sqlite3

from editing.lineage import record_edit_lineage
from editing.operations import plan_edit, render_text
from editing.revisions import Revision, append_revision, require_current_revision
from intake.storage import require_id


@dataclass(frozen=True)
class EditRequest:
    base_revision_id: int
    operation: str
    start: int
    end: int
    target: int | None = None
    text: str | None = None


def submit_edit(database: sqlite3.Connection, edition_id: int, request: EditRequest) -> Revision:
    base_id = require_id(request.base_revision_id, 'base_revision_id')
    base = require_current_revision(database, edition_id, base_id)
    plan = plan_edit(
        base.text, request.operation, request.start, request.end,
        target=request.target, text=request.text,
    )
    revision = append_revision(database, base, render_text(base.text, plan))
    record_edit_lineage(database, base, revision, plan)
    return revision
