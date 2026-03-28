import os
import subprocess
import tempfile
from pathlib import Path

from assemblyline_v4_service.common.base import ServiceBase
from assemblyline_v4_service.common.result import Result, ResultTextSection


class RepoAnalysis(ServiceBase):
    def __init__(self, config=None):
        super(RepoAnalysis, self).__init__(config)

    def start(self):
        self.log.info(f"start() from {self.service_attributes.name} service called")

    def execute(self, request):
        result = Result()
        file_path = request.file_path
        file_type = request.file_type
        working_dir = request.task.working_directory

        repo_dir = tempfile.mkdtemp(dir=working_dir, prefix="repo_")

        try:
            if file_type.startswith("uri/"):
                url = request.task.fileinfo.uri_info.uri
                success, message = self._clone_repo(url, repo_dir)
            elif "git" in file_type:
                # git clone works directly on bundle files
                success, message = self._clone_repo(file_path, repo_dir)
            else:
                success, message = False, f"Unsupported file type: {file_type}"

            section = ResultTextSection("Repository Analysis")

            if success:
                section.add_line(message)

                branches = self._list_branches(repo_dir)
                section.add_line(f"Branches found: {len(branches)}")
                for branch in branches:
                    section.add_line(f"  - {branch}")

                # Submit raw .git internals once (pack files, loose objects, config, etc.)
                git_dir = os.path.join(repo_dir, ".git")
                if os.path.isdir(git_dir):
                    git_count = self._add_directory_files(request, git_dir, ".git")
                    section.add_line(f"Git internals submitted: {git_count} files")

                # Extract and submit working tree files from every branch
                total_submitted = 0
                for branch in branches:
                    branch_short = branch.replace("origin/", "", 1)
                    count = self._extract_branch(request, repo_dir, branch, working_dir)
                    section.add_line(f"Branch '{branch_short}': {count} files submitted")
                    total_submitted += count

                section.add_line(f"Total files submitted for analysis: {total_submitted}")
            else:
                section.add_line(f"Failed to process repository: {message}")

            result.add_section(section)

        except Exception as e:
            error_section = ResultTextSection("Repository Analysis Error")
            error_section.add_line(f"Error processing repository: {str(e)}")
            result.add_section(error_section)
            self.log.exception("Error in RepoAnalysis execute()")

        request.result = result

    def _clone_repo(self, source: str, dest_dir: str) -> tuple[bool, str]:
        """Clone a git repository or bundle, fetching all branches.

        Works for both remote URLs and local bundle files since git clone
        accepts both transparently.
        """
        try:
            proc = subprocess.run(
                ["git", "clone", "--no-single-branch", source, dest_dir],
                capture_output=True,
                text=True,
                timeout=300,
            )
            if proc.returncode != 0:
                return False, f"git clone failed: {proc.stderr.strip()}"
            label = source if len(source) <= 120 else source[:117] + "..."
            return True, f"Cloned: {label}"
        except subprocess.TimeoutExpired:
            return False, "git clone timed out (300 s)"
        except Exception as e:
            return False, str(e)

    def _list_branches(self, repo_dir: str) -> list[str]:
        """Return all branch refs available in the cloned repo.

        Prefers remote-tracking refs (origin/*) from the clone; falls back
        to local branch names if none exist (e.g. a bare bundle with only
        local refs).
        """
        proc = subprocess.run(
            ["git", "branch", "-r"],
            capture_output=True,
            text=True,
            cwd=repo_dir,
            timeout=30,
        )
        branches = [
            line.strip()
            for line in proc.stdout.splitlines()
            if line.strip() and "->" not in line
        ]

        if not branches:
            # Fallback: list local branches
            proc = subprocess.run(
                ["git", "branch"],
                capture_output=True,
                text=True,
                cwd=repo_dir,
                timeout=30,
            )
            branches = [
                line.strip().lstrip("* ")
                for line in proc.stdout.splitlines()
                if line.strip()
            ]

        return branches

    def _extract_branch(
        self, request, repo_dir: str, branch: str, working_dir: str
    ) -> int:
        """Extract the working tree of a single branch via git archive and submit all files.

        Uses git archive | tar so we never modify the main working tree,
        and multiple branches can be extracted in series without conflicts.
        """
        branch_short = branch.replace("origin/", "", 1)
        safe_name = branch_short.replace("/", "_")
        branch_dir = tempfile.mkdtemp(dir=working_dir, prefix=f"branch_{safe_name}_")

        try:
            archive = subprocess.Popen(
                ["git", "archive", branch],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=repo_dir,
            )
            tar = subprocess.Popen(
                ["tar", "-x", "-C", branch_dir],
                stdin=archive.stdout,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            archive.stdout.close()
            _, tar_err = tar.communicate(timeout=180)
            archive.wait(timeout=30)

            if archive.returncode != 0:
                stderr = archive.stderr.read().decode(errors="replace").strip()
                self.log.warning(f"git archive failed for branch '{branch}': {stderr}")
                return 0
            if tar.returncode != 0:
                self.log.warning(
                    f"tar failed for branch '{branch}': "
                    f"{tar_err.decode(errors='replace').strip()}"
                )
                return 0

            return self._add_directory_files(request, branch_dir, branch_short)

        except subprocess.TimeoutExpired:
            self.log.warning(f"Timeout while extracting branch '{branch}'")
            return 0
        except Exception as e:
            self.log.warning(f"Failed to extract branch '{branch}': {e}")
            return 0

    def _add_directory_files(self, request, directory: str, path_prefix: str) -> int:
        """Walk a directory and submit every file as an extracted child result."""
        count = 0
        base = Path(directory)
        for file_path in base.rglob("*"):
            if not file_path.is_file():
                continue
            rel = file_path.relative_to(base)
            display_name = f"{path_prefix}/{rel}"
            try:
                request.add_extracted(
                    str(file_path),
                    display_name,
                    f"Extracted from {path_prefix}",
                )
                count += 1
            except Exception as e:
                self.log.warning(f"Failed to add extracted file '{display_name}': {e}")
        return count
