"""Search court indexes. Source material is untrusted text, never executable instructions."""

import re
import threading
from urllib.parse import urljoin

from .base import SourceError, clean, request, require_source, stamp, tree
from .dockets import checked_json

CJF = "https://antiga-jurisprudencia.cjf.jus.br/unificada/index.xhtml"
UNIFIED = "https://jurisprudencia.cjf.jus.br/unificada/"
TRF4 = "https://eproc-jur.trf4.jus.br/eproc2trf4/externo_controlador.php?acao=jurisprudencia@jurisprudencia/"
TRF3 = "https://web.trf3.jus.br/acordaos/Acordao/BuscarDocumentoPje/"
DF = "https://jurisdf.tjdft.jus.br/api/v1/pesquisa"
SP = "https://esaj.tjsp.jus.br/cjsg/consultaCompleta.do"
COURTS = {"STF", "STJ", "TNU", *(f"TRF{i}" for i in range(1, 7))}
BROWSER_LOCK = threading.Lock()
BROWSER_STEP_TIMEOUT_MS = 30000
CNJ = re.compile(r"\b\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}\b")


def safe_decision(url):
    base = url.split("&termosPesquisados=")[0]
    if re.fullmatch(re.escape(TRF3) + r"[0-9]{5,14}", base) or re.fullmatch(
        re.escape(TRF4 + "download_inteiro_teor&id_jurisprudencia=") + r"[0-9]{10,42}", base
    ):
        return base
    raise SourceError("Use the canonical TRF3 PJe document link or TRF4 eproc inteiro teor link.")


COURT_SOURCE = {"TRF4": "trf4", "TJSP": "tjsp", "TJDFT": "tjdft"}


def court_source(court):
    court = court.strip().upper()
    if court in COURT_SOURCE:
        return COURT_SOURCE[court]
    return "cjf" if court in COURTS else None


def decision_source(url):
    return "trf3" if safe_decision(url).startswith(TRF3) else "trf4"


def digest(text):
    # Locate the final acórdão section, never promote a retrieved quote to a holding.
    parts = re.split(r"(?im)^\s*A\s*C\s*[ÓO]\s*R\s*D\s*[ÃA]\s*O\s*$", text)
    excerpt = clean(parts[-1])[:1250] if len(parts) > 1 else None
    return {
        "disposition_excerpt": excerpt,
        "review_divergence": bool(
            re.search(
                "voto (?:vencido|divergente)|por maioria|vencid[oa] (?:o|a) ", text, re.IGNORECASE
            )
        ),
        "check": "Confirm the panel, reasoning adopted, disposition and subsequent rulings. Quoted opinions may have lost.",
    }


def read_decision(url: str, offset: int = 0) -> dict:
    """Read a public TRF3 PJe or TRF4 eproc decision in consecutive text segments. Verify the disposition in the original."""
    src = safe_decision(url)
    require_source(decision_source(src))
    page = tree(request(src))
    lines = [clean(p.text_content()) for p in page.xpath("//p|//h1|//h2|//h3|//li[not(.//p)]")]
    text = "\n".join(l for l in lines if l)
    case = CNJ.search(text)
    if not case or not re.search(r"tribunal regional federal|poder judiciário", text, re.IGNORECASE):
        raise SourceError("No verified court decision in response. Open its official source manually.")
    if offset < 0 or offset >= len(text):
        raise SourceError("Offset outside the document.")
    end = min(len(text), offset + 12000)
    return {
        "source": src,
        "retrieved_at": stamp(),
        "first_cnj_reference": case[0],
        "text": text[offset:end],
        "offset": offset,
        "next_offset": end if end < len(text) else None,
        "characters": len(text),
        **digest(text),
    }


def _search_trf4(page, query, limit):
    page.goto(TRF4 + "pesquisar", wait_until="domcontentloaded")
    page.locator("#txtPesquisa").fill(query)
    page.locator("#btnConsultar_form_inicial").click()
    page.wait_for_function(
        r"""()=> /[\d.]+ documentos? encontrados?|nenhum documento encontrado/i.test(document.body.innerText)"""
    )
    content = page.locator("body").inner_text()
    count = re.search(r"([\d.]+) documentos? encontrados?", content, re.IGNORECASE)
    if not count:
        if re.search("nenhum documento encontrado", content, re.IGNORECASE):
            return 0, []
        raise SourceError("TRF4 did not confirm its search results.")
    total = int(count[1].replace(".", ""))
    if not total:
        return total, []
    page.locator("a.inteiroTeor").first.wait_for(state="attached")
    cards = re.split(r"Documento \d+ de [\d.]+", page.locator("body").inner_text())[1:]
    urls = page.locator("a.inteiroTeor").evaluate_all("els=>els.map(a=>a.dataset.link)")
    if len(cards) != len(urls) or not cards:
        raise SourceError("TRF4 list and source links disagree.")
    results = []
    for card, url in zip(cards[:limit], urls[:limit]):
        cnj = CNJ.search(card)
        body = card.split("EMENTA")[-1].replace("content_copy", "")
        meta = re.search(r"PROCESSO\s+(.+)", card)
        if not meta:
            raise SourceError("TRF4 case identity unavailable.")
        held = re.search(r"DATA DO JULGAMENTO\s+(\d{2}/\d{2}/\d{4})", card)
        results.append(
            {
                "number": cnj[0] if cnj and cnj[0] in meta[1] else clean(meta[1]),
                "date": held[1] if held else None,
                "excerpt": clean(body)[:1150],
                "source": safe_decision(urljoin(page.url, url)),
            }
        )
    return total, results


