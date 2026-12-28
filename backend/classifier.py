"""Assign each posting one category, and build the key that spots duplicates."""
from __future__ import annotations

import re

CATEGORIES = ("AI/ML", "Data Engineer", "Java", "Python")  # highest priority first

_I = re.IGNORECASE

# "Spark", "Airflow" and "Flask" are ordinary words too ("spark change", "airflow in
# the server room"), so those three must be capitalised to count.
_RULES: dict[str, tuple[re.Pattern[str], ...]] = {
    "AI/ML": (
        re.compile(
            r"\b(?:AI|ML|AI\s*/\s*ML|ML\s*/\s*AI)\s+(?:\w+\s+)?(?:engineer|developer|scientist|architect)"
            r"|\bAI\s*/\s*ML\b|\bmachine[\s-]+learning\b|\bMLOps\b"
            r"|\bLLM(?:s|Ops)?\b|\blarge language models?\b"
            r"|\bgen(?:erative)?[\s-]*AI\b|\bNLP\b|\bnatural language processing\b"
            r"|\bcomputer vision\b", _I),
    ),
    "Data Engineer": (
        re.compile(
            r"\bdata\s+(?:\w+\s+)?engineer(?:s|ing)?\b|\bETL\b|\bELT\b|\bsnowflake\b"
            r"|\bpyspark\b|\bdatabricks\b|\bbig\s?query\b", _I),
        re.compile(r"\b(?:Spark|SPARK|Airflow|AIRFLOW)\b"),
    ),
    # \bjava\b does not match "JavaScript". "Microservices" alone names no language, so
    # it only counts next to Java, which this pattern already covers.
    "Java": (re.compile(r"\bjava\b|\bspring[\s-]?boot\b|\bj2ee\b", _I),),
    "Python": (
        re.compile(r"\bpython\b|\bdjango\b|\bfast\s?api\b", _I),
        re.compile(r"\b(?:Flask|FLASK)\b"),
    ),
}


def _match(text: str, min_mentions: int = 1) -> str | None:
    for category in CATEGORIES:
        if sum(len(pattern.findall(text)) for pattern in _RULES[category]) >= min_mentions:
            return category
    return None


def classify(title: str, description: str | None = "", *, title_first: bool = True,
             min_mentions: int = 1) -> str | None:
    """Return the posting's single category, or None if nothing matches.

    With title_first, the title decides whenever it matches, and the description is only
    read when it does not. That keeps a "Java Developer" ad that mentions the company's
    machine-learning team in Java. With title_first=False both are scanned as one text.
    The priority order applies in either mode.

    min_mentions is how many keyword hits a description needs before it decides by itself.
    """
    title, description = title or "", description or ""
    if title_first:
        return _match(title) or _match(description, min_mentions)
    return _match(f"{title}\n{description}")


# --- Deduplication -----------------------------------------------------------------

_STATES = {
    "alabama": "al", "alaska": "ak", "arizona": "az", "arkansas": "ar", "california": "ca",
    "colorado": "co", "connecticut": "ct", "delaware": "de", "district of columbia": "dc",
    "florida": "fl", "georgia": "ga", "hawaii": "hi", "idaho": "id", "illinois": "il",
    "indiana": "in", "iowa": "ia", "kansas": "ks", "kentucky": "ky", "louisiana": "la",
    "maine": "me", "maryland": "md", "massachusetts": "ma", "michigan": "mi", "minnesota": "mn",
    "mississippi": "ms", "missouri": "mo", "montana": "mt", "nebraska": "ne", "nevada": "nv",
    "new hampshire": "nh", "new jersey": "nj", "new mexico": "nm", "new york": "ny",
    "north carolina": "nc", "north dakota": "nd", "ohio": "oh", "oklahoma": "ok", "oregon": "or",
    "pennsylvania": "pa", "rhode island": "ri", "south carolina": "sc", "south dakota": "sd",
    "tennessee": "tn", "texas": "tx", "utah": "ut", "vermont": "vt", "virginia": "va",
    "washington": "wa", "west virginia": "wv", "wisconsin": "wi", "wyoming": "wy",
}
_COUNTRY = {"us", "usa", "u s", "u s a", "united states", "united states of america"}
_COMPANY_SUFFIX = re.compile(
    r"(?:\s+(?:inc|incorporated|llc|ltd|limited|corp|corporation|co|company|plc|lp|llp))+$")
_TITLE_WORDS = {"sr": "senior", "jr": "junior", "engr": "engineer", "dev": "developer"}


def _clean(text: str | None) -> str:
    # Keep + and # so "C++ Developer" and "C# Developer" stay different.
    return " ".join(re.sub(r"[^\w+#]+", " ", (text or "").lower().replace("&", " and ")).split())


def normalize_company(company: str | None) -> str:
    return _COMPANY_SUFFIX.sub("", _clean(company))


def normalize_title(title: str | None) -> str:
    return " ".join(_TITLE_WORDS.get(word, word) for word in _clean(title).split())


def normalize_location(location: str | None) -> str:
    parts = [_clean(re.sub(r"\b\d{5}(?:-\d{4})?\b", "", part)) for part in (location or "").split(",")]
    parts = [part for part in parts if part and part not in _COUNTRY]
    if any("remote" in part.split() for part in parts):
        return "remote"
    # Only the last part can be a state, so the cities New York and Washington survive.
    if parts:
        parts[-1] = _STATES.get(parts[-1], parts[-1])
    return " ".join(parts)


def dedupe_key(company: str | None, title: str, location: str | None, fallback: str) -> str:
    """Normalized company + title + location.

    Postings that hide the employer would all collapse together, so those use
    `fallback` (their URL) and are never merged.
    """
    name = normalize_company(company)
    if not name or name in {"confidential", "nan", "none"}:
        return f"url|{fallback}"
    return f"{name}|{normalize_title(title)}|{normalize_location(location)}"
