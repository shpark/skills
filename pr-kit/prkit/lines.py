"""Every name a tick may print, with its meaning. The procedures explain what to do for each."""
DEVICE_STATES = ("FREE", "HELD", "DIRTY")
DESK_ASKS = ("REQUEST", "EXTEND", "RETURN", "LIST")      # from a borrower
DESK_ANSWERS = ("GRANT", "WAIT", "REFUSE")               # from the manager
DESK_SWEEP = {
    "IDLE": "nothing to do",
    "GONE": "the holder vanished; the device is DIRTY now",
    "OVERDUE": "the end time passed; said once",
    "UNANSWERED": "still overdue 30 minutes after the question; said once",
    "NO_STATE": "lent for 15 minutes without a noted state; said once",
    "TO": "a line to send to the session named after it",
}
COMMON = {
    "IDLE": "nothing to do",
    "TICK_FAILED": "the tick could not finish; said once until it works again",
    "HELP": "the user asked for the usage text",
    "BAD_COMMAND": "a command has a word nobody knows",
    "STALE": "a job was taken long ago and did not end",
    "SLOT": "a queued job can start now",
    "BLOCKED": "a PR session waits for the user",
    "CRON_OLD": "the cron task expires soon",
    "CLOSED": "a PR was merged or closed; clean up",
}
REVIEW = {**COMMON,
    "REVIEW": "a new review was asked for",
    "FOLLOWUP": "the author changed or answered something, and it is quiet again",
    "QUESTION": "the user asks about a finding (?r)",
    "EDITED": "a /r comment changed after it was taken",
    "EXPIRED": "/r wait saw no change in time",
}
AUTHOR = {**COMMON,
    "FEEDBACK": "review comments without an answer",
    "ASK": "the user asks something (?a)",
    "ORDER": "the user orders something (!a)",
    "EXPLAIN": "the user wants the PR explained as a page",
    "MODE": "the mode of a PR changed",
    "MERGEABLE": "approved and checks pass",
    "APPROVAL_OLD": "approved, but commits came after the approval",
    "STRANGER": "someone without a role in the repository wrote; nothing was started",
    "LOOP": "two bots keep answering each other",
}
