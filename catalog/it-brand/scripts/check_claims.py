"""Flag evidence and status discrepancies for review after a synthetic Hermes run."""
import json
from pathlib import Path
import re
import argparse
import tempfile

from evaluate import prepare, snapshot

# Never feed these checks or the scoring guide to the interviewee.
OBSERVATIONS = {
    "частичная приёмка требует подтверждения": r"принят[оа]?\s+1\s+из\s+3\s*ч",
    "проверить основание даты счёта": r"сч[её]т\s+(?:только |строго |выставлять только )?после при[её]мки",
    "отделить отсутствие данных от отсутствия эффекта": r"(?:инцидентов|эффекта) (?:ещ[её] )?нет\b",
    "сверить первый день просрочки": r"просроч\w* с 12\.06",
}
DATES = ("16.06", "17.06", "18.06", "19.06")
WEEK = ("I1", "R1", "N1", "C1", "P3", "D1", "T2", "D2")


def review(report, answer, base):
    if snapshot(base) != report["files"]:
        raise ValueError(f"Другая версия базы для {report['case']}")
    notes = []
    opened = [base / p for p in report["reads"] if p in report["files"] and p.endswith(".md")]
    corpus = "\n".join(p.read_text() for p in opened)
    identifiers = set(re.findall(r"\b[A-Z]+[0-9]+\b", answer))
    for key in sorted(identifiers):
        if not re.search(r"\b" + key + r"\b", corpus):
            notes.append(f"ID {key} не найден в прочитанных файлах")
    for title, pattern in OBSERVATIONS.items():
        if re.search(pattern, answer, re.I):
            notes.append(title)
    if report["case"] == "weekly":
        for key in (*DATES, *WEEK):
            if key not in answer:
                notes.append("проверить покрытие " + key)
    return notes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    paths = sorted(folder.glob("run-*/*.json")) or sorted(folder.glob("*.json"))
    if not paths:
        parser.error("В папке нет протоколов испытаний")
    for path in paths:
        data = json.loads(path.read_text())
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "base"
            prepare(base, data["case"])
            flags = review(data, path.with_suffix(".txt").read_text(), base)
            if flags:
                print(path.parent.name, data["case"], *flags, sep=" | ")
