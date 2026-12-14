"""Contracts use invented fixtures, never copies of case files."""

import importlib.util
import io
import json
import sys
import threading
import time
from pathlib import Path

import httpx
import playwright.sync_api
import pytest
from brlegal import base, deadlines, dockets, laws, research
from brlegal.base import SourceError
from brlegal.deadlines import calculate, trf4_dates
from brlegal.dockets import collect_notices, extract_events, validate_case
from brlegal.laws import parse_article, resolve
from brlegal.research import digest, safe_decision


def test_exact_sections_and_versions():
    doc = """<p>Art. 1º Começo</p><p><strike>Art. 2º Antigo</strike></p>
    <p>A<a name='art2'></a>rt. 2º Texto <s>antigo</s>atual.</p>
    <p>§ 1º Ver art. 25. Continuação.</p><p>Art. 2º-A Outro.</p>
    <p>Art. 20. Mais.</p>"""
    text = parse_article(doc, "2")
    assert "Texto atual." in text and "Continuação" in text
    assert all(x not in text for x in ["Outro", "Mais", "antigo", "Antigo"])
    assert "Outro." in parse_article(doc, "2-A")
    with pytest.raises(SourceError):
        parse_article(doc, "3")


def test_no_ambiguous_or_retired_article():
    with pytest.raises(SourceError):
        parse_article("<p>Art. 3. A</p><p>Art. 3. B</p>", "3")
    with pytest.raises(SourceError):
        parse_article("<p>Art. 3. (Revogado pela Lei nº 100)</p>", "3")
    assert "texto" in parse_article("<p>Art. 1.003. texto</p>", "1003")
    con = "<p>Art. 4º " + "texto longo " * 400 + "fim.</p><p>CAPÍTULO II</p><p>Art. 5º X</p>"
    assert parse_article(con, "4").endswith("fim.")


def test_legacy_formatting_and_dash_do_not_change_article_number():
    doc = "<font><p></font><font>Art. 1º - A ordem.</font></p><p><b>Tema seguinte</b></p><p>Art. 2º - O fim.</p>"
    assert parse_article(doc, "1") == "Art. 1º - A ordem."
    assert parse_article(doc, "2") == "Art. 2º - O fim."


def test_clt_is_separate_from_promulgating_decree():
    doc = "<p>Art. 1º Decreto</p><p>CONSOLIDAÇÃO DAS LEIS DO TRABALHO</p><p>Art. 1º Consolidação</p>"
    assert parse_article(doc, "1", part="clt") == "Art. 1º Consolidação"


def test_transitional_chapter_has_its_own_numbers():
    doc = "<p>Art. 5º Regular.</p><p><a name='adct'></a>ATO DAS DISPOSIÇÕES CONSTITUCIONAIS TRANSITÓRIAS</p><p>Art. 5º. Transitório.</p>"
    assert parse_article(doc, "5", part="cf") == "Art. 5º Regular."
    assert parse_article(doc, "5", part="adct") == "Art. 5º. Transitório."


@pytest.mark.parametrize(
    "url",
    [
        "https://www.planalto.gov.br.invalid/ccivil_03/a.htm",
        "https://www.planalto.gov.br@invalid.example/ccivil_03/a.htm",
        "http://planalto.gov.br/ccivil_03/a.htm",
        "https://www.planalto.gov.br/ccivil_03/../a.htm",
    ],
)
def test_no_user_controlled_destinations(url):
    with pytest.raises(SourceError):
        resolve(url)
    with pytest.raises(SourceError):
        safe_decision(url)


def calendar(years=(2025, 2026), **extra):
    return {
        "court": "TEST",
        "sources": ["https://www.trf4.jus.br/"],
        "years": list(years),
        "closures": [],
        "suspensions": [],
        "boundary_only": [],
        **extra,
    }


def test_distinct_djen_events_and_cpc_suspension():
    cal = calendar(closures=["2026-01-22"])
    r = calculate("2025-12-19", 2, "available", cal)
    assert (r["publication"], r["first_day"], r["due"]) == ("2025-12-22", "2026-01-21", "2026-01-23")
    assert calculate("2026-02-06", 1, "published", calendar())["due"] == "2026-02-09"
    assert calculate("2026-02-06", 1, "available", calendar())["due"] == "2026-02-10"


def test_boundaries_and_calendar_coverage():
    cal = calendar(boundary_only=["2026-03-03", "2026-03-04"])
    assert calculate("2026-03-02", 1, "published", cal)["due"] == "2026-03-05"
    assert calculate("2026-02-27", 3, "published", cal)["due"] == "2026-03-05"
    assert calculate("2026-02-27", 4, "published", cal)["due"] == "2026-03-05"
    for years in [(), (2025,)]:
        with pytest.raises(SourceError):
            calculate("2025-12-19", 2, "published", calendar(years))
    with pytest.raises(SourceError):
        calculate("2026-02-01", 1, "published", calendar())
    with pytest.raises(SourceError):
        calculate("2026-02-02", 0, "published", calendar())
    with pytest.raises(SourceError):
        calculate("2026-02-02", 3, "published", calendar(closures=["2026-02-31"]))


