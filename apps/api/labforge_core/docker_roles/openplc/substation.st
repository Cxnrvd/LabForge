PROGRAM substation
  VAR
    breaker1 AT %QX0.0 : BOOL;
    breaker2 AT %QX0.1 : BOOL;
    close1 AT %QX0.2 : BOOL := TRUE;
    close2 AT %QX0.3 : BOOL := TRUE;
    lost AT %QX0.4 : BOOL;
    voltage AT %QW0 : INT;
    current AT %QW1 : INT;
    feed AT %QW2 : INT;
  END_VAR
  VAR
    kilovolts : REAL := 110.0;
    ampere : REAL := 0.0;
    wanted : REAL;
    angle : REAL := 0.0;
  END_VAR

  (* A wind farm gives its power to the grid over two breakers. An operator asks for a breaker to be
     closed or open, and it follows. The values are simulated here, in tenths: 1104 is 110.4 kV. *)
  breaker1 := close1;
  breaker2 := close2;
  angle := angle + 0.02;
  IF angle > 6.28 THEN
    angle := angle - 6.28;
  END_IF;
  wanted := 0.0;
  IF breaker1 THEN
    wanted := wanted + 95.0 + 6.0 * SIN(angle);
  END_IF;
  IF breaker2 THEN
    wanted := wanted + 88.0 + 5.0 * COS(angle);
  END_IF;
  ampere := ampere + (wanted - ampere) * 0.2;
  kilovolts := 110.0 + 0.6 * SIN(angle * 3.0);
  lost := NOT breaker1 AND NOT breaker2;
  voltage := REAL_TO_INT(kilovolts * 10.0);
  current := REAL_TO_INT(ampere * 10.0);
  (* Megawatts, in tenths: 1.732 x kV x A / 1000. *)
  feed := REAL_TO_INT(kilovolts * ampere * 1.732 / 100.0);
END_PROGRAM

CONFIGURATION Config0
  RESOURCE Res0 ON PLC
    TASK main(INTERVAL := T#100ms, PRIORITY := 0);
    PROGRAM instance0 WITH main : substation;
  END_RESOURCE
END_CONFIGURATION
