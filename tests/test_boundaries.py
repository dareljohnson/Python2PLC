"""The dependency direction §4 states, checked rather than trusted.

The design spec's §4.3 says `generators/` and `targets/` depend on `ir/` and on
abstractions, not on each other. This cycle's §4 makes that concrete: the one
shared abstraction is `Dialect`, which lives in `generators/` beside the
traversal it parameterizes, so `targets/` may name `generators/base.py` and
`generators/dialect.py` — protocols — and never `generators/st.py`, the concrete
traversal.

**The naive reading of that rule is false of the landed tree.** "Neither imports
the other" is not what §4 says and not what the tree does: `targets/base.py` and
`targets/l5x/__init__.py` each import the two protocol modules, which is the
concession the sentence "`targets/` imports `generators/base.py` and
`generators/dialect.py` only" is written to allow. A test asserting the naive
reading would fail today, and weakening it to "some import is allowed" would stop
it catching the one edge that matters — a target reaching for the ST traversal,
and with it the N-by-M coupling the dialect protocol exists to remove.

Read with `ast` and never imported: an import boundary is a fact about source
text, and importing a module to ask what it imports would run its module scope to
find out.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
PACKAGE = REPO_ROOT / "src" / "p2plc"

GENERATORS = PACKAGE / "generators"
TARGETS = PACKAGE / "targets"

# Floors rather than counts, measured on the landed tree: `generators/` holds
# `__init__.py`, `base.py`, `dialect.py` and `st.py`, and `targets/` holds its
# `__init__.py`, `base.py`, `negotiate.py` and the `l5x` pack's four files. They
# exist so a scan that found nothing — a moved directory, a pattern that stopped
# matching — fails here instead of passing every assertion below for the reason
# that it had nothing to look at.
GENERATOR_MODULES_AT_LEAST = 4
TARGET_MODULES_AT_LEAST = 7

# The only `generators/` modules a target may name (§4). `st.py` is the concrete
# traversal, and a target that imported it would be the second traversal §4's
# "N-by-M, not fifteen traversals" rejection is about. The package itself is not
# here either: `generators/__init__.py` re-exports, so naming it names whatever it
# happens to re-export today.
ALLOWED_EDGES = frozenset({"p2plc.generators.base", "p2plc.generators.dialect"})


def module_name(path: Path) -> str:
    """The dotted name ``path`` is imported by, from where it sits under ``src/``."""
    parts = list(path.relative_to(PACKAGE.parent).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def imported_modules(path: Path) -> list[tuple[str, str]]:
    """Every module ``path`` imports, as ``(absolute name, spelling in the source)``.

    Relative imports are resolved against the importing file's own package, and
    that is the whole reason this is a function rather than a comprehension over
    `ImportFrom.module`: the tree's edges are spelled relatively — `from
    ..generators.base import Artifact` — so a scan reading only `module` would see
    `generators.base`, which is neither the absolute name a rule is written in nor
    resolvable for a bare `from . import st`.

    A ``from .. import targets`` names its module in the *alias*, not in `module`,
    which is `None` there. Resolving only `module` would make that spelling
    invisible — a hole this test's first version had, measured by adding exactly
    that line to a throwaway package. When `module` is absent, each alias is
    appended to the resolved package, so ``from .. import targets`` becomes
    ``p2plc.targets`` and ``from . import st`` inside a target becomes
    ``p2plc.targets.l5x.st``. A name imported from a named module keeps that
    module's own resolution, because the interesting edge is the module, not the
    name it exports.
    """
    name = module_name(path)
    package = name if path.name == "__init__.py" else name.rpartition(".")[0]
    parts = package.split(".")
    found: list[tuple[str, str]] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.extend((alias.name, alias.name) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = parts[: len(parts) - (node.level - 1)]
                resolved = ".".join([*base, node.module] if node.module else base)
            else:
                resolved = node.module or ""
            spelling = ast.unparse(node)
            if node.module is None:
                found.extend((f"{resolved}.{alias.name}", spelling) for alias in node.names)
            else:
                found.append((resolved, spelling))
    return found


def edges_into(path: Path, package: str) -> list[tuple[str, str]]:
    """Every import in ``path`` that names ``package`` or something under it."""
    return [
        (resolved, spelling)
        for resolved, spelling in imported_modules(path)
        if resolved == package or resolved.startswith(f"{package}.")
    ]


def test_no_generator_module_imports_the_targets_package() -> None:
    """§4's first direction: the traversal must not know a controller pack exists.

    Any depth, so `from p2plc.targets.l5x.writer import …` is caught as well as the
    package itself. A `generators/` module with such an edge would make the IEC
    generator depend on the vendor one, and the edge would be invisible from
    outside because both paths are inside one package.
    """
    modules = sorted(GENERATORS.rglob("*.py"))
    assert len(modules) >= GENERATOR_MODULES_AT_LEAST, (
        f"the scan found {len(modules)} modules under {GENERATORS}, not the "
        f"{GENERATOR_MODULES_AT_LEAST} the rule lives in: it is not scanning the tree"
    )
    offenders = [
        (module_name(path), resolved, spelling)
        for path in modules
        for resolved, spelling in edges_into(path, "p2plc.targets")
    ]
    assert not offenders, (
        f"generators/ imports the targets package, which §4 forbids: {offenders}"
    )


def test_a_target_module_imports_only_the_generators_protocols() -> None:
    """§4's second direction, which is *not* "neither imports the other".

    Three claims, and the second is what makes the first mean anything: the scan
    found the target modules; at least one edge into `generators/` is present, so
    the allowed edges are actually exercised rather than merely permitted; and
    every edge present is one of the two protocols. `generators.st` is named
    separately in the failure because it is the one that would still resolve, still
    import, and still pass a test that only asked for *an* edge.
    """
    modules = sorted(TARGETS.rglob("*.py"))
    assert len(modules) >= TARGET_MODULES_AT_LEAST, (
        f"the scan found {len(modules)} modules under {TARGETS}, not the "
        f"{TARGET_MODULES_AT_LEAST} the rule lives in: it is not scanning the tree"
    )
    edges = [
        (module_name(path), resolved, spelling)
        for path in modules
        for resolved, spelling in edges_into(path, "p2plc.generators")
    ]
    assert edges, (
        "no module under targets/ imports any module under generators/, so the "
        "allowed edge is not present in the tree and this test proves nothing"
    )
    forbidden = [
        (where, resolved, spelling)
        for where, resolved, spelling in edges
        if resolved not in ALLOWED_EDGES
    ]
    assert not forbidden, (
        f"a target imports a generators module that is not one of the two protocols "
        f"§4 allows {sorted(ALLOWED_EDGES)}: {forbidden}"
    )


def test_a_submodule_named_only_in_an_alias_is_resolved(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The spelling the boundary guard used to miss, pinned directly.

    ``from .. import targets`` puts the interesting name in the alias and leaves
    `module` as `None`. A scan that resolves only `module` sees the importing
    package and no edge, so adding that one line to `generators/base.py` would
    cross the §4 boundary with every test green. The file is a temp path and the
    package is supplied by monkeypatch because this test is about the resolver,
    not about where the file sits.
    """
    probe = tmp_path / "probe.py"
    probe.write_text("from .. import targets\n", encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "module_name", lambda path: "p2plc.generators.probe")
    assert imported_modules(probe) == [
        ("p2plc.targets", "from .. import targets"),
    ]
    assert edges_into(probe, "p2plc.targets") == [
        ("p2plc.targets", "from .. import targets"),
    ]


def test_a_named_module_import_is_resolved_through_its_package(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The spelling that was already covered, kept as the control.

    If the alias fix above ever replaces `module` instead of extending it, this
    assertion is what notices: the named submodule is `targets.l5x`, and
    `writer` is a name inside it rather than a module to inspect.
    """
    probe = tmp_path / "probe.py"
    probe.write_text("from ..targets.l5x import writer\n", encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "module_name", lambda path: "p2plc.generators.probe")
    assert imported_modules(probe) == [
        ("p2plc.targets.l5x", "from ..targets.l5x import writer"),
    ]
