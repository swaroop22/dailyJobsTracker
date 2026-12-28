import pytest

from classifier import classify, dedupe_key


@pytest.mark.parametrize(("title", "description", "expected"), [
    ("AI Engineer", "", "AI/ML"),
    ("AI/ML Engineer", "", "AI/ML"),
    ("Senior Machine Learning Engineer, Data Engineering", "", "AI/ML"),
    ("GenAI Developer - Python", "", "AI/ML"),
    ("Data Engineer (Python, Java)", "", "Data Engineer"),
    ("Big Data Engineer", "", "Data Engineer"),
    ("Java / Python Developer", "", "Java"),
    ("Spring Boot Engineer", "", "Java"),
    ("Python Developer", "", "Python"),
    ("Backend Engineer", "Build services with FastAPI", "Python"),
    ("Backend Engineer", "Java microservices and Snowflake", "Data Engineer"),
    ("Java Developer", "Work alongside our machine learning team", "Java"),
    ("JavaScript Developer", "React and Node", None),
    ("Backend Engineer", "Microservices in Go", None),
    ("Building Engineer", "Keep airflow steady and spark change", None),
    ("Nurse", None, None),
])
def test_classify(title, description, expected):
    assert classify(title, description) == expected


def test_combined_mode_applies_priority_across_title_and_description():
    assert classify("Java Developer", "machine learning team", title_first=False) == "AI/ML"


def test_min_mentions_ignores_a_passing_reference():
    assert classify("Pavement Engineer", "We also do machine learning") == "AI/ML"
    assert classify("Pavement Engineer", "We also do machine learning", min_mentions=2) is None
    assert classify("Research Engineer", "LLM serving and LLM evaluation", min_mentions=2) == "AI/ML"


def key(company, title, location):
    return dedupe_key(company, title, location, "https://x")


def test_same_job_written_differently_has_one_key():
    assert (key("Acme, Inc.", "Sr. Data Engineer", "Austin, TX, USA")
            == key("ACME", "Senior Data Engineer", "Austin, Texas, United States")
            == key("Acme Inc", "senior data-engineer", "Austin, TX 78701"))
    assert key("Acme", "Java Developer", "New York, NY") == key("Acme", "Java Developer", "New York, New York, USA")


def test_different_jobs_keep_different_keys():
    base = key("Acme", "Data Engineer", "Austin, TX")
    assert base != key("Acme", "Data Engineer II", "Austin, TX")
    assert base != key("Acme", "Data Engineer", "Dallas, TX")
    assert base != key("Apex", "Data Engineer", "Austin, TX")


def test_hidden_employers_are_not_merged():
    assert dedupe_key(None, "Data Engineer", "", "https://a") != dedupe_key("", "Data Engineer", "", "https://b")
