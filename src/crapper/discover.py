"""Find source files and decide which language each one is written in."""

import os
from functools import lru_cache
from pathlib import Path

EXTENSIONS = {
    ".clj": "clojure",
    ".cljc": "clojure",
    ".cljs": "clojure",
    ".bb": "clojure",
    ".java": "java",
    ".go": "go",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".mts": "typescript",
    ".cts": "typescript",
    ".js": "typescript",
    ".jsx": "typescript",
    ".mjs": "typescript",
    ".cjs": "typescript",
    ".rs": "rust",
    ".py": "python",
    ".swift": "swift",
    ".php": "php",
    ".dart": "dart",
}

SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".idea",
    ".venv",
    "venv",
    "node_modules",
    "vendor",
    "target",
    "dist",
    "build",
    "out",
    "coverage",
    ".metrics",
    "testdata",
    "__pycache__",
    ".clj-kondo",
    ".build",
    ".swiftpm",
    "DerivedData",
    ".dart_tool",
}

TEST_DIRS = {"test", "tests", "spec", "specs", "__tests__"}

GO_TEST_SUFFIX = "_test.go"
PHP_TEST_SUFFIX = "Test.php"
DART_TEST_SUFFIX = "_test.dart"
DART_TEST_DIRS = {"integration_test", "test_driver"}
DART_GENERATED_SUFFIXES = (
    ".g.dart",
    ".freezed.dart",
    ".mocks.dart",
    ".gr.dart",
    ".config.dart",
    ".gen.dart",
    ".pb.dart",
    ".pbenum.dart",
    ".pbjson.dart",
    ".pbserver.dart",
    ".pbgrpc.dart",
    ".mapper.dart",
    ".chopper.dart",
)
DART_GENERATED_HEADER = "GENERATED CODE - DO NOT MODIFY BY HAND"
DART_HEADER_LINES = 5
L10N_DIR = "lib/l10n"
L10N_FILE = "app_localizations"
CLOJURE_TEST_SUFFIXES = ("_test.clj", "_test.cljc", "_test.cljs", "_test.bb")
JS_TEST_SUFFIXES = (
    ".test.ts",
    ".spec.ts",
    ".test.tsx",
    ".spec.tsx",
    ".test.mts",
    ".spec.mts",
    ".test.cts",
    ".spec.cts",
    ".test.js",
    ".spec.js",
    ".test.jsx",
    ".spec.jsx",
    ".test.mjs",
    ".spec.mjs",
    ".test.cjs",
    ".spec.cjs",
)


def language_of(path: str | Path) -> str | None:
    file_path = Path(path)
    name = file_path.name
    if name.endswith(".d.ts"):
        return None
    return EXTENSIONS.get(file_path.suffix)


def _swift_test(file_path: Path) -> bool:
    """XCTest and Swift Testing keep tests in `Tests/` or a `*Tests` target."""

    if file_path.suffix != ".swift":
        return False
    if file_path.name.endswith("Tests.swift"):
        return True
    return any(part.endswith("Tests") for part in file_path.parts)


def is_test_file(path: str | Path) -> bool:
    file_path = Path(path)
    name = file_path.name
    if name.endswith((GO_TEST_SUFFIX, PHP_TEST_SUFFIX, DART_TEST_SUFFIX)):
        return True
    if name.endswith(CLOJURE_TEST_SUFFIXES):
        return True
    if name.endswith(JS_TEST_SUFFIXES):
        return True
    if name == "conftest.py":
        return True
    if name.endswith("_test.py") or (name.startswith("test_") and name.endswith(".py")):
        return True
    if _swift_test(file_path):
        return True
    if file_path.suffix == ".dart" and any(
        part in DART_TEST_DIRS for part in file_path.parent.parts
    ):
        return True
    return any(part in TEST_DIRS for part in file_path.parts)


def _yaml_value(text: str, key: str) -> str | None:
    for raw in text.splitlines():
        line = raw.split(" #", 1)[0].rstrip()
        if line.startswith(f"{key}:"):
            value = line[len(key) + 1 :].strip().strip("'\"")
            return value or None
    return None


@lru_cache(maxsize=None)
def _l10n_output(package: Path) -> tuple[str, str] | None:
    """gen-l10n's output directory and file stem from `l10n.yaml`.

    Without `output-dir`, gen-l10n writes next to the ARB files.
    """

    config = package / "l10n.yaml"
    if not config.is_file():
        return None
    text = config.read_text(encoding="utf-8", errors="replace")
    directory = _yaml_value(text, "output-dir") or _yaml_value(text, "arb-dir") or L10N_DIR
    file = _yaml_value(text, "output-localization-file") or f"{L10N_FILE}.dart"
    return directory.strip("/"), Path(file).stem


def _pubspec_dir(file_path: Path) -> Path | None:
    for directory in file_path.parents:
        if (directory / "pubspec.yaml").is_file():
            return directory
    return None


def _l10n_file(name: str, stem: str) -> bool:
    return name.startswith(stem) and name.endswith(".dart")


def _configured_l10n(file_path: Path) -> bool:
    if not file_path.is_file():
        return False
    package = _pubspec_dir(file_path.resolve())
    output = _l10n_output(package) if package is not None else None
    if output is None:
        return False
    directory, stem = output
    parent = file_path.resolve().parent
    return parent == package / directory and _l10n_file(file_path.name, stem)


def _under_lib_generated(file_path: Path) -> bool:
    parents = file_path.parent.parts
    return any(parents[i : i + 2] == ("lib", "generated") for i in range(len(parents)))


def _has_generated_header(file_path: Path) -> bool:
    try:
        with file_path.open(encoding="utf-8", errors="replace") as handle:
            for _ in range(DART_HEADER_LINES):
                line = handle.readline()
                if not line:
                    return False
                if DART_GENERATED_HEADER in line:
                    return True
    except OSError:
        return False
    return False


def is_generated_file(path: str | Path) -> bool:
    """Dart sources that build_runner, intl, or gen-l10n write."""

    file_path = Path(path)
    name = file_path.name
    if file_path.suffix != ".dart":
        return False
    if name.endswith(DART_GENERATED_SUFFIXES) or _under_lib_generated(file_path):
        return True
    if file_path.parent.parts[-2:] == ("lib", "l10n") and _l10n_file(name, L10N_FILE):
        return True
    return _configured_l10n(file_path) or _has_generated_header(file_path)


def _walk(root: Path) -> list[Path]:
    if not root.exists():
        return []
    if root.is_file():
        return [root]
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            name for name in dirnames if name not in SKIP_DIRS and name not in TEST_DIRS
        ]
        for name in filenames:
            path = Path(dirpath) / name
            if language_of(path) is None or is_test_file(path) or is_generated_file(path):
                continue
            found.append(path)
    return found


def iter_source_files(roots: list[Path]) -> list[Path]:
    files: set[Path] = set()
    for root in roots:
        for path in _walk(root):
            files.add(path.resolve())
    return sorted(files, key=lambda path: path.as_posix())
