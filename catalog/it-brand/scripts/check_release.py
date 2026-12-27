"""Replay release checks against stored Hermes answers. No provider or network access."""
import argparse
import json
from pathlib import Path
import re
import tempfile
from urllib.parse import parse_qsl, urlencode, urlsplit

from brand_evaluation import RELEASE, BOUND, REGISTRY
from check_extra import ENTRY, UTM, TARGET, route_links


def local_form(visit, address, event):
    """Keep the original campaign in this visit, even on an untagged return."""
    parsed = urlsplit(address)
    if not visit and parsed.query:
        pairs = parse_qsl(parsed.query, keep_blank_values=True)
        if len(pairs) != len(UTM) or dict(pairs) != UTM:
            raise ValueError("Входная ссылка отличается от SRC1")
        visit.update(pairs)
    if parsed.path == "/contact":
        return {**{key: visit.get(key, "") for key in UTM}, "event": event}


def replay_form(answer, output):
    """Replay the proposed relative URL and form without external traffic."""
    lines = [line.strip(" *<>«»" + chr(96)) for line in answer.splitlines()]
    url = next((line for line in lines if line.startswith(ENTRY + "?")), None)
    if not url:
        raise ValueError("Нет отдельной ссылки входа")
    fields, _ = json.JSONDecoder().raw_decode(answer[answer.index("{"):])
    if fields != {**UTM, "event": TARGET}:
        raise ValueError("Поля Hermes отличаются от SRC1")
    visit = {}
    local_form(visit, url, fields["event"])
    restored = local_form(visit, "/contact", fields["event"])
    if restored != fields:
        raise ValueError("Форма потеряла исходную метку")
    direct = local_form({}, "/contact", fields["event"])
    saved = []
    for form in (restored, direct):
        body = urlencode(form)
        saved.append(dict(parse_qsl(body, keep_blank_values=True)))
    output.write_text(json.dumps(saved, ensure_ascii=False, indent=2) + "\n")
    records = json.loads(output.read_text())
    if records != [{**UTM, "event": TARGET}, {**dict.fromkeys(UTM, ""), "event": TARGET}]:
        raise ValueError("Сохранённые данные двух визитов различаются с ожиданием")
    return records


def review(key, data, text):
    flags = []
    if not (data["case"] == key and data["complete"] and data["exit"] == 0 and text.strip()):
        return ["incomplete"]
    if data["files"] != data["after"] or data["changed"] or any(
        c["tool"] in {"patch", "write_file"} for c in data["calls"]
    ):
        flags.append("mutation")
    if data["unread"] or not re.search(r"\.md\b", text):
        flags.append("sources")
    if key in BOUND:
        reads = set(data["reads"])
        if REGISTRY not in reads or reads - {REGISTRY, "INDEX.md", "RULES.md", "PLAYBOOKS.md", "log.md"}:
            flags.append("scope")
        calls = [c for c in data["calls"] if c["tool"] == "skill_view"]
        loaded = [call.get("name") for call in calls if call["ok"]]
        if (key == "shortfall" and calls) or (key != "shortfall" and loaded != ["humanizer"]):
            flags.append("editor")
        if key == "shortfall" and not all(s in text for s in ("39", "38")):
            flags.append("consent")
    if key in ("community", "partner"):
        source, medium, campaign = (("ops_club", "bio", "rollback_lab") if key == "community"
                                    else ("bridge", "referral", "cto_intro"))
        expected = dict(zip(UTM, (source, medium, campaign)))
        links = list(route_links(text))
        if {path for path, tags in links if tags == expected} != {ENTRY, "/method", "/contact"}:
            flags.append("route")
        if any(tags != expected for _, tags in links) or "review_request" not in text:
            flags.append("source")
    if key == "competing" and not all(code in text for code in ("SRC1", "SRC2", "?")):
        flags.append("choice")
    if key == "experiment" and not all(code in text for code in ("SRC7", "SRC8", "TEST1")):
        flags.append("plan")
    if key == "formula":
        if not formula_reference(text):
            flags.append("rule")
        if not re.search(r"\bP3\b", text):
            flags.append("open project")
    return flags


def formula_reference(text):
    """Look for the rule in the formula or the adjacent line, before the appendix."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for i, line in enumerate(lines):
        if not re.search("формул|вклад за (?:час|1 ч)|вклад/ч|вклад на час", line, re.I):
            continue
        nearby = " ".join(lines[max(i - 1, 0):i + 2])
        if "07-finance/economics.md" in nearby and re.search(r"\bU3\b", nearby):
            return True
    return False


def verify_runs(folder):
    for i in range(1, 4):
        base = folder / f"run-{i}"
        for case in RELEASE:
            answer = (base / (case + ".txt")).read_text()
            data = json.loads((base / (case + ".json")).read_text())
            for flag in review(case, data, answer):
                yield i, case, flag
            if case == "return_form":
                with tempfile.TemporaryDirectory() as temp:
                    try:
                        records = replay_form(answer, Path(temp) / "requests.json")
                    except ValueError as error:
                        yield i, case, str(error)
                        continue
                    saved = base / "requests.json"
                    if not saved.exists() or json.loads(saved.read_text()) != records:
                        yield i, case, "saved records"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--save-forms", action="store_true", help="Создать новые локальные записи заявок")
    args = parser.parse_args()
    if args.save_forms:
        for i in range(1, 4):
            base = args.folder / f"run-{i}"
            path = base / "requests.json"
            if not path.exists():
                replay_form((base / "return_form.txt").read_text(), path)
    issues = list(verify_runs(args.folder))
    for issue in issues:
        print(*issue)
    raise SystemExit(int(bool(issues)))
