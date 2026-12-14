"""Contracts use invented fixtures, never copies of case files."""

import pytest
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
