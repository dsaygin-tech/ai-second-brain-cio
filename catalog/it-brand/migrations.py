"""Append missing guidance to existing practices, preserving local edits."""
from datetime import date

STEPS = (
    ("0.2.0", ("Проверка выводов", "Проверка расчётов")),
    ("0.3.0", ("Сверка резюме", "Краткий ответ")),
)


def plan(base, entry, templates):
    log = base / "log.md"
    journal = log.read_bytes().decode("utf8")
    changes = {}
    for version, titles in STEPS:
        marker = f"<!-- second-brain-it-brand:migration:{version} -->"
        if marker in journal:
            continue
        names = []
        for name, title in zip(("RULES.md", "PLAYBOOKS.md"), titles):
            path = base / name
            template = (templates / name).read_text(encoding="utf8")
            old = changes.get(path)
            if old is None:
                old = path.read_bytes().decode("utf8") if path.exists() else ""
            heading = "## " + title
            if heading in old.splitlines():
                continue
            section = template[template.index(heading):].split("\n## ", 1)[0]
            changes[path] = old + "\n\n" + section.rstrip() + "\n" if old else template
            names.append(name)
        if names:
            journal += f"\n{date.today()} · IT-brand {version} · {', '.join(names)} {marker}\n"
            changes[log] = journal
    return changes
