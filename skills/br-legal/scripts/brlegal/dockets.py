"""Public records. Never infer service from publication or index timestamps."""

import json
import os
import re
from urllib.parse import urlsplit

from .base import SourceError, clean, request, require_source, stamp, tree

DJEN = "https://comunicaapi.pje.jus.br/api/v1/comunicacao"
WIKI = "https://datajud-wiki.cnj.jus.br/api-publica/"
DJ = "https://api-publica.datajud.cnj.jus.br/api_publica_"
STATES = [
    "AC",
    "AL",
    "AP",
    "AM",
    "BA",
    "CE",
    "DF",
    "ES",
    "GO",
    "MA",
    "MT",
    "MS",
    "MG",
    "PA",
    "PB",
    "PR",
    "PE",
    "PI",
    "RJ",
    "RN",
    "RS",
    "RO",
    "RR",
    "SC",
    "SE",
    "SP",
    "TO",
]


def validate_case(number, court):
    if not isinstance(number, str) or not re.fullmatch(
        r"(?:[0-9]{20}|[0-9]{7}-[0-9]{2}\.[0-9]{4}\.[1-9]\.[0-9]{2}\.[0-9]{4})", number
    ):
        raise SourceError("Expected one complete CNJ number.")
    n = re.sub("[.-]", "", number)
    if int(n[:7] + n[9:] + n[7:9]) % 97 != 1:
        raise SourceError("Invalid CNJ check digits.")
    court = court.upper()
    if not re.fullmatch(
        r"(?:STJ|TST|STM|TSE|STF|TRF[1-6]|TRT(?:[1-9]|1\d|2[0-4])|TJ(?:DFT|[A-Z]{2})|TRE[A-Z]{2})",
        court,
    ):
        raise SourceError("Unsupported tribunal acronym.")
    branch, region = n[13], int(n[14:16])
    if court.startswith(("TRF", "TRT")) and (branch, region) != (
        "4" if court.startswith("TRF") else "5",
        int(court[3:]),
    ):
        raise SourceError("Wrong regional court for the case number. Check the originating docket.")
    if court.startswith(("TJ", "TRE")):
        expected = "TJ" if branch == "8" else "TRE" if branch == "6" else ""
        state = STATES[region - 1] if 1 <= region <= len(STATES) else ""
        if (
            not state
            or not expected
            or court != expected + ("DFT" if branch == "8" and state == "DF" else state)
        ):
            raise SourceError("Wrong state court for the case number.")
    return n, court


def checked_json(url, **kwargs):
    try:
        data = json.loads(request(url, **kwargs))
    except (ValueError, UnicodeError) as err:
        if isinstance(err, SourceError):
            raise
        raise SourceError("Invalid JSON response. No records inferred.") from None
    if not isinstance(data, dict):
        raise SourceError("Unexpected service response.")
    return data


def public_link(url):
    if (
        isinstance(url, str)
        and url.startswith("https://")
        and (urlsplit(url).hostname or "").endswith(".jus.br")
    ):
        return url
    return None


def collect_notices(fetch, n, court, limit=5, include_text=False):
    expected = None
    records = {}
    stable = True
    for page in range(1, limit + 1):
        data = fetch(page)
        count = data.get("count")
        rows = data.get("items")
        if (
            data.get("status") != "success"
            or type(count) is not int
            or count < 0
            or not isinstance(rows, list)
        ):
            raise SourceError("DJEN response is incomplete. Do not infer an empty docket.")
        if expected is None:
            expected = count
        if expected != count:
            stable = False
        previous = len(records)
        for row in rows:
            if (
                not isinstance(row, dict)
                or row.get("numero_processo") != n
                or row.get("siglaTribunal") != court
            ):
                raise SourceError("DJEN returned another case or tribunal.")
            ident = row.get("id")
            if (
                type(ident) is not int
                or type(row.get("ativo")) is not bool
                or not row.get("data_disponibilizacao")
            ):
                raise SourceError("Unrecognized DJEN record.")
            if ident in records:
                stable = False
            record = {
                "id": ident,
                "available": row["data_disponibilizacao"],
                "type": row.get("tipoComunicacao"),
                "document": row.get("tipoDocumento"),
                "status": row.get("status"),
                "cancelled_at": row.get("data_cancelamento"),
                "active": row["ativo"]
                and not row.get("data_cancelamento")
                and not row.get("motivo_cancelamento"),
                "link": public_link(row.get("link")),
            }
            if include_text:
                raw = row.get("texto")
                record["text"] = clean(tree(raw).text_content()) if raw else None
            records[ident] = record
        if len(records) >= count or len(records) == previous or not stable:
            break
    complete = bool(stable and len(records) == expected and expected < 10000)
    return {
        "items": list(records.values()),
        "reported_count": expected,
        "complete": complete,
        "scope": "Public notices only. Availability does not establish personal service or receipt.",
        "warning": None if complete else "Partial or changing DJEN results. Do not infer absence.",
    }


