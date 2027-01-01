# Review rules

## Order

1. Read the rule documents of the repository first: CONTRIBUTING, CLAUDE.md, AGENTS.md, coding style.
2. List what the PR claims: title, text, commit messages. Match each part of the diff to a claim. Look hardest at claims without code and at code without a claim.
3. Go through the views below. With no `plus`, choose those that the diff touches.
4. Only when your own analysis is written down, read the reviews of others. Do not repeat what they found.
5. Try to refute each finding: is there a caller, a lock, a check or a document that makes it wrong? Post only what survives.
6. Do not ask the author what you can find out yourself.

## Views

| View | Look at |
|---|---|
| `inv` | What must always hold for the data that changed, and whether every path, also the early returns, keeps it. With the catalog, see `invariants.md` |
| `perf` | Work added to hot paths: allocation, copies, lock time, complexity. A number or a count, not a feeling |
| `irq_lock_safety` | Which contexts reach this code. Lock order, sleeping while atomic, a lock shared with an interrupt handler without masking it |
| `sync` | Shared data without a lock: which write must be visible before which, and which barrier or atomic orders them on both sides |
| `failsafe` | Every error path: is everything released once, is the state usable afterwards, does the caller learn of it |
| `hardware` | Register offsets, bits, reset values, order and delays against the document of the device. Name the section |
| `reset` | What survives a restart, crash or reload half way through: stale state, repeated setup, unfinished work |
| `iso` | Input from a less trusted side: checked, copied once, limited. Rights that got wider |
| `style` | Whether the diff holds only what its purpose needs: unrelated edits, mixed commits, dead code. Not taste |
| `policy` | The rules of the repository: who owns the files, required sign-offs, layers that may not depend on each other |

## Grades

| Grade | Meaning | Condition |
|---|---|---|
| 🧨 | Must be fixed before merging | You can give the author steps that show it: input, command or order of events. A guess is never 🧨 |
| 🤨 | Fix it unless it is meant that way | The code shows it, the intent is unknown |
| ☕ | Need not be fixed | Real, but small |
| 🙋 | Only the author can answer | You looked and could not find it |
| 🦖 | Was there before this PR | Does not count against it |

If something looks like a 🧨 but you have no steps, first try to make them: a test, a small program, a trace through the code with real values. If that fails, use 🤨 and say what is missing.

## Text

- One comment, one defect. The first sentence says what goes wrong and when. Then the cause, then a fix if you know one.
- At most 120 words in view. Longer evidence goes into `<details>`.
- No taste, no praise, no summary of the diff.
- Write in the language of the PR.
- The review text starts with the counts, then at most five lines, then the table of `invariants.md` if there is a catalog.
