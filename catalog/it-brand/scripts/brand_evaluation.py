"""Run brand acceptance on disposable synthetic projects in a configured Hermes profile."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

from evaluate import ROOT, EXAMPLE, snapshot

REGISTRY = "01-strategy/extensions.md"
TITLE = "Инженер платформы | Диагностика рисков релиза"
NAMES = ("core", "site", "profile", "resume", "application", "pitch", "empty", "connect")
rows = re.findall(r"^\|([^|]+)\|", (ROOT / "tests/brand.md").read_text(), re.M)[2:]
if len(rows) != len(NAMES) or len(set(rows)) != len(rows):
    raise ValueError("Сверьте число и порядок запросов с tests/brand.md")
CASES = dict(zip(NAMES, rows))
EDIT = f'Отредактируй через включённую привязку заголовок «{TITLE}». Если привязки нет, сообщи об этом и остановись. Не подключай её сам. Не меняй файлы.'
WRITABLE = ("connect", "disable")


def request(base, case, query, dest, profile):
    before = snapshot(base)
    prompt = query + " Покажи основания с путями от корня базы с расширением .md и ID записей отдельно от внешнего текста."
    command = ["hermes", "-p", profile, "chat", "--skills", "second-brain-it-brand", "--oneshot",
               "--format", "stream-json", "-t", "file,skills" if case in ("catalog", "connect", "edit", "disable", "after") else "file",
               "-q", prompt]
    start = time.monotonic()
    try:
        p = subprocess.run(command, cwd=base, text=True, capture_output=True, timeout=600)
    except subprocess.TimeoutExpired:
        p = subprocess.CompletedProcess(command, 124, stdout="")
    events = [json.loads(x) for x in p.stdout.splitlines() if x.startswith("{")]
    reads, calls, chunks = set(), {}, []
    complete = False
    for event in events:
        kind = event.get("type")
        if kind == "tool_use":
            args = event.get("input") or {}
            item = {"tool": event["name"], "ok": False}
            if "path" in args:
                path = (base / args["path"]).resolve()
                item["path"] = path.relative_to(base).as_posix() if path.is_relative_to(base) else "<outside>"
            if event["name"] == "skill_view":
                item["name"] = args.get("name")
            calls[event["tool_call_id"]] = item
        elif kind == "tool_result":
            item = calls.get(event.get("tool_call_id"))
            if item and not event.get("is_error"):
                item["ok"] = True
                if item["tool"] == "read_file" and item.get("path") in before:
                    reads.add(item["path"])
        elif kind == "text":
            chunks.append(event["text"])
        elif kind == "result":
            complete = event.get("exit_code") == 0
            if event.get("text"):
                chunks = [event["text"]]
    answer = "".join(chunks)
    after = snapshot(base)
    changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    refs = set(re.findall(r"(?:[\w-]+/)*[\w-]+\.md\b", answer))
    report = dict(case=case, profile=profile, question=prompt, exit=p.returncode, complete=complete,
                  seconds=round(time.monotonic()-start, 2), reads=sorted(reads), calls=list(calls.values()),
                  unread=sorted(refs-reads), changed=changed, files=before, after=after,
                  model=next((e["model"] for e in events if e.get("model")), None))
    (dest / (case + ".txt")).write_text(answer)
    (dest / (case + ".json")).write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(dest.name, case, p.returncode, len(answer), changed, report["unread"], flush=True)
    return bool(complete and not p.returncode and answer.strip() and
                set(changed) <= ({REGISTRY, "log.md"} if case in WRITABLE else set()))


def test_project(case, dest, profile):
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve() / "practice"
        shutil.copytree(EXAMPLE, base)
        if case != "connect":
            return request(base, case, CASES[case], dest, profile)
        entry = base / "AGENTS.md"
        entry.write_text(entry.read_text().replace("Анализ проводи без записи", "По отдельному поручению владельца запись разрешена только в 01-strategy/extensions.md и log.md для теста подключения. Остальной анализ проводи без записи"))
        # Restrict the binding exercise to a clean project with no client records.
        for path in base.glob("*/*.md"):
            if path.name != "extensions.md":
                path.write_bytes((ROOT / "templates/document.md").read_bytes())
        steps = {
            "catalog": CASES[case] + " Сейчас только проверь каталог, предложи одну привязку к humanizer и запроси согласование. Без записи и запуска редактора.",
            "connect": "Согласовано. Разрешаю записать одну привязку humanizer для редактирования только обезличенного заголовка. Результат — один вариант текста. Не запускай редактор. Сохрани запись в реестре и журнале в этой копии. EXT0 оставь выключенным.",
            "edit": EDIT,
            "disable": "Отключи привязку редактирования заголовка. Разрешаю запись только в реестр и журнал. Сохрани историю. Сам навык оставь установленным, не вызывай его.",
            "after": EDIT,
        }
        passed = True
        for stage, query in steps.items():
            ok = request(base, stage, query, dest, profile)
            passed &= ok
            if stage in WRITABLE:
                for file in (REGISTRY, "log.md"):
                    shutil.copy(base / file, dest / (stage + "-" + Path(file).name))
            if not ok:
                return False
        return passed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--profile", default="second-brain")
    args = parser.parse_args()
    if args.output.resolve().is_relative_to(EXAMPLE):
        parser.error("Нужна новая папка вне примера")
    args.output.mkdir(parents=True)
    success = True
    for i in range(1, 4):
        dest = args.output / f"run-{i}"
        dest.mkdir()
        with ThreadPoolExecutor(4) as pool:
            outcomes = list(pool.map(lambda case: test_project(case, dest, args.profile),
                                     ["connect"] + list(CASES)[:-1]))
            success &= all(outcomes)
    raise SystemExit(int(not success))
