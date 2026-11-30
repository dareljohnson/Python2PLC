(* Conveyor start/stop with part counting *)
PROGRAM Conveyor

VAR_EXTERNAL
    E_Stop_Healthy : BOOL; (* Safety chain, True = healthy | DI channel 0 *)
END_VAR

VAR
    start_btn : BOOL; (* Start pushbutton | DI channel 1 *)
    stop_btn : BOOL; (* Stop pushbutton, wired normally closed | DI channel 2 *)
    run_motor : BOOL; (* Motor contactor | DO channel 0 *)
    sealed : BOOL := FALSE; (* Seal-in latch *)
    edge : R_TRIG;
    parts : CTU; (* PV := 2 *)
END_VAR

VAR RETAIN
    part_count : INT := 0; (* Parts seen, survives a power cycle *)
END_VAR

(* latch [ST] *)
(* Seal the start button in, and count while running *)
edge(CLK := start_btn);
sealed := (((edge.Q OR sealed) AND stop_btn) AND E_Stop_Healthy);
run_motor := sealed;
parts.PV := 2;
parts(CU := sealed);
part_count := parts.CV;

END_PROGRAM