def test_trf4_calendar_must_match_bench():
    source = """<select name='selOrgao'><option selected>JFSC</option></select>
    <select name='ano'><option selected>2026</option></select>"""
    with pytest.raises(SourceError):
        trf4_dates(source, 2026)


def fake_number():
    raw = "0000001" + "2023" + "4" + "04" + "0000"
    return raw[:7] + str(98 - int(raw + "00") % 97).zfill(2) + raw[7:]


def test_case_number_checks():
    n = fake_number()
    assert validate_case(n, "trf4") == (n, "TRF4")
    for bad, court in [(n, "TRF1"), (n[:-1] + "1", "TRF4"), ("abc" + n, "TRF4"), (n, "../etc")]:
        with pytest.raises(SourceError):
            validate_case(bad, court)


def test_published_token_stops_at_next_html_element():
    from brlegal.dockets import public_access_key

    sample = "Z" * 20 + "=="
    assert public_access_key("<p>APIKey " + sample + "</p><h2>Alternativa</h2>") == sample
    with pytest.raises(SourceError):
        public_access_key("<p>APIKey " + sample + "Tail</p>")


def test_notices_cancelled_and_incomplete():
    n = fake_number()

    def row(i):
        return {
            "id": i,
            "numero_processo": n,
            "siglaTribunal": "TRF4",
            "ativo": i != 2,
            "data_disponibilizacao": "2026-02-05",
            "texto": "<p>Pauta</p>",
            "destinatarios": [{"name": "sensitive"}],
        }

    def page(*ids):
        return {"status": "success", "count": 3, "items": [row(i) for i in ids]}

    result = collect_notices(lambda p: page(1, 2) if p == 1 else page(3), n, "TRF4")
    assert result["complete"] and len(result["items"]) == 3
    assert not result["items"][1]["active"] and "sensitive" not in str(result)
    assert not collect_notices(lambda p: page(1), n, "TRF4")["complete"]
    with pytest.raises(SourceError):
        collect_notices(lambda p: page(1), n, "TRF2")
    with pytest.raises(SourceError):
        collect_notices(lambda p: {"message": "blocked"}, n, "TRF4")


def test_datajud_respects_suppression_and_different_instances():
    n = fake_number()

    def hit(level, degree="G1"):
        return {
            "_source": {
                "numeroProcesso": n,
                "tribunal": "TRF4",
                "grau": degree,
                "nivelSigilo": level,
                "dataHoraUltimaAtualizacao": "2026-03-01T00:12:00Z",
                "movimentos": [{"dataHora": "2026-02-13T10:00:00Z", "nome": "Registro", "codigo": 2}],
            }
        }

    def response(*entries):
        return {
            "timed_out": False,
            "_shards": {"failed": 0},
            "hits": {"total": {"value": len(entries), "relation": "eq"}, "hits": list(entries)},
        }

    assert len(extract_events(response(hit(0), hit(0, "G2")), n, "TRF4")["records"]) == 2
    with pytest.raises(SourceError):
        extract_events(response(hit(1)), n, "TRF4")
    with pytest.raises(SourceError):
        extract_events(response(hit(0)), n, "TRF3")
    with pytest.raises(SourceError):
        extract_events({**response(hit(0)), "timed_out": True}, n, "TRF4")


def test_ruling_is_not_a_quotation_from_a_lower_court():
    text = "RELATÓRIO\nO pedido foi deferido na origem.\nVOTO VENCIDO\nDeferir.\nACÓRDÃO\nA Turma decidiu por maioria negar o recurso."
    result = digest(text)
    assert "negar" in result["disposition_excerpt"] and "Deferir" not in result["disposition_excerpt"]
    assert result["review_divergence"]
    assert not digest("RELATÓRIO\nO juízo decidiu deferir.")["disposition_excerpt"]


ENV = "BRLEGAL_UNAVAILABLE_SOURCES"
LABELS = {
    "planalto": "Planalto",
    "djen": "DJEN",
    "datajud": "DataJud",
    "cjf": "CJF",
    "trf3": "TRF3",
    "trf4": "TRF4",
    "tjsp": "TJSP",
    "tjdft": "TJDFT",
}
COURT_SOURCES = {
    **{court: "cjf" for court in ("STF", "STJ", "TNU", "TRF1", "TRF2", "TRF3", "TRF5", "TRF6")},
    "TRF4": "trf4",
    "TJSP": "tjsp",
    "TJDFT": "tjdft",
}
TRF3_URL = research.TRF3 + "123456789"
TRF4_URL = research.TRF4 + "download_inteiro_teor&id_jurisprudencia=4100000000123"
BROWSER_BUSY = "Server busy: another browser search is running. Try again shortly."


