"""If, elif, else, a counted for loop, and a return that leaves the routine."""

from p2plc import (
    BOOL, INT, INPUT, INTERNAL, plc_program, routine, ST,
)


@plc_program(name="ControlFlow", doc="Branching, looping and early return")
class ControlFlow:
    mode: INT = INPUT(ai=0, doc="0, 1 or 2 picks a branch; below zero leaves early")

    label: INT = INTERNAL(initial=0)
    total: INT = INTERNAL(initial=0, doc="1 + 2 + 3 + 4")
    index: INT = INTERNAL(initial=0, doc="The loop counter, left at its last value")
    early: BOOL = INTERNAL(initial=False)

    @routine(language=ST, doc="Three branches, taken in turn")
    def choose(self):
        if self.mode == 0:
            self.label = 100
        elif self.mode == 1:
            self.label = 200
        else:
            self.label = 300

    @routine(language=ST, doc="range(1, 5) counts 1 to 4")
    def accumulate(self):
        self.total = 0
        for self.index in range(1, 5):
            self.total = self.total + self.index

    @routine(language=ST, doc="RETURN leaves this routine, not the scan")
    def guarded(self):
        self.early = False
        if self.mode < 0:
            return
        self.early = True
