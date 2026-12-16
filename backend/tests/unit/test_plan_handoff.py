import io
import zipfile
from datetime import UTC, datetime

from app.plans.handoff import Origin, Source, combined, export_zip, service_files
from app.plans.models import Notice, Step, StepTarget
from app.plans.services import service_of
from tests.unit.test_plan_markdown import plan


def _step(sid: str, path: str, layer: str, action: str = "MODIFY", **extra: object) -> Step:
    base = plan().steps[0]
    return base.model_copy(
        update={
            "id": sid,
            "layer": layer,
            "action": action,
            "target": StepTarget(path=path, symbol=None),
            "title": f"Step {sid}",
            **extra,
        }
    )


ALLOWANCE = plan().model_copy(
    update={
        "language": "id",
        "steps": (
            _step("S1", "backend/migrations/000003_leave_allowance.up.sql", "db", "CREATE"),
            _step(
                "S2", "backend/internal/leave/application/service.go", "usecase", depends_on=("S1",)
            ),
            _step("S3", "frontend/features/leave/leave-allowance-form.tsx", "ui", "CREATE"),
        ),
        "open_questions": ("Berapa jatah awal karyawan baru?",),
    }
)
BALANCE = plan().model_copy(
    update={
        "language": "id",
        "steps": (_step("S1", "backend/internal/leave/application/service.go", "usecase"),),
    }
)
SOURCES = [
    Source("Tetapkan jatah tahunan", "JATAH-L3-TETAPKAN", 3, ALLOWANCE),
    Source("Permintaan cuti", "CUTI-L2-PERMINTAAN", 2, BALANCE),
]
ORIGIN = Origin(
    project="Simple Cuti",
    title="Project plan v2",
    created_at=datetime(2026, 11, 11, 13, 47, tzinfo=UTC),
    language="id",
    notices=(Notice(kind="conflict", message="Nomor migration 000003 dipakai dua plan."),),
)


def test_service_follows_path_then_layer() -> None:
    assert service_of("backend/migrations/000001_x.up.sql", "db") == "database"
    assert service_of("backend/internal/x/handler_test.go", "api") == "tests"
    assert service_of("frontend/lib/api.ts", "api") == "frontend"
    assert service_of("src/handlers/leave.py", "api") == "backend"
    assert service_of("src/components/Form.tsx", "ui") == "frontend"


def test_one_file_per_service_in_build_order_plus_a_readme() -> None:
    files = service_files(SOURCES, ORIGIN)

    assert list(files) == ["README.md", "database.md", "backend.md", "frontend.md"]


def test_a_service_file_has_front_matter_files_and_steps_from_every_process() -> None:
    backend = service_files(SOURCES, ORIGIN)["backend.md"]

    assert backend.startswith('---\nformat: "bpmn-change-plan/service-v1"\nservice: "backend"\n')
    assert (
        '  - path: "backend/internal/leave/application/service.go"\n    action: "modify"' in backend
    )
    assert 'steps: ["JATAH-L3-TETAPKAN/S2", "CUTI-L2-PERMINTAAN/S1"]' in backend
    assert "### 1. `backend/internal/leave/application/service.go` · ubah" in backend
    assert "#### JATAH-L3-TETAPKAN/S2 · Step S2" in backend
    assert "- Bergantung pada: JATAH-L3-TETAPKAN/S1" in backend
    assert "- Proses: Tetapkan jatah tahunan (L3)" in backend
    assert "- Dari BPMN: Inserted it" in backend
    # What a person must settle first, for the processes that touch this service.
    assert "Berapa jatah awal karyawan baru?" in backend


def test_the_readme_says_what_to_build_and_what_to_settle_first() -> None:
    readme = service_files(SOURCES, ORIGIN)["README.md"]

    assert readme.startswith("# Project plan v2: Simple Cuti")
    assert "Rencana ini dipecah per lapisan." in readme
    assert "| Lapisan | File | Isi |" in readme
    assert "Nomor migration 000003 dipakai dua plan." in readme
    assert "[database.md](database.md)" in readme and "1 file" in readme
    assert "[backend.md](backend.md)" in readme


def test_model_text_cannot_add_headings() -> None:
    sneaky = ALLOWANCE.model_copy(
        update={"steps": (_step("S1", "backend/a.go", "usecase", title="# Not a heading"),)}
    )
    text = service_files([Source("P", "P-L3", 3, sneaky)], ORIGIN)["backend.md"]

    assert "\n# Not a heading" not in text and "· \\# Not a heading" in text


def test_one_markdown_and_one_zip_hold_the_same_services() -> None:
    whole = combined(SOURCES, ORIGIN)
    assert "## Database" in whole and "## Frontend" in whole

    archive = zipfile.ZipFile(io.BytesIO(export_zip(SOURCES, ORIGIN)))
    assert sorted(archive.namelist()) == ["README.md", "backend.md", "database.md", "frontend.md"]


def test_open_points_are_listed_once_each() -> None:
    from app.plans.models import ChangeRef, ChecklistCoverage, Finding, Review

    def missing(change: str) -> ChecklistCoverage:
        return ChecklistCoverage(
            change_id=change,
            item_id="state.transition",
            layer="state",
            text="Status",
            status="missing",
        )

    noisy = ALLOWANCE.model_copy(
        update={
            "changes": (
                ChangeRef(
                    id="A", type="ACTIVITY_ADDED", summary='Added "Isi jatah"', needs_human=False
                ),
                ChangeRef(
                    id="B", type="ACTIVITY_ADDED", summary='Added "Simpan"', needs_human=False
                ),
            ),
            "checklist_coverage": (missing("A"), missing("B")),
            "review": Review(
                findings=(
                    Finding(
                        severity="high",
                        message="Nothing addresses state.transition (Status) for A. Add the step.",
                    ),
                    Finding(severity="high", message="The allowance table is missing."),
                )
            ),
            "open_questions": (),
        }
    )
    readme = service_files([Source("Tetapkan", "T-L3", 3, noisy)], ORIGIN)["README.md"]

    assert readme.count("Nothing addresses") == 0
    assert readme.count("**Belum ada langkahnya**") == 1
    assert 'Status (untuk: Added "Isi jatah"; Added "Simpan")' in readme
    assert "The allowance table is missing." in readme


def test_the_notes_tell_the_implementer_to_check_with_the_user() -> None:
    files = service_files(SOURCES, ORIGIN)

    readme = files["README.md"]
    assert "## Catatan untuk implementer" in readme
    assert "konfirmasi ke user" in readme
    assert "Perlu diperhatikan" not in "".join(files.values())
