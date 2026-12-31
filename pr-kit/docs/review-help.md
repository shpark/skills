**Reviewer commands** (first line of a comment in the PR conversation, only from the owner of this account)

| Comment | Meaning |
|---|---|
| `/r` | Review and post at once |
| `/r draft` | Leave the review pending, nobody else sees it |
| `/r lab` | Run what can be run before judging a claim |
| `/r auto` | Approve if there is no 🧨, 🤨 or 🙋 |
| `/r explain` | Explain the PR as a page with figures, shown only to the owner |
| `/r full` | Start over without the earlier review |
| `/r wait` | Start at the next change. Expires after a week without one |
| `/r once` | Do not look again after later changes |
| `/r help` | This text |
| `+view`, `-view` | Look at this for certain / leave it out |
| `?r question` | Ask about a finding, in its thread |

Views: `inv` `perf` `irq_lock_safety` `sync` `failsafe` `hardware` `reset` `iso` `style` `policy`

Example: `/r lab +sync -style`. Words can be combined in any order.
