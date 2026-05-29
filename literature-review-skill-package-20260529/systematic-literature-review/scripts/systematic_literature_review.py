#!/usr/bin/env python3
"""Collect and finalize systematic literature review metadata.

This script does not call an LLM and does not bypass paywalls. It gathers open
metadata, records OA/PDF availability as metadata, prepares official Impact
Factor evidence templates, filters papers after official evidence is supplied,
and creates manual/authorized-browser PDF access queues.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


OPENALEX_WORKS = "https://api.openalex.org/works"
OPENALEX_SOURCES = "https://api.openalex.org/sources"
UNPAYWALL = "https://api.unpaywall.org/v2"
USER_AGENT = "CodexSystematicLiteratureReview/1.0"
DEFAULT_MIN_IF = 5.0
DEFAULT_YEARS = 1


def today() -> dt.date:
    return dt.datetime.now(dt.timezone.utc).date()


def clean_text(value: Any) -> str:
    if isinstance(value, list):
        value = " ".join(str(item) for item in value if item)
    if not isinstance(value, str):
        return ""
    value = html.unescape(value)
    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def slugify(value: str, fallback: str = "literature-review") -> str:
    value = clean_text(value).lower()
    value = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "-", value)
    value = value.strip("-")
    return value[:80] or fallback


def normalize_doi(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    doi = value.strip().lower()
    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi)
    return doi.strip()


def doi_url(doi: str) -> str:
    return f"https://doi.org/{doi}" if doi else ""


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def http_get(url: str, *, accept: str = "application/json", retries: int = 3, sleep: float = 0.8) -> bytes:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": accept,
    }
    last_error: str | None = None
    for attempt in range(1, retries + 1):
        request = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            last_error = f"HTTP {exc.code} for {url}"
            if exc.code in {429, 500, 502, 503, 504} and attempt < retries:
                retry_after = exc.headers.get("Retry-After")
                wait = float(retry_after) if retry_after and retry_after.isdigit() else sleep * attempt
                time.sleep(wait)
                continue
            raise RuntimeError(last_error) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            if attempt < retries:
                time.sleep(sleep * attempt)
                continue
            raise RuntimeError(last_error) from exc
    raise RuntimeError(last_error or f"Failed to fetch {url}")


def http_json(url: str, *, retries: int = 3, sleep: float = 0.8) -> Any:
    raw = http_get(url, retries=retries, sleep=sleep)
    return json.loads(raw.decode("utf-8"))


def inverted_abstract(index: Any) -> str:
    if not isinstance(index, dict):
        return ""
    positions: list[tuple[int, str]] = []
    for word, indexes in index.items():
        if not isinstance(indexes, list):
            continue
        for position in indexes:
            if isinstance(position, int):
                positions.append((position, word))
    positions.sort(key=lambda pair: pair[0])
    return clean_text(" ".join(word for _, word in positions))


def unique_strings(values: list[str]) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for value in values:
        text = clean_text(value)
        key = text.lower()
        if text and key not in seen:
            unique.append(text)
            seen.add(key)
    return unique


def parse_keyword_group_specs(specs: list[str]) -> dict[str, list[str]]:
    """Parse CLI specs like domain=building|architecture|construction."""
    groups: dict[str, list[str]] = {}
    for spec in specs:
        if "=" not in spec:
            raise SystemExit(f"Invalid --keyword-group value: {spec!r}. Use name=term1|term2.")
        name, raw_terms = spec.split("=", 1)
        group_name = clean_text(name)
        terms = unique_strings(re.split(r"[|;]", raw_terms))
        if not group_name or not terms:
            raise SystemExit(f"Invalid --keyword-group value: {spec!r}.")
        groups[group_name] = terms
    return groups


def years_ago(end: dt.date, years: int) -> dt.date:
    try:
        return end.replace(year=end.year - years)
    except ValueError:
        return end - dt.timedelta(days=365 * years)


def default_keyword_groups() -> dict[str, list[str]]:
    return {
        "construction": [
            "prefabricated building",
            "prefabricated construction",
            "prefab",
            "precast construction",
            "modular building",
            "modular construction",
            "modular integrated construction",
            "off-site construction",
            "offsite construction",
        ],
        "lca": [
            "life cycle assessment",
            "life-cycle assessment",
            "LCA",
            "embodied carbon",
            "carbon footprint",
        ],
        "optimization": [
            "multi-objective optimization",
            "multiobjective optimization",
            "Pareto",
            "NSGA-II",
            "multi-criteria optimization",
        ],
    }


def default_config(
    topic: str,
    mailto: str = "",
    *,
    years: int = DEFAULT_YEARS,
    min_if: float = DEFAULT_MIN_IF,
    keyword_groups: dict[str, list[str]] | None = None,
    queries: list[str] | None = None,
) -> dict[str, Any]:
    end = today()
    start = years_ago(end, max(1, int(years)))
    groups = keyword_groups or default_keyword_groups()
    group_names = list(groups)
    required_groups = [group_names[0]] if len(group_names) > 1 else group_names
    optional_groups = group_names[1:] if len(group_names) > 1 else []
    return {
        "topic": topic,
        "language": "zh-en",
        "mailto": mailto,
        "from_date": start.isoformat(),
        "to_date": end.isoformat(),
        "min_impact_factor": float(min_if),
        "query_logic": "first keyword group AND any later keyword group; override with `queries` for custom searches",
        "include_reviews": True,
        "keyword_groups": groups,
        "required_groups": required_groups,
        "optional_groups": optional_groups,
        "queries": unique_strings(queries or []),
    }


def init_config(args: argparse.Namespace) -> None:
    mailto = args.mailto or os.environ.get("LITERATURE_REVIEW_EMAIL", "")
    keyword_groups = parse_keyword_group_specs(args.keyword_group) if args.keyword_group else None
    payload = default_config(
        args.topic,
        mailto,
        years=args.years,
        min_if=args.min_if,
        keyword_groups=keyword_groups,
        queries=args.query,
    )
    output = Path(args.output)
    write_json(output, payload)
    print(str(output.resolve()))


def openalex_url(path: str, params: dict[str, str], mailto: str = "") -> str:
    if mailto:
        params = {**params, "mailto": mailto}
    return path + "?" + urllib.parse.urlencode(params)


def query_terms(config: dict[str, Any]) -> list[str]:
    explicit_queries = unique_strings([str(item) for item in config.get("queries", []) if item])
    if explicit_queries:
        return explicit_queries
    groups = config.get("keyword_groups", {})
    if not isinstance(groups, dict) or not groups:
        return unique_strings([clean_text(config.get("topic"))])
    group_names = list(groups)
    first_group = [str(item) for item in groups.get(group_names[0], []) if item]
    other_terms: list[str] = []
    for name in group_names[1:]:
        other_terms.extend(str(item) for item in groups.get(name, []) if item)
    if not other_terms:
        return unique_strings(first_group)
    terms: list[str] = []
    for base_term in first_group:
        for other_term in other_terms:
            terms.append(f"{base_term} {other_term}")
    return unique_strings(terms)


def text_hits(text: str, terms: list[str]) -> list[str]:
    text_l = text.lower()
    hits: list[str] = []
    for term in terms:
        term_l = term.lower()
        if term_l in text_l:
            hits.append(term)
    return hits


def classify_candidate(work: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    title = clean_text(work.get("title") or work.get("display_name"))
    abstract = inverted_abstract(work.get("abstract_inverted_index"))
    concepts = [
        clean_text(item.get("display_name"))
        for item in work.get("concepts", [])
        if isinstance(item, dict) and clean_text(item.get("display_name"))
    ]
    topics = [
        clean_text(item.get("display_name"))
        for item in work.get("topics", [])
        if isinstance(item, dict) and clean_text(item.get("display_name"))
    ]
    blob = " ".join([title, abstract, " ".join(concepts), " ".join(topics)]).lower()
    groups_raw = config.get("keyword_groups", {})
    groups = groups_raw if isinstance(groups_raw, dict) else {}
    group_hits = {
        str(name): text_hits(blob, [str(item) for item in terms if item])
        for name, terms in groups.items()
        if isinstance(terms, list)
    }
    matched_groups = [name for name, hits in group_hits.items() if hits]
    required_groups = [str(item) for item in config.get("required_groups", []) if item]
    optional_groups = [str(item) for item in config.get("optional_groups", []) if item]
    if not required_groups and group_hits:
        required_groups = [next(iter(group_hits))]
        optional_groups = [name for name in group_hits if name not in required_groups]
    if not group_hits:
        cross_theme = True
        all_group_match = True
    elif optional_groups:
        cross_theme = all(group_hits.get(name) for name in required_groups) and any(group_hits.get(name) for name in optional_groups)
        all_group_match = all(bool(hits) for hits in group_hits.values())
    else:
        cross_theme = all(group_hits.get(name) for name in required_groups)
        all_group_match = cross_theme
    construction_hits = group_hits.get("construction", [])
    lca_hits = group_hits.get("lca", [])
    optimization_hits = group_hits.get("optimization", [])
    all_three = bool(construction_hits and lca_hits and optimization_hits) if {"construction", "lca", "optimization"} <= set(group_hits) else all_group_match
    score = sum(len(hits) * 2 for hits in group_hits.values()) + len(matched_groups) * 2
    if all_group_match:
        score += 8
    elif cross_theme:
        score += 4
    title_l = title.lower()
    type_value = clean_text(work.get("type"))
    type_crossref = clean_text(work.get("type_crossref"))
    is_review = (
        "review" in type_value.lower()
        or "review" in type_crossref.lower()
        or re.search(r"\b(review|systematic review|bibliometric)\b", title_l) is not None
    )
    return {
        "abstract": abstract,
        "concepts": concepts,
        "topics": topics,
        "construction_hits": construction_hits,
        "lca_hits": lca_hits,
        "optimization_hits": optimization_hits,
        "matched_groups": matched_groups,
        "keyword_hits": group_hits,
        "cross_theme": cross_theme,
        "all_three_themes": all_three,
        "relevance_score": score,
        "article_type": "review article" if is_review else "research article",
    }


def author_string(work: dict[str, Any], max_authors: int = 8) -> str:
    names: list[str] = []
    for authorship in work.get("authorships", [])[:max_authors]:
        if not isinstance(authorship, dict):
            continue
        author = authorship.get("author")
        if isinstance(author, dict):
            name = clean_text(author.get("display_name"))
            if name:
                names.append(name)
    if len(work.get("authorships", [])) > max_authors:
        names.append("et al.")
    return "; ".join(names)


def primary_source(work: dict[str, Any]) -> dict[str, Any]:
    location = work.get("primary_location") if isinstance(work.get("primary_location"), dict) else {}
    source = location.get("source") if isinstance(location.get("source"), dict) else {}
    return source


def best_pdf_url(work: dict[str, Any]) -> tuple[str, str]:
    for location_key in ("best_oa_location", "primary_location"):
        location = work.get(location_key)
        if isinstance(location, dict):
            pdf = clean_text(location.get("pdf_url"))
            if pdf:
                return pdf, f"OpenAlex {location_key}"
    for location in work.get("locations", []) or []:
        if not isinstance(location, dict):
            continue
        pdf = clean_text(location.get("pdf_url"))
        if pdf:
            return pdf, "OpenAlex locations"
    return "", ""


def fetch_source(source_id: str, mailto: str, cache: dict[str, dict[str, Any]]) -> dict[str, Any]:
    if not source_id:
        return {}
    if source_id in cache:
        return cache[source_id]
    if source_id.startswith("https://openalex.org/"):
        source_key = source_id.rstrip("/").rsplit("/", 1)[-1]
        url = f"{OPENALEX_SOURCES}/{urllib.parse.quote(source_key)}"
    elif source_id.startswith("https://api.openalex.org/sources/"):
        url = source_id
    else:
        url = f"{OPENALEX_SOURCES}/{urllib.parse.quote(source_id)}"
    if mailto:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode({"mailto": mailto})
    try:
        payload = http_json(url, retries=2)
    except Exception as exc:  # noqa: BLE001
        payload = {"id": source_id, "error": str(exc)}
    cache[source_id] = payload
    return payload


def unpaywall_pdf(doi: str, email: str) -> tuple[str, str]:
    if not doi or not email:
        return "", ""
    url = f"{UNPAYWALL}/{urllib.parse.quote(doi)}?" + urllib.parse.urlencode({"email": email})
    try:
        payload = http_json(url, retries=2)
    except Exception:
        return "", ""
    best = payload.get("best_oa_location") if isinstance(payload.get("best_oa_location"), dict) else {}
    pdf = clean_text(best.get("url_for_pdf"))
    landing = clean_text(best.get("url"))
    return pdf, landing


def normalize_work(work: dict[str, Any], config: dict[str, Any], source_cache: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    title = clean_text(work.get("title") or work.get("display_name"))
    if not title:
        return None
    classification = classify_candidate(work, config)
    if not classification["cross_theme"]:
        return None
    source = primary_source(work)
    source_id = clean_text(source.get("id"))
    source_full = fetch_source(source_id, clean_text(config.get("mailto")), source_cache) if source_id else {}
    summary_stats = source_full.get("summary_stats") if isinstance(source_full.get("summary_stats"), dict) else {}
    openalex_proxy = summary_stats.get("2yr_mean_citedness", "")
    if isinstance(openalex_proxy, (int, float)):
        openalex_proxy_value: str | float = round(float(openalex_proxy), 3)
    else:
        openalex_proxy_value = ""
    source_issn = source_full.get("issn") if isinstance(source_full.get("issn"), list) else source.get("issn", [])
    if not isinstance(source_issn, list):
        source_issn = []
    doi = normalize_doi(work.get("doi"))
    pdf_url, pdf_source = best_pdf_url(work)
    unpaywall_url = ""
    if doi and not pdf_url:
        pdf_url, unpaywall_url = unpaywall_pdf(doi, clean_text(config.get("mailto")))
        if pdf_url:
            pdf_source = "Unpaywall best_oa_location"
    open_access = work.get("open_access") if isinstance(work.get("open_access"), dict) else {}
    return {
        "openalex_id": clean_text(work.get("id")),
        "doi": doi,
        "doi_url": doi_url(doi),
        "title": title,
        "publication_year": work.get("publication_year", ""),
        "publication_date": clean_text(work.get("publication_date")),
        "authors": author_string(work),
        "journal": clean_text(source.get("display_name") or source_full.get("display_name")),
        "source_id": source_id,
        "issn_l": clean_text(source_full.get("issn_l") or source.get("issn_l")),
        "issn": "; ".join(clean_text(item) for item in source_issn if clean_text(item)),
        "publisher": clean_text(source_full.get("host_organization_name") or source.get("host_organization_name")),
        "homepage_url": clean_text(source_full.get("homepage_url")),
        "landing_page_url": clean_text(work.get("doi")) or doi_url(doi) or clean_text(work.get("id")),
        "openalex_url": clean_text(work.get("id")),
        "is_oa": open_access.get("is_oa", ""),
        "oa_status": clean_text(open_access.get("oa_status")),
        "pdf_url": pdf_url,
        "pdf_source": pdf_source,
        "unpaywall_landing_url": unpaywall_url,
        "article_type": classification["article_type"],
        "abstract": classification["abstract"],
        "concepts": "; ".join(classification["concepts"]),
        "topics": "; ".join(classification["topics"]),
        "construction_hits": "; ".join(classification["construction_hits"]),
        "lca_hits": "; ".join(classification["lca_hits"]),
        "optimization_hits": "; ".join(classification["optimization_hits"]),
        "matched_groups": "; ".join(classification["matched_groups"]),
        "keyword_hits": "; ".join(
            f"{name}: {', '.join(hits)}"
            for name, hits in classification["keyword_hits"].items()
            if hits
        ),
        "all_three_themes": classification["all_three_themes"],
        "relevance_score": classification["relevance_score"],
        "cited_by_count": work.get("cited_by_count", ""),
        "openalex_2yr_mean_citedness_proxy": openalex_proxy_value,
        "official_impact_factor": "",
        "official_if_year": "",
        "if_evidence_url": "",
        "if_evidence_note": "",
        "if_verified_date": "",
        "if_status": "official verification needed",
        "access_status": "oa-pdf-available" if pdf_url else "non-oa-or-no-pdf-url",
        "local_pdf": "",
    }


def collect(args: argparse.Namespace) -> None:
    config = read_json(Path(args.config), {})
    if not config:
        raise SystemExit(f"Missing or invalid config: {args.config}")
    output_dir = Path(args.output_dir)
    metadata_dir = output_dir / "metadata"
    metadata_dir.mkdir(parents=True, exist_ok=True)
    per_page = max(1, min(args.rows_per_query, 200))
    max_results = max(1, args.max_results)
    filters = [
        f"from_publication_date:{config['from_date']}",
        f"to_publication_date:{config['to_date']}",
        "type:article",
        "primary_location.source.type:journal",
    ]
    works_by_key: dict[str, dict[str, Any]] = {}
    errors: list[dict[str, str]] = []
    source_cache: dict[str, dict[str, Any]] = {}
    for term in query_terms(config):
        if len(works_by_key) >= max_results * 4:
            break
        cursor = "*"
        fetched_for_term = 0
        while fetched_for_term < args.max_pages_per_query * per_page:
            params = {
                "search": term,
                "filter": ",".join(filters),
                "per-page": str(per_page),
                "cursor": cursor,
            }
            url = openalex_url(OPENALEX_WORKS, params, clean_text(config.get("mailto")))
            try:
                payload = http_json(url)
            except Exception as exc:  # noqa: BLE001
                errors.append({"source": "OpenAlex", "term": term, "error": str(exc)})
                break
            for work in payload.get("results", []):
                if not isinstance(work, dict):
                    continue
                paper = normalize_work(work, config, source_cache)
                if not paper:
                    continue
                paper["query_term"] = term
                key = paper["doi"] or paper["openalex_id"] or paper["title"].lower()
                existing = works_by_key.get(key)
                if not existing or float(paper.get("relevance_score") or 0) > float(existing.get("relevance_score") or 0):
                    works_by_key[key] = paper
            fetched_for_term += per_page
            cursor = clean_text(payload.get("meta", {}).get("next_cursor"))
            if not cursor:
                break
            time.sleep(args.sleep)
    papers = sorted(
        works_by_key.values(),
        key=lambda item: (
            bool(item.get("all_three_themes")),
            float(item.get("relevance_score") or 0),
            int(item.get("cited_by_count") or 0),
            str(item.get("publication_date") or ""),
        ),
        reverse=True,
    )[:max_results]
    candidate_fields = candidate_fieldnames()
    write_json(metadata_dir / "all-candidates.json", {"config": config, "papers": papers, "errors": errors})
    write_csv(metadata_dir / "all-candidates.csv", papers, candidate_fields)
    evidence_rows = journal_evidence_rows(papers)
    write_csv(metadata_dir / "journal-if-evidence.csv", evidence_rows, evidence_fieldnames())
    write_if_needed(output_dir / "if-verification-needed.md", papers, evidence_rows, config)
    print(str((metadata_dir / "all-candidates.json").resolve()))


def candidate_fieldnames() -> list[str]:
    return [
        "openalex_id",
        "doi",
        "doi_url",
        "title",
        "publication_year",
        "publication_date",
        "authors",
        "journal",
        "source_id",
        "issn_l",
        "issn",
        "publisher",
        "homepage_url",
        "landing_page_url",
        "openalex_url",
        "is_oa",
        "oa_status",
        "pdf_url",
        "pdf_source",
        "unpaywall_landing_url",
        "article_type",
        "construction_hits",
        "lca_hits",
        "optimization_hits",
        "matched_groups",
        "keyword_hits",
        "all_three_themes",
        "relevance_score",
        "cited_by_count",
        "openalex_2yr_mean_citedness_proxy",
        "official_impact_factor",
        "official_if_year",
        "if_evidence_url",
        "if_evidence_note",
        "if_verified_date",
        "if_status",
        "access_status",
        "local_pdf",
        "abstract",
        "concepts",
        "topics",
        "query_term",
    ]


def evidence_fieldnames() -> list[str]:
    return [
        "journal",
        "source_id",
        "issn_l",
        "issn",
        "publisher",
        "homepage_url",
        "openalex_2yr_mean_citedness_proxy",
        "candidate_paper_count",
        "official_impact_factor",
        "official_if_year",
        "evidence_url",
        "evidence_note",
        "verified_date",
        "verified_by",
    ]


def journal_evidence_rows(papers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_source: dict[str, dict[str, Any]] = {}
    for paper in papers:
        key = clean_text(paper.get("source_id")) or clean_text(paper.get("journal")).lower()
        if not key:
            continue
        row = by_source.setdefault(
            key,
            {
                "journal": paper.get("journal", ""),
                "source_id": paper.get("source_id", ""),
                "issn_l": paper.get("issn_l", ""),
                "issn": paper.get("issn", ""),
                "publisher": paper.get("publisher", ""),
                "homepage_url": paper.get("homepage_url", ""),
                "openalex_2yr_mean_citedness_proxy": paper.get("openalex_2yr_mean_citedness_proxy", ""),
                "candidate_paper_count": 0,
                "official_impact_factor": "",
                "official_if_year": "",
                "evidence_url": "",
                "evidence_note": "",
                "verified_date": "",
                "verified_by": "",
            },
        )
        row["candidate_paper_count"] = int(row.get("candidate_paper_count") or 0) + 1
    return sorted(by_source.values(), key=lambda item: (-int(item.get("candidate_paper_count") or 0), clean_text(item.get("journal")).lower()))


def write_if_needed(path: Path, papers: list[dict[str, Any]], evidence_rows: list[dict[str, Any]], config: dict[str, Any]) -> None:
    lines = [
        "# Impact Factor Verification Needed",
        "",
        f"Topic: {config.get('topic', '')}",
        f"Date window: {config.get('from_date', '')} to {config.get('to_date', '')}",
        "",
        "Use official journal or publisher pages only. Fill `metadata/journal-if-evidence.csv`, then run `finalize`.",
        "",
        "## Journals",
        "",
    ]
    for row in evidence_rows:
        lines.extend(
            [
                f"### {row.get('journal', '')}",
                "",
                f"- Source ID: {row.get('source_id', '')}",
                f"- ISSN-L: {row.get('issn_l', '')}",
                f"- ISSN: {row.get('issn', '')}",
                f"- Publisher: {row.get('publisher', '')}",
                f"- Homepage: {row.get('homepage_url', '')}",
                f"- OpenAlex 2yr mean citedness proxy: {row.get('openalex_2yr_mean_citedness_proxy', '')}",
                f"- Candidate papers: {row.get('candidate_paper_count', '')}",
                "",
            ]
        )
    lines.extend(["## Candidate Papers", ""])
    for paper in papers:
        lines.extend(
            [
                f"- {paper.get('title', '')}",
                f"  - Journal: {paper.get('journal', '')}",
                f"  - DOI: {paper.get('doi_url', '')}",
                f"  - Article type: {paper.get('article_type', '')}",
                f"  - OA/PDF: {paper.get('pdf_url', '') or 'No OA PDF found'}",
            ]
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def evidence_lookup(rows: list[dict[str, str]]) -> dict[str, dict[str, str]]:
    lookup: dict[str, dict[str, str]] = {}
    for row in rows:
        for key in (clean_text(row.get("source_id")), clean_text(row.get("journal")).lower()):
            if key:
                lookup[key] = row
    return lookup


def parse_float(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).strip()
    match = re.search(r"\d+(?:\.\d+)?", text)
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None


def safe_pdf_name(paper: dict[str, Any]) -> str:
    year = clean_text(paper.get("publication_year")) or "year"
    title = slugify(clean_text(paper.get("title")), "paper")[:90]
    doi = clean_text(paper.get("doi"))
    digest = hashlib.sha1((doi or clean_text(paper.get("openalex_id")) or title).encode("utf-8")).hexdigest()[:8]
    return f"{year}-{title}-{digest}.pdf"


def download_pdf(url: str, output_path: Path) -> bool:
    try:
        raw = http_get(url, accept="application/pdf,*/*", retries=2)
    except Exception:
        return False
    if not raw.startswith(b"%PDF") and b"%PDF" not in raw[:1024]:
        return False
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(raw)
    return True


def finalize(args: argparse.Namespace) -> None:
    payload = read_json(Path(args.candidates), {})
    papers = payload.get("papers", [])
    if not isinstance(papers, list):
        raise SystemExit("Candidate file does not contain a papers list.")
    evidence_rows = read_csv(Path(args.if_evidence))
    lookup = evidence_lookup(evidence_rows)
    min_if = float(args.min_if)
    limit = int(args.limit) if args.limit else 0
    output_dir = Path(args.output_dir)
    pdf_dir = output_dir / "pdfs"
    included: list[dict[str, Any]] = []
    verification_needed: list[dict[str, Any]] = []
    manual_download: list[dict[str, Any]] = []
    for paper in papers:
        if not isinstance(paper, dict):
            continue
        evidence = lookup.get(clean_text(paper.get("source_id"))) or lookup.get(clean_text(paper.get("journal")).lower()) or {}
        official_if = parse_float(evidence.get("official_impact_factor"))
        evidence_url = clean_text(evidence.get("evidence_url"))
        if official_if is None or official_if <= min_if or not evidence_url:
            paper["if_status"] = "official IF > 5 not verified"
            verification_needed.append(paper)
            continue
        paper["official_impact_factor"] = official_if
        paper["official_if_year"] = clean_text(evidence.get("official_if_year"))
        paper["if_evidence_url"] = evidence_url
        paper["if_evidence_note"] = clean_text(evidence.get("evidence_note"))
        paper["if_verified_date"] = clean_text(evidence.get("verified_date"))
        paper["if_status"] = "official IF > 5 verified"
        if limit and len(included) >= limit:
            continue
        if clean_text(paper.get("pdf_url")):
            paper["access_status"] = "pdf-url-available-publisher-page-review-required"
            if args.queue_all_manual:
                manual_download.append(paper)
        else:
            paper["access_status"] = "non-oa-or-no-pdf-url"
            manual_download.append(paper)
        included.append(paper)
    metadata_dir = output_dir / "metadata"
    write_json(metadata_dir / "papers.json", {"papers": included})
    write_csv(metadata_dir / "papers.csv", included, candidate_fieldnames())
    write_manual_download(output_dir / "manual-download.md", manual_download)
    write_if_needed(output_dir / "if-verification-needed.md", verification_needed, journal_evidence_rows(verification_needed), payload.get("config", {}))
    print(str((metadata_dir / "papers.json").resolve()))


def write_manual_download(path: Path, papers: list[dict[str, Any]]) -> None:
    lines = [
        "# Manual Download Queue",
        "",
        "These papers passed official IF filtering but do not have a downloaded local PDF. Ask the user to log in manually through their school/library/publisher page, then process only the explicit batch they confirm.",
        "",
    ]
    if not papers:
        lines.append("No manual downloads needed.")
    for paper in papers:
        lines.extend(
            [
                f"## {paper.get('title', '')}",
                "",
                f"- Journal: {paper.get('journal', '')}",
                f"- Year: {paper.get('publication_year', '')}",
                f"- DOI: {paper.get('doi_url', '')}",
                f"- Publisher/OpenAlex URL: {paper.get('landing_page_url', '') or paper.get('openalex_url', '')}",
                f"- Article type: {paper.get('article_type', '')}",
                f"- IF evidence: {paper.get('official_impact_factor', '')} ({paper.get('if_evidence_url', '')})",
                f"- Access status: {paper.get('access_status', '')}",
                f"- Reason: relevant cross-theme paper needing full-text review.",
                "",
            ]
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Systematic literature review helper.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init = subparsers.add_parser("init-config", help="Write a default review config.")
    init.add_argument("--topic", default="prefabricated modular construction LCA multi-objective optimization")
    init.add_argument("--output", required=True)
    init.add_argument("--mailto", default="")
    init.add_argument("--years", type=int, default=DEFAULT_YEARS)
    init.add_argument("--min-if", type=float, default=DEFAULT_MIN_IF)
    init.add_argument(
        "--keyword-group",
        action="append",
        default=[],
        help="Keyword group as name=term1|term2. Repeat for cross-theme searches.",
    )
    init.add_argument(
        "--query",
        action="append",
        default=[],
        help="Explicit search query. Repeat to override automatic group combinations.",
    )
    init.set_defaults(func=init_config)

    collect_parser = subparsers.add_parser("collect", help="Collect candidate papers and journal IF checklist.")
    collect_parser.add_argument("--config", required=True)
    collect_parser.add_argument("--output-dir", required=True)
    collect_parser.add_argument("--max-results", type=int, default=100)
    collect_parser.add_argument("--rows-per-query", type=int, default=25)
    collect_parser.add_argument("--max-pages-per-query", type=int, default=1)
    collect_parser.add_argument("--sleep", type=float, default=0.25)
    collect_parser.set_defaults(func=collect)

    finalize_parser = subparsers.add_parser("finalize", help="Filter by official IF evidence and create PDF access queues.")
    finalize_parser.add_argument("--candidates", required=True)
    finalize_parser.add_argument("--if-evidence", required=True)
    finalize_parser.add_argument("--output-dir", required=True)
    finalize_parser.add_argument("--min-if", type=float, default=DEFAULT_MIN_IF)
    finalize_parser.add_argument("--limit", type=int, default=0, help="Keep only the top N verified papers in papers.json.")
    finalize_parser.add_argument(
        "--download-oa",
        action="store_true",
        help="Deprecated no-op: PDFs should be saved only after opening the publisher article page and clicking the visible PDF control.",
    )
    finalize_parser.add_argument("--queue-all-manual", action="store_true", help="Add even OA-available-but-not-downloaded papers to manual-download.md.")
    finalize_parser.set_defaults(func=finalize)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    args.func(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
