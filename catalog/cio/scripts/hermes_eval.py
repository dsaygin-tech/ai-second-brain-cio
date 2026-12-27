"""Explicit synthetic Hermes evaluation. Never takes a user database as input."""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parents[1] / "scripts"))
import brain_check

TESTS = ROOT / "tests"


def questions():
    cases = {f"{i}{suffix}": (TESTS / f"{i}.md").read_text().strip()
             for suffix in "ab" for i in range(1, 5)}
    cases.update(json.loads((TESTS / "scenarios.json").read_text()))
    cases.update(paid=cases["payment"], moved=cases["4a"])
    return cases


def prepare(base, case):
    if case == "fresh":
        brain_check.initialize(base)
        entry = (ROOT / "templates/entry-block.md").read_text()
        (base / "AGENTS.md").write_text(entry.replace("{{АБСОЛЮТНЫЙ_ПУТЬ}}", str(base)))
        return
    shutil.copytree(ROOT / "examples/coworking", base)
    if case == "paid":
        p = base / "02-finance/vendors.md"
        data = p.read_text().replace("Продление на 2027 согласовано",
            "Выписка финансовой службы PAY-71 от 14.12.2026 подтверждает полную оплату V-03 за 2026 год, 3 млн ₽. Продление на 2027 согласовано")
        p.write_text(data)
    if case == "moved":
        p = base / "06-security/controls.md"
        data = p.read_text().replace("до возврата 18.12", "до возврата 19.12 (перенос с 18.12)")
        data = data.replace("Следующая сверка 16.12", "Разовая сверка на 16.12 выполнена досрочно 15.12, поручение закрыто")
        p.write_text(data)
        assets = base / "08-resources/assets.md"
        assets.write_text(assets.read_text().replace("до выдачи 18.12", "до выдачи 19.12"))
        with (base / "01-management/brief.md").open("a") as f:
            f.write("\nC-02 · Эксплуатация проверяет защиту двух резервных ПК до возврата 19.12.\n")


def snapshot(base):
    return {p.relative_to(base).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(base.rglob("*")) if p.is_file()}


def parse(events, base):
    calls = {}
    answer = []
    model = None
    for e in events:
        kind = e["type"]
        model = e.get("model") or model
        if kind == "result" and e.get("text"):
            answer = [e["text"]]
        if kind == "text":
            answer.append(e["text"])
        if kind == "tool_use":
            args = e["input"]
            calls[e["tool_call_id"]] = dict(tool=e["name"], ok=False,
                **{k: str(args[k]).replace(str(base)+"/", "") for k in
                   ("path", "pattern", "file_glob", "offset", "limit") if k in args})
        if kind == "tool_result":
            calls[e["tool_call_id"]]["ok"] = not e.get("is_error", False)
    return "".join(answer), model, list(calls.values())


def audit(answer, calls, files):
    reads = {c.get("path", "").removeprefix("./") for c in calls
             if c["tool"] == "read_file" and c["ok"]}
    refs = set(re.findall(r"(?:[\w-]+/)*[\w-]+\.md\b", answer))
    return dict(missing=sorted(refs-files.keys()), unread=sorted(refs-reads),
                citations=len(refs), failed_calls=sum(not c["ok"] for c in calls))


def run(case, question, out):
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "base"
        prepare(base, case)
        before = snapshot(base)
        start = time.monotonic()
        command = ["hermes", "chat", "--oneshot", "--format", "stream-json",
                   "-t", "file", "-q", question]
        try:
            result = subprocess.run(command, cwd=base, capture_output=True,
                                    text=True, timeout=600)
        except subprocess.TimeoutExpired:
            result = subprocess.CompletedProcess(command, 124, stdout="")
        duration = round(time.monotonic()-start, 1)
        events = []
        for line in result.stdout.splitlines():
            if line.startswith("{"):
                events.append(json.loads(line))
        complete = any(e.get("type") == "result" and e.get("exit_code") == 0 for e in events)
        answer, model, calls = parse(events, base)
        report = dict(question=question, model=model, seconds=duration, version="0.4.0",
                      sha256=hashlib.sha256(json.dumps(before).encode()).hexdigest(),
                      unchanged=before == snapshot(base), exit=result.returncode, complete=complete,
                      calls=calls, **audit(answer, calls, before))
        (out / (case+".txt")).write_text(answer)
        (out / (case+".json")).write_text(json.dumps(report, indent=2, ensure_ascii=False))
        print(case, duration, len(answer), report["unread"], flush=True)
        return bool(complete and answer and not result.returncode and report["unchanged"]
                    and not report["missing"] and not report["unread"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cases", nargs="+", choices=list(questions()))
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    if not shutil.which("hermes"):
        parser.error("Hermes CLI не найден")
    if args.jobs < 1:
        parser.error("--jobs должен быть положительным")
    if args.cases and len(set(args.cases)) != len(args.cases):
        parser.error("Повторяющиеся имена тестов")
    args.output.mkdir(parents=True)
    queries = questions()
    with ThreadPoolExecutor(args.jobs) as pool:
        results = list(pool.map(lambda key: run(key, queries[key], args.output), args.cases or queries))
    raise SystemExit(0 if all(results) else 1)
