"""Git-based analysis utilities for code churn, hotspot detection, and historical trends."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any


class GitAnalyzer:
    """Analyzes git history for code churn, hotspots, and trend data."""

    def __init__(self, repo_path: str | Path | None = None):
        self.repo_path = Path(repo_path) if repo_path else Path.cwd()
        self._available: bool | None = None

    @property
    def available(self) -> bool:
        """Check if git is available and we're in a repo."""
        if self._available is None:
            try:
                import git

                self._repo = git.Repo(self.repo_path, search_parent_directories=True)
                self._available = True
            except Exception:
                self._available = False
        return self._available

    def get_changes_by_file(
        self, months: int = 6, max_files: int = 50
    ) -> dict[str, dict[str, Any]]:
        """Get change frequency for files in the repository.

        Returns a dict mapping file paths to their change metrics.
        """
        if not self.available:
            return {}

        result: dict[str, dict[str, Any]] = {}
        try:
            import git

            repo = git.Repo(self.repo_path, search_parent_directories=True)
            # Get commits from the last N months
            since_date = f"{months} months ago"

            file_changes: dict[str, int] = defaultdict(int)
            for commit in repo.iter_commits(since=since_date):
                try:
                    for diff_obj in commit.diff(
                        commit.parents[0] if commit.parents else None
                    ):
                        if diff_obj.a_path:
                            path = diff_obj.a_path
                            file_changes[path] += 1
                except Exception:
                    continue

            # Sort by frequency and take top N
            sorted_files = sorted(
                file_changes.items(), key=lambda x: x[1], reverse=True
            )
            for file_path, count in sorted_files[:max_files]:
                result[file_path] = {
                    "changes": count,
                    "is_hotspot": count > 10,
                    "change_frequency": (
                        "high" if count > 10 else "medium" if count > 5 else "low"
                    ),
                }

        except ImportError:
            pass
        except Exception:
            pass

        return result

    def get_blame_metrics(self, file_path: str | Path) -> dict[str, Any]:
        """Get git blame metrics for a single file.

        Returns contributor count and last modification info.
        """
        if not self.available:
            return {}

        try:
            import git

            repo = git.Repo(self.repo_path, search_parent_directories=True)
            rel_path = str(file_path)

            contributors: set[str] = set()
            blame_entries = repo.blame("HEAD", rel_path)
            if blame_entries:
                for _commit, _lines in blame_entries:
                    contributors.add(
                        _commit.author.name if _commit.author else "unknown"
                    )

            # Get last commit for the file
            commits = list(repo.iter_commits(paths=rel_path, max_count=1))
            last_modified = (
                commits[0].committed_datetime.isoformat() if commits else None
            )

            return {
                "contributors": len(contributors),
                "contributor_names": sorted(contributors),
                "last_modified": last_modified,
                "single_owner": len(contributors) == 1,
            }

        except ImportError:
            return {}
        except Exception:
            return {}

    def get_changed_files(self, scope: str = "staged") -> list[str]:
        """Get paths of changed files from the working tree or index.

        Args:
            scope: One of 'staged' (cached/index), 'unstaged' (working tree),
                or 'all' (union of both).

        Returns:
            List of relative file paths that are changed.
        """
        if not self.available:
            return []

        try:
            import git

            repo = git.Repo(self.repo_path, search_parent_directories=True)
            changed: set[str] = set()

            if scope in ("staged", "all"):
                diff_index = repo.index.diff("HEAD")
                for d in diff_index:
                    if d.a_path:
                        changed.add(d.a_path)
                    if d.b_path:
                        changed.add(d.b_path)

            if scope in ("unstaged", "all"):
                diff_working = repo.index.diff(None)
                for d in diff_working:
                    if d.a_path:
                        changed.add(d.a_path)
                    if d.b_path:
                        changed.add(d.b_path)

                # Also include untracked files that match source extensions
                for item in repo.untracked_files:
                    changed.add(item)

            return sorted(changed)

        except ImportError:
            return []
        except Exception:
            return []

    def get_historical_debt_trends(self) -> list[dict[str, Any]]:
        """Try to estimate historical debt trends from commit patterns.

        Returns a list of quarterly snapshots.
        """
        if not self.available:
            return []

        try:
            import git
            from datetime import datetime, timedelta

            repo = git.Repo(self.repo_path, search_parent_directories=True)
            trends = []

            # Look back 4 quarters
            for quarter_offset in range(4, 0, -1):
                end_date = datetime.now() - timedelta(days=90 * (quarter_offset - 1))
                start_date = end_date - timedelta(days=90)

                # Count commits and file touches in this quarter
                commit_count = 0
                touched_files: set[str] = set()
                for commit in repo.iter_commits(
                    since=start_date.isoformat(), until=end_date.isoformat()
                ):
                    commit_count += 1
                    try:
                        for diff_obj in commit.diff(
                            commit.parents[0] if commit.parents else None
                        ):
                            if diff_obj.a_path:
                                touched_files.add(diff_obj.a_path)
                    except Exception:
                        pass

                quarter_label = f"{start_date.year}_Q{(start_date.month - 1) // 3 + 1}"
                trends.append(
                    {
                        "quarter": quarter_label,
                        "commits": commit_count,
                        "files_touched": len(touched_files),
                        "churn_rate": commit_count / max(len(touched_files), 1),
                    }
                )

            return trends

        except ImportError:
            return []
        except Exception:
            return []
