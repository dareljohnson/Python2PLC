"""Timers: a delay on, a delay off, and the scan time they are measured in."""

from p2plc import (
    BOOL, TIME, TON, TOF, TIMER,
    INPUT, INTERNAL, plc_program, routine, ST,
)


@plc_program(name="Timers", doc="A delay on and a delay off, at 10 ms a scan")
class Timers:
    start: BOOL = INPUT(di=0, doc="Runs both timers")
    delayed: BOOL = INTERNAL(initial=False, doc="True 30 ms after start")
    held: BOOL = INTERNAL(initial=False, doc="True until 20 ms after start drops")

    on_delay: TON = TIMER(preset=TIME(ms=30))
    off_delay: TOF = TIMER(preset=TIME(ms=20))

    @routine(language=ST, doc="Both timers, from one input")
    def timers(self):
        self.on_delay(IN=self.start)
        self.off_delay(IN=self.start)
        self.delayed = self.on_delay.Q
        self.held = self.off_delay.Q
