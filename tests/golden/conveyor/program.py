"""A conveyor that seals in and counts parts, with a controller-scoped input."""

from p2plc import (
    BOOL, INT, CTU, R_TRIG, COUNTER, INSTANCE,
    INPUT, OUTPUT, INTERNAL, RETAIN, plc_program, routine, ST,
)

E_Stop_Healthy: BOOL = INPUT(di=0, doc="Safety chain, True = healthy")


@plc_program(name="Conveyor", doc="Conveyor start/stop with part counting")
class Conveyor:
    start_btn: BOOL = INPUT(di=1, doc="Start pushbutton")
    stop_btn: BOOL = INPUT(di=2, doc="Stop pushbutton, wired normally closed")
    run_motor: BOOL = OUTPUT(do=0, doc="Motor contactor")
    sealed: BOOL = INTERNAL(initial=False, doc="Seal-in latch")
    part_count: INT = RETAIN(initial=0, doc="Parts seen, survives a power cycle")

    edge: R_TRIG = INSTANCE()
    parts: CTU = COUNTER(preset=2)

    @routine(language=ST, doc="Seal the start button in, and count while running")
    def latch(self):
        self.edge(CLK=self.start_btn)
        self.sealed = (self.edge.Q | self.sealed) & self.stop_btn & E_Stop_Healthy
        self.run_motor = self.sealed
        self.parts(CU=self.sealed)
        self.part_count = self.parts.CV
