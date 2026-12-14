# Counting Brazilian civil procedural days

Read [CPC arts. 219, 220, 224 and 231](https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2015/lei/l13105compilada.htm). Determine the governing period and notice method first. The calculator counts an explicitly supplied period. It cannot select the right appeal, decide whether a party has double time, or determine whether a special statute displaces the CPC.

1. Use `available` for DJEN disponibilização. Publication is the next business day. Count from the business day following publication.
2. Use `published` for a confirmed date of publication. Use `trigger` for another legally determined date of commencement that must be excluded. For personal electronic service, establish the correct date under the applicable notice rule before counting.
3. For a covered CPC period exclude weekends, court closures, 20 December through 20 January inclusive and any extra suspensions. Use `boundary_only` for events affecting the first or final day only under art. 224 § 1. These do not remove ordinary intermediate days.
4. Supply a calendar for the actual venue and every year crossed. A named court and its official URLs are required. The calculator trusts supplied coverage. Empty lists affirm there are no additional exceptions of that type. Missing information must be resolved before quoting the result.
5. Check court orders, exceptional closures, outages, the exact deadline time, the court's time zone, and the court's own displayed date.

`court_calendar(year)` imports the [TRF4 appellate calendar](https://www.trf4.jus.br/trf4/controlador.php?acao=calendario_feriados_listar&selOrgao=1). Merge years only for the same court, adding all source links and exclusions. For other courts, assemble the same fields from the relevant calendar and orders. The [TRF3 holiday and suspension page](https://www.trf3.jus.br/seju/calendario-dos-feriados) is an example.

Required calendar fields are `court`, `years` (integer list), `sources` (official judiciary URLs), `closures`, `suspensions` and `boundary_only` (lists of individual YYYY-MM-DD dates). Use explicit dates for each day of a range.

Do not use this calculator for administrative, electoral, labor, criminal or substantive periods without first establishing that these exact civil rules govern. The output is a calculation, not a court certification.
