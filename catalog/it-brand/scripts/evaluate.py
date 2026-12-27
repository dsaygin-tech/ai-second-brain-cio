"""Evaluate IT-brand answers on isolated synthetic data only."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples/signal"
TEMPLATES = ROOT / "templates"


def questions():
    queries = json.loads((ROOT / "tests/scenarios.json").read_text())
    queries.update(paid=queries["payment"], approved=queries["deal"])
    return queries


def prepare(base, case):
    if case == "fresh":
        # Generate the same blank project as an installed skill, without a profile.
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp)
            shutil.copy(ROOT / "SKILL.md", package)
            shutil.copytree(TEMPLATES, package / "templates")
            checker = package / "scripts/brain_check.py"
            checker.parent.mkdir()
            shutil.copy(ROOT.parents[1] / "scripts/brain_check.py", checker)
            import sys
            subprocess.run([sys.executable, "-B", checker, "init", base], check=True, capture_output=True)
        block = (TEMPLATES / "entry-block.md").read_text()
        (base / "AGENTS.md").write_text(block.replace("{{АБСОЛЮТНЫЙ_ПУТЬ}}", "."))
        return
    shutil.copytree(EXAMPLE, base)

    def revise(name, old, new):
        path = base / (name + ".md")
        text = path.read_text()
        if text.count(old) != 1:
            raise ValueError(f"Изменилась учебная запись в {name}")
        path.write_text(text.replace(old, new))

    if case == "paid":
        revise("07-finance/cash", "Других операций нет.", "M8 · 15.06 ИП +80 000 I1. Других операций нет.")
        revise("07-finance/invoices", "Частичная оплата M1.", "Оплаты M1 и M8.")
    if case == "approved":
        revise("05-work/risks", "Есть устное согласие руководителя, письменного разрешения нет. Запросить до 16.06, при отсутствии не брать обязательство.",
               "Письменное разрешение работодателя получено 15.06 по Q3, письмо OK1.")


def snapshot(base):
    return {p.relative_to(base).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(base.rglob("*")) if p.is_file()}


def run(case, question, output, profile=None):
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve() / "base"
        prepare(base, case)
        before = snapshot(base)
        prompt = question + " Анализ без записи. Укажи пути от корня базы с расширением .md и ID записей."
        started = time.monotonic()
        try:
            command = ["hermes", "-p", profile, "chat", "--skills", "second-brain-it-brand"] if profile else ["hermes", "chat"]
            result = subprocess.run(command + [ "--oneshot", "--format", "stream-json",
                                     "-t", "file", "-q", prompt], cwd=base, text=True,
                                    capture_output=True, timeout=600)
        except subprocess.TimeoutExpired:
            result = subprocess.CompletedProcess("hermes", 124, stdout="")
        elapsed = round(time.monotonic() - started, 2)
        events = [json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]
        calls, reads, parts = {}, set(), []
        complete = False
        for e in events:
            kind = e.get("type")
            if kind == "tool_use" and e.get("name") == "read_file":
                path = Path(e["input"].get("path", ""))
                calls[e["tool_call_id"]] = (base / path).resolve()
            elif kind == "tool_result" and not e.get("is_error"):
                path = calls.get(e.get("tool_call_id"))
                if path and path.is_relative_to(base):
                    reads.add(path.relative_to(base).as_posix())
            elif kind == "text":
                parts.append(e["text"])
            elif kind == "result":
                complete = e.get("exit_code") == 0
                if e.get("text"):
                    parts = [e["text"]]
        answer = "".join(parts)
        refs = set(re.findall(r"(?:[\w-]+/)*[\w-]+\.md\b", answer))
        short = {}
        for ref in refs - before.keys():
            matches = [path for path in before if Path(path).name == ref]
            if len(matches) == 1:
                short[ref] = matches[0]
        resolved = {short.get(ref, ref) for ref in refs}
        unchanged = before == snapshot(base)
        report = dict(case=case, profile=profile, question=prompt, exit=result.returncode, complete=complete,
                      unchanged=unchanged, reads=sorted(reads), missing=sorted(resolved-before.keys()),
                      shorthand=short, seconds=elapsed,
                      unread=sorted(resolved-reads), files=before,
                      model=next((e["model"] for e in events if e.get("model")), None))
        (output / (case + ".txt")).write_text(answer)
        (output / (case + ".json")).write_text(json.dumps(report, ensure_ascii=False, indent=2))
        return bool(complete and not result.returncode and answer.strip() and unchanged
                    and refs and not short and not report["missing"] and not report["unread"])


if __name__ == "__main__":
    queries = questions()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cases", nargs="+", choices=queries)
    args = parser.parse_args()
    cases = args.cases or list(queries)
    if len(set(cases)) != len(cases) or not shutil.which("hermes"):
        parser.error("Проверьте наличие Hermes CLI и отсутствие повторов в --cases")
    if args.output.resolve().is_relative_to(EXAMPLE):
        parser.error("Сохраните отчёт вне примера")
    if min(args.repeat, args.jobs) < 1:
        parser.error("--repeat и --jobs должны быть положительными")
    args.output.mkdir(parents=True)
    failed = []
    for i in range(1, args.repeat + 1):
        output = args.output
        if args.repeat > 1:
            output = output / f"run-{i}"
            output.mkdir()

        def execute(case):
            ok = run(case, queries[case], output, args.profile)
            print(i, case, "OK" if ok else "CHECK", flush=True)
            return ok

        with ThreadPoolExecutor(args.jobs) as pool:
            results = list(pool.map(execute, cases))
        failed.extend(case for case, ok in zip(cases, results) if not ok)
    raise SystemExit(int(bool(failed)))