@pytest.fixture(autouse=True)
def every_source_available(monkeypatch):
    """Start from a host where no source is listed, whatever the shell exports."""
    monkeypatch.delenv(ENV, raising=False)


def unreachable(key):
    return (
        f"{LABELS[key]} does not accept connections from this server's location. "
        "Run br-legal locally for this source: https://github.com/illlefr4u/br-legal"
    )


@pytest.fixture
def offline(monkeypatch):
    """Any HTTP request or browser session fails the test."""

    def refuse(*args, **kwargs):
        raise AssertionError("network access")

    for module in (laws, dockets, deadlines, research):
        monkeypatch.setattr(module, "request", refuse)
    monkeypatch.setattr(research, "_browser_search", refuse)
    monkeypatch.setattr(httpx.Client, "send", refuse)
    monkeypatch.setattr(playwright.sync_api, "sync_playwright", refuse)


def test_unavailable_sources_come_from_the_environment(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    assert base.unavailable_sources() == frozenset()
    for empty in ("", " ", " , ,"):
        monkeypatch.setenv(ENV, empty)
        assert base.unavailable_sources() == frozenset()
    monkeypatch.setenv(ENV, " djen,cjf , tjdft,djen,")
    assert base.unavailable_sources() == frozenset({"djen", "cjf", "tjdft"})
    monkeypatch.setenv(ENV, ",".join(LABELS))
    assert base.unavailable_sources() == frozenset(LABELS)
    for value, key in [("djen,nope", "nope"), ("DJEN", "DJEN"), ("cjf;djen", "cjf;djen")]:
        monkeypatch.setenv(ENV, value)
        with pytest.raises(SourceError) as err:
            base.unavailable_sources()
        assert key in str(err.value) and ENV in str(err.value)


SOURCE_CALLS = [
    ("planalto", lambda: laws.read_article("cpc", "219")),
    ("djen", lambda: dockets.djen(fake_number(), "TRF4")),
    ("datajud", lambda: dockets.datajud(fake_number(), "TRF4")),
    ("trf4", lambda: deadlines.court_calendar(2026)),
    ("trf3", lambda: research.read_decision(TRF3_URL)),
    ("trf4", lambda: research.read_decision(TRF4_URL)),
]


@pytest.mark.parametrize(
    "key,call",
    SOURCE_CALLS,
    ids=["read_article", "djen", "datajud", "court_calendar", "trf3_decision", "trf4_decision"],
)
def test_listed_source_fails_at_once_without_network(monkeypatch, offline, key, call):
    monkeypatch.setenv(ENV, key)
    started = time.monotonic()
    with pytest.raises(SourceError) as err:
        call()
    assert str(err.value) == unreachable(key)
    assert time.monotonic() - started < 1


@pytest.mark.parametrize("court", sorted(COURT_SOURCES))
def test_each_court_search_needs_its_own_source(monkeypatch, offline, court):
    key = COURT_SOURCES[court]
    monkeypatch.setenv(ENV, key)
    with pytest.raises(SourceError) as err:
        research.find_cases("prazo recursal", court)
    assert str(err.value) == unreachable(key)

    def found(*args):
        return 1, [{"excerpt": "Ementa.", "source": "https://www.trf4.jus.br/"}]

    monkeypatch.setattr(research, "_browser_search", found)
    monkeypatch.setattr(research, "_district", found)
    monkeypatch.setenv(ENV, ",".join(k for k in LABELS if k != key))
    assert research.find_cases("prazo recursal", court)["status"] == "index_only"


def test_decision_source_follows_the_validated_url(monkeypatch, offline):
    page = "<p>PODER JUDICIÁRIO</p><p>Processo 0000001-23.2023.4.03.0000</p><p>Voto.</p>"
    monkeypatch.setattr(research, "request", lambda url: page.encode())
    monkeypatch.setenv(ENV, "trf4")
    assert research.read_decision(TRF3_URL)["source"] == TRF3_URL
    monkeypatch.setenv(ENV, "trf3")
    assert research.read_decision(TRF4_URL)["source"] == TRF4_URL


def test_offline_tools_ignore_unavailable_sources(monkeypatch, offline):
    monkeypatch.setenv(ENV, ",".join(LABELS))
    assert laws.procedure("civil_deadlines")["sources"]
    assert calculate("2026-02-06", 1, "published", calendar())["due"] == "2026-02-09"


class Chromium:
    def __init__(self, fail):
        self.fail = fail

    def launch(self, **options):
        if self.fail:
            raise playwright.sync_api.Error("launch failed")
        return self

    def new_page(self, **options):
        return self

    def set_default_timeout(self, ms):
        pass

    def close(self):
        pass


class Sessions:
    """Stands in for sync_playwright and counts sessions open at the same time."""

    def __init__(self, fail=False):
        self.chromium = Chromium(fail)
        self.count = self.active = self.peak = 0
        self.guard = threading.Lock()

    def __call__(self):
        return self

    def __enter__(self):
        with self.guard:
            self.count += 1
            self.active += 1
            self.peak = max(self.peak, self.active)
        return self

    def __exit__(self, *exc):
        with self.guard:
            self.active -= 1
        return False


def attempt(results):
    """Run one browser search for STJ and record how it ended."""
    try:
        research._browser_search("prazo", "STJ", 1)
        results.append("searched")
    except SourceError as exc:
        results.append(str(exc))


def test_concurrent_browser_searches_open_one_session(monkeypatch):
    sessions = Sessions()
    monkeypatch.setattr(playwright.sync_api, "sync_playwright", sessions)

    def search(page, query, court, limit):
        time.sleep(0.5)
        return 0, []

    monkeypatch.setattr(research, "_search_cjf", search)
    results = []
    gate = threading.Barrier(3)

    def run():
        gate.wait(5)
        attempt(results)

    threads = [threading.Thread(target=run) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert sorted(results) == sorted(["searched", BROWSER_BUSY, BROWSER_BUSY])
    assert (sessions.count, sessions.peak) == (1, 1)


def test_a_second_browser_search_is_refused_at_once(monkeypatch):
    sessions = Sessions()
    monkeypatch.setattr(playwright.sync_api, "sync_playwright", sessions)

    def search(page, query, court, limit):
        time.sleep(1.0)
        return 0, []

    monkeypatch.setattr(research, "_search_cjf", search)
    first = threading.Thread(target=research._browser_search, args=("prazo", "STJ", 1))
    first.start()
    deadline = time.monotonic() + 5
    while not sessions.active and time.monotonic() < deadline:
        time.sleep(0.01)
    try:
        started = time.monotonic()
        with pytest.raises(SourceError) as err:
            research._browser_search("prazo", "STJ", 1)
        waited = time.monotonic() - started
        result = research.find_cases("prazo recursal", "STJ")
    finally:
        first.join(5)
    assert str(err.value) == BROWSER_BUSY
    assert waited < 0.5
    assert (result["status"], result["reason"]) == ("unavailable", BROWSER_BUSY)
    assert sessions.count == 1


def test_browser_failure_releases_the_lock(monkeypatch):
    monkeypatch.setattr(playwright.sync_api, "sync_playwright", Sessions(fail=True))
    for _ in range(2):
        with pytest.raises(SourceError) as err:
            research._browser_search("prazo", "STJ", 1)
        assert str(err.value).startswith("Browser or court page unavailable.")


def load_script(name):
    path = Path(__file__).resolve().parents[1] / "skills/br-legal/scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"br_legal_{name}_script", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cli = load_script("run")


def test_cli_refuses_an_unknown_source_key(monkeypatch, capsys):
    monkeypatch.setenv(ENV, "djen,nope")
    monkeypatch.setattr(sys, "argv", ["run.py", "list"])
    assert cli.main() == 2
    out = capsys.readouterr()
    assert out.out == ""
    assert "nope" in json.loads(out.err)["error"]


def test_cli_reports_a_listed_source(monkeypatch, capsys, offline):
    monkeypatch.setenv(ENV, "planalto")
    monkeypatch.setattr(sys, "argv", ["run.py", "read_article"])
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"document": "cpc", "article": "219"}'))
    assert cli.main() == 2
    assert json.loads(capsys.readouterr().err) == {"error": unreachable("planalto")}


class TimedChromium(Chromium):
    """Records every per-step timeout the browser search sets."""

    def __init__(self):
        super().__init__(fail=False)
        self.timeouts = []

    def set_default_timeout(self, ms):
        self.timeouts.append(ms)


def test_browser_steps_wait_for_slow_court_pages(monkeypatch):
    # TRF4 assets load in about 15 s from outside Brazil.
    sessions = Sessions()
    sessions.chromium = TimedChromium()
    monkeypatch.setattr(playwright.sync_api, "sync_playwright", sessions)
    monkeypatch.setattr(research, "_search_cjf", lambda page, query, court, limit: (0, []))
    assert research._browser_search("prazo", "STJ", 1) == (0, [])
    assert sessions.chromium.timeouts == [research.BROWSER_STEP_TIMEOUT_MS]
    assert research.BROWSER_STEP_TIMEOUT_MS == 30000
