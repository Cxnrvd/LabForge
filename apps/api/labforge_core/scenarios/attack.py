"""Which ATT&CK tactic a technique id belongs to, for the scenario cards' tactic strip.

Tactic ids match the web app's (recon, initial, exec, persist, ...). Sub-techniques use their
parent's tactic. An id that is not listed has no tactic: the card simply leaves it out.
"""

from __future__ import annotations

_TACTIC_OF: dict[str, str] = {
    "T1595": "recon", "T1592": "recon", "T1590": "recon", "T1589": "recon",
    "T1190": "initial", "T1566": "initial", "T1078": "initial", "T1133": "initial", "T1189": "initial",
    "T1059": "exec", "T1204": "exec", "T1047": "exec", "T1203": "exec",
    "T1053": "persist", "T1098": "persist", "T1136": "persist", "T1547": "persist", "T1505": "persist",
    "T1543": "persist",
    "T1068": "privesc", "T1548": "privesc", "T1134": "privesc",
    "T1070": "evasion", "T1564": "evasion", "T1562": "evasion", "T1027": "evasion", "T1055": "evasion",
    "T1003": "cred", "T1110": "cred", "T1558": "cred", "T1552": "cred",
    "T1082": "disc", "T1083": "disc", "T1033": "disc", "T1057": "disc", "T1087": "disc", "T1046": "disc", "T1018": "disc",
    "T1021": "lateral", "T1570": "lateral",
    "T1005": "collect", "T1560": "collect", "T1039": "collect", "T1114": "collect",
    "T1071": "c2", "T1105": "c2", "T1090": "c2",
    "T1048": "exfil", "T1041": "exfil", "T1567": "exfil",
    "T1486": "impact", "T1490": "impact", "T1485": "impact", "T1489": "impact",
}


def tactic_of(technique: str | None) -> str | None:
    """The tactic id for a technique like T1059.004, or None when it is not known."""
    if not technique:
        return None
    return _TACTIC_OF.get(technique.split(".", 1)[0])
