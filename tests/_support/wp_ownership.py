"""A work package task file that declares ``owned_files``, for tests that drive ``move-task`` state directly.

The ``for_review`` auto-commit stages only the files a work package owns (#7876), and it reads
that ownership from the work package's task file. A test that builds ``_MoveTaskState`` by hand
must therefore say what its work package owns; a state with no task file commits nothing.
"""

from __future__ import annotations

from pathlib import Path

from specify_cli.task_utils.support import WorkPackage

__all__ = ["work_package_owning"]


def work_package_owning(directory: Path, wp_id: str, *owned_files: str, mission_slug: str = "fixture-mission") -> WorkPackage:
    """Write ``<directory>/<wp_id>.md`` declaring *owned_files* and return the ``WorkPackage`` naming it.

    Keep *directory* outside the checkout under test, so the task file is not itself a dirty path.
    """
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{wp_id}.md"
    owned = "".join(f"  - {pattern!r}\n" for pattern in owned_files) if owned_files else ""
    frontmatter = f"work_package_id: {wp_id}\ntitle: {wp_id}\ndependencies: []\nowned_files:{' []' if not owned_files else ''}\n{owned}"
    body = f"# {wp_id}\n"
    path.write_text(f"---\n{frontmatter}---\n{body}", encoding="utf-8")
    return WorkPackage(
        feature=mission_slug,
        path=path,
        current_lane="in_progress",
        relative_subpath=Path(path.name),
        frontmatter=frontmatter,
        body=body,
        padding="",
    )
