"""Contract tests for the working-tree scope gate (scripts/checks/scope_gate.py)."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "checks" / "scope_gate.py"

# Hermetic git: ignore the host's global/system config so rename detection and
# commit signing behave the same on every machine.
GIT_ENV = {
    **os.environ,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
}


def git(repo: Path, *args: str) -> None:
    subprocess.run(
        [
            "git",
            "-c",
            "user.email=scope-gate@example.invalid",
            "-c",
            "user.name=Scope Gate",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "init.defaultBranch=main",
            *args,
        ],
        cwd=repo,
        env=GIT_ENV,
        check=True,
        capture_output=True,
    )


def write(repo: Path, relative: str, text: str = "x\n") -> Path:
    path = repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def commit(repo: Path) -> None:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "baseline")


def run_gate(repo: Path, scope: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(repo), "--scope", scope],
        capture_output=True,
        text=True,
        env=GIT_ENV,
        check=False,
    )


def status(repo: Path) -> str:
    result = subprocess.run(
        ["git", "status", "--porcelain=v1", "-z", "-uall"],
        cwd=repo,
        env=GIT_ENV,
        check=True,
        capture_output=True,
    )
    return result.stdout.decode("utf-8", errors="surrogateescape")


def working_tree_files(repo: Path) -> list[str]:
    return sorted(
        path.relative_to(repo).as_posix()
        for path in repo.rglob("*")
        if path.is_file() and ".git" not in path.relative_to(repo).parts
    )


def snapshot(repo: Path) -> tuple[str, list[str]]:
    return status(repo), working_tree_files(repo)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    path = tmp_path / "repo"
    path.mkdir()
    git(path, "init", "-q")
    return path


def test_clean_tree_passes(repo):
    write(repo, "src/a.py")
    commit(repo)

    assert run_gate(repo, "src/").returncode == 0


def test_staged_rename_inside_scope_passes(repo):
    write(repo, "src/a.py")
    commit(repo)
    git(repo, "mv", "src/a.py", "src/b.py")

    assert run_gate(repo, "src/").returncode == 0


def test_staged_rename_with_source_outside_scope_fails(repo):
    write(repo, "legacy.py")
    write(repo, "src/keep.py")
    commit(repo)
    git(repo, "mv", "legacy.py", "src/moved.py")

    result = run_gate(repo, "src/")

    assert result.returncode == 1
    assert "legacy.py" in result.stdout


def test_untracked_file_outside_scope_fails_and_is_named(repo):
    write(repo, "src/a.py")
    commit(repo)
    write(repo, "stray.txt")

    result = run_gate(repo, "src/")

    assert result.returncode == 1
    assert "stray.txt" in result.stdout


def test_untracked_file_inside_directory_prefix_passes(repo):
    write(repo, "src/a.py")
    commit(repo)
    write(repo, "src/fresh.py")

    assert run_gate(repo, "src/").returncode == 0


def test_exact_file_declaration_excludes_sibling(repo):
    write(repo, "src/a.py", "a\n")
    write(repo, "src/b.py", "b\n")
    commit(repo)

    write(repo, "src/a.py", "changed\n")
    assert run_gate(repo, "src/a.py").returncode == 0

    write(repo, "src/b.py", "changed\n")
    result = run_gate(repo, "src/a.py")

    assert result.returncode == 1
    assert "src/b.py" in result.stdout


def test_dot_scope_allows_the_whole_working_tree(repo):
    write(repo, "src/a.py", "a\n")
    commit(repo)

    write(repo, "src/a.py", "changed\n")
    write(repo, "src/nested/b.py")
    write(repo, "file.txt")

    assert run_gate(repo, ".").returncode == 0

    result = run_gate(repo, "src/")

    assert result.returncode == 1
    assert "file.txt" in result.stdout


@pytest.mark.parametrize("scope", ["", " , "])
def test_empty_scope_is_rejected_even_on_a_clean_tree(repo, scope):
    write(repo, "src/a.py")
    commit(repo)

    assert run_gate(repo, scope).returncode == 1


def test_graph_artifacts_are_ignored_outside_declared_scope(repo):
    write(repo, "src/a.py")
    commit(repo)
    write(repo, ".omp/graph/x.lbug", "graph")

    assert run_gate(repo, "src/").returncode == 0


def test_gate_is_a_pure_reader_of_the_working_tree(repo):
    write(repo, "src/a.py")
    commit(repo)
    git(repo, "mv", "src/a.py", "src/b.py")
    write(repo, "stray.txt")

    before_drift = snapshot(repo)
    drifting = run_gate(repo, "src/")
    assert drifting.returncode == 1
    assert "stray.txt" in drifting.stdout
    assert snapshot(repo) == before_drift

    (repo / "stray.txt").unlink()
    before_pass = snapshot(repo)
    passing = run_gate(repo, "src/")
    assert passing.returncode == 0
    assert snapshot(repo) == before_pass
