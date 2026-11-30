"""The route the shuttle takes between the transfer point (A1) and a location.

Rule: the shuttle moves one cell at a time (up, down, left or right) and goes
around occupied locations. The shortest such route is found with a
breadth-first search (BFS): it explores cells in order of distance from A1, so
the first time it reaches the target it has used the fewest steps.
"""

from collections import deque
from typing import Iterable, NamedTuple

from .models import COLUMNS, ROWS, TRANSFER_POINT_CODE


class Route(NamedTuple):
    path: list[str]  # cells from A1 to the target, both included
    through_occupied: bool  # True when no free route exists and the direct route is used


def _position(code: str) -> tuple[int, int]:
    """'C4' -> (2, 3): zero-based column and row."""
    return COLUMNS.index(code[0]), int(code[1:]) - 1


def _code(column: int, row: int) -> str:
    return f"{COLUMNS[column]}{row + 1}"


def _neighbours(code: str) -> list[str]:
    column, row = _position(code)
    candidates = [(column + 1, row), (column, row + 1), (column - 1, row), (column, row - 1)]
    return [_code(c, r) for c, r in candidates if 0 <= c < len(COLUMNS) and 0 <= r < len(ROWS)]


def _direct_route(target: str) -> list[str]:
    """Along row 1 to the target's column, then down that column."""
    column, row = _position(target)
    return [_code(c, 0) for c in range(column + 1)] + [_code(column, r) for r in range(1, row + 1)]


def shortest_route(target: str, occupied: Iterable[str]) -> Route:
    """Shortest route from A1 to `target` that avoids the `occupied` locations.

    The target itself never counts as blocked (on unload it holds the pallet).
    """
    blocked = set(occupied) - {target}
    came_from: dict[str, str] = {}  # cell -> the cell it was reached from
    visited = {TRANSFER_POINT_CODE}
    queue = deque([TRANSFER_POINT_CODE])

    while queue:
        current = queue.popleft()
        if current == target:
            break
        for nxt in _neighbours(current):
            if nxt in visited or nxt in blocked:
                continue
            visited.add(nxt)
            came_from[nxt] = current
            queue.append(nxt)

    # The target is walled in by occupied locations: no free route exists.
    if target not in visited:
        return Route(_direct_route(target), True)

    # Walk back from the target to A1 to recover the route.
    path = [target]
    while path[-1] != TRANSFER_POINT_CODE:
        path.append(came_from[path[-1]])
    path.reverse()
    return Route(path, False)
