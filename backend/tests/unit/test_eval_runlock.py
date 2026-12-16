"""Two evaluation runs on one process overwrite each other's draft, so only one may run."""

from pathlib import Path

import pytest

from evaluation.runlock import RunBusy, exclusive


def test_a_second_run_on_the_same_process_is_refused(tmp_path: Path) -> None:
    with (
        exclusive("p1", folder=tmp_path),
        pytest.raises(RunBusy, match="p1"),
        exclusive("p1", folder=tmp_path),
    ):
        pass


def test_the_lock_is_free_again_after_the_run(tmp_path: Path) -> None:
    with exclusive("p1", folder=tmp_path):
        pass
    with exclusive("p1", folder=tmp_path):
        pass


def test_runs_on_different_processes_do_not_block_each_other(tmp_path: Path) -> None:
    with exclusive("p1", folder=tmp_path), exclusive("p2", folder=tmp_path):
        pass
