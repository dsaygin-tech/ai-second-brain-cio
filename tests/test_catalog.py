"""Include profile suites in the usual unittest discovery command."""
import importlib.util
from pathlib import Path
import sys


def load_tests(loader, tests, pattern):
    catalog = Path(__file__).resolve().parents[1] / "catalog"
    for path in sorted(catalog.glob("*/tests/test*.py")):
        name = f"catalog_{path.parents[1].name}_{path.stem}"
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        tests.addTests(loader.loadTestsFromModule(module))
    return tests
