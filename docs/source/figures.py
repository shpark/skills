"""Figures of the page. Drawn with clean-figures, see build.py."""
from cleanfig import figure, waveform


@figure("overview", "Sessions, GitHub and you",
        "GitHub on the left. Two managers, pr-review-manager and pr-author-manager, read news from it every 5 minutes and pass jobs to PR sessions on the right. "
        "PR sessions post reviews, answers and pushes to GitHub. You write commands on GitHub and talk to the PR sessions directly. "
        "PR sessions ask lab-resource-manager for a turn before they change a lab resource, such as a board or a test account. Reviews check the PR against a catalog of what must always hold and add to it, and invariants-manager tends it once a day.",
        "Each bold name except GitHub and You is a Claude Code session of its own. The two PR managers read and hand over. On GitHub they leave at most a 👀 on your command, or the list of commands when you ask for it.")
def _(f):
    f.box(0, 90, 120, 220, "GitHub", "pull requests", "comments", name=True)
    f.box(240, 90, 170, 54, "pr-review-manager", "looks for /r and ?r", name=True)
    f.box(240, 256, 170, 54, "pr-author-manager", "looks at your PRs", name=True)
    f.rect(530, 76, 210, 248, "guide")
    f.text(635, 205, "PR sessions", cls="name")
    f.text(635, 223, "one per PR and side")
    f.box(550, 90, 170, 54, "app12-review", "reviews PR 12", name=True)
    f.box(550, 256, 170, 54, "app34-author", "looks after your PR 34", name=True)
    f.line((120, 117), (240, 117), arrow="end")
    f.text(180, 108, "every 5 min")
    f.line((120, 283), (240, 283), arrow="end")
    f.text(180, 274, "every 5 min")
    f.line((410, 117), (550, 117), arrow="end")
    f.text(470, 108, "one job")
    f.line((410, 283), (550, 283), arrow="end")
    f.text(470, 274, "one job")
    f.line((530, 200), (120, 200), arrow="end")
    f.text(325, 191, "reviews, answers, pushes")
    f.box(550, 0, 170, 36, "You", name=True)
    f.line((550, 18), (60, 18), (60, 90), arrow="end")
    f.text(305, 9, "commands in comments: /r  ?r  /a  ?a  !a")
    f.line((635, 36), (635, 76), arrow="both")
    f.text(625, 61, "questions, approvals", anchor="end")
    f.box(240, 376, 170, 54, "lab-resource-manager", "lends, one at a time", name=True)
    f.line((590, 324), (590, 403), (410, 403), arrow="both")
    f.text(500, 394, "asks for a turn")
    f.box(240, 465, 170, 54, "lab resources", "boards, test accounts")
    f.line((680, 324), (680, 492), (410, 492), arrow="end")
    f.text(545, 483, "uses, then restores")
    f.box(240, 554, 170, 54, "catalog", "what must always hold")
    f.line((720, 324), (720, 581), (410, 581), arrow="both")
    f.text(565, 572, "checks against it, adds to it")
    f.box(0, 554, 146, 54, "invariants-manager", "tends it", name=True)
    f.line((146, 581), (240, 581), arrow="end")
    f.text(193, 572, "once a day")


@waveform("review-time", "From /r to the second look",
          "You comment /r at minute 2. The tick of pr-review-manager at minute 5 finds it and starts a PR session, which reviews until minute 16 and posts. "
          "The author pushes at minutes 21 and 24. After 10 quiet minutes, the tick at minute 35 hands the same PR session a second job, until minute 41.",
          "Grey: working. The small boxes are the ticks of pr-review-manager. Times of the work are illustrative; 5 and 10 minutes are the default settings.",
          scale=[(0, 0), (45, 610)], unit="min", ticks=[0, 5, 10, 15, 20, 25, 30, 35, 40, 45])
