(* Three counter forms at a preset of two *)
PROGRAM Counters

VAR
    pulse : BOOL; (* The edge being counted | DI channel 0 *)
    load : BOOL; (* Loads a preset | DI channel 1 *)
    clear : BOOL; (* Resets to zero | DI channel 2 *)
    down_pulse : BOOL; (* Counts the both-ways counter down | DI channel 3 *)
    up_count : INT := 0;
    down_count : INT := 0;
    both_count : INT := 0;
    up_done : BOOL := FALSE; (* The up counter reached its preset *)
    both_up : BOOL := FALSE;
    both_down : BOOL := FALSE;
    up : CTU; (* PV := 2 *)
    down : CTD; (* PV := 2 *)
    both : CTUD; (* PV := 2 *)
END_VAR

(* count [ST] *)
(* Every counter, and every output they publish *)
up.PV := 2;
up(CU := pulse, R := clear);
down.PV := 2;
down(CD := pulse, LD := load);
both.PV := 2;
both(CU := pulse, CD := down_pulse, R := clear, LD := load);
up_count := up.CV;
down_count := down.CV;
both_count := both.CV;
up_done := up.Q;
both_up := both.QU;
both_down := both.QD;

END_PROGRAM
