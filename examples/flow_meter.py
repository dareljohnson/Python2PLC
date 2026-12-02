"""Flow meter: square-root extraction from differential pressure and elapsed ms.

A differential-pressure transmitter gives a scaled 0-16383 word; the classic
orifice relation makes flow proportional to its square root. The same routine
converts a timer's elapsed time to whole milliseconds for the HMI and raises a
high-flow alarm through a branch.
"""

from p2plc import (
    BOOL,
    INPUT,
    INT,
    INTERNAL,
    OUTPUT,
    SQRT,
    ST,
    TIME,
    TIMER,
    TO_INT,
    TON,
    plc_program,
    routine,
)


@plc_program(name="FlowMeter", doc="DP flow extraction, elapsed ms and alarm")
class FlowMeter:
    run_it: BOOL = INPUT(di=0, doc="Flow run enable")
    flow_high: BOOL = INPUT(di=1, doc="Upstream high-flow switch")
    dp: INT = INTERNAL(initial=100, doc="Scaled differential pressure")
    flow: INT = INTERNAL(initial=0, doc="Square-root flow")
    elapsed_ms: INT = INTERNAL(initial=0, doc="Timer elapsed, milliseconds")
    alarm: BOOL = OUTPUT(do=0)

    timer: TON = TIMER(preset=TIME(s=30))

    @routine(language=ST, doc="Extract flow and publish elapsed time")
    def run(self):
        self.timer(IN=self.run_it)
        self.flow = TO_INT(SQRT(self.dp))
        self.elapsed_ms = TO_INT(self.timer.ET)
        self.alarm = self.flow_high | (self.flow > 1000)
