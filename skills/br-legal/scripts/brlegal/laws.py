"""Article lookup, preserving numbered subsections and amendment notes."""

import re
from urllib.parse import urlsplit

from .base import SourceError, clean, decode, request, require_source, stamp, tree

ORIGIN = "https://www.planalto.gov.br/ccivil_03/"
PATHS = {
    "cf": "constituicao/constituicao.htm",
    "adct": "constituicao/constituicao.htm",
    "cpc": "_ato2015-2018/2015/lei/l13105compilada.htm",
    "cc": "leis/2002/l10406compilada.htm",
    "cdc": "leis/l8078compilado.htm",
    "clt": "decreto-lei/del5452compilado.htm",
    "cp": "decreto-lei/del2848compilado.htm",
    "cpp": "decreto-lei/del3689compilado.htm",
    "lgpd": "_ato2015-2018/2018/lei/l13709.htm",
    "lai": "_ato2011-2014/2011/lei/l12527.htm",
    "l9784": "leis/l9784.htm",
    "l12016": "_ato2007-2010/2009/lei/l12016.htm",
    "l11419": "_ato2004-2006/2006/lei/l11419.htm",
}
ART = re.compile(
    r"^A\s*rt(?:igo)?\.?\s*(\d+(?:\.\d{3})*)\s*[º°o]?(?:\s*[-–]([A-Z]{1,2})(?=[.\s:º°]|$))?(?=[.\s:–-]|$)",
    re.IGNORECASE,
)


def resolve(document):
    doc = document.strip()
    if doc.lower() in PATHS:
        return ORIGIN + PATHS[doc.lower()]
    u = urlsplit(doc)
    if (
        u.scheme != "https"
        or u.netloc not in ("www.planalto.gov.br", "planalto.gov.br")
        or u.query
        or ".." in u.path
        or not re.fullmatch(r"/ccivil_03/[a-zA-Z0-9._/-]+\.html?", u.path, re.IGNORECASE)
    ):
        raise SourceError("Use a listed alias or a direct HTTPS Planalto /ccivil_03/ HTML address.")
    return u._replace(fragment="").geturl()


def article_id(m):
    return m[1].replace(".", "") + ("-" + m[2].upper() if m[2] else "")


def parse_article(raw, article, *, part=None):
    number = re.fullmatch(r"([1-9]\d{0,4}|[1-9]\d?\.\d{3})(?:-([A-Za-z]{1,2}))?", article.strip())
    if not number:
        raise SourceError("Provide one article number, e.g. 5, 1.003 or 10-A.")
    wanted = article_id(number)
    # Legacy documents open <font> outside a paragraph and close it inside.
    # Remove presentational wrappers before parsing, retaining strike styling.
    markup = decode(raw)
    if not re.search(r"<font\b[^>]*(?:line-through|display\s*:\s*none)", markup, re.IGNORECASE):
        markup = re.sub(r"</?font\b[^>]*>", "", markup, flags=re.IGNORECASE)
    root = tree(markup)
    for element in root.xpath("//strike|//s|//del|//*[@style]"):
        style = element.get("style", "").replace(" ", "").lower()
        if element.getparent() is not None and (
            element.tag in ("strike", "s", "del") or "line-through" in style or "display:none" in style
        ):
            element.drop_tree()
    results = []
    active = None
    transitional = False
    in_code = part != "clt"
    for p in root.xpath("//p|//h1|//h2|//h3|//h4|//li[not(.//p)]"):
        if not in_code:
            in_code = clean(p.text_content()).upper() == "CONSOLIDAÇÃO DAS LEIS DO TRABALHO"
            continue
        if part and (p.xpath('.//a[@name="adct"]') or p.get("id") == "adct"):
            transitional = True
            active = None
        if (part == "adct" and not transitional) or (part == "cf" and transitional):
            continue
        for br in p.xpath(".//br"):
            br.tail = "\n" + (br.tail or "")
        for block in re.split(
            r"\n(?=\s*(?:Art\.|§|Parágrafo único|CAPÍTULO|TÍTULO|ANEXO))", p.text_content()
        ):
            text = clean(block)
            if not text:
                continue
            match = ART.match(text)
            if match:
                active = None
                if article_id(match) == wanted:
                    active = [text]
                    results.append(active)
            elif active is not None:
                if any(
                    clean(b.text_content()) == text for b in p.xpath(".//b|.//strong")
                ) and not text.endswith((".", ":", ";")):
                    continue
                if p.tag in ("h1", "h2", "h3", "h4") or re.match(
                    r"^(?:CAPÍTULO|TÍTULO|SEÇÃO|SUBSEÇÃO|LIVRO|ANEXO|PARTE (?:GERAL|ESPECIAL)|Brasília,|Este texto não substitui|ATO DAS DISPOSIÇÕES)\b",
                    text,
                    re.IGNORECASE,
                ):
                    active = None
                else:
                    active.append(text)
    if len(results) != 1:
        raise SourceError(
            "Article missing or ambiguous. Inspect the official version and annexes manually."
        )
    first = results[0][0]
    after = first[ART.match(first).end() :].lstrip(" .-–(")
    if re.match(r"^(?:Revogad[oa]|Vetad[oa]|Suprimid[oa])\b", after, re.IGNORECASE):
        raise SourceError(
            "The article is marked repealed, suppressed or vetoed. Inspect the official text."
        )
    text = "\n".join(results[0])
    if len(text) < 7 or len(text) > 120000:
        raise SourceError("Cannot provide a reliable complete article. Open the official text.")
    return text


