# Borrowing a shared device

For every session that wants to change something that others use too: a device, a machine, a test account, a shared database. Reading that changes nothing needs no loan. Load that could disturb the measurement of someone else counts as a change.

`KIT` is the `kit` file one folder above this document. The messages are in the table of `lab-resource-manager.md`, "A message comes in".

## Order

1. **Can it be undone?** If not, get the approval of the user before you ask for the device. A `GRANT` is only your turn, not an approval, and while you hold a device and wait for the user, everyone else waits too.
2. Send the session `lab-resource-manager` one line with SendMessage: `REQUEST DEVICE until=TIME need=THINGS task="..."`. TIME has a date and a zone. Plan the time to restore into it.
3. Wait for `GRANT`. See below for the other answers.
4. **Measure the state yourself** and note it before the first change:
   `KIT desk before DEVICE --from YOUR_SESSION_NAME --state "..."`
   If it says "differs", send the manager `DEVICE differs: last="..." measured="..."` and wait for its answer before you change anything. If not, start at once, without another question.
5. Do the work. Start nothing new if there might not be enough time left to restore. If you need longer: `EXTEND DEVICE until=TIME`, before the end.
6. Restore what you measured in step 4.
7. Check that it is restored by measuring again.
8. Send `RETURN DEVICE restored=yes`.

**Steps 6 to 8 also apply if the work fails or someone tells you to stop.** Restore and return first, report afterwards.

If restoring fails or cannot be checked: `RETURN DEVICE restored=no state="WHAT IS LEFT"`. Never say `yes` without having checked.

## Answers

| Answer | Do |
|---|---|
| `GRANT` | Step 4. `last` is the last known state, `missing` is what you have to install or set up |
| `WAIT` | Do what needs no device. Then note in the job what waits (`KIT end JOB --as parked --note "waits for DEVICE to check ..."`), and end the turn. The `GRANT` comes by itself, and the same job goes on then: do not ask again and do not use the device. Do not post that you checked something that you did not |
| `REFUSE` with a time in `next` | As with `WAIT`, but nothing comes by itself: put the time in the note |
| `REFUSE` with `next=none` | Go on without the device. Say in the result what was not checked, and tell the user why |
| `OVERDUE` question from the manager | Answer with `EXTEND` or `RETURN` at once |

## If the manager is off

If there is no session `lab-resource-manager`, call the script yourself:

```sh
python3 KIT desk message --direct --from YOUR_SESSION_NAME <<'MESSAGE'
REQUEST DEVICE until=TIME task="..."
MESSAGE
```

It lends only what is free and not waited for, and puts you in no queue. On `REFUSE` tell the user and stop. `RETURN` and `EXTEND` work the same way. If the output has a line `TO NAME GRANT ...`, send the part after NAME to that session.

## What must not get out

The real names and addresses of devices stay out of PR comments, commits and pages that others see. Write "checked on a test device".
