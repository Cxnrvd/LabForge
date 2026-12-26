PROGRAM boiler
  VAR
    burner AT %QX0.0 : BOOL;
    overheat AT %QX0.1 : BOOL;
    enabled AT %QX0.2 : BOOL := TRUE;
    temperature AT %QW0 : INT;
    setpoint AT %MW0 : INT := 700;
  END_VAR
  VAR
    water : REAL := 20.0;
    target : REAL;
  END_VAR

  (* Values on the wire are in tenths of a degree. The water is simulated here: it warms up while
     the burner is on and always loses some heat to the room. *)
  target := INT_TO_REAL(setpoint) / 10.0;
  IF NOT enabled OR water >= target THEN
    burner := FALSE;
  ELSIF water < target - 1.0 THEN
    burner := TRUE;
  END_IF;
  IF burner THEN
    water := water + 0.2;
  END_IF;
  water := water - (water - 20.0) * 0.0012;
  overheat := water > 95.0;
  temperature := REAL_TO_INT(water * 10.0);
END_PROGRAM

CONFIGURATION Config0
  RESOURCE Res0 ON PLC
    TASK main(INTERVAL := T#100ms, PRIORITY := 0);
    PROGRAM instance0 WITH main : boiler;
  END_RESOURCE
END_CONFIGURATION
