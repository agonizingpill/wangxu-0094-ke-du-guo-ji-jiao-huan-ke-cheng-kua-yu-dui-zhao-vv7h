import threading
from collections import defaultdict

from core.errors import DomainError
from domain.lexical import occurs, units

FIELDS = "code,title,overview,locale,credits,semester,campus,exchange_open"


def list_courses(conn):
    return conn.execute(
        f"SELECT {FIELDS} FROM partner_course ORDER BY campus,code"
    ).fetchall()


def course_for_submission(conn, code):
    row = conn.execute("SELECT * FROM partner_course WHERE code=%s FOR SHARE", (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Partner course not found")
    return row


def exclusions(course, brief):
    issues = []
    if course["semester"] != brief["semester"]:
        issues.append("semester_mismatch")
    if course["credits"] < brief["minimum_credits"]:
        issues.append("insufficient_credits")
    if not course["exchange_open"]:
        issues.append("exchange_closed")
    return issues


def urgent_campuses(conn, window_days):
    """Campuses whose review deadline falls inside the current review week."""
    rows = conn.execute(
        "SELECT campus FROM campus_deadline WHERE review_deadline <= CURRENT_DATE + %s",
        (window_days,),
    ).fetchall()
    return {row["campus"] for row in rows}


# --- Compiled catalog cache ---------------------------------------------------
# Comparing one brief tokenizes every course and replays every approved alias
# against it. That work depends only on the catalog and glossary contents, so
# the compiled form is cached per content fingerprint and rebuilt whenever the
# fingerprint moves (courses added or closed, aliases approved, ...). The
# fingerprint is two cheap aggregate hashes, so bursts of compare jobs over a
# large catalog score against the cache instead of re-reading every row.

_compile_lock = threading.Lock()
_compiled_cache = {}


def _fingerprint(conn):
    course_fp = conn.execute(
        "SELECT coalesce(md5(string_agg(md5("
        "code || E'\\x01' || title || E'\\x01' || overview || E'\\x01' || locale || E'\\x01' || "
        "credits || E'\\x01' || semester || E'\\x01' || campus || E'\\x01' || exchange_open"
        "), '' ORDER BY code)), 'none') AS fp FROM partner_course"
    ).fetchone()["fp"]
    alias_fp = conn.execute(
        "SELECT coalesce(md5(string_agg(md5(concept || E'\\x01' || locale || E'\\x01' || phrase), "
        "'' ORDER BY concept, locale, phrase)), 'none') AS fp "
        "FROM glossary_alias WHERE status='approved'"
    ).fetchone()["fp"]
    return (course_fp, alias_fp)


def _compile(courses, aliases):
    by_locale = defaultdict(list)
    for alias in aliases:
        by_locale[alias["locale"]].append({**alias, "units": units(alias["phrase"])})
    compiled = []
    for course in courses:
        title_units, overview_units = units(course["title"]), units(course["overview"])
        hits = {}
        for alias in by_locale[course["locale"]]:
            title_hit = occurs(title_units, alias["units"])
            weight = 3 if title_hit else 1 if occurs(overview_units, alias["units"]) else 0
            if weight and (alias["concept"] not in hits or weight > hits[alias["concept"]][0]):
                hits[alias["concept"]] = (weight, "title" if title_hit else "overview", alias["phrase"])
        compiled.append({
            "code": course["code"], "locale": course["locale"], "credits": course["credits"],
            "semester": course["semester"], "campus": course["campus"],
            "exchange_open": course["exchange_open"],
            "title_units": title_units, "hits": hits,
        })
    return {"courses": compiled, "aliases_by_locale": by_locale}


def compiled_catalog(conn):
    fingerprint = _fingerprint(conn)
    with _compile_lock:
        if fingerprint not in _compiled_cache:
            _compiled_cache.clear()
            _compiled_cache[fingerprint] = _compile(
                list_courses(conn),
                conn.execute(
                    "SELECT concept,locale,phrase FROM glossary_alias "
                    "WHERE status='approved' ORDER BY concept,locale,id"
                ).fetchall(),
            )
        return _compiled_cache[fingerprint]
