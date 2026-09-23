(* Divides the accumulator by an input *)
PROGRAM Divider

VAR
    divisor : INT; (* Must never be zero | AI channel 0 *)
    ratio : INT := 100; (* Starts at 100, so a divisor of 10 gives 10 *)
END_VAR

(* divide [ST] *)
(* A zero divisor stops the scan *)
ratio := (ratio / divisor);

END_PROGRAM
