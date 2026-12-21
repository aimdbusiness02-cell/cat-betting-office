"""Match team display names across providers by mascot (unique in the NBA).
'Los Angeles Clippers' and 'LA Clippers' both -> 'clippers'; 'Hornets' != 'Nets'."""
from __future__ import annotations


def mascot(name: str) -> str:
    n = (name or "").strip().lower()
    if n.endswith("trail blazers"):
        return "trail blazers"
    return n.split()[-1] if n else ""


def build_index(teams: list[tuple[str, str]]) -> dict[str, str]:
    """teams: (team_id, full_name). Raises if two teams share a mascot (would make matching unsafe)."""
    idx: dict[str, str] = {}
    for tid, name in teams:
        m = mascot(name)
        if m in idx:
            raise ValueError(f"duplicate mascot {m!r}")
        idx[m] = tid
    return idx


def lookup(index: dict[str, str], display_name: str) -> str | None:
    return index.get(mascot(display_name))