def _(w):
    w.lane("You", [])
    w.event("You", 2, "/r")
    w.lane("Manager", [(t, t + .6, "run", "") for t in range(0, 45, 5)])
    w.lane("PR session", [(5.6, 16, "run", "reviews, posts"), (35.6, 41, "run", "2nd look")])
    w.lane("PR author", [])
    w.event("PR author", 21, "push")
    w.event("PR author", 24, "push")
    w.message("Manager", 5.6, "PR session", 5.6)
    w.message("Manager", 35.6, "PR session", 35.6)
    w.message("PR session", 16, "PR author", 16, "review", side="left")
    w.guide(24, start="PR author")
    w.guide(34, start="PR author")
    w.span(24, 34, "10 min quiet")


@figure("job", "States of a job",
        "A job is offered by a tick. kit start makes it running, or queued when all places are taken or the PR has a running job. A queued job runs when a place is free. "
        "A running job ends as done, or becomes waiting when you have to decide, or parked when it waits for a device. Waiting becomes done after your decision. Parked goes on when the device is granted, or comes back after a day.",
        "")
def _(f):
    top = 60
    f.box(0, top, 100, 44, "offered", name=True)
    f.box(280, top, 110, 44, "running", name=True)
    f.box(620, top, 110, 44, "done", name=True)
    f.box(140, top + 110, 100, 44, "queued", name=True)
    f.box(450, top - 60, 110, 44, "waiting", "for you", name=True)
    f.box(280, top + 110, 110, 44, "parked", "for a device", name=True)
    f.line((100, top + 22), (280, top + 22), arrow="end")
    f.text(190, top + 13, "kit start")
    f.line((50, top + 44), (50, top + 132), (140, top + 132), arrow="end")
    f.text(60, top + 90, "no place free", anchor="start")
    f.line((190, top + 110), (190, top + 66), (300, top + 66), (300, top + 44), arrow="end")
    f.text(200, top + 84, "a place is free", anchor="start", cls="lab")
    f.line((390, top + 22), (620, top + 22), arrow="end")
    f.text(505, top + 39, "kit end")
    f.line((335, top), (335, top - 38), (450, top - 38), arrow="end")
    f.line((560, top - 38), (675, top - 38), (675, top), arrow="end")
    f.text(618, top - 47, "you decided")
    f.line((345, top + 44), (345, top + 110), arrow="both")
    f.text(355, top + 84, "granted, or a day later", anchor="start")


@waveform("author-time", "A review of your PR",
          "A reviewer comments at minute 3. The tick of pr-author-manager at minute 5 starts a PR session, which checks, fixes and tests until minute 20 and shows you the diff. "
          "Its turn ends there, and the job waits until you say push at minute 40. Then it pushes and answers until minute 45.",
          "Mode human, the default. Manager: pr-author-manager. Grey: working. Empty box: the job waits for you. In mode auto the session pushes and answers at minute 20, without this wait. Illustrative times.",
          scale=[(0, 0), (48, 610)], unit="min", ticks=[0, 5, 10, 15, 20, 25, 30, 35, 40, 45])
def _(w):
    w.lane("Reviewer", [])
    w.event("Reviewer", 3, "comments")
    w.lane("Manager", [(t, t + .6, "run", "") for t in range(0, 48, 5)])
    w.lane("PR session", [(5.6, 20, "run", "checks, fixes, tests"), (20, 40, "wait", "nothing pushed yet"), (40, 45, "run", "pushes")])
    w.lane("You", [])
    w.message("Manager", 5.6, "PR session", 5.6)
    w.message("PR session", 20, "You", 20, "diff and answers")
    w.message("You", 40, "PR session", 40, "“push it”", side="left")


@waveform("device-time", "Two sessions share one device",
          "Session A asks at minute 1, gets the device and returns it at minute 20, restored. Session B asks at minute 7 and must wait. At minute 20 the manager sends it the grant by itself, and B works until minute 38.",
          "Manager: the session lab-resource-manager. Grey: holds the device. Empty box: waits in the queue. Its turn has ended, and it need not ask again. Illustrative times.",
          scale=[(0, 0), (40, 610)], unit="min", ticks=[0, 10, 20, 30, 40])
