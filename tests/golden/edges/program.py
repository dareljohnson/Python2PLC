"""Edge detection and the two bistables, including the first scan."""

from p2plc import (
    BOOL, R_TRIG, F_TRIG, SR, RS, INSTANCE,
    INPUT, INTERNAL, plc_program, routine, ST,
)


@plc_program(name="Edges", doc="One scan of output per edge, and both bistables")
class Edges:
    pulse: BOOL = INPUT(di=0, doc="The signal being watched")
    set_it: BOOL = INPUT(di=1, doc="Sets both bistables")
    reset_it: BOOL = INPUT(di=2, doc="Resets both bistables")

    rising: BOOL = INTERNAL(initial=False)
    falling: BOOL = INTERNAL(initial=False)
    set_dominant: BOOL = INTERNAL(initial=False, doc="S1 beats R")
    reset_dominant: BOOL = INTERNAL(initial=False, doc="R1 beats S")

    up: R_TRIG = INSTANCE()
    down: F_TRIG = INSTANCE()
    keeper: SR = INSTANCE()
    dropper: RS = INSTANCE()

    @routine(language=ST, doc="Both edges, both bistables, from three inputs")
    def detect(self):
        self.up(CLK=self.pulse)
        self.down(CLK=self.pulse)
        self.keeper(S1=self.set_it, R=self.reset_it)
        self.dropper(S=self.set_it, R1=self.reset_it)
        self.rising = self.up.Q
        self.falling = self.down.Q
        self.set_dominant = self.keeper.Q1
        self.reset_dominant = self.dropper.Q1
