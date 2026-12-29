"""!
********************************************************************************
@file   git_sync.py
@brief  Background worker for transferring the data to and from a remote Git repository.
********************************************************************************
"""

import os
import enum
import logging
import subprocess
from subprocess import CompletedProcess

from PyQt6.QtCore import QThread, pyqtSignal

from Source.Util.app_data import GIT_REPO_PATH, run_subprocess
from Source.Model.data_handler import PORTABLE_GIT_EXE, GIT_OPTIONS, GIT_REMOTE, get_git_branch, has_git_commits, get_git_output, ensure_git_config, hide_credentials

log = logging.getLogger(__name__)

POLL_TIME = 0.2  # time in seconds to check for a requested interruption
MAX_LISTED_FILES = 10  # maximum number of file names or Git output lines in an error text
SYMREF_PREFIX = "ref: refs/heads/"

# use the login window of the portable Git and stop if there is no data transfer for a minute
REMOTE_OPTIONS = ["-c", "credential.helper=", "-c", "credential.helper=manager", "-c", "http.lowSpeedLimit=1", "-c", "http.lowSpeedTime=60"]

REJECTED_MARKS = ("[rejected]",)
LOGIN_MARKS = ("authentication failed", "could not read username", "could not read password", "permission denied", "error: 401", "error: 403",
               "cancelled", "canceled", "invalid username or token", "host key verification failed")
ADDRESS_MARKS = ("repository not found", "does not appear to be a git repository", "error: 404", "' not found", "does not exist")
NETWORK_MARKS = ("could not resolve host", "failed to connect", "could not connect", "timed out", "connection", "too slow", "unable to access")


class EGitAction(enum.StrEnum):
    """!
    @brief Actions with the remote repository.
    """
    PUSH = "Push"
    PULL = "Pull"


class GitSyncError(Exception):
    """!
    @brief The data could not be transferred.
    @param text : text for the user.
    @param is_address_issue : True if another address of the repository can solve the problem.
    """

    def __init__(self, text: str, is_address_issue: bool = False) -> None:
        super().__init__(text)
        self.is_address_issue = is_address_issue


def get_detail_text(output: str) -> str:
    """!
    @brief Get the relevant lines of a Git error output.
    @param output : output of the Git command.
    @return error lines without credentials.
    """
    lines = [line.strip() for line in output.splitlines() if line.strip() and not line.startswith("hint:")]
    return hide_credentials("\n".join(lines[-MAX_LISTED_FILES:]))


def get_file_list_text(files: list[str]) -> str:
    """!
    @brief Get a list of files for an error text.
    @param files : files to list.
    @return files line by line, long lists are shortened.
    """
    lines = files[:MAX_LISTED_FILES]
    if len(files) > MAX_LISTED_FILES:
        lines.append(f"… und {len(files) - MAX_LISTED_FILES} weitere")
    return "\n".join(lines)


def create_remote_error(output: str) -> GitSyncError:
    """!
    @brief Get an understandable error for a failed command with the remote repository.
    @param output : output of the Git command.
    @return error for the user.
    """
    def has_mark(marks: tuple[str, ...]) -> bool:
        """!
        @brief Check if the output contains one of the texts.
        @param marks : texts to search in lower case.
        @return True if at least one text was found.
        """
        return any(mark in output.lower() for mark in marks)

    if has_mark(REJECTED_MARKS):
        error = GitSyncError("Auf dem Server gibt es neuere Daten. Bitte zuerst Pull ausführen und danach erneut Push.")
    elif has_mark(LOGIN_MARKS):
        error = GitSyncError(f"Die Anmeldung war nicht möglich oder das Konto hat keine Berechtigung.\n\n{get_detail_text(output)}", is_address_issue=True)
    elif has_mark(ADDRESS_MARKS):
        error = GitSyncError(f"Das Repository wurde nicht gefunden oder das Konto hat keine Berechtigung.\n\n{get_detail_text(output)}", is_address_issue=True)
    elif has_mark(NETWORK_MARKS):
        error = GitSyncError(f"Der Server ist nicht erreichbar. Bitte Internetverbindung und Adresse prüfen.\n\n{get_detail_text(output)}", is_address_issue=True)
    else:
        error = GitSyncError(f"Git meldet einen Fehler:\n\n{get_detail_text(output)}")
    return error


