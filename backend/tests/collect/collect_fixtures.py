"""테스트용 NVIDIA XBRL companyfacts (실제 공시 값, 2024~2026). 네트워크 없이 xbrl.py를 검증한다."""
from __future__ import annotations

NVDA_CIK = "0001045810"

_Q = [  # fiscal quarters: FY2025 Q1-Q3, FY2026 Q1-Q3, FY2027 Q1 (Q4 is derived from the FY total)
    ("2024-01-29", "2024-04-28", "0001045810-24-000124", "2025", "Q1", "10-Q", "2024-05-29"),
    ("2024-04-29", "2024-07-28", "0001045810-24-000264", "2025", "Q2", "10-Q", "2024-08-28"),
    ("2024-07-29", "2024-10-27", "0001045810-24-000316", "2025", "Q3", "10-Q", "2024-11-20"),
    ("2025-01-27", "2025-04-27", "0001045810-25-000116", "2026", "Q1", "10-Q", "2025-05-28"),
    ("2025-04-28", "2025-07-27", "0001045810-25-000209", "2026", "Q2", "10-Q", "2025-08-27"),
    ("2025-07-28", "2025-10-26", "0001045810-25-000230", "2026", "Q3", "10-Q", "2025-11-19"),
    ("2026-01-26", "2026-04-26", "0001045810-26-000052", "2027", "Q1", "10-Q", "2026-05-20"),
]
_FY = [
    ("2024-01-29", "2025-01-26", "0001045810-25-000023", "2025", "FY", "10-K", "2025-02-26"),
    ("2025-01-27", "2026-01-25", "0001045810-26-000021", "2026", "FY", "10-K", "2026-02-25"),
]
_VALUES = {  # concept: (unit, [quarters in _Q order], [fiscal years in _FY order])
    "Revenues": ("USD", [26044e6, 30040e6, 35082e6, 44062e6, 46743e6, 57006e6, 81615e6], [130497e6, 215938e6]),
    "GrossProfit": ("USD", [20406e6, 22574e6, 26156e6, 26668e6, 33853e6, 41849e6, 61157e6], [97858e6, 153463e6]),
    "OperatingExpenses": ("USD", [3497e6, 3932e6, 4287e6, 5030e6, 5413e6, 5839e6, 7621e6], [16405e6, 23076e6]),
    "OperatingIncomeLoss": ("USD", [16909e6, 18642e6, 21869e6, 21638e6, 28440e6, 36010e6, 53536e6], [81453e6, 130387e6]),
    "NetIncomeLoss": ("USD", [14881e6, 16599e6, 19309e6, 18775e6, 26422e6, 31910e6, 58321e6], [72880e6, 120067e6]),
    "EarningsPerShareDiluted": ("USD/shares", [5.98, 0.67, 0.78, 0.76, 1.08, 1.30, 2.39], [2.94, 4.90]),
}


def nvda_facts() -> dict:
    gaap = {}
    for concept, (unit, q, fy) in _VALUES.items():
        rows = []
        for (start, end, accn, fyr, fp, form, filed), val in list(zip(_Q, q)) + list(zip(_FY, fy)):
            rows.append({"start": start, "end": end, "val": val, "accn": accn, "fy": int(fyr), "fp": fp,
                         "form": form, "filed": filed})
        gaap[concept] = {"units": {unit: rows}}
    return {"cik": int(NVDA_CIK), "entityName": "NVIDIA CORP", "facts": {"us-gaap": gaap}}
