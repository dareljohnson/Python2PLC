(* A delay on and a delay off, at 10 ms a scan *)
PROGRAM Timers

VAR
    start : BOOL; (* Runs both timers | DI channel 0 *)
    delayed : BOOL := FALSE; (* True 30 ms after start *)
    held : BOOL := FALSE; (* True until 20 ms after start drops *)
    on_delay : TON; (* PT := T#30ms *)
    off_delay : TOF; (* PT := T#20ms *)
END_VAR

(* timers [ST] *)
(* Both timers, from one input *)
on_delay.PT := T#30ms;
on_delay(IN := start);
off_delay.PT := T#20ms;
off_delay(IN := start);
delayed := on_delay.Q;
held := off_delay.Q;

END_PROGRAM