def _(w):
    w.lane("Session A", [(1.6, 20, "run", "measures, works, restores")])
    w.lane("Manager", [(1, 1.6, "run", ""), (7, 7.6, "run", ""), (20, 20.6, "run", ""), (38, 38.6, "run", "")])
    w.lane("Session B", [(7.6, 20.6, "wait", "waits"), (20.6, 38, "run", "measures, works, restores")])
    w.message("Session A", 1.3, "Manager", 1.3, "REQUEST")
    w.message("Session A", 20, "Manager", 20, "RETURN")
    w.message("Session B", 7.3, "Manager", 7.3, "REQUEST", side="right")
    w.message("Manager", 20.6, "Session B", 20.6, "GRANT")
    w.message("Session B", 38, "Manager", 38, "RETURN", side="left")


@figure("device-states", "States of a device",
        "FREE becomes HELD with a grant. HELD becomes FREE when it is returned restored, and DIRTY when it is returned changed or the holder is gone. DIRTY becomes FREE only when you say so to lab-resource-manager.", "")
def _(f):
    f.state(60, 70, "FREE")
    f.state(330, 70, "HELD")
    f.state(600, 70, "DIRTY")
    f.bend(f.rim(60, 70, -30), (150, 30), (240, 30), f.rim(330, 70, -150))
    f.text(195, 30, "GRANT")
    f.bend(f.rim(330, 70, 150), (240, 110), (150, 110), f.rim(60, 70, 30))
    f.text(195, 122, "returned, restored")
    f.line(f.rim(330, 70, 0), f.rim(600, 70, 0 - 180), arrow="end")
    f.text(465, 43, "returned changed,")
    f.text(465, 60, "or holder is gone")
    f.bend(f.rim(600, 70, 110), (540, 190), (120, 190), f.rim(60, 70, 70))
    f.text(330, 184, "only you, in the session lab-resource-manager")


@waveform("move-time", "Moving a session between tmux and Rex",
          "The old process runs in tmux until second 4 and is ended by the script. The script checks that it is gone, then starts the new process in Rex at second 6, with the same conversation. Only one process ever has the conversation.",
          "The two grey boxes of the conversation never overlap. Illustrative times.",
          scale=[(0, 0), (14, 610)], unit="s", ticks=[0, 2, 4, 6, 8, 10, 12, 14])
def _(w):
    w.lane("tmux", [(0, 4, "run", "old process")])
    w.lane("Script", [(2, 8, "run", "ends, checks, resumes")])
    w.lane("Rex", [(6, 14, "run", "new process, same conversation")])
    w.message("Script", 2.6, "tmux", 2.6)
    w.message("Script", 6, "Rex", 6)
    w.guide(4)
    w.guide(6, start="Rex")
    w.span(4, 6, "no process")


@figure("catalog", "How a statement gets into the catalog",
        "The diff of a PR goes into a review. The catalog gives the review the statements that the diff may touch. After the review is posted, new statements go into the catalog. "
        "Changed sentences become proposals, and only after you accept one does the catalog change.",
        "A review can add a statement, but it cannot change one that is there.")
def _(f):
    f.box(0, 0, 120, 54, "diff of a PR")
    f.box(240, 0, 150, 54, "review", "looks for more", name=True)
    f.box(570, 0, 150, 54, "posted review")
    f.box(240, 140, 150, 54, "catalog", name=True)
    f.box(240, 270, 150, 54, "You", name=True)
    f.box(570, 270, 150, 54, "proposals")
    f.line((120, 27), (240, 27), arrow="end")
    f.line((390, 27), (570, 27), arrow="end")
    f.line((315, 140), (315, 54), arrow="end")
    f.text(305, 102, "statements that the diff may touch", anchor="end")
    f.line((610, 54), (610, 167), (390, 167), arrow="end")
    f.text(500, 158, "new statements")
    f.line((680, 54), (680, 270), arrow="end")
    f.text(670, 225, "changed sentences", anchor="end")
    f.line((570, 297), (390, 297), arrow="end")
    f.text(480, 288, "once a week")
    f.line((315, 270), (315, 194), arrow="end")
    f.text(305, 237, "what you accept", anchor="end")
