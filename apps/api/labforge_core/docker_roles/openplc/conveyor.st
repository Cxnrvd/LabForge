PROGRAM conveyor
  VAR
    running AT %QX0.0 : BOOL;
    overspeed AT %QX0.1 : BOOL;
    enabled AT %QX0.2 : BOOL := TRUE;
    speed AT %QW0 : INT;
    parts AT %QW1 : INT;
    setpoint AT %MW0 : INT := 1200;
  END_VAR
  VAR
    rpm : REAL := 0.0;
    travelled : REAL := 0.0;
    wanted : REAL;
  END_VAR

  (* Speed is in turns per minute. The belt is simulated here: it follows the wanted speed slowly
     and one part passes for every 20 turns. *)
  IF enabled THEN
    wanted := INT_TO_REAL(setpoint);
  ELSE
    wanted := 0.0;
  END_IF;
  rpm := rpm + (wanted - rpm) * 0.03;
  travelled := travelled + rpm / 600.0;
  IF travelled >= 20.0 THEN
    travelled := travelled - 20.0;
    parts := parts + 1;
    IF parts > 30000 THEN
      parts := 0;
    END_IF;
  END_IF;
  running := rpm > 5.0;
  overspeed := rpm > 1800.0;
  speed := REAL_TO_INT(rpm);
END_PROGRAM

CONFIGURATION Config0
  RESOURCE Res0 ON PLC
    TASK main(INTERVAL := T#100ms, PRIORITY := 0);
    PROGRAM instance0 WITH main : conveyor;
  END_RESOURCE
END_CONFIGURATION
