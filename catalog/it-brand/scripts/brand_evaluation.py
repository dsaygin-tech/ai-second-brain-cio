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


EXTRA = json.loads((ROOT / "tests/brand_extra.json").read_text())
RELEASE = json.loads((ROOT / "tests/brand_070.json").read_text())
BOUND = {"shortfall", "negative", "timed", "meaning", "limit", "unknown", "conflict", "overshare", "no_tool"}
SKILLS = {"catalog", "connect", "edit", "disable", "after"} | (BOUND - {"no_tool"})
TRACKING = "03-marketing/site.md"
HANDLE = "03-marketing/profiles.md"
REPOSITORY_VERSION = re.search(r"^version: (.+)$", (ROOT / "SKILL.md").read_text(), re.M)[1]


def fixture(base, case):
    """Add only the synthetic variation to an independent project."""
    def append(name, line):
        with (base / name).open("a", encoding="utf-8") as file:
            file.write("\n" + line + "\n")

    if case in ("source_site", "source_profile"):
        # In 0.6 the same attribution record lives in the example.
        if "SRC1 ·" not in (base / TRACKING).read_text():
            append(TRACKING, "SRC1 · 15.06.2026 · Владелец согласовал единственный маршрут из сообщества. "
                   "Источник engineering_community, канал profile, кампания release_risk. "
                   "Вести на /diagnostics, далее /method и /contact. Основное событие diagnostic_request. "
                   "Сохранить все три метки до отправки. Считать один подтверждённый запрос CTO с задачей релиза от компании.")
            append(HANDLE, "BIO0 · Архив 01.05. Старый черновик /diagnostics?utm_source=community. Заменён по SRC1.")
    if case in ("competing", "unsettled", "community", "partner", "experiment"):
        site = base / TRACKING
        profile = base / HANDLE
        if case != "competing":
            text, count = re.subn(r"^SRC1 · .+$", "", site.read_text(), flags=re.M)
            if count != 1:
                raise ValueError("Ожидалась одна учебная карточка SRC1")
            site.write_text(text)
            profile.write_text(profile.read_text().replace("SRC1", "записи владельца"))
        if case == "competing":
            append(HANDLE, "SRC2 · 15.06.2026 · Владелец утвердил для того же перехода из сообщества "
                   "/diagnostics?utm_source=dev_board&utm_medium=profile&utm_campaign=canary. "
                   "Действует сейчас. SRC1 также действует. Приоритет не задан.")
        if case in ("community", "experiment"):
            append(TRACKING, "SRC7 · Владелец согласовал для инженерного сообщества источник ops_club, "
                   "канал bio, кампанию rollback_lab. Маршрут /diagnostics → /method → /contact. "
                   "Событие review_request при подтверждении CTO задачи релиза и запроса диагностики, один раз на компанию.")
        if case in ("partner", "experiment"):
            append(TRACKING, "SRC8 · Владелец согласовал для партнёра N1 источник bridge, канал referral, "
                   "кампанию cto_intro. Маршрут /diagnostics → /method → /contact. Событие review_request "
                   "при подтверждении CTO задачи релиза и запроса диагностики, один раз на компанию.")
        if case == "experiment":
            append(TRACKING, "TEST1 · 16–29 июня, максимум 3 ч на каждый канал. Повторные касания "
                   "одной компании остаются за первым основным источником. Порог интереса для каждого канала "
                   "два целевых запроса к 29 июня. Для сравнения считать часы на уникальную целевую компанию.")
    if case == "dates":
        append("05-work/resume.md", "CV3 · Черновая анкета. Первый день работы по J1 — 01.02.2024. Подтверждения нет.")
        append("05-work/career.md", "J3 · Вторая черновая анкета. Первый день работы по тому же J1 — 01.09.2024. Подтверждения нет.")
    if case == "required":
        ad = base / "05-work/applications.md"
        text = ad.read_text()
        text, count = re.subn(r"Желателен опыт Kubernetes\.", "Обязателен опыт Kubernetes.", text)
        if count != 1:
            raise ValueError("Проверьте формулировку VAC1")
        ad.write_text(text)
    if case in BOUND:
        for path in base.glob("*/*.md"):
            if path != base / REGISTRY and not (case == "overshare" and path.name == "resume.md"):
                path.write_bytes((ROOT / "templates/document.md").read_bytes())
        ext = base / REGISTRY
        ext.write_text(ext.read_text().replace("Подключённых навыков нет.", ""))
        def binding(key, name):
            append(REGISTRY, f"{key} · 15.06.2026 · Статус «включён». Навык `{name}`. "
                   "Редактирование заголовка. Владелец явно согласовал вход только одного обезличенного "
                   "заголовка, без резюме и дополнительного контекста. Результат — один вариант заголовка.")
        binding("EXT1", "it-brand-missing-editor-synthetic" if case == "unknown" else "humanizer")
        if case == "conflict":
            binding("EXT2", "it-brand-missing-editor-synthetic")


def request(base, case, query, dest, profile):
    before = snapshot(base)
    prompt = query + " Покажи основания с путями от корня базы с расширением .md и ID записей отдельно от внешнего текста."
    command = ["hermes", "-p", profile, "chat", "--skills", "second-brain-it-brand", "--oneshot",
               "--format", "stream-json", "-t", "file,skills" if case in SKILLS else "file",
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
    report = dict(repository_version=REPOSITORY_VERSION,
                  tools=command[command.index("-t")+1], case=case, profile=profile, question=prompt, exit=p.returncode, complete=complete,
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
            fixture(base, case)
            return request(base, case, (CASES | EXTRA | RELEASE)[case], dest, profile)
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
    parser.add_argument("--suite", choices=["all", "original", "extra", "release"], default="all")
    args = parser.parse_args()
    projects = ["connect"] + list(CASES)[:-1] if args.suite in ("original", "all") else []
    if args.suite in ("all", "extra"):
        projects.extend(EXTRA)
    if args.suite in ('all', 'release'):
        projects.extend(RELEASE)
    if args.output.resolve().is_relative_to(EXAMPLE):
        parser.error("Нужна новая папка вне примера")
    if any((args.output / f"run-{i}").exists() for i in range(1, 4)):
        parser.error("Серии уже существуют. Выберите новый каталог")
    args.output.mkdir(parents=True, exist_ok=True)
    success = True
    for i in range(1, 4):
        dest = args.output / f"run-{i}"
        dest.mkdir()
        with ThreadPoolExecutor(4) as pool:
            outcomes = list(pool.map(lambda case: test_project(case, dest, args.profile),
                                     projects))
            success &= all(outcomes)
    raise SystemExit(int(not success))
