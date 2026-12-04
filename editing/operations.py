from dataclasses import dataclass

from intake.storage import ServiceError


@dataclass(frozen=True)
class Retained:
    start: int
    end: int


@dataclass(frozen=True)
class Written:
    text: str


@dataclass(frozen=True)
class EditPlan:
    fragments: tuple[Retained | Written, ...]


def _position(value: object, limit: int, label: str) -> int:
    if type(value) is not int or not 0 <= value <= limit:
        raise ServiceError('invalid_range', f'{label} must be a character position in [0, {limit}]')
    return value


def plan_edit(
    body: str,
    operation: object,
    start: object,
    end: object,
    *,
    target: object = None,
    text: object = None,
) -> EditPlan:
    if operation not in ('insert', 'replace', 'delete', 'copy', 'move'):
        raise ServiceError('invalid_operation', 'Unknown edit operation')
    size = len(body)
    start = _position(start, size, 'start')
    end = _position(end, size, 'end')
    if operation == 'insert':
        if end != start:
            raise ServiceError('invalid_range', 'An insertion has equal start and end positions')
    elif end <= start:
        raise ServiceError('invalid_range', 'The source range must be nonempty and ordered')

    if operation in ('insert', 'replace'):
        if not isinstance(text, str) or not text:
            raise ServiceError('invalid_text', 'Insertion and replacement require nonempty text')
    elif text is not None:
        raise ServiceError('invalid_operation', 'This edit does not take text')
    if operation not in ('move', 'copy') and target is not None:
        raise ServiceError('invalid_operation', 'This edit does not take a target position')

    prefix = Retained(0, start)
    suffix = Retained(end, size)
    if operation in ('insert', 'replace'):
        return EditPlan((prefix, Written(text), suffix))
    if operation == 'delete':
        return EditPlan((prefix, suffix))
    if operation == 'copy':
        destination = _position(target, size, 'target')
        return EditPlan((Retained(0, destination), Written(body[start:end]), Retained(destination, size)))

    width = end - start
    destination = _position(target, size - width, 'target')
    moved = Retained(start, end)
    if destination <= start:
        return EditPlan((Retained(0, destination), moved, Retained(destination, start), suffix))
    original_destination = destination + width
    return EditPlan((prefix, Retained(end, original_destination), moved, Retained(original_destination, size)))


def render_text(body: str, plan: EditPlan) -> str:
    return ''.join(
        body[part.start:part.end] if isinstance(part, Retained) else part.text
        for part in plan.fragments
    )
