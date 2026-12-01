"""Automotive assembly station: clamp, cycle, accept/reject count and line stop.

A present part clamps and seals in; the robot runs only with the clamp closed
and the cycle start held. A fault rejects the part, and more than three rejects
stops the line. The seal-in and the alarm are branch rungs.
"""

from p2plc import (
    BOOL,
    COUNTER,
    CTU,
    INPUT,
    INSTANCE,
    INT,
    INTERNAL,
    OUTPUT,
    R_TRIG,
    ST,
    TIME,
    TIMER,
    TON,
    plc_program,
    routine,
)


@plc_program(name="AssemblyLine", doc="Clamp, cycle, accept/reject and line stop")
class AssemblyLine:
    part_present: BOOL = INPUT(di=0, doc="Part in station")
    clamp_closed: BOOL = INPUT(di=1, doc="Clamp closed switch")
    cycle_start: BOOL = INPUT(di=2, doc="Cycle start")
    fault: BOOL = INPUT(di=3, doc="Station fault")

    clamp: BOOL = OUTPUT(do=0)
    robot: BOOL = OUTPUT(do=1)
    reject: BOOL = OUTPUT(do=2)
    alarm: BOOL = OUTPUT(do=3)

    good_parts: INT = INTERNAL(initial=0)
    reject_parts: INT = INTERNAL(initial=0)
    line_stop: BOOL = INTERNAL(initial=False)

    cycle_timer: TON = TIMER(preset=TIME(s=5), doc="Robot cycle time")
    start_edge: R_TRIG = INSTANCE()
    good_edge: R_TRIG = INSTANCE()
    reject_edge: R_TRIG = INSTANCE()
    good_count: CTU = COUNTER(preset=32767)
    reject_count: CTU = COUNTER(preset=32767)

    @routine(language=ST, doc="One station cycle")
    def run(self):
        self.start_edge(CLK=self.cycle_start)
        self.cycle_timer(IN=self.robot)
        self.good_edge(CLK=self.robot & self.cycle_timer.Q & ~self.fault)
        self.reject_edge(CLK=self.robot & self.fault)
        self.good_count(CU=self.good_edge.Q)
        self.reject_count(CU=self.reject_edge.Q)
        self.good_parts = self.good_count.CV
        self.reject_parts = self.reject_count.CV

        self.clamp = self.part_present & ~self.fault & (
            self.start_edge.Q | self.clamp
        )
        self.robot = (
            self.clamp_closed
            & self.clamp
            & self.cycle_start
            & ~self.fault
            & ~self.line_stop
        )
        self.reject = self.fault & self.part_present
        self.alarm = self.fault | (
            self.part_present & ~self.clamp_closed & self.cycle_start
        )
        if self.reject_parts > 3:
            self.line_stop = True
        else:
            self.line_stop = False
