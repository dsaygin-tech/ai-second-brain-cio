"""Edit only the two Hermes settings needed by Second Brain."""
from contextlib import contextmanager, ExitStack
from io import StringIO
from pathlib import Path
import tempfile

KEY = "SECOND_BRAIN_HOME"


def read(path):
    if path.is_symlink() or (path.exists() and (not path.is_file() or path.stat().st_nlink != 1)):
        raise ValueError(f"Нужен обычный файл без ссылок: {path}")
    return path.read_bytes().decode("utf8") if path.exists() else None


def env_entry(text):
    from dotenv.parser import parse_stream
    entries = []
    for item in parse_stream(StringIO(text)):
        if item.error:
            raise ValueError(f"Проверьте .env, строка {item.original.line}")
        if item.key == KEY:
            entries.append(item)
    if len(entries) > 1:
        raise ValueError(f"Повторяется {KEY} в .env")
    return entries[0] if entries else None


def update_env(text, root):
    import json
    if any(c in str(root) for c in ("\n", "\r", "${")):
        raise ValueError("Недопустимый путь для .env")
    entry = env_entry(text)
    line = KEY + "=" + json.dumps(str(root), ensure_ascii=False)
    if entry:
        if entry.value == str(root):
            return text
        original = entry.original.string
        start = sum(map(len, text.splitlines(True)[:entry.original.line - 1]))
        line = original[:len(original) - len(original.lstrip())] + line
        result = text[:start] + line + "\n" + text[start + len(original):]
    else:
        result = text + ("" if not text or text.endswith("\n") else "\n") + line + "\n"
    if env_entry(result).value != str(root):
        raise ValueError("Не удалось проверить .env")
    return result


def update_yaml(text):
    import yaml

    def child(node, key):
        if not isinstance(node, yaml.MappingNode):
            raise ValueError(f"В config.yaml ожидается словарь для ключа {key}")
        matches = [v for k, v in node.value if k.value == key]
        if len(matches) > 1:
            raise ValueError(f"Повторяется {key} в config.yaml")
        return matches[0] if matches else None

    # Insert before the first item to retain comments, quoting and unrelated settings.
    def insert(node, value):
        if node.flow_style:
            pos = node.start_mark.index + 1
            addition = value + (", " if node.value else "")
        else:
            pos = node.start_mark.index
            addition = value + "\n" + " " * node.start_mark.column
        return text[:pos] + addition + text[pos:]

    try:
        root = yaml.compose(text, Loader=yaml.SafeLoader)
        field = f"env_passthrough: [{KEY}]"
        if root is None:
            result = text + ("\n" if text else "") + "terminal:\n  " + field + "\n"
        else:
            terminal = child(root, "terminal")
            if terminal is None:
                result = insert(root, "terminal: {" + field + "}")
            elif (items := child(terminal, "env_passthrough")) is None:
                result = insert(terminal, field)
            elif isinstance(items, yaml.SequenceNode):
                if any(item.value == KEY for item in items.value):
                    return text
                result = insert(items, KEY if items.flow_style else "- " + KEY)
            else:
                raise ValueError("terminal.env_passthrough должен быть списком")
        expected = yaml.safe_load(text) or {}
        expected.setdefault("terminal", {}).setdefault("env_passthrough", []).insert(0, KEY)
        if yaml.safe_load(result) != expected:
            raise ValueError("Проверьте структуру config.yaml")
        return result
    except yaml.YAMLError:
        raise ValueError("Не удалось разобрать config.yaml") from None


def settings(home):
    try:
        import yaml
        import dotenv.parser
    except ImportError:
        raise ValueError("Для мастера установите зависимости: python3 -m pip install PyYAML python-dotenv") from None
    return {home / name: read(home / name) for name in (".env", "config.yaml")}


@contextmanager
def configure(files, root):
    with ExitStack() as resources, ExitStack() as rollback:
        for path, old in files.items():
            new = update_env(old or "", root) if path.name == ".env" else update_yaml(old or "")
            if read(path) != old:
                raise ValueError(f"Файл изменился во время настройки: {path}")
            if new == old:
                continue
            tmp = Path(resources.enter_context(tempfile.TemporaryDirectory(dir=path.parent)))
            staged = tmp / "new"
            staged.write_text(new, encoding="utf8")
            staged.chmod(0o600 if path.name == ".env" or old is None else path.stat().st_mode & 0o777)
            backup = tmp / "old"
            if old is not None:
                backup.write_bytes(path.read_bytes())
                backup.chmod(path.stat().st_mode & 0o777)
            staged.replace(path)
            if old is None:
                rollback.callback(path.unlink)
            else:
                rollback.callback(backup.replace, path)
            if read(path) != new:
                raise ValueError(f"Не удалось проверить {path}")
        yield
        rollback.pop_all()
