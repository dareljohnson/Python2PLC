"""Water treatment: PID wet-well level control with a VFD and level cutouts.

The level is a scaled 0-16383 value (from a level transmitter or an HMI
scaled word). The PID drives a VFD's speed reference; high and low level
switches cut the pump out and raise an alarm. The SLC PID control block is a
23-word PD file, so the target allocates PD9:0 and records SP and the tuning
in the artifact's PID setup section for the instruction's Setup Screen; the
instruction owns the rest of the block. Both the 1100 and 1400 implement PID
with this PD file; the installed Starter Lite help page that omits the 1100 is
stale (1763-RM001D-EN-P documents it).
"""

from p2plc import (
    BOOL,
    INPUT,
    INSTANCE,
    INT,
    INTERNAL,
    OUTPUT,
    PID,
    ST,
    plc_program,
    routine,
)


@plc_program(name="WaterPID", doc="PID level loop with high/low cutouts")
class WaterPID:
    high_level: BOOL = INPUT(di=0, doc="High-level trip")
    low_level: BOOL = INPUT(di=1, doc="Low-level cutout")
    vfd_ok: BOOL = INPUT(di=2, doc="VFD healthy")
    level_pv: INT = INTERNAL(initial=0, doc="Scaled level, 0-16383")
    output: INT = INTERNAL(initial=0, doc="PID output, 0-16383")
    pump_run: BOOL = OUTPUT(do=0)
    alarm: BOOL = OUTPUT(do=1)
    loop: PID = INSTANCE()

    @routine(language=ST, doc="PID level loop and cutouts")
    def run(self):
        self.loop(
            PV=self.level_pv,
            SP=8000,
            KC=150,
            TI=600,
            TD=0,
            UPDATE=100,
            REVERSE=True,
        )
        self.output = self.loop.OUT
        self.pump_run = (
            (self.output > 0)
            & self.vfd_ok
            & ~self.high_level
            & ~self.low_level
        )
        self.alarm = self.high_level | self.low_level
