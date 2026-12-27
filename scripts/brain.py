"""Manage independent Second Brain projects across Hermes profiles."""
import argparse
from datetime import datetime
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

import agents
import manage
import profile_config

ROOT = Path(os.getenv("SECOND_BRAIN_HOME") or Path.home() / "Documents/SecondBrains").expanduser().resolve()
DEFAULT = manage.NAME.removeprefix("second-brain-")
CONTEXT = r"[a-z0-9][a-z0-9-]*"
PROJECT = r"[\w][\w .-]*"
ERRORS = (OSError, ValueError, subprocess.CalledProcessError)


def safe(path):
    if path.is_symlink():
        raise ValueError(f"Символическая ссылка: {path}")
    return path


def run(package, script, *args, quiet=False):
    skills = package.parent
    if skills.name == "note-taking":
        skills = skills.parent
    result = subprocess.run([sys.executable, "-B", package / "scripts" / script, *args],
                            env=dict(os.environ, HERMES_HOME=str(skills.parent)),
                            stdout=subprocess.PIPE if quiet else None, text=True)
    if result.returncode and quiet:
        print(result.stdout, file=sys.stderr)
    result.check_returncode()


def validate(base, skill, legacy=False):
    if not safe(base).is_dir():
        raise ValueError(f"Нет проекта {base}")
    for path in base.rglob("*"):
        if path.is_symlink() or (path.is_file() and path.stat().st_nlink > 1):
            raise ValueError(f"Ссылка внутри проекта: {path}")
    index = (base / "INDEX.md").read_text(encoding="utf8")
    tags = [s.strip() for s in index.splitlines() if s.strip().startswith("<!-- second-brain:skill=")]
    old_cio = legacy and skill == manage.NAME and not tags and all(
        (base / name).is_file() for name in (
            "07-governance/mandate.md", "02-finance/budget.md", "08-resources/investments.md"
        )
    )
    if not old_cio and tags != [f"<!-- second-brain:skill={skill} -->"]:
        raise ValueError(f"Проверьте метку {skill} в INDEX.md и необходимость миграции")
    for name in manage.brain_check.ENTRY_FILES:
        entry = base / name
        if entry.is_file():
            markers = re.findall(r"<!-- (second-brain[^: ]*):start -->", entry.read_text(encoding="utf8"))
            if any(m != skill and not (legacy and m == "second-brain") for m in markers):
                raise ValueError(f"Чужой блок в {entry}")


def check(package, base, quiet=False):
    run(package, "brain_check.py", "check", base, quiet=quiet)
    entry = manage.brain_check.hermes_entry(base)
    if not entry or entry.parent != base:
        raise ValueError("Нужен локальный входной файл Hermes")


def initialize(base, skill, package, agent, files=None):
    if base.exists():
        raise ValueError(f"Путь уже существует: {base}")
    base.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".brain-", dir=base.parent) as tmp:
        stage = Path(tmp) / base.name
        run(package, "brain_check.py", "init", stage, quiet=files is not None)
        block = (package / "templates/entry-block.md").read_text(encoding="utf8")
        with (stage / "AGENTS.md").open("x", encoding="utf8") as out:
            out.write(block.replace("{{АБСОЛЮТНЫЙ_ПУТЬ}}", str(base)))
        meta = (package / "SKILL.md").read_text(encoding="utf8")
        version = re.search(r"^version: (\d+\.\d+\.\d+)$", meta, re.M)
        if version:
            with (stage / "log.md").open("a", encoding="utf8") as log:
                log.write(f"\n<!-- {skill}:init:{version[1]} -->\n")
        agents.bind(stage, base.parent.name, agent, package)
        validate(stage, skill)
        check(package, stage, quiet=files is not None)
        if base.exists() or base.is_symlink():
            raise ValueError("Путь уже занят")
        if agents.owner(stage, base.parent.name) != agent:
            raise ValueError("Не удалось проверить привязку агента")
        with profile_config.configure(files or {}, base.parent.parent):
            stage.rename(base)
    print("Создан проект:", base)


def folder(base):
    return safe(base.parent / ".second-brain-backups")


def snapshots(base, skill, owner):
    paths = []
    for p in folder(base).glob(skill + "-*"):
        if not p.is_symlink() and safe(p / base.name).is_dir():
            if owner and agents.owner(p / base.name, base.parent.name) == owner:
                paths.append(p / base.name)
    return sorted(paths, key=lambda p: p.parent.stat().st_mtime_ns, reverse=True)


