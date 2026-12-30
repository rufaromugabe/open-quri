"""Optional, read-only restriction on which lectures a course exposes."""

import posixpath
import re
import sqlite3
from dataclasses import dataclass, field
from uuid import UUID

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

_SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
# The catalog uses this grouping lecture for course-wide materials.
_COMMON = "common"


def parse_lecture_allowlist(value: str) -> dict[str, set[str]]:
    """Parse course:lecture-a,lecture-b;other-course:lecture-c. Empty disables it."""
    result: dict[str, set[str]] = {}
    if not value.strip():
        return result
    for part in value.split(";"):
        course, sep, lectures = part.partition(":")
        course = course.strip()
        items = {item.strip() for item in lectures.split(",") if item.strip()}
        if (
            not sep
            or not _SLUG.fullmatch(course)
            or not items
            or any(not _SLUG.fullmatch(item) for item in items)
            or course in result
        ):
            raise ValueError(
                "LECTURE_ALLOWLIST must look like course:lecture-a,lecture-b;other:lecture-c"
            )
        result[course] = items | {_COMMON}
    return result


def _uuid(value: str) -> str:
    try:
        return str(UUID(value))
    except ValueError:
        return value


@dataclass
class LectureAllowlist:
    allowed: dict[str, set[str]]
    hidden_materials: set[str] = field(default_factory=set)
    hidden_files: set[str] = field(default_factory=set)

    def hidden(self, course: str, lecture: str) -> bool:
        return course in self.allowed and lecture not in self.allowed[course]

    def blocks(self, raw_path: str) -> bool:
        path = posixpath.normpath("/" + raw_path.lstrip("/"))
        parts = path.strip("/").split("/")
        if len(parts) >= 5 and parts[:2] == ["v1", "courses"] and parts[3] == "lectures":
            return self.hidden(parts[2], parts[4])
        if len(parts) >= 4 and parts[:2] == ["static", "recordings"]:
            return self.hidden(parts[2], parts[3])
        if len(parts) >= 3 and parts[:2] == ["v1", "materials"]:
            return _uuid(parts[2]) in self.hidden_materials
        if len(parts) >= 3 and parts[:2] == ["static", "materials"]:
            return "/".join(parts[2:]) in self.hidden_files
        return False


def apply_lecture_allowlist(conn: sqlite3.Connection, value: str) -> LectureAllowlist | None:
    """Expose only allowed lectures through temporary views; the index file is not changed."""
    allowed = parse_lecture_allowlist(value)
    if not allowed:
        return None

    def condition(lecture_col: str) -> str:
        # All values were validated as lowercase slugs above.
        tests = []
        for course, lectures in allowed.items():
            quoted = ", ".join(f"'{item}'" for item in sorted(lectures))
            tests.append(f"(course_slug = '{course}' AND {lecture_col} NOT IN ({quoted}))")
        return "NOT (" + " OR ".join(tests) + ")"

    limit = LectureAllowlist(allowed=allowed)
    cols = {r[1] for r in conn.execute("PRAGMA main.table_info(materials)")}
    thumb = "thumbnail_name" if "thumbnail_name" in cols else "NULL"
    hidden_files: set[str] = set()
    visible_files: set[str] = set()
    rows = conn.execute(
        f"SELECT id, course_slug, lecture_slug, file_name, {thumb} FROM main.materials"
    ).fetchall()
    for mid, course, lecture, file_name, thumbnail in rows:
        files = {posixpath.normpath(f) for f in (file_name, thumbnail) if f}
        if limit.hidden(course, lecture):
            limit.hidden_materials.add(_uuid(str(mid)))
            hidden_files |= files
        else:
            visible_files |= files
    limit.hidden_files = hidden_files - visible_files

    conn.execute(
        f"CREATE TEMP VIEW lectures AS SELECT * FROM main.lectures WHERE {condition('slug')}"
    )
    conn.execute(
        "CREATE TEMP VIEW materials AS SELECT * FROM main.materials "
        f"WHERE {condition('lecture_slug')}"
    )
    return limit


class LectureAllowlistMiddleware:
    def __init__(self, app: ASGIApp, limit: LectureAllowlist) -> None:
        self.app = app
        self.limit = limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and self.limit.blocks(scope.get("path", "")):
            detail = "Not Found"
            parts = scope["path"].strip("/").split("/")
            if len(parts) == 3 and parts[:2] == ["v1", "materials"]:
                # Match the response for a material that does not exist.
                detail = f"Material not found: {_uuid(parts[2])}"
            response = JSONResponse(status_code=404, content={"detail": detail})
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)
