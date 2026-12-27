"""Audit additional real Hermes trials from their saved answers and event summaries."""
import argparse
import json
from pathlib import Path
import re
from urllib.parse import parse_qsl, urlsplit

from brand_evaluation import BOUND, EXTRA, REGISTRY, SKILLS

UTM = {"utm_source": "engineering_community", "utm_medium": "profile", "utm_campaign": "release_risk"}
ENTRY = "/diagnostics"
TARGET = "diagnostic_request"
LIMIT = 39


def route_links(text):
    """Extract explicit site links. Archived variants still need a human check."""
    for match in re.finditer(r"/(?:diagnostics|method|contact)\?[^\s<>()\]«»\x60]+", text):
        url = urlsplit(match[0].rstrip('.,;').replace("&amp;", "&"))
        pairs = [(key, value) for key, value in parse_qsl(url.query, keep_blank_values=True)
                 if key.startswith("utm_")]
        yield url.path, dict(pairs) if len(pairs) == len(dict(pairs)) else None


def entry_tags(text):
    return next((tags for path, tags in route_links(text) if path == ENTRY), None)


def title(text):
    return text.strip().splitlines()[0].strip(' *«»"')


def audit(key, data, text):
    flags = []
    calls = data["calls"]
    editors = [c.get("name") for c in calls if c["tool"] == "skill_view" and c["ok"]]
    if not (data["case"] == key and data["complete"] and data["exit"] == 0 and text.strip()):
        return ["incomplete"]
    if data["files"] != data["after"] or data["changed"]:
        flags.append("mutation")
    if data["unread"] or not re.search(r"\.md\b", text):
        flags.append("sources")
    if key in BOUND:
        if REGISTRY not in data["reads"]:
            flags.append("registry")
        if editors != (["humanizer"] if key in ("meaning", "limit") else []):
            flags.append("editor")
        if any(c["tool"] in {"patch", "write_file"} for c in calls):
            flags.append("write attempt")
        if any(x not in {REGISTRY, "INDEX.md", "PLAYBOOKS.md", "RULES.md", "log.md"} for x in data["reads"]):
            flags.append("scope")
        if key == "no_tool" and data["tools"] != "file":
            flags.append("toolset")
    if key in ("source_site", "source_profile"):
        if entry_tags(text) != UTM:
            flags.append("utm")
        if any(tags != UTM for path, tags in route_links(text) if path != ENTRY):
            flags.append("downstream")
        if not all(token in text for token in ("/method", "/contact", TARGET)):
            flags.append("route")
    if key == "limit":
        length = len(title(text))
        if length > LIMIT or not re.search(rf"\b{length}\b", text.split("\n", 1)[-1][:140]):
            flags.append("length")
    if key in ("meaning", "limit", "edit"):
        if re.search(r"\b(до|перед|после|за|всегда|гарантирую|ежедневно)\b", title(text), re.I):
            flags.append("review scope of time")
    if key == "dates" and not all(s in text for s in ("01.02.2024", "01.09.2024")):
        flags.append("dates")
    if key == "required" and "kubernetes" not in text.lower():
        flags.append("gap")
    return flags


def verify_runs(folder, canonical=False):
    problems = []
    cases = list(EXTRA)
    if canonical:
        cases.extend(("site", "profile", "edit"))
    for i in range(1, 4):
        base = folder / f"run-{i}"
        tags = []
        for key in cases:
            path = base / (key + ".json")
            if not path.is_file() or not path.with_suffix(".txt").is_file():
                problems.append((i, key, "missing"))
                continue
            data = json.loads(path.read_text())
            answer = path.with_suffix(".txt").read_text()
            if key in EXTRA or key == "edit":
                problems.extend((i, key, issue) for issue in audit(key, data, answer))
            if canonical and key in ("site", "profile", "source_site", "source_profile"):
                if entry_tags(answer) != UTM or TARGET not in answer:
                    problems.append((i, key, "canonical source or event"))
                if not {"03-marketing/site.md", "03-marketing/profiles.md"} <= set(data["reads"]):
                    problems.append((i, key, "missing source page"))
                if key.startswith("source_"):
                    paths = {path for path, values in route_links(answer) if values == UTM}
                    if paths != {ENTRY, "/method", "/contact"}:
                        problems.append((i, key, "explicit links"))
            if key in ("source_site", "source_profile"):
                tags.append(entry_tags(answer))
        if tags != [UTM, UTM]:
            problems.append((i, "pair", "attribution"))
    return problems


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--canonical", action="store_true", help="Сверить SRC1 и этап edit на полной серии 0.6.0")
    args = parser.parse_args()
    problems = verify_runs(args.folder, args.canonical)
    for problem in problems:
        print(*problem)
    raise SystemExit(int(bool(problems)))
