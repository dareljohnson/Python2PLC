"""Logistics hub: sorter diverter with jam and bin-full interlocks.

A parcel is diverted when the photo-eye sees it or the destination bin is full;
a jam timer stops the conveyor and raises an alarm. The ``|`` conditions
become branch rungs, and ``MAX`` reports the busier downstream queue.
"""

from p2plc import (
    BOOL,
    COUNTER,
    CTU,
    INPUT,
    INSTANCE,
    INT,
    INTERNAL,
    MAX,
    OUTPUT,
    R_TRIG,
    ST,
    TIME,
    TIMER,
    TON,
    plc_program,
    routine,
)


@plc_program(name="LogisticsHub", doc="Sorter diverter, jam timer and queue load")
class LogisticsHub:
    package: BOOL = INPUT(di=0, doc="Package at the diverter")
    photo: BOOL = INPUT(di=1, doc="Divert photo-eye")
    jam: BOOL = INPUT(di=2, doc="Jam detector")
    bin_full: BOOL = INPUT(di=3, doc="Destination bin full")

    conveyor: BOOL = OUTPUT(do=0)
    diverter: BOOL = OUTPUT(do=1)
    alarm: BOOL = OUTPUT(do=2)

    diverted: INT = INTERNAL(initial=0, doc="Packages diverted")
    queue_a: INT = INTERNAL(initial=0, doc="Queue A depth, from the HMI")
    queue_b: INT = INTERNAL(initial=0, doc="Queue B depth, from the HMI")
    load: INT = INTERNAL(initial=0, doc="Busiest queue")

    jam_timer: TON = TIMER(preset=TIME(s=2))
    divert_edge: R_TRIG = INSTANCE()
    divert_count: CTU = COUNTER(preset=32767)

    @routine(language=ST, doc="Run the sorter")
    def run(self):
        self.conveyor = self.package & ~self.bin_full
        self.diverter = self.package & (self.photo | self.bin_full) & ~self.jam_timer.Q
        self.alarm = self.jam_timer.Q | self.bin_full
        self.load = MAX(self.queue_a, self.queue_b)

        self.jam_timer(IN=self.conveyor & self.jam)
        self.divert_edge(CLK=self.diverter)
        self.divert_count(CU=self.divert_edge.Q)
        self.diverted = self.divert_count.CV