def stamp(snapshot):
    return datetime.fromtimestamp(snapshot.parent.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")


def restore(base, skill, snapshot, apply, owner):
    matches = [p for p in snapshots(base, skill, owner) if p.parent.name == snapshot]
    if not matches:
        raise ValueError("Укажите ID копии из команды backups для этого проекта")
    source = matches[0]
    validate(source, skill, legacy=True)
    if base.exists():
        validate(base, skill, legacy=True)
    print(f"{source} → {base}", flush=True)
    package = agents.package(owner, skill)
    check(package, source)
    if not apply:
        print("Предпросмотр. Для восстановления добавьте --apply.")
        return
    with tempfile.TemporaryDirectory(prefix=".brain-", dir=base.parent) as tmp:
        stage, old = Path(tmp) / "new", Path(tmp) / "old"
        shutil.copytree(source, stage)
        if base.exists():
            manage.backup(base, folder(base), skill)
            base.rename(old)
        try:
            stage.rename(base)
            check(package, base)
        except BaseException:
            if base.exists():
                base.rename(stage)
            if old.exists():
                old.rename(base)
            raise
    print("Восстановлено:", base)


def operate(args, base):
    context = base.parent.name
    skill = "second-brain-" + context
    action = args.action
    safe(base)
    if action == "init":
        initialize(base, skill, agents.package(args.agent, skill), args.agent)
        return
    owner = agents.owner(base)
    if action == "bind":
        if owner and owner != args.agent and not args.apply:
            raise ValueError(f"Смена агента {owner} → {args.agent} требует --apply")
        package = agents.package(args.agent, skill)
        validate(base, skill, legacy=True)
        check(package, base)
        if owner == args.agent:
            print("Проект уже привязан:", owner)
            return
        manage.backup(base, folder(base), skill)
        agents.bind(base, context, args.agent, package)
        print(f"{base} → {args.agent}")
        return
    if args.agent and owner != args.agent and (args.all or action == "list"):
        return
    if args.all:
        print(f"== {context}/{base.name} ({owner or 'нет агента'}) ==", flush=True)
    if action == "list":
        status = "НЕ ПРИВЯЗАН"
        if owner:
            try:
                agents.package(owner, skill)
                validate(base, skill)
                status = "OK"
            except (OSError, ValueError) as error:
                status = str(error)
        copies = snapshots(base, skill, owner)
        latest = stamp(copies[0]) if copies else "—"
        version = agents.metadata(base).get("version") or "—"
        print(f"{context}/{base.name}\t{owner or '—'}\t{skill}\t{version}\t{latest}\t{status}")
        return
    if action in ("restore", "backups") and not base.exists():
        owner = args.agent
    if not owner:
        raise ValueError("Нужна привязка через bind. Для удалённого проекта укажите --agent")
    if args.agent and args.agent != owner:
        raise ValueError(f"Проект закреплён за агентом {owner}")
    if action == "backups":
        for p in snapshots(base, skill, owner):
            print(stamp(p), p.parent.name)
        return
    if action == "restore":
        restore(base, skill, args.snapshot, args.apply, owner)
        return
    validate(base, skill, legacy=action == "migrate")
    if action == "backup":
        manage.backup(base, folder(base), skill)
        return
    package = agents.package(owner, skill)
    if action == "migrate":
        folder(base)
        run(package, "manage.py", "update", "--agent", owner, "--migrate", base,
            *(["--apply"] if args.apply else []))
    else:
        check(package, base)
        if action == "open":
            subprocess.run(["hermes", "-p", owner], cwd=base, check=True,
                           env=dict(os.environ, HERMES_HOME=str(agents.profile(owner))))


def projects(directory):
    if safe(directory).is_dir():
        for p in sorted(directory.iterdir()):
            if re.fullmatch(PROJECT, p.name) and (p.is_symlink() or p.is_dir()):
                yield p


def wizard(args):
    def ask(label, default):
        return input(f"{label} [{default}]: ").strip() or str(default)

    print("Настройка Second Brain. Enter принимает значение в скобках.")
    context = args.context or ask("Контекст (" + ", ".join(manage.CATALOG) + ")", DEFAULT)
    if not re.fullmatch(CONTEXT, context):
        raise ValueError("Недопустимый контекст")
    skill = "second-brain-" + context
    choices = []
    for agent in agents.available():
        try:
            agents.package(agent, skill)
        except (ValueError, OSError):
            continue
        choices.append(agent)
    if not choices:
        raise ValueError(f"Установите {skill} в профиль Hermes (./install.sh --context {context} --agent ИМЯ)")
    preferred = "second-brain" if "second-brain" in choices else choices[0]
    agent = args.agent or ask("Профиль Hermes (" + ", ".join(choices) + ")", preferred)
    package = agents.package(agent, skill)
    home = agents.profile(agent)
    files = profile_config.settings(home)
    entry = profile_config.env_entry(files[home / ".env"] or "")
    default = entry.value if entry and entry.value else ROOT
    root = Path(ask("Общий каталог баз", default)).expanduser().resolve()
    name = ask("Имя нового проекта", "company-a")
    if not re.fullmatch(PROJECT, name):
        raise ValueError("Недопустимое имя проекта")
    base = safe(safe(root / context) / name)
    initialize(base, skill, package, agent, files)
    print(f"Локальное подключение проверено: {context}/{name} → {agent} ({skill})")
    print(f"Настройки проверены: {home / '.env'}, {home / 'config.yaml'}")
    print("Начните новую сессию Hermes:")
    if root != ROOT:
        print("export SECOND_BRAIN_HOME=" + shlex.quote(str(root)))
    print("./brain.sh open " + shlex.quote(f"{context}/{name}"))
    print("\nСтартовый промпт:")
    print(f"Используй навык {skill}. Проведи первичное интервью по проекту «{name}». "
          "База уже создана. Прочитай INDEX.md и RULES.md, проверь существующие записи. "
          "Работай только с этой базой. Начни с вопроса о ближайшем решении, "
          "которое мне предстоит принять. Задавай по одному вопросу.")


def main():
    parser = argparse.ArgumentParser(prog=os.getenv("BRAIN_COMMAND", "brain.sh"), description="Проекты Second Brain. Для пошаговой настройки запустите init без имени проекта.", allow_abbrev=False)
    parser.add_argument("action", choices="agents bind init list open check backup backups restore migrate".split())
    parser.add_argument("project", nargs="?", help="контекст/проект или проект CIO")
    parser.add_argument("snapshot", nargs="?", help="ID копии для restore")
    parser.add_argument("--agent", help="профиль Hermes или default")
    parser.add_argument("--context", help="контекст для коротких имён и групповых команд")
    parser.add_argument("--all", action="store_true", help="все проекты одного контекста")
    parser.add_argument("--apply", action="store_true", help="подтвердить смену агента, миграцию или восстановление")
    args = parser.parse_intermixed_args()
    if args.action == "agents":
        if args.project or args.context or args.agent or args.all or args.apply:
            parser.error("agents не требует параметров")
        for agent in agents.available():
            print(agent)
        return 0
    if args.action == "init" and args.project is None and not (args.apply or args.all):
        wizard(args)
        return 0
    if args.action in ("bind", "init") and not args.agent:
        parser.error("Укажите профиль Hermes через --agent")
    if args.agent is not None:
        agents.name(args.agent)
    if args.apply and args.action not in ("migrate", "restore", "bind"):
        parser.error("--apply допустим только для bind, migrate и restore")
    if bool(args.snapshot) != (args.action == "restore"):
        parser.error("ID копии нужен только для restore")
    if args.all and args.action not in ("check", "backup", "migrate"):
        parser.error("--all допустим для check, backup и migrate")
    if bool(args.project) == (args.all or args.action == "list"):
        parser.error("Укажите один проект либо --all. Для list используйте --context")
    context = args.context if args.context is not None else DEFAULT
    name = args.project
    if name and "/" in name:
        if args.context is not None:
            parser.error("Контекст уже указан в пути")
        context, name = name.split("/", 1)
    if not re.fullmatch(CONTEXT, context) or (name is not None and not re.fullmatch(PROJECT, name)):
        parser.error("Недопустимый контекст или проект")
    directory = safe(ROOT / context)
    if args.action == "list" and args.context is None:
        bases = [p for d in projects(ROOT) if re.fullmatch(CONTEXT, d.name) for p in projects(d)]
    else:
        bases = [directory / name] if name else list(projects(directory))
    if args.action == "list":
        print("ПРОЕКТ\tАГЕНТ\tНАВЫК\tВЕРСИЯ\tПОСЛЕДНЯЯ КОПИЯ\tСТАТУС")
    if not bases:
        print("Проекты не найдены.")
        return int(args.all)
    failed = False
    for base in bases:
        try:
            operate(args, base)
        except ERRORS as error:
            print(f"{base}: {error}", file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nНастройка прервана.")
    except ERRORS as error:
        sys.exit(f"Ошибка: {error}")
