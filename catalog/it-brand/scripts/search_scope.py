"""Hermes pre_tool_call hook for local it-brand sessions opened in the project."""
import json
from pathlib import Path
import sys


def guard(event):
    if event.get("tool_name") != "search_files":
        return {}
    cwd = Path(event["cwd"]).resolve(strict=True)
    for root in (cwd, *cwd.parents):
        binding = root / ".brain.json"
        if binding.is_file():
            if json.loads(binding.read_text(encoding="utf8")).get("context") != "it-brand":
                return {}
            break
    else:
        return {}

    args = event["tool_input"]
    path = args.get("path") or "."
    # Hermes can retry missing paths as a list of comma/space-separated roots.
    # Pass a single existing canonical path to the tool, including for ".".
    if isinstance(path, str) and not path.startswith("~") and ".." not in Path(path).parts:
        target = (cwd / path).resolve()
        if target.is_relative_to(root) and target.exists():
            return {"action": "modify", "args": {**args, "path": str(target)}}
    return {"action": "block", "message": "Поиск доступен только в текущей базе it-brand. Укажи path='.' или существующий каталог внутри базы."}


if __name__ == "__main__":
    print(json.dumps(guard(json.load(sys.stdin)), ensure_ascii=False))
