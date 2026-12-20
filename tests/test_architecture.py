"""The rules of the hexagonal design and of CQRS that are easiest to break (see docs/Architecture.md)."""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
BOT = ROOT / "bot"
WRITE_SIDE_PORTS = (
    "bot.core.ports.driven.question_repository",
    "bot.core.ports.driven.game_repository",
    "bot.core.ports.driven.round_repository",
)
READ_SIDE_PORTS = ("bot.core.ports.driven.trivia_reader",)


def imported_modules(path: Path) -> set[str]:
    modules = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            modules.add(node.module)
    return modules


def python_files(folder: Path) -> list[Path]:
    return sorted(folder.rglob("*.py"))


def imports_any(path: Path, packages: tuple[str, ...]) -> set[str]:
    """The modules the file imports from any of these packages (or modules)."""
    return {
        module
        for module in imported_modules(path)
        if any(module == package or module.startswith(f"{package}.") for package in packages)
    }


@pytest.mark.parametrize("path", python_files(BOT / "core"), ids=lambda p: str(p.relative_to(BOT)))
def test_the_core_imports_no_framework_or_database_driver(path):
    forbidden = ("discord", "sqlalchemy", "aiosqlite", "sqlite3", "dotenv")
    assert imports_any(path, forbidden) == set()


@pytest.mark.parametrize("path", python_files(BOT / "adapters" / "driving"), ids=lambda p: str(p.relative_to(BOT)))
def test_driving_adapters_call_the_core_only_through_driving_ports(path):
    # Only main.py imports use case classes and driven adapters.
    assert imports_any(path, ("bot.core.use_cases", "bot.adapters.driven", "bot.core.ports.driven")) == set()


@pytest.mark.parametrize("path", python_files(BOT / "core" / "use_cases" / "queries"), ids=lambda p: p.parent.name)
def test_queries_never_use_the_write_side(path):
    assert imports_any(path, WRITE_SIDE_PORTS) == set()


@pytest.mark.parametrize("path", python_files(BOT / "core" / "use_cases" / "commands"), ids=lambda p: p.parent.name)
def test_commands_never_use_the_read_side(path):
    assert imports_any(path, READ_SIDE_PORTS) == set()


def test_the_write_side_uses_sqlalchemy_and_the_read_side_plain_sql():
    for path in python_files(BOT / "adapters" / "driven" / "sqlalchemy"):
        assert imports_any(path, ("aiosqlite", "sqlite3")) == set(), path
    for path in python_files(BOT / "adapters" / "driven" / "sqlite"):
        assert imports_any(path, ("sqlalchemy",)) == set(), path
    assert imports_any(BOT / "adapters" / "driven" / "sqlite" / "trivia_reader.py", ("aiosqlite",))


def test_every_use_case_has_a_driving_port_and_is_wired_in_main():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    for kind in ("commands", "queries"):
        for folder in sorted((BOT / "core" / "use_cases" / kind).iterdir()):
            if folder.is_dir() and folder.name != "__pycache__":
                assert f"bot.core.use_cases.{kind}.{folder.name} import" in main, folder.name
