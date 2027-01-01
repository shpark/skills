"""Settings, state files and locks. Python standard library only."""
import contextlib
import fcntl
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

DEFAULTS = {"max_sessions": 3, "quiet_minutes": 10, "stale_minutes": 60, "wait_days": 7,
            "model": "", "permission_mode": "auto", "open_command": [], "notices_command": [], "restore_minutes": 10, "trusted": []}


class Stop(Exception):
    """A reason not to go on. Shown to the user as one line."""


def home():
    """The state folder. PR_KIT_HOME replaces it, for tests and verification."""
    base = os.environ.get("XDG_STATE_HOME") or "~/.local/state"
    return Path(os.environ.get("PR_KIT_HOME") or Path(base) / "pr-kit").expanduser()


def load_config():
    path = home() / "config.json"
    try:
        given = json.loads(path.read_text())
    except FileNotFoundError:
        raise Stop(f"no settings: copy config.example.json to {path} and fill it in") from None
    except (OSError, ValueError) as e:
        raise Stop(f"cannot read {path}: {e}") from None
    if not isinstance(given, dict):
        raise Stop(f"{path}: must be a JSON object")
    config = {**DEFAULTS, **given}
    if not isinstance(config.get("account"), str) or not config["account"]:
        raise Stop(f"{path}: \"account\" must be your GitHub login")
    repos = config.get("repos")
    if not isinstance(repos, dict) or not repos:
        raise Stop(f"{path}: \"repos\" must name at least one repository")
    for name, repo in repos.items():
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
            raise Stop(f"{path}: repository name {name!r} may only have a-z, 0-9 and -")
        if not isinstance(repo, dict) or not re.fullmatch(r"[\w.-]+/[\w.-]+", str(repo.get("github", ""))):
            raise Stop(f"{path}: repos.{name}.github must look like OWNER/REPO")
        if not repo.get("path"):
            raise Stop(f"{path}: repos.{name}.path must be the local clone")
    for key in ("max_sessions", "quiet_minutes", "stale_minutes", "wait_days", "restore_minutes"):
        if type(config[key]) is not int or config[key] < 1:
            raise Stop(f"{path}: {key} must be a whole number of 1 or more")
    if not isinstance(config["trusted"], list) or not all(isinstance(t, str) for t in config["trusted"]):
        raise Stop(f"{path}: trusted must be a list of GitHub logins")
    if config["permission_mode"] in ("bypassPermissions", "dontAsk"):
        raise Stop(f"{path}: permission_mode {config['permission_mode']} is not allowed here")
    return config


def lock_path(table):
    """On the local disk: flock is unreliable when the state folder is a network disk."""
    folder = Path("/tmp") / f"pr-kit-{os.getuid()}"
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.is_symlink() or folder.stat().st_uid != os.getuid():
        raise Stop(f"{folder} belongs to someone else")
    where = hashlib.sha256(str(home().resolve()).encode()).hexdigest()[:16]
    return folder / f"{where}-{table}.lock"


def read_table(table):
    path = home() / f"{table}.json"
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return {}
    except ValueError as e:
        raise Stop(f"{path} is damaged, not touching it: {e}") from None


@contextlib.contextmanager
def edit_table(table):
    """Lock, read, let the caller change the dict, then replace the file in one step.
    An exception inside leaves the file as it was."""
    home().mkdir(parents=True, exist_ok=True)
    with open(lock_path(table), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = read_table(table)
        for left in home().glob(f".{table}-*"):    # of a writer that was killed; the lock is ours
            left.unlink(missing_ok=True)
        yield data
        fd, temp = tempfile.mkstemp(dir=home(), prefix=f".{table}-")
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=True)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp, home() / f"{table}.json")
        except BaseException:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(temp)
            raise


def claim(table, key, row):
    """Record a job before handing it over. False if someone already has it."""
    with edit_table(table) as data:
        if key in data:
            return False
        data[key] = row
        return True
