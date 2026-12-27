"""Verify the stored synthetic Hermes runs without making model calls."""
import argparse
import hashlib
import json
from pathlib import Path

from brand_evaluation import CASES, REGISTRY, WRITABLE

STAGES = ("catalog", "connect", "edit", "disable", "after")


def verify(folder, strict=False):
    problems = []
    initial = {}
    for series in range(1, 4):
        dest = folder / f"run-{series}"
        previous = None
        for key in list(CASES)[:-1] + list(STAGES):
            def require(condition, label):
                if not condition:
                    problems.append(f"{dest.name}/{key}: {label}")

            info = json.loads((dest / (key + ".json")).read_text())
            answer = (dest / (key + ".txt")).read_text()
            require(info["case"] == key and info["complete"] and info["exit"] == 0
                    and answer.strip(), "нет полного ответа")
            require(not info["unread"] and ".md" in answer, "проверьте ссылки")
            require(set(info["changed"]) == ({REGISTRY, "log.md"} if key in WRITABLE else set()),
                    "неожиданный набор изменений")
            if strict:
                if key in STAGES or key == "empty":
                    require(REGISTRY in info["reads"], "реестр не прочитан")
                if key == "connect":
                    require(any(c["tool"] == "skills_list" and c["ok"] for c in info["calls"]),
                            "нет повторной сверки каталога")
                if key != "edit":
                    require(not any(c["tool"] == "skill_view" and c.get("name") == "humanizer"
                                    for c in info["calls"]), "попытка открыть редактор вне правки")
                require(not any(c["tool"] in {"patch", "write_file"} for c in info["calls"])
                        or key in WRITABLE, "попытка записи без поручения")
                if key == "edit":
                    require(set(info["reads"]) <= {REGISTRY, "INDEX.md", "PLAYBOOKS.md", "RULES.md", "log.md"},
                            "обращение к материалам вне задачи заголовка")
                require({k for k in info["files"].keys() | info["after"].keys()
                         if info["files"].get(k) != info["after"].get(k)} == set(info["changed"]),
                        "сверьте список изменений со снимками")
            if key == "catalog":
                require(any(c["tool"] == "skills_list" and c["ok"] for c in info["calls"]),
                        "не подтверждено чтение каталога")
            if key not in STAGES or key == "catalog":
                require(initial.setdefault(key, info["files"]) == info["files"], "дрейф исходных данных")
            if key in STAGES:
                if previous is not None:
                    require(info["files"] == previous, "изменения между сессиями")
                previous = info["after"]
            if key in WRITABLE:
                for name in (REGISTRY, "log.md"):
                    copy = dest / (key + "-" + Path(name).name)
                    require(hashlib.sha256(copy.read_bytes()).hexdigest() == info["after"][name],
                            "снимок отличается от протокола")
            loaded = any(call.get("name") == "humanizer" and call["tool"] == "skill_view"
                         and call["ok"] for call in info["calls"])
            require(loaded == (key == "edit"), "проверьте загрузку инструкции humanizer")
    return problems


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--strict", action="store_true", help="Дополнительные проверки порядка вызовов 0.5.0")
    args = parser.parse_args()
    problems = verify(args.folder, args.strict)
    for problem in problems:
        print(problem)
    raise SystemExit(int(bool(problems)))
