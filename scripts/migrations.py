"""Ordered, additive migrations for CIO bases. Keep released steps idempotent."""
from datetime import date
import re

from brain_check import START, END, OLD_START, OLD_END, IDENTITY, SKILL


def read(path):
    return path.read_bytes().decode("utf8")


def missing_sections(current, template, titles=None):
    existing = {s.strip() for s in re.findall(r"^## (.+)$", current, re.M)}
    for section in re.split(r"(?m)(?=^## )", template)[1:]:
        title = section.splitlines()[0][3:].strip()
        if title not in existing and (titles is None or title in titles):
            current += "\n\n" + section.strip() + "\n"
    return current


def to_040(base, entry, templates, changes):
    if not (base / "07-governance/mandate.md").is_file():
        raise ValueError("Нужна база CIO с 07-governance/mandate.md. Универсальную базу переносите вручную.")

    def propose(path, content):
        if not path.exists() or content != read(path):
            changes[path] = content

    rules = base / "RULES.md"
    propose(rules, missing_sections(read(rules), read(templates / rules.name),
                                    {"Аналитический запрос", "Сроки и полнота", "Бюджет на новый период"}))
    plays = base / "PLAYBOOKS.md"
    source = read(templates / plays.name)
    propose(plays, missing_sections(read(plays), source) if plays.exists() else source)

    index = read(templates / "INDEX.md")
    route = next(line for line in index.splitlines() if line.startswith("Для плана начни"))
    current = read(base / "INDEX.md")
    if "Для плана начни" not in current:
        propose(base / "INDEX.md", current + "\n\n" + route + "\n")

    for name in ("02-finance/budget", "08-resources/investments"):
        path = base / (name + ".md")
        if not path.is_file():
            raise ValueError(f"Отсутствует {path}. Сверьте структуру с templates/INDEX.md")
        line = next(s for s in index.splitlines() if s.startswith("- [[" + name + "|"))
        fields = line.split(" — ", 1)[1].split(", ")
        text = read(path)
        missing = [field for field in fields if field.casefold() not in text.casefold()]
        if missing:
            propose(path, text + "\n\n## Дополнительные поля для проверки (0.4.0)\n\n" +
                    ", ".join(missing) + "\n")

    text = read(entry)
    start, stop = (OLD_START, OLD_END) if OLD_START in text else (START, END)
    before, _, rest = text.partition(start)
    block, end, after = rest.partition(stop)
    if not end:
        raise ValueError("Неверный порядок маркеров входного блока")
    if "PLAYBOOKS.md" not in block:
        addition = "Для анализа не меняй базу. Примени нужный раздел PLAYBOOKS.md при наличии. " \
                   "Проверь источники, сроки и бюджет по RULES.md.\n"
        propose(entry, before + start + block + "\n" + addition + stop + after)


def to_041(base, entry, templates, changes):
    index = base / "INDEX.md"
    content = changes.get(index, read(index))
    if IDENTITY not in content:
        changes[index] = IDENTITY + "\n" + content
    text = changes.get(entry, read(entry))
    if OLD_START in text:
        intro = f"{START}\nДля этого проекта используй навык {SKILL}."
        changes[entry] = text.replace(OLD_START, intro).replace(OLD_END, END)


STEPS = [("0.4.0", to_040), ("0.4.1", to_041)]


def plan(base, entry, templates):
    changes = {}
    log = base / "log.md"
    journal = read(log)
    for version, step in STEPS:
        marker = f"<!-- {SKILL}:migration:{version} -->"
        if marker in journal or (version == "0.4.0" and "<!-- second-brain:migration:0.4.0 -->" in journal):
            continue
        previous = changes.copy()
        step(base, entry, templates, changes)
        files = ", ".join(str(p.relative_to(base)) for p, text in changes.items()
                          if previous.get(p) != text)
        if files:
            journal += f"\n{date.today()} — миграция CIO {version}. Изменены {files}. {marker}\n"
            changes[log] = journal
    return changes