def djen(number: str, court: str, max_pages: int = 5, include_text: bool = False) -> dict:
    """Read public DJEN notices by complete CNJ number and court. Text is opt-in and can contain personal information."""
    n, court = validate_case(number, court)
    if not 1 <= max_pages <= 10:
        raise SourceError("max_pages must be between 1 and 10.")
    require_source("djen")

    def fetch(page):
        return checked_json(
            DJEN,
            params={"numeroProcesso": n, "siglaTribunal": court, "pagina": page, "itensPorPagina": 100},
        )

    result = collect_notices(fetch, n, court, max_pages, include_text)
    return {
        **result,
        "court": court,
        "source": DJEN,
        "portal": "https://comunica.pje.jus.br/",
        "retrieved_at": stamp(),
    }


def extract_events(data, n, court):
    container = data.get("hits", {})
    if (
        not isinstance(container, dict)
        or data.get("timed_out") is not False
        or data.get("_shards", {}).get("failed") != 0
        or not isinstance(container.get("hits"), list)
    ):
        raise SourceError("Incomplete DataJud search.")
    total = container.get("total", {})
    if not isinstance(total, dict) or type(total.get("value")) is not int:
        raise SourceError("Missing DataJud record count.")
    records = []
    for hit in container["hits"]:
        row = hit.get("_source", {})
        if row.get("numeroProcesso") != n or row.get("tribunal") != court:
            raise SourceError("Unexpected DataJud court or case.")
        if row.get("nivelSigilo") not in (0, "0"):
            raise SourceError("This tool only returns public records.")
        if not isinstance(row.get("movimentos"), list) or not row.get("dataHoraUltimaAtualizacao"):
            raise SourceError("Missing DataJud movements or update time.")
        events = []
        for event in row["movimentos"]:
            if not event.get("dataHora") or event.get("codigo") is None:
                raise SourceError("Incomplete movement record.")
            events.append({key: event.get(key) for key in ("dataHora", "codigo", "nome")})
        records.append(
            {
                "degree": row.get("grau"),
                "updated": row["dataHoraUltimaAtualizacao"],
                "events": sorted(events, key=lambda e: e["dataHora"]),
            }
        )
    return {
        "records": records,
        "complete": total["relation"] == "eq" and total["value"] == len(records),
        "scope": "Index coverage only. Updates can lag. Confirm documents, receipt and deadlines at the court.",
    }


def public_access_key(document):
    source = clean(" ".join(tree(document).itertext()))
    keys = set(re.findall(r"APIKey\s+([a-zA-Z0-9_+/-]{18,}={0,2})(?=\s|$)", source))
    if len(keys) != 1:
        raise SourceError("Check CNJ's DataJud access page. No unambiguous public key.")
    return keys.pop()


def datajud(number: str, court: str) -> dict:
    """Read public DataJud metadata and movements, separately for each degree. This is not a live court docket."""
    n, court = validate_case(number, court)
    if court == "STF" or court.startswith("TRE"):
        raise SourceError(
            "Use the court portal. This DataJud adapter does not cover the requested tribunal."
        )
    require_source("datajud")
    key = os.getenv("DATAJUD_API_KEY")
    if not key:
        key = public_access_key(request(WIKI + "acesso/"))
    if not re.fullmatch(r"[a-zA-Z0-9_+/=-]{18,}", key):
        raise SourceError("Invalid DataJud configuration.")
    url = DJ + court.lower() + "/_search"
    response = checked_json(
        url,
        headers={"Authorization": "APIKey " + key},
        payload={
            "size": 100,
            "track_total_hits": True,
            "query": {"match": {"numeroProcesso": n}},
            "_source": [
                "numeroProcesso",
                "tribunal",
                "grau",
                "nivelSigilo",
                "dataHoraUltimaAtualizacao",
                "movimentos.codigo",
                "movimentos.dataHora",
                "movimentos.nome",
            ],
        },
    )
    return {
        **extract_events(response, n, court),
        "source": url,
        "retrieved_at": stamp(),
        "court": court,
        "portal": "https://www.jus.br/",
    }
