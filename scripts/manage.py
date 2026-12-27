"""Install a local Hermes skill or migrate an explicitly selected knowledge base."""
import argparse
import os
from pathlib import Path
import re
import runpy
import shutil
import sys
import tempfile

import agents
import brain_check

ROOT = Path(__file__).resolve().parents[1]
NAME = brain_check.SKILL


def backup(source, folder, skill=NAME):
    if folder.resolve().is_relative_to(source.resolve()):
        raise ValueError("Каталог копий внутри исходной папки")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    snapshot = Path(tempfile.mkdtemp(prefix=skill + "-", dir=folder)) / source.name
    with tempfile.TemporaryDirectory(dir=snapshot.parent) as tmp:
        staged = Path(tmp) / "copy"
        shutil.copytree(source, staged, symlinks=True)
        staged.rename(snapshot)
    print("Резервная копия:", snapshot, flush=True)
    return snapshot


DEFAULT = NAME.removeprefix("second-brain-")


def discover():
    if brain_check.PACKAGE == ROOT:
        return {DEFAULT: ROOT}
    return {path.name: path for path in sorted((ROOT / "catalog").iterdir())
            if re.fullmatch(r"[a-z0-9][a-z0-9-]*", path.name)
            and not path.is_symlink() and (path / "SKILL.md").is_file()}


CATALOG = discover()


def deploy(home, update, context=DEFAULT):
    source = CATALOG[context]
    skill = "second-brain-" + context
    metadata = (source / "SKILL.md").read_text(encoding="utf8")
    if re.findall(r"^name: (.+)$", metadata, re.M) != [skill]:
        raise ValueError(f"В {source}/SKILL.md ожидается name: {skill}")
    version = re.search(r"^version: [0-9]+[.][0-9]+[.][0-9]+$", metadata, re.M)
    if not version:
        raise ValueError(f"Проверьте версию в {source}/SKILL.md")
    templates = source / "templates"
    for filename in ("INDEX.md", "RULES.md", "PLAYBOOKS.md", "document.md", "entry-block.md"):
        if not (templates / filename).is_file():
            raise ValueError(f"Нет шаблона {templates / filename}")
    if f"<!-- second-brain:skill={skill} -->" not in (templates / "INDEX.md").read_text(encoding="utf8").splitlines():
        raise ValueError(f"Проверьте метку {skill} в INDEX.md")
    block = (templates / "entry-block.md").read_text(encoding="utf8")
    if any(f"<!-- {skill}:{marker} -->" not in block for marker in ("start", "end")):
        raise ValueError(f"Проверьте блок {skill} в entry-block.md")
    skills = home / "skills"
    targets = [skills / skill, skills / "note-taking" / skill]
    existing = [p for p in targets if p.exists() or p.is_symlink()]
    if len(existing) > 1:
        raise ValueError(f"Две установки {skill}. Оставьте одну в skills.")
    dest = existing[0] if existing else targets[1]
    if dest.is_symlink() or dest.parent.is_symlink() or skills.is_symlink():
        raise ValueError("Путь установки содержит символическую ссылку")
    if existing:
        if not (dest / "SKILL.md").is_file() or not re.search(
            rf"^name: {re.escape(skill)}\s*$", (dest / "SKILL.md").read_text(encoding="utf8"), re.M
        ):
            raise ValueError(f"Неизвестный каталог: {dest}")
        if not update:
            raise ValueError("Навык уже установлен. Используйте ./update.sh")
    elif update:
        raise ValueError("Навык не найден. Используйте ./install.sh")
    if ROOT.is_relative_to(dest) or dest.is_relative_to(ROOT):
        raise ValueError("Храните репозиторий отдельно от установленного навыка")

    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / "new"
        stage.mkdir()
        shutil.copy2(ROOT / "LICENSE", stage)
        shutil.copy2(source / "SKILL.md", stage)
        for name in ("scripts", "templates"):
            parent = ROOT if name == "scripts" else source
            shutil.copytree(parent / name, stage / name,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        if (source / "migrations.py").is_file():
            shutil.copy2(source / "migrations.py", stage)
        if existing:
            backup(dest, home / "skill-backups", skill)
            dest.rename(Path(tmp) / "old")
        try:
            stage.rename(dest)
        except BaseException:
            if existing:
                (Path(tmp) / "old").rename(dest)
            raise
    print(f"{dest} ({version[0]})")


def migrate(base, apply):
    if not base.is_dir() or base == base.parent:
        raise ValueError("Укажите каталог базы")
    if any(p.is_symlink() for p in base.rglob("*")):
        raise ValueError("Миграция баз с символическими ссылками не поддерживается")
    entry = brain_check.hermes_entry(base)
    if not entry or entry.parent != base or brain_check.check(base):
        raise ValueError("Проверьте структуру базы и локальный входной файл Hermes")
    package = brain_check.PACKAGE
    migration = package / "migrations.py"
    changes = {}
    if migration.is_file():
        plan = runpy.run_path(str(migration))["plan"]
        changes = plan(base, entry, package / "templates")
    if not changes:
        print("Нет изменений.")
        return
    for path in changes:
        print("Изменится:", path.relative_to(base))
    if not apply:
        print("Предпросмотр. Для записи добавьте --apply.")
        return
    snapshot = backup(base, base.parent / ".second-brain-backups")
    written = []
    try:
        for path, content in changes.items():
            written.append(path)
            path.write_bytes(content.encode("utf8"))
        if brain_check.check(base):
            raise ValueError("Проверка после миграции не прошла")
    except BaseException:
        for path in reversed(written):
            old = snapshot / path.relative_to(base)
            if old.exists():
                shutil.copy2(old, path)
            else:
                path.unlink(missing_ok=True)
        raise
    print("Миграция завершена.")


def main():
    parser = argparse.ArgumentParser(prog=os.getenv("BRAIN_COMMAND"), allow_abbrev=False)
    parser.add_argument("--context", choices=CATALOG, default=DEFAULT)
    parser.add_argument("--agent", help="профиль Hermes или default")
    parser.add_argument("action", choices=["install", "update"], help=argparse.SUPPRESS)
    parser.set_defaults(migrate=None, apply=False)
    if sys.argv[1:2] == ["update"]:
        parser.add_argument("--migrate", type=Path, metavar="BASE", help="Предпросмотр миграции базы")
        parser.add_argument("--apply", action="store_true", help="Записать изменения базы")
    args = parser.parse_args()
    if args.migrate:
        if args.context != DEFAULT:
            parser.error("Для этого контекста используйте brain.sh migrate из репозитория")
        if args.action != "update":
            parser.error("Для миграции используйте update.sh")
        base = args.migrate.expanduser().resolve()
        owner = agents.owner(base)
        if owner:
            if args.agent != owner or agents.package(owner, NAME).resolve() != ROOT:
                parser.error("Для привязанного проекта используйте brain.sh migrate из репозитория")
        elif args.agent:
            parser.error("Сначала выполните brain.sh bind")
        migrate(base, args.apply)
    elif args.apply:
        parser.error("--apply требует --migrate BASE")
    else:
        home = Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")
        deploy(agents.profile(args.agent) if args.agent is not None else home.expanduser().resolve(),
               args.action == "update", args.context)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        sys.exit(f"Ошибка: {error}")