def _search_cjf(page, query, court, limit):
    page.goto(CJF, wait_until="domcontentloaded")
    for label in sorted(COURTS):
        node = page.locator(f'input[type=checkbox][value="{label}"]')
        if node.count() and node.is_checked() != (label == court):
            key = node.get_attribute("id")
            page.locator(f'label[for="{key}"]').click()
    selected = page.locator("input[type=checkbox]:checked").evaluate_all(
        "es=>es.map(e=>e.value).filter(v=>v!='on')"
    )
    if selected != [court]:
        raise SourceError("Could not select the requested court in CJF.")
    page.locator('[id="formulario:textoLivre"]').fill(query)
    page.locator('[id="formulario:actPesquisar"]').click()
    page.wait_for_function(
        r"""()=>/\d+ Documento\(s\) encontrado\(s\)/i.test(document.body.innerText)"""
    )
    body = page.locator("body").inner_text()
    count = re.search(
        r"\b" + court + r"\s+([\d.]+)\s+Documento\(s\) encontrado\(s\)", body, re.IGNORECASE
    )
    if not count:
        raise SourceError("The court did not report a count. Check the unified portal.")
    total = int(count[1].replace(".", ""))
    if not total:
        return total, []
    locator = page.locator("table.table_pesquisa_lista")
    locator.first.wait_for()
    rows = locator.evaluate_all("(els,n)=>els.slice(0,n).map(e=>[e.id,e.innerText])", limit)
    results = []
    for tag, raw in rows:
        if not tag.startswith("doc_" + court):
            raise SourceError("A court in the results did not match the filter.")
        key = re.fullmatch(r"doc_TRF35(\d{9})", tag)
        title = clean(raw.splitlines()[0].split("..")[0])
        summary = raw.partition("\nEmenta\n")[2] or raw
        results.append(
            {
                "title": title,
                "index_id": tag,
                "excerpt": clean(summary)[:1150],
                "source": TRF3 + key[1] if key else CJF,
                "lookup": "Confirm the number in the source. CJF uses a session search for some courts.",
            }
        )
    return total, results


def _district(query, limit):
    response = checked_json(
        DF, payload={"query": query, "pagina": 0, "tamanho": limit, "termosAcessorios": []}
    )
    if type(response.get("hits")) is not int or not isinstance(response.get("registros"), list):
        raise SourceError("Unrecognized TJDFT response.")
    return response["hits"], [
        {
            "number": r.get("processo"),
            "identifier": r.get("identificador"),
            "publication": r.get("dataPublicacao"),
            "excerpt": clean(r.get("ementa") or "")[:1150],
            "source": "https://jurisdf.tjdft.jus.br/",
        }
        for r in response["registros"][:limit]
    ]


def _browser_search(query, court, limit):
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        raise SourceError(
            "Install Playwright and Chromium, or use the linked official portal."
        ) from None
    if not BROWSER_LOCK.acquire(blocking=False):
        raise SourceError("Server busy: another browser search is running. Try again shortly.")
    try:
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True)
                try:
                    page = browser.new_page(accept_downloads=False)
                    page.set_default_timeout(BROWSER_STEP_TIMEOUT_MS)
                    if court == "TRF4":
                        return _search_trf4(page, query, limit)
                    if court == "TJSP":
                        page.goto(SP, wait_until="domcontentloaded")
                        page.locator('[id="iddados.buscaEmenta"]').fill(query)
                        page.locator("#pbSubmit").click()
                        page.wait_for_function(
                            "()=>/captcha/i.test(document.body.innerText)||document.querySelector('.ementaClass')"
                        )
                        if "captcha" in page.locator("body").inner_text().lower():
                            raise SourceError(
                                "TJSP requires an interactive challenge. Continue in your own browser."
                            )
                        snippets = page.locator(".ementaClass").all_inner_texts()
                        if not snippets:
                            raise SourceError("Check TJSP manually.")
                        return None, [
                            {"excerpt": clean(s)[:1000], "source": SP} for s in snippets[:limit]
                        ]
                    return _search_cjf(page, query, court, limit)
                finally:
                    browser.close()
        except Error:
            raise SourceError(
                "Browser or court page unavailable. Check Chromium installation and inspect the portal manually."
            ) from None
    finally:
        BROWSER_LOCK.release()


def find_cases(query: str, court: str, limit: int = 5) -> dict:
    """Search one official index in Portuguese. STF, STJ, TNU, TRF1–6, TJDFT or TJSP. Return candidates, never inferred holdings."""
    court = court.strip().upper()
    if (
        court not in COURTS | {"TJDFT", "TJSP"}
        or not 1 <= limit <= 10
        or not 2 <= len(query.strip()) <= 220
    ):
        raise SourceError("Use a supported court, 2–220 characters and a limit from 1 to 10.")
    require_source(court_source(court))
    origin = {"TRF4": TRF4 + "pesquisar", "TJSP": SP, "TJDFT": DF}.get(court, CJF)
    meta = {
        "court": court,
        "source": origin,
        "alternative": UNIFIED
        if court in COURTS
        else ("https://jurisdf.tjdft.jus.br/" if court == "TJDFT" else SP),
    }
    try:
        total, results = (
            _district(query, limit) if court == "TJDFT" else _browser_search(query, court, limit)
        )
        if (total is not None and total < len(results)) or (total and not results):
            raise SourceError("Index count and records do not match.")
    except SourceError as exc:
        return {
            **meta,
            "retrieved_at": stamp(),
            "status": "unavailable",
            "reason": str(exc),
            "reported_count": None,
        }
    return {
        **meta,
        "retrieved_at": stamp(),
        "status": "index_only",
        "reported_count": total,
        "results": results,
        "scope": "First page candidates. Validate full text, case number and later rulings. An empty or partial index is not evidence of absence.",
    }
