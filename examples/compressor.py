"""Compressor: retentive runtime and service alarm.

The pressure switch calls for air; an RTO accumulates the compressor's run
time across starts and holds it while the compressor is off. The service
alarm latches when the demo interval is reached, and the operator reset clears
the accumulator. A fault and the service bit share one alarm branch.
"""

from p2plc import (
    BOOL,
    INPUT,
    INT,
    INTERNAL,
    OUTPUT,
    RTO,
    ST,
    TIME,
    TIMER,
    TO_INT,
    plc_program,
    routine,
)


@plc_program(name="Compressor", doc="Retentive runtime and service alarm")
class Compressor:
    demand: BOOL = INPUT(di=0, doc="Pressure switch calls for air")
    reset: BOOL = INPUT(di=1, doc="Service reset")
    fault: BOOL = INPUT(di=2, doc="Compressor fault")

    motor: BOOL = OUTPUT(do=0)
    service: BOOL = OUTPUT(do=1)
    alarm: BOOL = OUTPUT(do=2)

    runtime_ms: INT = INTERNAL(initial=0, doc="Cumulative run, milliseconds")
    runtime: RTO = TIMER(preset=TIME(s=30))

    @routine(language=ST, doc="Run the compressor and total its runtime")
    def run(self):
        self.runtime(IN=self.demand & ~self.fault, R=self.reset)
        self.motor = self.demand & ~self.fault
        self.runtime_ms = TO_INT(self.runtime.ET)
        self.service = self.runtime.Q
        self.alarm = self.fault | self.service
