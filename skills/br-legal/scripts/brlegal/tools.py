"""Shared command registry for the standalone skill and the MCP transports."""

from .deadlines import calculate, court_calendar
from .dockets import datajud, djen
from .laws import procedure, read_article
from .research import find_cases, read_decision

TOOLS = {
    f.__name__: f
    for f in (
        read_article,
        procedure,
        court_calendar,
        calculate,
        djen,
        datajud,
        find_cases,
        read_decision,
    )
}
