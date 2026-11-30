(* One scan of output per edge, and both bistables *)
PROGRAM Edges

VAR
    pulse : BOOL; (* The signal being watched | DI channel 0 *)
    set_it : BOOL; (* Sets both bistables | DI channel 1 *)
    reset_it : BOOL; (* Resets both bistables | DI channel 2 *)
    rising : BOOL := FALSE;
    falling : BOOL := FALSE;
    set_dominant : BOOL := FALSE; (* S1 beats R *)
    reset_dominant : BOOL := FALSE; (* R1 beats S *)
    up : R_TRIG;
    down : F_TRIG;
    keeper : SR;
    dropper : RS;
END_VAR

(* detect [ST] *)
(* Both edges, both bistables, from three inputs *)
up(CLK := pulse);
down(CLK := pulse);
keeper(S1 := set_it, R := reset_it);
dropper(S := set_it, R1 := reset_it);
rising := up.Q;
falling := down.Q;
set_dominant := keeper.Q1;
reset_dominant := dropper.Q1;

END_PROGRAM
