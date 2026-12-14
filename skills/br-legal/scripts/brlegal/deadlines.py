"""CPC business days, with explicit calendar coverage and event type."""

import re
from datetime import date, timedelta

from .base import SourceError, clean, request, require_source, stamp, tree
from .laws import resolve

TRF4 = "https://www.trf4.jus.br/trf4/controlador.php?acao=calendario_feriados_listar&selOrgao=1&ano="
MONTHS = [
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
]
ONE = timedelta(days=1)


def trf4_dates(raw, year):
    page = tree(raw)
    for field, value in [("selOrgao", "TRF4"), ("ano", str(year))]:
        selected = page.xpath("//select[@name=$n]/option[@selected]", n=field)
        if len(selected) != 1 or clean(selected[0].text_content()) != value:
            raise SourceError("The official court or calendar year does not match.")
    result = {}
    rows = page.xpath("//table[.//tr/*[normalize-space(.)='FERIADO']]//tr")
    for row in rows:
        cells = [clean(n.text_content()) for n in row.xpath("./td|./th")]
        if not cells or cells[0].upper() == "MÊS":
            continue
        if len(cells) < 3 or cells[0].lower() not in MONTHS:
            raise SourceError("Inspect the court calendar format before counting.")
        month = MONTHS.index(cells[0].lower()) + 1
        m = re.fullmatch(r"(\d{1,2})º?(?:\s+a\s+(\d{1,2}))?", cells[1])
        if not m or int(m[1]) > int(m[2] or m[1]):
            raise SourceError("Unrecognized court calendar range.")
        for day in range(int(m[1]), int(m[2] or m[1]) + 1):
            result[date(year, month, day).isoformat()] = cells[2]
    if not {f"{year}-01-01", f"{year}-12-31"}.issubset(result):
        raise SourceError("Calendar missing or incomplete. Verify the annual court schedule.")
    return result


def court_calendar(year: int) -> dict:
    """Fetch the TRF4 appellate calendar, excluding local first-instance courts. Verify exceptional acts separately."""
    if not 1900 <= year <= 9998:
        raise SourceError("Calendar year outside supported range.")
    require_source("trf4")
    url = TRF4 + str(year)
    days = trf4_dates(request(url), year)
    return {
        "court": "TRF4",
        "years": [year],
        "sources": [url],
        "closures": sorted(days),
        "suspensions": [],
        "boundary_only": [],
        "labels": days,
        "retrieved_at": stamp(),
        "scope": "TRF4 appellate court only. Add exceptional suspensions, partial days and system outages separately.",
    }


def as_date(s):
    if not isinstance(s, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        raise SourceError("Dates must be YYYY-MM-DD.")
    try:
        return date.fromisoformat(s)
    except ValueError:
        raise SourceError("Invalid civil date.") from None


def calculate(start: str, days: int, event: str, calendar: dict) -> dict:
    """Count CPC procedural business days. Event: available (DJEN disponibilização), published, or trigger (confirmed legal start, excluded). Mandatory calendar keys: court, sources (https court URLs), years (integer[]), closures, suspensions, boundary_only (ISO date arrays). Include all exceptional orders. Never use for substantive or administrative periods."""
    if (
        type(days) is not int
        or not 1 <= days <= 1000
        or event not in ("available", "published", "trigger")
    ):
        raise SourceError(
            "Provide a positive procedural period up to 1000 days and an explicit event type."
        )
    if (
        not isinstance(calendar, dict)
        or not isinstance(calendar.get("court"), str)
        or not calendar["court"].strip()
    ):
        raise SourceError("Name the court and venue.")
    for key in ["closures", "suspensions", "boundary_only", "years", "sources"]:
        if not isinstance(calendar.get(key), list):
            raise SourceError("Missing calendar list: " + key)
    if not calendar["sources"] or not all(
        isinstance(s, str) and re.fullmatch(r"https://[a-zA-Z0-9.-]+\.jus\.br/[^ \n]*", s)
        for s in calendar["sources"]
    ):
        raise SourceError("Cite the official .jus.br calendar URL for the court and venue.")
    if not all(type(y) is int and 1900 <= y <= 9998 for y in calendar["years"]):
        raise SourceError("Invalid calendar year.")

    def require_year(d):
        if d.year not in calendar["years"]:
            raise SourceError(f"Missing verified court calendar for {d.year}.")
        return d

    closed, suspended, partial = [
        {require_year(as_date(s)) for s in calendar[k]}
        for k in ("closures", "suspensions", "boundary_only")
    ]

    def excluded(d, phase):
        if d.weekday() >= 5:
            return "weekend"
        if d in closed:
            return "closed"
        if phase != "publication":
            if (d.month == 12 and d.day >= 20) or (d.month == 1 and d.day <= 20):
                return "CPC art. 220"
            if d in suspended:
                return "court suspension"
            if phase in ("start", "end") and d in partial:
                return "CPC art. 224 § 1"
        return None

    skipped = []

    def following(d, phase):
        while True:
            d = require_year(d + ONE)
            reason = excluded(d, phase)
            if not reason:
                return d
            skipped.append({"date": d.isoformat(), "reason": reason, "phase": phase})

    d = require_year(as_date(start))
    if event == "published" and excluded(d, "publication"):
        raise SourceError("A court closure is not a valid DJEN publication date. Check the event.")
    if event == "available":
        d = following(d, "publication")
    if event == "trigger" and (excluded(d, "publication") or d in partial):
        raise SourceError("Provide the legally adjusted triggering date and verify the notice rule.")
    publication = d.isoformat() if event != "trigger" else None
    counted = []
    for i in range(days):
        phase = "start" if i == 0 else "end" if i == days - 1 else "interior"
        d = following(d, phase)
        counted.append(d.isoformat())
    return {
        "court": calendar["court"],
        "event": event,
        "event_date": start,
        "publication": publication,
        "first_day": counted[0],
        "due": counted[-1],
        "counted": counted,
        "skipped": skipped,
        "basis": "CPC arts. 219, 220, 224. Computed from supplied calendar and event. Confirm special rules and exceptional acts.",
        "sources": [resolve("cpc"), *calendar["sources"]],
        "calculated_at": stamp(),
    }
