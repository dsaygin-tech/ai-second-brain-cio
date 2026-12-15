"""Resolve local Hermes profiles and verify project ownership."""
import json
import os
from pathlib import Path
import re
import tempfile

IDENTITY = ("config.yaml", ".env", "SOUL.md", "profile.yaml", "auth.json", "state.db")
PROFILE = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
META = ".brain.json"


def root():
    native = (Path.home() / ".hermes").resolve()
    home = Path(os.path.expandvars(os.getenv("HERMES_HOME") or str(native))).expanduser().resolve()
    if home.is_relative_to(native):
        return native
    return home.parent.parent if home.parent.name == "profiles" else home


def name(value):
    if not isinstance(value, str) or not PROFILE.fullmatch(value):
        raise ValueError("Недопустимый идентификатор агента")
    return value


def profile(agent):
    home = root()
    if name(agent) != "default":
        home = home / "profiles" / agent
        if home.parent.is_symlink() or home.is_symlink() or not any((home / f).is_file() for f in IDENTITY):
            raise ValueError(f"Нет профиля Hermes: {agent}")
    if not home.is_dir():
        raise ValueError(f"Нет каталога Hermes: {home}")
    return home


def available():
    home = root()
    if home.is_dir():
        yield "default"
    profiles = home / "profiles"
    if profiles.is_dir() and not profiles.is_symlink():
        for path in sorted(profiles.iterdir()):
            if path.name == "default":
                continue
            try:
                profile(path.name)
            except ValueError:
                continue
            yield path.name


def package(agent, skill):
    skills = profile(agent) / "skills"
    if skills.is_symlink() or (skills / "note-taking").is_symlink():
        raise ValueError(f"Проверьте ссылки в {skills}")
    found = [p for p in (skills / skill, skills / "note-taking" / skill) if p.is_dir()]
    if len(found) != 1 or found[0].is_symlink():
        raise ValueError(f"Для агента {agent} нужна одна локальная установка {skill}")
    path = found[0]
    meta = path / "SKILL.md"
    if meta.is_symlink() or f"name: {skill}" not in meta.read_text(encoding="utf8").splitlines():
        raise ValueError(f"Проверьте имя навыка в {path}")
    return path


def identity(context, project):
    return dict(schema_version=1, context=context, project=project, skill="second-brain-" + context)


def metadata(base, context=None):
    path = base / META
    if path.is_symlink():
        raise ValueError(f"Недопустимая ссылка {path}")
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf8"))
    expected = identity(context or base.parent.name, base.name)
    if not isinstance(data, dict) or any(data.get(k) != v for k, v in expected.items()):
        raise ValueError(f"Привязка не соответствует проекту: {path}")
    name(data.get("agent"))
    return data


def owner(base, context=None):
    return metadata(base, context).get("agent")


def bind(base, context, agent, package):
    data = identity(context, base.name)
    text = (package / "SKILL.md").read_text(encoding="utf8")
    match = re.search(r"^version: (\d+\.\d+\.\d+)$", text, re.M)
    data.update(agent=name(agent), version=match[1] if match else None)
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        path = Path(tmp) / META
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
        path.replace(base / META)
