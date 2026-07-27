from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .state import RunState, RunStatus, load_state


class RunLookupError(ValueError):
    pass


@dataclass(frozen=True)
class RunRecord:
    run_dir: Path
    state: RunState


def diagnostic_run_root(workflow_root: Path) -> Path:
    return workflow_root / "configs" / "runs"


def resolve_run_reference(reference: str | Path, run_root: Path) -> Path:
    """Resolve a complete run directory or a run_id within one explicit root."""
    candidate = Path(reference)
    if candidate.exists():
        run_dir = candidate.resolve()
    else:
        if candidate.name != str(reference) or candidate.name in {".", ".."}:
            raise RunLookupError(f"run reference is not a directory or run_id: {reference}")
        run_dir = (run_root.resolve() / candidate.name).resolve()
    state_path = run_dir / "state.json"
    if not state_path.is_file():
        raise RunLookupError(f"run state was not found: {state_path}")
    return run_dir


def list_runs(run_root: Path) -> list[RunRecord]:
    """List only immediate, state-bearing run directories in the supplied root."""
    if not run_root.exists():
        return []
    records: list[RunRecord] = []
    for child in run_root.iterdir():
        if child.is_dir() and (child / "state.json").is_file():
            records.append(RunRecord(child.resolve(), load_state(child / "state.json")))
    return sorted(records, key=lambda record: record.state.created_at, reverse=True)


def find_accepted_duplicate(
    run_root: Path,
    config_hash: str,
    source_hashes: dict[str, str],
) -> RunRecord | None:
    for record in list_runs(run_root):
        if (
            record.state.status in {
                RunStatus.ACCEPTED,
                RunStatus.PHYSICS_VALID_NO_REFERENCE,
            }
            and record.state.config_hash == config_hash
            and record.state.source_hashes == source_hashes
        ):
            return record
    return None
