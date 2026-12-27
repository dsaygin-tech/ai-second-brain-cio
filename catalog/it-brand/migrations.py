"""Append missing guidance to existing practices, preserving local edits."""
import re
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
    marker = "<!-- second-brain-it-brand:migration:0.4.0 -->"
    def upgrade():
        for release, rules, play in (
            ("0.5.0", "Порядок вызова расширения", "Контроль материалов"),
            ("0.6.0", "Смысл заголовка", "Метки и факты для публикации"),
            ("0.7.0", "Условия публикации и сокращения", "Проверка маршрута и вклада"),
            ("0.8.0", "Согласование рабочего эпизода", "Разбор рабочего эпизода"),
            ("0.8.1", "Границы поиска в базе", "Локальная проверка записи"),
        ):
            token = f"<!-- second-brain-it-brand:migration:{release} -->"
            if token in journal:
                continue
            names = []
            for name, title in (("RULES.md", rules), ("PLAYBOOKS.md", play)):
                path = base / name
                old = current(path)
                heading = "## " + title
                if heading in old.splitlines():
                    continue
                template = (templates / name).read_text(encoding="utf8")
                section = template[template.index(heading):].split("\n## ", 1)[0]
                changes[path] = old + "\n\n" + section.rstrip() + "\n" if old else template
                names.append(name)
            if names:
                changes[log] = current(log) + f"\n{date.today()} · IT-brand {release} · {', '.join(names)} {token}\n"
        # Replace only the old operator commands, preserving surrounding local notes.
        rules_path = base / "RULES.md"
        old = current(rules_path)
        updated = old.replace(
            "Перед массовыми правками сделай копию через `./brain.sh backup it-brand/имя` из репозитория и проверь её через backups.",
            "Перед массовыми правками дождись, пока владелец сделает копию через `./brain.sh backup it-brand/имя` из репозитория и проверит её через backups.",
        ).replace(
            "Выполни из репозитория `./brain.sh check it-brand/имя` с фактическим именем проекта.",
            "Для отдельной проверки предложи владельцу выполнить из репозитория `./brain.sh check it-brand/имя` с фактическим именем проекта.",
        )
        if updated != old:
            changes[rules_path] = updated
        return changes

    def current(path):
        if path in changes:
            return changes[path]
        return path.read_bytes().decode("utf8") if path.exists() else ""

    if marker in journal:
        return upgrade()
    added = []
    for name, titles in (("RULES.md", ("Этапы и основания", "Подключение навыков")),
                         ("PLAYBOOKS.md", ("Полнота плана", "Бренд и карьера"))):
        path = base / name
        template = (templates / name).read_text(encoding="utf8")
        for title in titles:
            heading = "## " + title
            if heading not in current(path).splitlines():
                section = template[template.index(heading):].split("\n## ", 1)[0]
                changes[path] = current(path) + "\n\n" + section.rstrip() + "\n"
                added.append(title)

    index = base / "INDEX.md"
    heading = "## Материалы бренда и дополнительные навыки"
    routes = (templates / "INDEX.md").read_text(encoding="utf8").split(heading, 1)[1]
    document = (templates / "document.md").read_text(encoding="utf8")
    links = []
    for route, title, fields in re.findall(r"^- \[\[([a-z0-9-]+/[a-z0-9-]+)\|([^\]]+)\]\] — (.+)$", routes, re.M):
        page = base / (route + ".md")
        if not page.exists():
            changes[page] = document.replace("{{title}}", title).replace("{{fields}}", fields)
            added.append(route)
        if not re.search(r"\[\[" + re.escape(route) + r"(?:\.md)?[|#\]]", current(index)):
            links.append(f"- [[{route}|{title}]]")
    if links:
        prefix = "" if heading in current(index).splitlines() else heading + "\n\n"
        changes[index] = current(index) + "\n\n" + prefix + "\n".join(links) + "\n"
        added.append("INDEX.md")
    if added:
        changes[log] = journal + f"\n{date.today()} · IT-brand 0.4.0 · {', '.join(added)} {marker}\n"
    return upgrade()
