"""Integer division, MOD, and the standard functions, next to Python's answers."""

from p2plc import (
    INT, REAL, ABS, MIN, MAX, LIMIT, SEL, TO_REAL,
    INPUT, INTERNAL, plc_program, routine, ST,
)


@plc_program(name="Functions", doc="Arithmetic that does not behave like Python's")
class Functions:
    a: INT = INPUT(ai=0, doc="First operand, driven negative first")
    b: INT = INPUT(ai=1, doc="Second operand")

    quotient: INT = INTERNAL(initial=0)
    remainder: INT = INTERNAL(initial=0)
    ratio: REAL = INTERNAL(initial=0.0)
    smallest: INT = INTERNAL(initial=0)
    largest: INT = INTERNAL(initial=0)
    clamped: INT = INTERNAL(initial=0)
    magnitude: INT = INTERNAL(initial=0)
    picked: INT = INTERNAL(initial=0)

    @routine(language=ST, doc="Division truncates, MOD follows the dividend")
    def calculate(self):
        self.quotient = self.a / self.b
        self.remainder = self.a % self.b
        self.ratio = TO_REAL(self.a) / TO_REAL(self.b)
        self.smallest = MIN(self.a, self.b)
        self.largest = MAX(self.a, self.b)
        self.clamped = LIMIT(0, self.a, 10)
        self.magnitude = ABS(self.a)
        self.picked = SEL(self.a > self.b, self.a, self.b)
