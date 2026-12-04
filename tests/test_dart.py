"""Dart functions, Dart discovery, and Dart coverage runs."""

import json
from pathlib import Path

import pytest

from crapper.cli import run
from crapper.discover import is_generated_file, is_test_file, iter_source_files, language_of
from crapper.languages.dart import functions_in_source
from crapper.runners import (
    dart_command,
    dart_packages,
    dart_sdk_problem,
    rebase_lcov,
    run_coverage,
    uses_flutter,
)

_FLUTTER_PUBSPEC = """name: app
environment:
  sdk: ^3.5.0

dependencies:
  flutter:
    sdk: flutter

dev_dependencies:
  flutter_test:
    sdk: flutter
"""

_DART_PUBSPEC = """name: core
environment:
  sdk: ^3.5.0

dev_dependencies:
  coverage: ^1.9.0
  test: ^1.25.0
"""


def _rows(functions):
    return [(fn.namespace, fn.name, fn.complexity) for fn in functions]


def _write(root: Path, relative: str, source: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
    return path


def test_each_decision_counts_once():
    source = """
int score(int? a, bool b, List<int> xs, Map? m) {
  if (a == null) {
  } else if (b) {
  } else {}
  for (var i = 0; i < 3; i++) {}
  for (final x in xs) {}
  while (b || a == 1) {}
  do {} while (b && b);
  try {
    a ??= 1;
  } on StateError catch (e) {
  } on FormatException {
  } catch (e) {
  } finally {}
  switch (a) {
    case 1:
    case 2:
      break;
    default:
      break;
  }
  final y = switch (a) { 1 => 'one', 2 || 3 => 'few', _ => 'many' };
  final c = b ? 1 : 2;
  final l = [if (b) 1 else 2, for (final x in xs) x];
  final d = a?.isEven;
  final e = m?['k'];
  m?..clear();
  return a ?? 0;
}
"""
    assert _rows(functions_in_source(source, "lib/score.dart", "/proj")) == [
        ("score", "score", 26),
    ]


def test_patterns_and_await_for_follow_the_documented_rules():
    source = """
Future<int> climb(Object a, Stream<int> s) async {
  if (a case 1 || 2) {}
  switch (a) {
    case int v when v > 0 && v < 3:
      break;
  }
  await for (final x in s) {}
  assert(a != null);
  return (a as int)!;
}
"""
    assert _rows(functions_in_source(source, "lib/climb.dart", "/proj")) == [
        ("climb", "climb", 5),
    ]


def test_every_member_kind_is_an_entry():
    source = """
int top(int a) => a > 0 ? a : 0;

int get topGetter => 1;

set topSetter(int v) {}

abstract class Shape {
  double area();
  external void native();
  int get sides;
}

class User extends Base with Named {
  final int x;
  const User(this.x);
  User.named(int y) : x = y ?? 0;
  User.copy(User other) : this.named(other.x);
  factory User.make(int? v) {
    return User(v ?? 0);
  }
  factory User.other() = Admin;
  external User.native();

  int get doubled => x * 2;
  set value(int v) {
    if (v < 0) throw ArgumentError();
  }
  bool operator ==(Object o) => o is User && o.x == x;
  int operator [](int i) => i;
  static User empty() => const User(0);

  @override
  String toString() {
    void local() {
      if (x > 0) {}
    }
    final f = (int z) => z > 0 ? z : -z;
    [1].forEach((e) {
      if (e > 0) {}
    });
    return '$x';
  }
}

mixin Named on Base {
  String label() => 'n';
}

extension Shout on String {
  String shout() => toUpperCase();
}

extension on int {
  int twice() => this * 2;
}

enum Color {
  red, green;

  Color get next => this == red ? green : red;
}

extension type Id(int value) {
  int plus() => value + 1;
}
"""
    assert _rows(functions_in_source(source, "lib/user.dart", "/proj")) == [
        ("user", "top", 2),
        ("user", "topGetter", 1),
        ("user", "topSetter=", 1),
        ("user.User", "User.named", 2),
        ("user.User", "User.copy", 1),
        ("user.User", "User.make", 2),
        ("user.User", "doubled", 1),
        ("user.User", "value=", 2),
        ("user.User", "operator ==", 2),
        ("user.User", "operator []", 1),
        ("user.User", "empty", 1),
        ("user.User", "toString", 4),
        ("user.Named", "label", 1),
        ("user.Shout", "shout", 1),
        ("user.int", "twice", 1),
        ("user.Color", "next", 2),
        ("user.Id", "plus", 1),
    ]


def test_an_entry_spans_its_signature_and_body():
    source = """class A {
  @override
  int run(int x) {
    return x;
  }

  A.named(int y)
      : assert(y > 0);
}
"""
    functions = functions_in_source(source, "lib/a.dart", "/proj")
    assert [(fn.name, fn.start_line, fn.end_line) for fn in functions] == [
        ("run", 3, 5),
        ("A.named", 7, 8),
    ]
    assert functions[0].language == "dart"


def test_keywords_in_comments_and_strings_are_not_decisions():
    source = """
String stable(String? name) {
  // if && || ? ?? case catch
  /* while for do */
  final text = 'if && || ?? ?. case default';
  return "$text ${name ?? 'none'}";
}
"""
    assert _rows(functions_in_source(source, "lib/stable.dart", "/proj")) == [
        ("stable", "stable", 2),
    ]


def test_the_namespace_is_the_package_library(tmp_path):
    _write(tmp_path, "packages/core/pubspec.yaml", _DART_PUBSPEC)
    source = "class Box {\n  int open() => 1;\n}\n\nint helper() => 1;\n"
    path = "packages/core/lib/src/models/box.dart"
    _write(tmp_path, path, source)
    assert _rows(functions_in_source(source, path, str(tmp_path))) == [
        ("core.src.models.box.Box", "open", 1),
        ("core.src.models.box", "helper", 1),
    ]
    tool = "packages/core/bin/main.dart"
    _write(tmp_path, tool, "void main() {}\n")
    assert _rows(functions_in_source("void main() {}\n", tool, str(tmp_path))) == [
        ("core.bin.main", "main", 1),
    ]


def test_a_file_outside_any_package_uses_its_dotted_path():
    functions = functions_in_source("void run() {}\n", "/proj/tool/lib/gen.dart", "/proj")
    assert _rows(functions) == [("tool.lib.gen", "run", 1)]


def test_dart_files_tests_and_generated_code_are_told_apart():
    assert language_of("lib/main.dart") == "dart"
    assert is_test_file("lib/main_test.dart") is True
    assert is_test_file("test/widget_test.dart") is True
    assert is_test_file("lib/main.dart") is False
    for name in (
        "lib/user.g.dart",
        "lib/user.freezed.dart",
        "lib/user.mocks.dart",
        "lib/router.gr.dart",
        "lib/injection.config.dart",
        "lib/generated/intl/messages_en.dart",
        "lib/l10n/app_localizations.dart",
        "lib/l10n/app_localizations_en.dart",
    ):
        assert is_generated_file(name) is True, name
    assert is_generated_file("lib/l10n/locale_names.dart") is False
    assert is_generated_file("lib/src/generated.dart") is False
    assert is_generated_file("lib/main.dart") is False


def test_flutter_gen_protobuf_mapper_and_chopper_output_is_generated():
    for name in (
        "lib/gen/assets.gen.dart",
        "lib/proto/user.pb.dart",
        "lib/proto/user.pbenum.dart",
        "lib/proto/user.pbjson.dart",
        "lib/proto/user.pbserver.dart",
        "lib/proto/user.pbgrpc.dart",
        "lib/user.mapper.dart",
        "lib/api.chopper.dart",
    ):
        assert is_generated_file(name) is True, name
    assert is_generated_file("lib/pb.dart") is False
    assert is_generated_file("lib/mapper.dart") is False


def test_the_build_runner_header_marks_a_file_as_generated(tmp_path):
    header = "// GENERATED CODE - DO NOT MODIFY BY HAND\n\npart of 'user.dart';\n"
    marked = _write(tmp_path, "lib/user_part.dart", header)
    late = _write(tmp_path, "lib/late.dart", "// x\n" * 4 + header)
    deep = _write(tmp_path, "lib/deep.dart", "// x\n" * 5 + header)
    plain = _write(tmp_path, "lib/plain.dart", "void main() {}\n")
    other = _write(tmp_path, "tool/other.py", header)
    assert is_generated_file(marked) is True
    assert is_generated_file(late) is True
    assert is_generated_file(deep) is False
    assert is_generated_file(plain) is False
    assert is_generated_file(other) is False
    assert is_generated_file(tmp_path / "lib" / "missing.dart") is False
    (tmp_path / "lib" / "folder.dart").mkdir()
    assert is_generated_file(tmp_path / "lib" / "folder.dart") is False
    assert iter_source_files([tmp_path / "lib"]) == [deep.resolve(), plain.resolve()]


def test_integration_test_and_test_driver_dart_files_are_tests():
    assert is_test_file("integration_test/app_flow.dart") is True
    assert is_test_file("packages/app/integration_test/robots/login.dart") is True
    assert is_test_file("test_driver/integration_test.dart") is True
    assert is_test_file("packages/app/test_driver/main.dart") is True
    assert is_test_file("lib/test_driver.dart") is False


def test_discovery_skips_tests_generated_files_and_build_output(tmp_path):
    _write(tmp_path, "pubspec.yaml", _FLUTTER_PUBSPEC)
    keep = _write(tmp_path, "lib/main.dart", "void main() {}\n")
    other = _write(tmp_path, "lib/l10n/locale_names.dart", "void x() {}\n")
    for relative in (
        "lib/main_test.dart",
        "lib/user.g.dart",
        "lib/user.freezed.dart",
        "lib/generated/l10n.dart",
        "lib/l10n/app_localizations.dart",
        "test/main_test.dart",
        ".dart_tool/flutter_gen/gen_l10n/app_localizations.dart",
        "build/app.dart",
    ):
        _write(tmp_path, relative, "void x() {}\n")
    found = iter_source_files([tmp_path])
    assert found == sorted([keep.resolve(), other.resolve()], key=lambda p: p.as_posix())


def test_a_configured_l10n_output_is_generated_code(tmp_path):
    _write(tmp_path, "app/pubspec.yaml", _FLUTTER_PUBSPEC)
    _write(
        tmp_path,
        "app/l10n.yaml",
        "arb-dir: lib/i18n\n"
        "output-dir: lib/src/translations # generated\n"
        "output-localization-file: 'strings.dart'\n",
    )
    keep = _write(tmp_path, "app/lib/i18n/app_localizations.dart", "void x() {}\n")
    _write(tmp_path, "app/lib/src/translations/strings.dart", "void x() {}\n")
    _write(tmp_path, "app/lib/src/translations/strings_de.dart", "void x() {}\n")
    assert iter_source_files([tmp_path]) == [keep.resolve()]


def test_l10n_output_defaults_to_the_arb_dir(tmp_path):
    _write(tmp_path, "pubspec.yaml", _FLUTTER_PUBSPEC)
    _write(tmp_path, "l10n.yaml", "arb-dir: lib/i18n\n")
    keep = _write(tmp_path, "lib/i18n/locale_names.dart", "void x() {}\n")
    _write(tmp_path, "lib/i18n/app_localizations.dart", "void x() {}\n")
    _write(tmp_path, "lib/i18n/app_localizations_en.dart", "void x() {}\n")
    assert iter_source_files([tmp_path]) == [keep.resolve()]


def test_each_pubspec_is_its_own_package(tmp_path):
    _write(tmp_path, "pubspec.yaml", "name: workspace\n")
    files = [
        _write(tmp_path, "packages/app/lib/main.dart", ""),
        _write(tmp_path, "packages/app/lib/src/view.dart", ""),
        _write(tmp_path, "packages/core/lib/core.dart", ""),
        _write(tmp_path, "tool/release.dart", ""),
        _write(tmp_path, "notes.md", ""),
    ]
    _write(tmp_path, "packages/app/pubspec.yaml", _FLUTTER_PUBSPEC)
    _write(tmp_path, "packages/core/pubspec.yaml", _DART_PUBSPEC)
    assert dart_packages(tmp_path, files) == [
        tmp_path.resolve(),
        (tmp_path / "packages" / "app").resolve(),
        (tmp_path / "packages" / "core").resolve(),
    ]


def test_only_a_flutter_sdk_dependency_makes_a_flutter_package(tmp_path):
    flutter = tmp_path / "flutter"
    _write(flutter, "pubspec.yaml", _FLUTTER_PUBSPEC)
    inline = tmp_path / "inline"
    _write(inline, "pubspec.yaml", "name: x\ndependencies:\n  flutter: {sdk: flutter}\n")
    quoted = tmp_path / "quoted"
    _write(
        quoted,
        "pubspec.yaml",
        "name: x\ndependencies:\n  # the UI\n  flutter:\n    sdk: \"flutter\"\n",
    )
    pure = tmp_path / "pure"
    _write(pure, "pubspec.yaml", _DART_PUBSPEC)
    dev_only = tmp_path / "dev_only"
    _write(
        dev_only,
        "pubspec.yaml",
        "name: x\ndependencies:\n  meta: any\ndev_dependencies:\n  flutter:\n    sdk: flutter\n",
    )
    assert uses_flutter(flutter) is True
    assert uses_flutter(inline) is True
    assert uses_flutter(quoted) is True
    assert uses_flutter(pure) is False
    assert uses_flutter(dev_only) is False
    assert uses_flutter(tmp_path / "missing") is False


def test_flutter_and_pure_dart_each_run_their_own_coverage(tmp_path, monkeypatch):
    monkeypatch.setattr("crapper.runners.shutil.which", lambda name: None)
    _write(tmp_path, "pubspec.yaml", _FLUTTER_PUBSPEC)
    assert dart_command(tmp_path, tmp_path) == ["flutter", "test", "--coverage"]
    _write(tmp_path, "pubspec.yaml", _DART_PUBSPEC)
    assert dart_command(tmp_path, tmp_path) == [
        "dart",
        "run",
        "coverage:test_with_coverage",
    ]


def test_fvm_runs_the_pinned_sdk_when_it_is_installed(tmp_path, monkeypatch):
    package = tmp_path / "packages" / "app"
    _write(package, "pubspec.yaml", _FLUTTER_PUBSPEC)
    installed = {"fvm": "/usr/local/bin/fvm"}
    monkeypatch.setattr("crapper.runners.shutil.which", installed.get)
    assert dart_command(package, tmp_path)[0] == "flutter"
    _write(tmp_path, ".fvmrc", '{"flutter": "3.24.0"}\n')
    assert dart_command(package, tmp_path) == ["fvm", "flutter", "test", "--coverage"]
    (tmp_path / ".fvmrc").unlink()
    (package / ".fvm").mkdir()
    _write(package, "pubspec.yaml", _DART_PUBSPEC)
    assert dart_command(package, tmp_path)[:3] == ["fvm", "dart", "run"]
    installed.clear()
    assert dart_command(package, tmp_path)[:2] == ["dart", "run"]


@pytest.fixture
def fvm_home(tmp_path, monkeypatch):
    """An empty home with fvm on the PATH and no fvm override in the environment."""

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    for name in ("FVM_CACHE_PATH", "FVM_HOME", "XDG_CONFIG_HOME", "APPDATA"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("crapper.runners.sys.platform", "darwin")
    monkeypatch.setattr("crapper.runners.shutil.which", lambda name: "/bin/" + name)
    return home


def _project(tmp_path: Path, pin: str = '{"flutter": "3.47.8"}\n') -> Path:
    root = tmp_path / "project"
    _write(root, "packages/app/pubspec.yaml", _FLUTTER_PUBSPEC)
    if pin:
        _write(root, ".fvmrc", pin)
    return root


def test_an_fvm_pin_without_fvm_is_a_problem(tmp_path, fvm_home, monkeypatch):
    monkeypatch.setattr("crapper.runners.shutil.which", lambda name: None)
    root = _project(tmp_path)
    package = root / "packages" / "app"
    assert dart_sdk_problem(package, root) == (
        f"{package} pins Flutter 3.47.8 with FVM, but fvm is not installed. "
        "Install fvm. Dart coverage will score 0%."
    )


def test_a_pinned_version_missing_from_the_fvm_cache_is_a_problem(tmp_path, fvm_home):
    root = _project(tmp_path)
    package = root / "packages" / "app"
    assert dart_sdk_problem(package, root) == (
        f"{package} pins Flutter 3.47.8 with FVM, but it is not installed. "
        "Run: fvm install 3.47.8. Dart coverage will score 0%."
    )
    (fvm_home / "fvm" / "versions" / "3.47.9").mkdir(parents=True)
    assert "fvm install 3.47.8" in dart_sdk_problem(package, root)
    (fvm_home / "fvm" / "versions" / "3.47.8").mkdir()
    assert dart_sdk_problem(package, root) is None


def test_no_pin_is_no_problem(tmp_path, fvm_home, monkeypatch):
    monkeypatch.setattr("crapper.runners.shutil.which", lambda name: None)
    root = _project(tmp_path, pin="")
    assert dart_sdk_problem(root / "packages" / "app", root) is None


def test_the_nearest_pin_wins_and_the_legacy_config_is_read(tmp_path, fvm_home):
    root = _project(tmp_path)
    package = root / "packages" / "app"
    _write(package, ".fvm/fvm_config.json", '{"flutterSdkVersion": "3.24.0"}\n')
    assert "fvm install 3.24.0" in dart_sdk_problem(package, root)
    (root / ".fvmrc").unlink()
    (fvm_home / "fvm" / "versions" / "3.24.0").mkdir(parents=True)
    assert dart_sdk_problem(package, root) is None


def test_the_fvm_cache_path_follows_the_environment(tmp_path, fvm_home, monkeypatch):
    root = _project(tmp_path)
    package = root / "packages" / "app"
    (fvm_home / "fvm" / "versions" / "3.47.8").mkdir(parents=True)
    cache = tmp_path / "cache"
    monkeypatch.setenv("FVM_HOME", str(cache))
    assert dart_sdk_problem(package, root) is not None
    (cache / "versions" / "3.47.8").mkdir(parents=True)
    assert dart_sdk_problem(package, root) is None
    monkeypatch.setenv("FVM_CACHE_PATH", str(tmp_path / "elsewhere"))
    assert dart_sdk_problem(package, root) is not None


def test_the_fvm_cache_path_follows_the_global_config(tmp_path, fvm_home, monkeypatch):
    root = _project(tmp_path)
    package = root / "packages" / "app"
    cache = tmp_path / "cache"
    (cache / "versions" / "3.47.8").mkdir(parents=True)
    mac = fvm_home / "Library" / "Application Support" / "fvm" / ".fvmrc"
    _write(mac.parent, mac.name, json.dumps({"cachePath": str(cache)}))
    assert dart_sdk_problem(package, root) is None
    monkeypatch.setattr("crapper.runners.sys.platform", "linux")
    assert dart_sdk_problem(package, root) is not None
    _write(fvm_home, ".config/fvm/.fvmrc", json.dumps({"cachePath": str(cache)}))
    assert dart_sdk_problem(package, root) is None
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert dart_sdk_problem(package, root) is not None
    _write(tmp_path, "xdg/fvm/.fvmrc", json.dumps({"cachePath": str(cache)}))
    assert dart_sdk_problem(package, root) is None


def test_a_project_link_to_an_existing_sdk_counts_as_installed(tmp_path, fvm_home):
    root = _project(tmp_path)
    package = root / "packages" / "app"
    sdk = tmp_path / "sdk"
    link = root / ".fvm" / "flutter_sdk"
    link.parent.mkdir()
    link.symlink_to(sdk)
    assert dart_sdk_problem(package, root) is not None
    sdk.mkdir()
    assert dart_sdk_problem(package, root) is None
    link.unlink()
    versions = root / ".fvm" / "versions"
    versions.mkdir()
    (versions / "3.47.8").symlink_to(sdk)
    assert dart_sdk_problem(package, root) is None


def test_an_uncertain_fvm_cache_does_not_block(tmp_path, fvm_home):
    root = _project(tmp_path, pin=json.dumps({"flutter": "3.47.8", "cachePath": "/x"}))
    package = root / "packages" / "app"
    assert dart_sdk_problem(package, root) is None
    _write(root, ".fvmrc", '{"flutter": "3.47.8@beta"}')
    assert dart_sdk_problem(package, root) is None
    _write(root, ".fvmrc", '{"flutter": "3.47.8"}')
    _write(fvm_home, "Library/Application Support/fvm/.fvmrc", "not json")
    assert dart_sdk_problem(package, root) is None
    _write(root, ".fvmrc", "not json")
    assert dart_sdk_problem(package, root) is None


def test_a_dart_sdk_problem_skips_the_package_run(tmp_path, fvm_home, monkeypatch, capsys):
    calls = []
    monkeypatch.setattr("crapper.runners.run_shell", lambda command, cwd: calls.append(command) or 0)
    root = _project(tmp_path)
    stale = _write(root, "target/coverage/dart/packages__app/lcov.info", "old")
    source = _write(root, "packages/app/lib/main.dart", "void main() {}\n")
    assert run_coverage(root, [source], None) == 0
    assert calls == []
    assert not stale.exists()
    assert "fvm install 3.47.8. Dart coverage will score 0%." in capsys.readouterr().err


def test_no_fvm_warning_without_a_pin(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("crapper.runners.shutil.which", lambda name: None)
    _write(tmp_path, "pubspec.yaml", _DART_PUBSPEC)
    assert dart_command(tmp_path, tmp_path)[0] == "dart"
    assert dart_sdk_problem(tmp_path, tmp_path) is None
    assert capsys.readouterr().err == ""


def test_an_fvm_pin_above_the_project_root_is_ignored(tmp_path, monkeypatch):
    monkeypatch.setattr("crapper.runners.shutil.which", lambda name: "/bin/" + name)
    _write(tmp_path, ".fvmrc", "{}\n")
    root = tmp_path / "project"
    _write(root, "pubspec.yaml", _DART_PUBSPEC)
    assert dart_command(root, root)[0] == "dart"


def test_lcov_paths_become_project_relative(tmp_path):
    package = tmp_path / "packages" / "app"
    text = (
        "SF:lib/main.dart\nDA:1,1\nend_of_record\n"
        f"SF:{package / 'lib' / 'src' / 'view.dart'}\nDA:2,0\nend_of_record\n"
        "SF:/elsewhere/lib/other.dart\nDA:3,1\nend_of_record\n"
    )
    assert rebase_lcov(text, package, tmp_path) == (
        "SF:packages/app/lib/main.dart\nDA:1,1\nend_of_record\n"
        "SF:packages/app/lib/src/view.dart\nDA:2,0\nend_of_record\n"
        "SF:/elsewhere/lib/other.dart\nDA:3,1\nend_of_record\n"
    )


def test_dart_coverage_runs_in_each_package(tmp_path, monkeypatch, capsys):
    calls = []

    def shell(command, cwd):
        calls.append((command, cwd))
        assert not (cwd / "coverage" / "lcov.info").exists()
        if cwd.name == "app":
            _write(cwd, "coverage/lcov.info", "SF:lib/main.dart\nDA:1,1\nend_of_record\n")
            return 1
        return 0

    monkeypatch.setattr("crapper.runners.run_shell", shell)
    monkeypatch.setattr("crapper.runners.shutil.which", lambda name: None)
    _write(tmp_path, "packages/app/pubspec.yaml", _FLUTTER_PUBSPEC)
    _write(tmp_path, "packages/core/pubspec.yaml", _DART_PUBSPEC)
    _write(tmp_path, "packages/core/coverage/lcov.info", "SF:lib/core.dart\nDA:1,1\n")
    stale = _write(tmp_path, "target/coverage/dart/packages__core/lcov.info", "old")
    files = [
        _write(tmp_path, "packages/app/lib/main.dart", "void main() {}\n"),
        _write(tmp_path, "packages/core/lib/core.dart", "void run() {}\n"),
        _write(tmp_path, "loose/script.dart", "void main() {}\n"),
    ]
    assert run_coverage(tmp_path, files, None) == 0
    assert [(command[0], cwd.name) for command, cwd in calls] == [
        ("flutter", "app"),
        ("dart", "core"),
    ]
    report = tmp_path / "target/coverage/dart/packages__app/lcov.info"
    assert report.read_text(encoding="utf-8").startswith("SF:packages/app/lib/main.dart\n")
    assert not stale.exists()
    assert not (tmp_path / "packages/core/coverage/lcov.info").exists()
    err = capsys.readouterr().err
    assert "Dart tests exited 1" in err and "Coverage was still recorded" in err
    assert "No LCOV report in" in err and "core" in err
    assert "package:coverage" in err


def test_dart_without_a_pubspec_is_skipped(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("crapper.runners.run_shell", lambda command, cwd: 0)
    loose = _write(tmp_path, "loose/script.dart", "void main() {}\n")
    run_coverage(tmp_path, [loose], None)
    assert "No pubspec.yaml; skipping Dart coverage." in capsys.readouterr().err


def test_a_custom_coverage_command_replaces_the_dart_runner(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(
        "crapper.runners.run_shell", lambda command, cwd: calls.append(command) or 0
    )
    _write(tmp_path, "pubspec.yaml", _FLUTTER_PUBSPEC)
    source = _write(tmp_path, "lib/main.dart", "void main() {}\n")
    assert run_coverage(tmp_path, [source], "make cover") == 0
    assert calls == ["make cover"]


def test_existing_lcov_feeds_dart_functions(tmp_path):
    _write(tmp_path, "packages/app/pubspec.yaml", _FLUTTER_PUBSPEC)
    _write(
        tmp_path,
        "packages/app/lib/board.dart",
        "class Board {\n  int place(bool x) {\n    if (x) {\n      return 1;\n    }\n"
        "    return 0;\n  }\n}\n",
    )
    _write(
        tmp_path,
        "target/coverage/dart/packages__app/lcov.info",
        "SF:packages/app/lib/board.dart\nDA:3,1\nDA:4,0\nDA:6,1\nend_of_record\n",
    )
    assert run(["--root", str(tmp_path), "--use-existing-coverage"]) == 0
    text = (tmp_path / ".metrics" / "crap.edn").read_text(encoding="utf-8")
    assert ':name "place"' in text
    assert ':namespace "app.board.Board"' in text
    assert ":complexity 2" in text
    assert ":coverage 66.6667" in text
