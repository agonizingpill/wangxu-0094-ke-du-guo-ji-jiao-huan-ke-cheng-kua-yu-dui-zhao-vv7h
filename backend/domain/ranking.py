from decimal import Decimal

from domain.catalog import exclusions
from domain.lexical import matched_concepts, occurs, units


def score(brief, compiled_courses, source_aliases):
    """Rank the compiled catalog for one brief.

    compiled_courses come from domain.catalog.compiled_catalog with glossary
    hits and tokenized titles precomputed, and source_aliases are the approved
    aliases for the brief locale. The ordering keeps the historical caliber —
    reviewable candidates first, then score, then course code — while the
    weekly desk rotation in domain.rotation reorders equal scores afterwards.
    """
    concepts = matched_concepts(brief["search_text"], source_aliases)
    query_units = None
    matches = []
    for course in compiled_courses:
        evidence = {}
        for concept, (weight, field, phrase) in course["hits"].items():
            if concept in concepts:
                evidence[concept] = {
                    "source": concepts[concept], "translation": phrase,
                    "field": field, "weight": weight,
                }
        # Same-locale titles can also match exact words outside the glossary.
        if not evidence and course["locale"] == brief["locale"]:
            if query_units is None:
                query_units = units(brief["search_text"])
            if occurs(course["title_units"], query_units):
                evidence["literal"] = {
                    "source": brief["search_text"], "field": "title", "weight": 1,
                }
        if evidence:
            denominator = 3 * max(len(concepts), 1)
            relevance = Decimal(sum(x["weight"] for x in evidence.values())) / Decimal(denominator)
            matches.append({
                "course_code": course["code"], "campus": course["campus"],
                "score": relevance.quantize(Decimal("0.001")),
                "evidence": evidence, "exclusions": exclusions(course, brief),
            })
    return sorted(matches, key=lambda row: (bool(row["exclusions"]), -row["score"], row["course_code"]))
