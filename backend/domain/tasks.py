from core.errors import DomainError
from domain import briefs, catalog, match_sheet, ranking, rotation


def run(conn, kind, payload):
    if kind != "compare_courses":
        raise DomainError(422, "Unknown course job")
    brief = briefs.find(conn, payload["reference"], lock=True)
    issued = match_sheet.sheet_counts(conn, brief["id"])
    if issued["matches"]:
        # Sheets already issued — and retried jobs — replay the original roster:
        # no positions are added and the rotation counters stay untouched.
        return {
            "reference": brief["reference"], "matches": issued["matches"],
            "eligible": issued["eligible"], "replayed": True,
        }
    briefs.change_state(conn, brief, "queued", "review")
    compiled = catalog.compiled_catalog(conn)
    matches = ranking.score(brief, compiled["courses"], compiled["aliases_by_locale"][brief["locale"]])
    eligible = [match for match in matches if not match["exclusions"]]
    excluded = [match for match in matches if match["exclusions"]]
    counters = rotation.lock_counters(conn, [match["course_code"] for match in eligible])
    urgent = catalog.urgent_campuses(conn, rotation.URGENT_WINDOW_DAYS)
    positioned = rotation.assign(eligible, counters, urgent)
    rotation.record(conn, eligible, positioned)
    sheet = positioned + excluded
    match_sheet.save(conn, brief["id"], sheet)
    return {
        "reference": brief["reference"], "matches": len(sheet), "eligible": len(positioned),
    }