def is_file_locked(file_path: str) -> bool:
    """!
    @brief Check if a file is opened in another program and can not be replaced.
    @param file_path : file to check.
    @return True if the file exists and can not be replaced.
    """
    is_locked = False
    if os.path.isfile(file_path):
        try:
            os.rename(file_path, file_path)
        except OSError:
            is_locked = True
    return is_locked


class GitSync(QThread):
    """!
    @brief Background QThread worker that pushes or pulls the current branch.
           Only the current branch is transferred and nothing is overwritten by force.
    """
    finish_signal = pyqtSignal(str)
    error_signal = pyqtSignal(str, bool)

    def __init__(self) -> None:
        super().__init__()
        self.action = EGitAction.PUSH

    def start_action(self, action: EGitAction) -> None:
        """!
        @brief Start the transfer in the background.
        @param action : action to execute.
        """
        self.action = action
        self.start()

    def cancel(self) -> None:
        """!
        @brief Cancel a running transfer without further signals and wait until it is finished.
        """
        self.blockSignals(True)
        self.requestInterruption()
        self.wait()

    def run_git(self, params: list[str]) -> CompletedProcess[str]:
        """!
        @brief Run a Git command without any console input. A network command is stopped if an interruption is requested.
        @param params : Git command parameters.
        @return result of the command.
        """
        env = {**os.environ, "LC_ALL": "C", "GIT_TERMINAL_PROMPT": "0", "GIT_EDITOR": "true"}
        env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")
        command = [PORTABLE_GIT_EXE, *GIT_OPTIONS, "-C", os.path.abspath(GIT_REPO_PATH), *params]
        is_remote = params[:len(REMOTE_OPTIONS)] == REMOTE_OPTIONS
        with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", errors="replace",
                              env=env, creationflags=subprocess.CREATE_NO_WINDOW) as process:
            is_stopped = False
            while True:
                try:
                    stdout, stderr = process.communicate(timeout=POLL_TIME)
                    break
                except subprocess.TimeoutExpired:
                    if is_remote and not is_stopped and self.isInterruptionRequested():
                        is_stopped = True
                        self.stop_process(process.pid)
        return CompletedProcess(command, process.returncode, stdout, stderr)

    def stop_process(self, pid: int) -> None:
        """!
        @brief Stop a Git command with all its child processes.
        @param pid : process ID of the Git command.
        """
        try:
            run_subprocess(["taskkill", "/F", "/T", "/PID", str(pid)])
        except subprocess.CalledProcessError as e:  # the command has been finished in the meantime
            log.warning("Git command not stopped: %s", e.stderr)

    def run_remote(self, params: list[str]) -> CompletedProcess[str]:
        """!
        @brief Run a Git command that needs the remote repository. A GitSyncError is raised if it fails.
        @param params : Git command parameters.
        @return result of the command.
        """
        result = self.run_git([*REMOTE_OPTIONS, *params])
        if self.isInterruptionRequested():
            raise GitSyncError("Die Übertragung wurde abgebrochen.")
        if result.returncode != 0:
            raise create_remote_error(result.stderr)
        return result

    def push(self) -> str:
        """!
        @brief Push the current branch to the remote repository.
        @return status text.
        """
        result = self.run_remote(["push", "--set-upstream", GIT_REMOTE, "HEAD"])
        return "Auf dem Server ist bereits der aktuelle Stand." if ("Everything up-to-date" in result.stderr) else "Daten zum Server übertragen"

    def pull(self) -> str:
        """!
        @brief Get the data of the current branch from the remote repository.
        @return status text.
        """
        branch = get_git_branch()
        lines = self.run_remote(["ls-remote", "--symref", GIT_REMOTE, "HEAD", f"refs/heads/{branch}"]).stdout.splitlines()
        is_branch_available = any(line.endswith(f"\trefs/heads/{branch}") for line in lines)
        default_branch = next((line.removeprefix(SYMREF_PREFIX).split("\t")[0] for line in lines if line.startswith(SYMREF_PREFIX)), None)
        is_first_pull = not has_git_commits()
        if not is_branch_available:
            if not is_first_pull or default_branch is None:
                raise GitSyncError(f"Auf dem Server gibt es noch keine Daten für den Branch '{branch}'. Bitte zuerst Push ausführen.")
            branch = default_branch
        self.run_remote(["fetch", GIT_REMOTE, f"+refs/heads/{branch}:refs/remotes/{GIT_REMOTE}/{branch}"])
        old_commit = get_git_output(["rev-parse", "--verify", "-q", "HEAD"])
        if is_first_pull:
            self.checkout_data(branch)
        else:
            self.merge_data(f"refs/remotes/{GIT_REMOTE}/{branch}")
        is_changed = get_git_output(["rev-parse", "--verify", "-q", "HEAD"]) != old_commit
        return "Daten vom Server übernommen" if is_changed else "Die Daten sind bereits aktuell."

    def checkout_data(self, branch: str) -> None:
        """!
        @brief Take the data of the remote repository in a new repository without any commit. Existing files are not overwritten.
        @param branch : branch of the remote repository.
        """
        result = self.run_git(["checkout", "-b", branch, "--track", f"{GIT_REMOTE}/{branch}"])
        if result.returncode != 0:
            if "would be overwritten" in result.stderr:
                files = [line.strip() for line in result.stderr.splitlines() if line.startswith("\t")]
                raise GitSyncError(f"Diese Dateien gibt es auf diesem Rechner schon. Sie werden nicht überschrieben, es wurde nichts übernommen:\n\n{get_file_list_text(files)}\n\n"
                                   "Bitte die Dateien an einen anderen Ort verschieben und Pull erneut ausführen.")
            raise GitSyncError(f"Die Daten konnten nicht übernommen werden:\n\n{get_detail_text(result.stderr)}")

    def merge_data(self, remote_ref: str) -> None:
        """!
        @brief Merge the data of the remote repository. The own data stays unchanged if this is not possible.
        @param remote_ref : fetched branch of the remote repository.
        """
        if self.run_git(["merge-base", "HEAD", remote_ref]).returncode != 0:
            raise GitSyncError("Die Daten auf dem Server gehören zu einem anderen Repository und haben keinen gemeinsamen Stand mit diesen Daten. Es wurde nichts übernommen.",
                               is_address_issue=True)
        changed_files = self.run_git(["diff", "--name-only", "--no-renames", "-z", f"HEAD...{remote_ref}"]).stdout.split("\0")
        locked_files = [file for file in changed_files if file and is_file_locked(os.path.join(os.path.abspath(GIT_REPO_PATH), file))]
        if locked_files:
            raise GitSyncError(f"Diese Dateien sind noch geöffnet. Bitte schließen und Pull erneut ausführen:\n\n{get_file_list_text(locked_files)}")
        ensure_git_config()
        result = self.run_git(["merge", "--no-edit", remote_ref])
        if result.returncode != 0:
            conflict_files = self.run_git(["diff", "--name-only", "--diff-filter=U", "-z"]).stdout.split("\0")
            conflict_files = [file for file in conflict_files if file]
            if get_git_output(["rev-parse", "--verify", "-q", "MERGE_HEAD"]):
                abort_result = self.run_git(["merge", "--abort"])
                if abort_result.returncode != 0:
                    raise GitSyncError(f"Das Zusammenführen konnte nicht zurückgenommen werden:\n\n{get_detail_text(abort_result.stderr)}")
            if conflict_files:
                raise GitSyncError(f"Diese Dateien wurden hier und auf dem Server unterschiedlich geändert:\n\n{get_file_list_text(conflict_files)}\n\n"
                                   "Es wurde nichts übernommen, die Daten auf diesem Rechner sind unverändert. Der Konflikt muss mit einem Git-Programm gelöst werden.")
            raise GitSyncError(f"Die Daten konnten nicht zusammengeführt werden:\n\n{get_detail_text(result.stderr or result.stdout)}")

    def run(self) -> None:
        """!
        @brief Worker execution method. Either the finish signal or the error signal is sent.
        """
        try:
            status = self.push() if (self.action == EGitAction.PUSH) else self.pull()
        except GitSyncError as e:
            log.warning("Git %s failed: %s", self.action, e)
            self.error_signal.emit(str(e), e.is_address_issue)
        except (OSError, subprocess.SubprocessError) as e:
            log.error("Git %s failed: %s", self.action, e)
            self.error_signal.emit(f"Git konnte nicht ausgeführt werden: {e}", False)
        else:
            self.finish_signal.emit(status)
