(* Branching, looping and early return *)
PROGRAM ControlFlow

VAR
    mode : INT; (* 0, 1 or 2 picks a branch; below zero leaves early | AI channel 0 *)
    label : INT := 0;
    total : INT := 0; (* 1 + 2 + 3 + 4 *)
    index : INT := 0; (* The loop counter, left at its last value *)
    early : BOOL := FALSE;
END_VAR

(* choose [ST] *)
(* Three branches, taken in turn *)
IF (mode = 0) THEN
    label := 100;
ELSIF (mode = 1) THEN
    label := 200;
ELSE
    label := 300;
END_IF;

(* accumulate [ST] *)
(* range(1, 5) counts 1 to 4 *)
total := 0;
FOR index := 1 TO 4 BY 1 DO
    total := (total + index);
END_FOR;

(* guarded [ST] *)
(* RETURN leaves this routine, not the scan *)
early := FALSE;
IF (mode < 0) THEN
    RETURN;
END_IF;
early := TRUE;

END_PROGRAM
