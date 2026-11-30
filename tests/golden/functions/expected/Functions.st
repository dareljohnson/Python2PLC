(* Arithmetic that does not behave like Python's *)
PROGRAM Functions

VAR
    a : INT; (* First operand, driven negative first | AI channel 0 *)
    b : INT; (* Second operand | AI channel 1 *)
    quotient : INT := 0;
    remainder : INT := 0;
    ratio : REAL := 0.0;
    smallest : INT := 0;
    largest : INT := 0;
    clamped : INT := 0;
    magnitude : INT := 0;
    picked : INT := 0;
END_VAR

(* calculate [ST] *)
(* Division truncates, MOD follows the dividend *)
quotient := (a / b);
remainder := (a MOD b);
ratio := (INT_TO_REAL(a) / INT_TO_REAL(b));
smallest := MIN(a, b);
largest := MAX(a, b);
clamped := LIMIT(0, a, 10);
magnitude := ABS(a);
picked := SEL((a > b), a, b);

END_PROGRAM
