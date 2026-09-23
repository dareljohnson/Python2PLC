"""Counters: up, down, and both directions, from the same inputs."""

from p2plc import (
    BOOL, INT, CTU, CTD, CTUD, COUNTER,
    INPUT, INTERNAL, plc_program, routine, ST,
)


@plc_program(name="Counters", doc="Three counter forms at a preset of two")
class Counters:
    pulse: BOOL = INPUT(di=0, doc="The edge being counted")
    load: BOOL = INPUT(di=1, doc="Loads a preset")
    clear: BOOL = INPUT(di=2, doc="Resets to zero")
    down_pulse: BOOL = INPUT(di=3, doc="Counts the both-ways counter down")

    up_count: INT = INTERNAL(initial=0)
    down_count: INT = INTERNAL(initial=0)
    both_count: INT = INTERNAL(initial=0)
    up_done: BOOL = INTERNAL(initial=False, doc="The up counter reached its preset")
    both_up: BOOL = INTERNAL(initial=False)
    both_down: BOOL = INTERNAL(initial=False)

    up: CTU = COUNTER(preset=2)
    down: CTD = COUNTER(preset=2)
    both: CTUD = COUNTER(preset=2)

    @routine(language=ST, doc="Every counter, and every output they publish")
    def count(self):
        self.up(CU=self.pulse, R=self.clear)
        self.down(CD=self.pulse, LD=self.load)
        self.both(CU=self.pulse, CD=self.down_pulse, R=self.clear, LD=self.load)
        self.up_count = self.up.CV
        self.down_count = self.down.CV
        self.both_count = self.both.CV
        self.up_done = self.up.Q
        self.both_up = self.both.QU
        self.both_down = self.both.QD