def read_article(document: str, article: str) -> dict:
    """Read one federal article by Planalto URL or alias (cf, adct, cpc, cc, cdc, clt, cp, cpp, lgpd, lai, l9784, l12016, l11419)."""
    url = resolve(document)
    part = None
    if url.lower().endswith("/decreto-lei/del5452compilado.htm"):
        part = "clt"
    if url.lower().endswith("/constituicao/constituicao.htm"):
        part = (
            "adct" if document.strip().lower() == "adct" or document.lower().endswith("#adct") else "cf"
        )
    require_source("planalto")
    text = parse_article(request(url), article, part=part)
    return {
        "source": url + ("#adct" if part == "adct" else ""),
        "retrieved_at": stamp(),
        "article": article,
        "text": text,
        "scope": "Text displayed by Planalto, with inline struck text removed. Check commencement, amendments and the version applicable on the relevant date.",
    }


GUIDES = {
    "mandado_de_seguranca": [
        ("l12016", "7", "Notice to the authority, information and the liminar standard"),
        (
            "l12016",
            "12",
            "Submission to the Ministério Público and decision after the information period",
        ),
        ("l12016", "13", "Communication of a favorable judgment"),
        ("l12016", "20", "Priority and exceptions"),
        ("l12016", "26", "Noncompliance with a court decision"),
    ],
    "administrative_request": [
        ("l9784", "6", "Written filing and unsupported refusal"),
        ("l9784", "48", "Duty to issue a decision within competence"),
        ("l9784", "49", "Decision period following completion of instruction"),
    ],
    "judicial_delay": [("cpc", "235", "Representation for unjustified excess delay")],
    "civil_deadlines": [
        ("cpc", "219", "Business days"),
        ("cpc", "220", "Suspension"),
        ("cpc", "224", "Exclusion, publication and start"),
        ("cpc", "231", "Event triggering a period"),
    ],
}


def procedure(topic: str) -> dict:
    """Find source articles and issues for mandado_de_seguranca, administrative_request, judicial_delay or civil_deadlines."""
    if topic not in GUIDES:
        raise SourceError("Choose one of: " + ", ".join(GUIDES))
    return {
        "topic": topic,
        "sources": [
            {"document": doc, "article": a, "issue": label, "url": resolve(doc)}
            for doc, a, label in GUIDES[topic]
        ],
        "scope": "Research pointers. Read the current articles before applying a rule. A missed deadline alone does not establish misconduct.",
    }
