"""Bottling line: two-head labeler alternation and a signed reject offset.

Every bottle advances a counter; ``count % 2`` alternates the labeler head.
The operator's tare trim is negated into a signed offset for the reject
station. The manual reject and the vision reject are one branch.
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
    plc_program,
    routine,
)


@plc_program(name="BottlingLine", doc="Two-head labeler, signed offset and rejects")
class BottlingLine:
    bottle: BOOL = INPUT(di=0, doc="Bottle at the labeler")
    reject: BOOL = INPUT(di=1, doc="Vision reject")
    manual_reject: BOOL = INPUT(di=2, doc="Operator reject")

    label: BOOL = OUTPUT(do=0)
    reject_gate: BOOL = OUTPUT(do=1)

    head: INT = INTERNAL(initial=1, doc="Labeler head, 1 or 2")
    count: INT = INTERNAL(initial=0, doc="Bottles labelled")
    tare: INT = INTERNAL(initial=5, doc="Operator trim, whole units")
    offset: INT = INTERNAL(initial=0, doc="Signed reject offset")

    edge: R_TRIG = INSTANCE()
    bottles: CTU = COUNTER(preset=32767)

    @routine(language=ST, doc="Alternate heads and route rejects")
    def run(self):
        self.edge(CLK=self.bottle)
        self.bottles(CU=self.edge.Q)
        self.count = self.bottles.CV
        self.head = (self.count % 2) + 1
        self.offset = -self.tare
        self.label = self.bottle & ~self.reject & ~self.manual_reject
        self.reject_gate = self.bottle & (self.reject | self.manual_reject)
