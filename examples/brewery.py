"""Brewery: four-step brew sequence with fill/boil timers and batch count.

Step 0 waits for start, step 1 fills to the level switch or a fill timeout,
step 2 heats while the temperature switch is satisfied, step 3 drains on the
operator's advance button, and step 4 counts the batch and returns to idle.
The ``if/elif`` chain becomes ladder selection rungs; the tank-full/fill-done
condition becomes a branch rung.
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


@plc_program(name="Brewery", doc="Fill, heat, drain and batch count")
class Brewery:
    start: BOOL = INPUT(di=0, doc="Start the batch")
    advance: BOOL = INPUT(di=1, doc="Operator advance")
    tank_full: BOOL = INPUT(di=2, doc="Tank level switch")
    temp_ok: BOOL = INPUT(di=3, doc="Mash temperature switch")

    valve_in: BOOL = OUTPUT(do=0)
    heater: BOOL = OUTPUT(do=1)
    valve_out: BOOL = OUTPUT(do=2)
    alarm: BOOL = OUTPUT(do=3)

    step: INT = INTERNAL(initial=0, doc="0 idle, 1 fill, 2 heat, 3 drain")
    batches: INT = INTERNAL(initial=0, doc="Completed batches")

    fill_timer: TON = TIMER(preset=TIME(s=10), doc="Fill timeout")
    boil_timer: TON = TIMER(preset=TIME(s=30), doc="Heat period")
    advance_edge: R_TRIG = INSTANCE()
    batch_count: CTU = COUNTER(preset=32767)

    @routine(language=ST, doc="One brew sequence")
    def run(self):
        self.advance_edge(CLK=self.advance)
        self.fill_timer(IN=(self.step == 1) & ~self.tank_full)
        self.boil_timer(IN=(self.step == 2) & self.temp_ok)
        self.batch_count(CU=(self.step == 4) & self.advance_edge.Q)
        self.batches = self.batch_count.CV

        if self.step == 0:
            self.valve_in = False
            self.heater = False
            self.valve_out = False
            if self.start:
                self.step = 1
        elif self.step == 1:
            self.valve_in = True
            self.heater = False
            self.valve_out = False
            if self.tank_full | self.fill_timer.Q:
                self.step = 2
        elif self.step == 2:
            self.valve_in = False
            self.heater = self.temp_ok
            self.valve_out = False
            if self.boil_timer.Q:
                self.step = 3
        elif self.step == 3:
            self.valve_in = False
            self.heater = False
            self.valve_out = True
            if self.advance_edge.Q:
                self.step = 4
        else:
            self.valve_in = False
            self.heater = False
            self.valve_out = False
            self.step = 0
        self.alarm = (self.step == 2) & ~self.temp_ok
