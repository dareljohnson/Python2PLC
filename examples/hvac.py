"""HVAC: supply fan with proof-of-flow, heating/cooling staging and filter hours.

The fan seals in from the start button; losing the proof-of-flow switch after
the start delay raises an alarm. The filter timer resets itself every five
minutes, and a counter turns those pulses into filter periods.
"""

from p2plc import (
    BOOL,
    COUNTER,
    CTU,
    INPUT,
    INT,
    INTERNAL,
    OUTPUT,
    ST,
    TIME,
    TIMER,
    TON,
    plc_program,
    routine,
)


@plc_program(name="HVAC", doc="Fan proof, staging and filter service")
class HVAC:
    start: BOOL = INPUT(di=0, doc="Start button")
    stop: BOOL = INPUT(di=1, doc="Stop button")
    proof: BOOL = INPUT(di=2, doc="Fan proof-of-flow switch")
    filter_ok: BOOL = INPUT(di=3, doc="Filter differential switch")
    call_heat: BOOL = INPUT(di=4, doc="Heating thermostat")
    call_cool: BOOL = INPUT(di=5, doc="Cooling thermostat")

    fan: BOOL = OUTPUT(do=0)
    heat: BOOL = OUTPUT(do=1)
    cool: BOOL = OUTPUT(do=2)
    alarm: BOOL = OUTPUT(do=3)

    sealed: BOOL = INTERNAL(initial=False)
    filter_periods: INT = INTERNAL(initial=0, doc="Five-minute fan periods")
    service: BOOL = INTERNAL(initial=False, doc="Filter service due")

    proof_timer: TON = TIMER(preset=TIME(s=5), doc="Proof-of-flow delay")
    filter_timer: TON = TIMER(preset=TIME(s=300), doc="Filter period")
    filter_count: CTU = COUNTER(preset=32767)

    @routine(language=ST, doc="Fan, staging and filter monitoring")
    def run(self):
        self.sealed = (self.start | self.sealed) & ~self.stop & self.filter_ok
        self.fan = self.sealed
        self.heat = self.fan & self.proof & self.call_heat
        self.cool = self.fan & self.proof & self.call_cool & ~self.call_heat

        self.proof_timer(IN=self.fan)
        self.filter_timer(IN=self.fan & ~self.filter_timer.Q)
        self.filter_count(CU=self.filter_timer.Q)
        self.filter_periods = self.filter_count.CV
        self.alarm = (self.proof_timer.Q & ~self.proof) | ~self.filter_ok

        if self.filter_periods > 100:
            self.service = True
        else:
            self.service = False
