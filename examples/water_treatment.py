"""Water treatment: lead/lag raw-water pumps with runtime totals.

The lead pump alternates every time the wet well refills, so wear is shared.
A faulted pump hands over to its partner, and a contradictory pair of level
switches raises an alarm. The pump-run expressions are deliberately written
with ``|``: those become real BST/NXB/BND branch rungs in the ladder.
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


@plc_program(name="WaterTreatment", doc="Lead/lag pumps, runtime totals and level alarms")
class WaterTreatment:
    low_level: BOOL = INPUT(di=0, doc="Wet well low level")
    high_level: BOOL = INPUT(di=1, doc="Wet well high level")
    pump1_fault: BOOL = INPUT(di=2, doc="Pump 1 overload")
    pump2_fault: BOOL = INPUT(di=3, doc="Pump 2 overload")

    pump1: BOOL = OUTPUT(do=0)
    pump2: BOOL = OUTPUT(do=1)
    alarm: BOOL = OUTPUT(do=2)

    lead_is_one: BOOL = INTERNAL(initial=True, doc="Pump 1 is the lead")
    seconds_1: INT = INTERNAL(initial=0, doc="Pump 1 runtime, seconds")
    seconds_2: INT = INTERNAL(initial=0, doc="Pump 2 runtime, seconds")
    starts: INT = INTERNAL(initial=0, doc="High-level starts")

    second: TON = TIMER(preset=TIME(ms=1000), doc="One-second runtime tick")
    level_edge: R_TRIG = INSTANCE()
    low_edge: R_TRIG = INSTANCE()
    pump1_seconds: CTU = COUNTER(preset=32767)
    pump2_seconds: CTU = COUNTER(preset=32767)
    start_count: CTU = COUNTER(preset=32767)

    @routine(language=ST, doc="Lead/lag selection, faults and runtime totals")
    def run(self):
        # IN = NOT Q makes the timer reset itself every second; DN is then a
        # one-scan pulse that the runtime counters can count.
        self.second(IN=~self.second.Q)
        self.level_edge(CLK=self.high_level)
        self.low_edge(CLK=self.low_level)
        self.pump1_seconds(CU=self.pump1 & self.second.Q)
        self.pump2_seconds(CU=self.pump2 & self.second.Q)
        self.start_count(CU=self.level_edge.Q)

        self.lead_is_one = (self.low_edge.Q & ~self.lead_is_one) | (
            ~self.low_edge.Q & self.lead_is_one
        )
        self.pump1 = (
            self.high_level
            & ~self.low_level
            & ~self.pump1_fault
            & (self.lead_is_one | self.pump2_fault)
        )
        self.pump2 = (
            self.high_level
            & ~self.low_level
            & ~self.pump2_fault
            & (~self.lead_is_one | self.pump1_fault)
        )
        self.alarm = self.pump1_fault | self.pump2_fault | (
            self.high_level & self.low_level
        )
        self.seconds_1 = self.pump1_seconds.CV
        self.seconds_2 = self.pump2_seconds.CV
        self.starts = self.start_count.CV
