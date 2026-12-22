"""Synthetic assets only. An exact serial lookup pins the manual revision."""
from datetime import date

ASSETS = {
    "CAM-1001": ("VISION-G1", "2.0", "2028-01-31"),
    "CAM-1002": ("VISION-G1", "1.0", "2025-06-30"),
    "CAM-2001": ("VISION-U2", "1.0", "2028-03-01"),
    "CAM-3001": ("VISION-G1", "3.0", None),  # Deliberate gap in documentation
}


def lookup(serial: str) -> dict | None:
    row = ASSETS.get(serial)
    if not row:
        return None
    return dict(serial=serial, model=row[0], version=row[1])


def warranty(serial: str, as_of: date | None = None) -> dict:
    row = ASSETS.get(serial)
    until = row[2] if row else None
    today = as_of or date.today()
    state = "待核实"
    if until:
        state = "在保" if date.fromisoformat(until) >= today else "已过期"
    return dict(status=state, until=until, as_of=today.isoformat())
