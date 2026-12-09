"""Weekly review-desk rotation.

The desk offers WEEKLY_POSITIONS positions on every equivalency sheet. Eligible
candidates compete per sheet: higher scores first, and equal scores rotate so
that every tied course reaches the desk over a run of sheets instead of losing
to course-code order. Courses whose campus deadline falls inside the current
review week are served first among their tied peers, and the counters even out
afterwards, so miss counts across a tied group stay within two of each other.
"""

WEEKLY_POSITIONS = 12
URGENT_WINDOW_DAYS = 7


def lock_counters(conn, course_codes):
    """Read and lock the rotation rows for the competing courses."""
    if not course_codes:
        return {}
    rows = conn.execute(
        "SELECT course_code, positioned, missed FROM review_rotation "
        "WHERE course_code = ANY(%s) ORDER BY course_code FOR UPDATE",
        (sorted(set(course_codes)),),
    ).fetchall()
    return {row["course_code"]: row for row in rows}


def assign(eligible, counters, urgent_campuses, positions=WEEKLY_POSITIONS):
    """Order eligible matches into this week's positions.

    eligible is sorted by (-score, course_code); ties inside a score are broken
    by the least-positioned course first, urgent courses ahead of their peers,
    then course code for determinism. Returns the ordered positioned matches.
    """
    def order(match):
        counter = counters.get(match["course_code"])
        positioned = counter["positioned"] if counter else 0
        urgent = match["campus"] in urgent_campuses
        return (-match["score"], positioned, not urgent, match["course_code"])

    return sorted(eligible, key=order)[:positions]


def record(conn, eligible, positioned):
    """Persist the outcome: positioned courses gain a seat, the rest a miss."""
    chosen = {match["course_code"] for match in positioned}
    rows = sorted(
        (
            match["course_code"],
            1 if match["course_code"] in chosen else 0,
            0 if match["course_code"] in chosen else 1,
        )
        for match in eligible
    )
    if not rows:
        return
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO review_rotation(course_code, positioned, missed, updated_at) "
            "VALUES (%s,%s,%s,now()) "
            "ON CONFLICT (course_code) DO UPDATE SET "
            "positioned = review_rotation.positioned + EXCLUDED.positioned, "
            "missed = review_rotation.missed + EXCLUDED.missed, "
            "updated_at = now()",
            rows,
        )
