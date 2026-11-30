"""Python2PLC — translate Python to IEC 61131-3 and controller project formats.

A program written in this project's dialect begins ``from p2plc import ...``. That
line is parsed by the frontend and never executed by Python, so that a PLC-Python
file is a *description* of a program rather than a Python program with controller
side effects. The names are bound here so that the line resolves, and declared for
a type checker in ``dsl/vocabulary.pyi``: a checker reads that stub for
``p2plc.dsl.vocabulary``, and cannot follow the binding loop below, so an editor
resolves ``from p2plc.dsl.vocabulary import TON`` rather than this spelling.
"""

from . import dsl as _dsl

__version__ = "0.1.0"

# The whole vocabulary: the types, the constructors, the decorators, the block
# names and the standard functions. `dsl.__all__` is the list, so a name added
# there is reachable from here without a second edit.
for _name in _dsl.__all__:
    globals()[_name] = getattr(_dsl, _name)

__all__ = ["__version__", *_dsl.__all__]
