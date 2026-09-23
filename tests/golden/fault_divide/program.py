"""A divide that faults when its input is zero, the way a controller does."""

from p2plc import (
    INT, INPUT, INTERNAL, plc_program, routine, ST,
)


@plc_program(name="Divider", doc="Divides the accumulator by an input")
class Divider:
    divisor: INT = INPUT(ai=0, doc="Must never be zero")
    ratio: INT = INTERNAL(initial=100, doc="Starts at 100, so a divisor of 10 gives 10")

    @routine(language=ST, doc="A zero divisor stops the scan")
    def divide(self):
        self.ratio = self.ratio / self.divisor
