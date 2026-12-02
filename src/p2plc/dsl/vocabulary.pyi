"""The vocabulary, for a type checker. See `vocabulary.py` for why.

These declarations are what an editor reads. They must agree with `FB_PARAMS`,
`FB_PARAM_TYPES` and `FB_MEMBERS` in `stdlib.py`, and `tests/dsl/test_vocabulary.py`
checks both directions: a name missing here is a name the user's editor refuses,
and a name here that the tables do not have is worse — an editor would approve a
program this compiler rejects.
"""

from collections.abc import Callable
from typing import Any

from .types import BOOL, INT, TIME

# The names `dsl/__init__.py` and `tests/dsl/test_vocabulary.py` import from this
# module, and `__all__` itself: a `.pyi` shadows its `.py`, so what a type checker
# sees is only what is declared here.
__all__: list[str]
BLOCK_NAMES: tuple[str, ...]
FUNCTION_NAMES: tuple[str, ...]
block: Callable[[str], type]
function: Callable[[str], Any]

class _Block:
    def __init__(self, **kwargs: Any) -> None: ...
    def __call__(self, **kwargs: Any) -> None: ...

class TON(_Block):
    IN: BOOL
    PT: TIME
    Q: BOOL
    ET: TIME

class TOF(_Block):
    IN: BOOL
    PT: TIME
    Q: BOOL
    ET: TIME

class TP(_Block):
    IN: BOOL
    PT: TIME
    Q: BOOL
    ET: TIME

class RTO(_Block):
    IN: BOOL
    R: BOOL
    PT: TIME
    Q: BOOL
    ET: TIME

class CTU(_Block):
    CU: BOOL
    R: BOOL
    PV: INT
    Q: BOOL
    CV: INT

class CTD(_Block):
    CD: BOOL
    LD: BOOL
    PV: INT
    Q: BOOL
    CV: INT

class CTUD(_Block):
    CU: BOOL
    CD: BOOL
    R: BOOL
    LD: BOOL
    PV: INT
    QU: BOOL
    QD: BOOL
    CV: INT

class R_TRIG(_Block):
    CLK: BOOL
    Q: BOOL

class F_TRIG(_Block):
    CLK: BOOL
    Q: BOOL

class SR(_Block):
    S1: BOOL
    R: BOOL
    Q1: BOOL

class RS(_Block):
    S: BOOL
    R1: BOOL
    Q1: BOOL

class PID(_Block):
    PV: INT
    SP: INT
    KC: INT
    TI: INT
    TD: INT
    UPDATE: INT
    REVERSE: BOOL
    OUT: INT

def TO_INT(value: Any) -> INT: ...
def TO_DINT(value: Any) -> Any: ...
def TO_LINT(value: Any) -> Any: ...
def TO_SINT(value: Any) -> Any: ...
def TO_REAL(value: Any) -> Any: ...
def TO_LREAL(value: Any) -> Any: ...
def ABS(value: Any) -> Any: ...
def SQRT(value: Any) -> Any: ...
def MIN(*values: Any) -> Any: ...
def MAX(*values: Any) -> Any: ...
def LIMIT(low: Any, value: Any, high: Any) -> Any: ...
def SEL(selector: BOOL, when_false: Any, when_true: Any) -> Any: ...
