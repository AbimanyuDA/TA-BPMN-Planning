# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_extended_leave_flow.up.sql

Buat migrasi skema untuk alur verifikasi cuti panjang dan peran HR

Menambahkan peran 'hr' pada CHECK constraint tabel employees, serta menambahkan kolom-kolom terkait tahap cuti panjang/singkat ke tabel leave_requests (hr_verifier_id, substitute_id, notified_team, handed_over_work). Juga menambahkan foreign key substitute_id ke employees dan constraint bahwa pemohon tidak boleh menjadi pengganti tugasnya sendiri (substitute_id <> employee_id).

- Migrasi 000003_extended_leave_flow.up.sql berhasil dieksekusi tanpa error.
- Role 'hr' valid untuk ditambahkan pada tabel employees.
- Kolom hr_verifier_id, substitute_id, notified_team, dan handed_over_work tersedia pada tabel leave_requests.
- Constraint substitute_id <> employee_id mencegah pemohon menjadi pengganti dirinya sendiri.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hr'));

ALTER TABLE leave_requests
    ADD COLUMN hr_verifier_id TEXT REFERENCES employees (id),
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN notified_team BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN handed_over_work BOOLEAN NOT NULL DEFAULT FALSE,
    ADD CONSTRAINT check_substitute_not_requester CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_extended_leave_flow.down.sql

Buat migrasi rollback untuk perubahan alur cuti

Menghapus kolom tambahan (hr_verifier_id, substitute_id, notified_team, handed_over_work) dan mengembalikan constraint role employees.

- Migrasi 000003_extended_leave_flow.down.sql berhasil dieksekusi mengembalikan skema seperti semula.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_substitute_not_requester,
    DROP COLUMN IF EXISTS handed_over_work,
    DROP COLUMN IF EXISTS notified_team,
    DROP COLUMN IF EXISTS substitute_id,
    DROP COLUMN IF EXISTS hr_verifier_id;

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · scan

Perbarui pemetaan kolom query dan fungsi scan dengan field baru

Memperbarui fungsi scan() dan kueri SELECT/INSERT pada Store untuk menyertakan kolom hr_verifier_id, substitute_id, notified_team, dan handed_over_work.

- Fungsi scan membaca field hr_verifier_id, substitute_id, notified_team, dan handed_over_work dari pgx.Row tanpa error.
- Store.Create menyimpan nilai flag atau field baru ke leave_requests jika relevan.

```go
func scan(row pgx.Row) (domain.LeaveRequest, error) {
	var r domain.LeaveRequest
	err := row.Scan(&r.ID, &r.EmployeeID, &r.EmployeeName, &r.StartDate, &r.EndDate, &r.Days, &r.Reason,
		&r.Status, &r.ReviewerID, &r.ReviewNote, &r.CreatedAt, &r.DecidedAt,
		&r.HRVerifierID, &r.SubstituteID, &r.NotifiedTeam, &r.HandedOverWork)
	return r, err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · Role

Perbarui peran dan elemen penelusuran BPMN pada domain cuti

Tambahkan konstanta RoleHR ('hrd') untuk mendukung lane HRD (LV-015), serta konstanta Trace untuk tugas-tugas baru pada diagram: TraceVerifyHR (LV-015), TraceAssignBackup (LV-016), TraceNotifyTeam (LV-017), dan TraceHandoverTask (LV-018).

- Konstanta RoleHR bernilai 'hrd'
- Konstanta TraceVerifyHR bernilai 'LV-015'
- Konstanta TraceAssignBackup bernilai 'LV-016'
- Konstanta TraceNotifyTeam bernilai 'LV-017'
- Konstanta TraceHandover bernilai 'LV-018'

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHR       Role = "hrd"
)

const (
	TraceSubmit       = "LV-001"
	TraceApprove      = "LV-003"
	TraceReject       = "LV-004"
	TraceVerifyHR     = "LV-015"
	TraceAssignBackup = "LV-016"
	TraceNotifyTeam   = "LV-017"
	TraceHandover     = "LV-018"
)
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · SubmitInput

Perbarui struktur input pengajuan cuti di layer aplikasi

Perbarui SubmitInput untuk menampung flag alur cuti singkat jika diperlukan oleh gateway inklusif (rekan_terdampak dan pekerjaan_berjalan) serta ID pengganti untuk tugas alur cuti panjang.

- SubmitInput memiliki field BackupEmployeeID, TeamImpacted, dan OngoingTask
- JSON tag terpasang dengan benar pada SubmitInput

```go
type SubmitInput struct {
	StartDate        string `json:"start_date"`
	EndDate          string `json:"end_date"`
	Reason           string `json:"reason"`
	BackupEmployeeID string `json:"backup_employee_id,omitempty"`
	TeamImpacted     bool   `json:"team_impacted,omitempty"`
	OngoingTask      bool   `json:"ongoing_task,omitempty"`
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Register

Daftarkan rute endpoint HTTP untuk verifikasi HRD dan penunjukan pengganti

Tambahkan pendaftaran endpoint rute HTTP baru pada Handler.Register untuk mendukung tugas verifikasi HRD (LV-015) dan tugas penunjukan pengganti tugas (LV-016).

- Endpoint POST /api/v1/leave-requests/{id}/verify-hr terdaftar di ServeMux
- Endpoint POST /api/v1/leave-requests/{id}/assign-backup terdaftar di ServeMux

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)               // LV-001
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hr", h.verifyHR) // LV-015
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/assign-backup", h.assignBackup) // LV-016
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve) // LV-002 -> LV-003
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)   // LV-002 -> LV-004
}
```

## S7 [api] MODIFY frontend/lib/api.ts

Perbarui tipe data dan fungsi pemanggilan API pada frontend

Perbarui payload pengajuan cuti dan sediakan helper function untuk memanggil endpoint verifikasi HR (LV-015) dan penunjukan pengganti (LV-016).

- Interface SubmitLeavePayload memiliki properti pendukung alur baru
- Fungsi verifyLeaveHR mengirim permintaan POST ke endpoint verifikasi HR dengan header actor

```ts
export interface SubmitLeavePayload {
  start_date: string;
  end_date: string;
  reason: string;
  backup_employee_id?: string;
  team_impacted?: boolean;
  ongoing_task?: boolean;
}

export async function verifyLeaveHR(id: string, actorId: string): Promise<void> {
  await apiRequest(`/api/v1/leave-requests/${id}/verify-hr`, { method: 'POST', actorId });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambahkan input rekan terdampak dan pekerjaan berjalan pada formulir pengajuan cuti

Perbarui LeaveRequestForm untuk menyertakan input atau checkbox terkait kondisi rekan terdampak dan pekerjaan berjalan, serta mengirimkannya saat pengajuan cuti dibuat sesuai kondisi percabangan BPMN GW-LV-SINGKAT-SPLIT.

- Formulir menampilkan checkbox untuk rekan terdampak dan pekerjaan berjalan.
- Nilai checkbox dikirimkan ke fungsi submitLeaveRequest saat form disubmit.

```tsx
const [rekanTerdampak, setRekanTerdampak] = useState(false);
const [pekerjaanBerjalan, setPekerjaanBerjalan] = useState(false);

// Pada submit:
const created = await submitLeaveRequest(actorId, {
  startDate,
  endDate,
  reason,
  rekanTerdampak,
  pekerjaanBerjalan,
});

// Di dalam JSX:
<label className="leave-form__checkbox">
  <input type="checkbox" checked={rekanTerdampak} onChange={(e) => setRekanTerdampak(e.target.checked)} />
  Kabari rekan satu tim jika terdampak
</label>
<label className="leave-form__checkbox">
  <input type="checkbox" checked={pekerjaanBerjalan} onChange={(e) => setPekerjaanBerjalan(e.target.checked)} />
  Pekerjaan sedang berjalan dan perlu dititipkan
</label>
```

## S9 [ui] CREATE frontend/features/leave/leave-hr-panel.tsx · LeaveHrPanel

Buat komponen panel verifikasi HRD untuk cuti panjang

Buat panel antarmuka untuk pengguna berrole HRD (LV-015 Verifikasi oleh HRD) untuk meninjau dan memverifikasi pengajuan cuti lebih dari 5 hari.

- Komponen LeaveHrPanel merender daftar permintaan cuti yang memerlukan verifikasi HRD.
- Tersedia tombol aksi untuk memverifikasi permintaan.

```tsx
import React from 'react';
import { LeaveRequest } from '@/lib/api';

interface LeaveHrPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: (request: LeaveRequest) => void;
}

export function LeaveHrPanel({ actorId, requests, onVerified }: LeaveHrPanelProps) {
  const waitingHr = requests.filter((r) => r.status === 'WAITING_HR' || (r.days > 5 && r.status === 'SUBMITTED'));
  return (
    <section className="leave-card" aria-labelledby="leave-hr-title">
      <h2 id="leave-hr-title">Verifikasi HRD</h2>
      {waitingHr.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {waitingHr.map((req) => (
            <li key={req.id} className="leave-review__item">
              <p className="leave-review__who">{req.employeeName} · {req.days} hari</p>
              <button type="button" className="leave-btn" onClick={() => onVerified(req)}>Verifikasi</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S10 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan styling untuk checkbox form cuti dan tombol aksi verifikasi

Tambahkan class CSS untuk .leave-form__checkbox dan styling tombol atau badge status baru yang muncul terkait alur baru.

- Checkbox pada formulir pengajuan tertata rapi dengan jarak yang konsisten.
- Komponen UI baru terintegrasi secara visual tanpa merusak layout leave-grid.

```css
.leave-form__checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  cursor: pointer;
}

.leave-form__checkbox input[type="checkbox"] {
  margin: 0;
}
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestDesignateSubstitute

Tambah unit test domain untuk penunjukan pengganti tugas (LV-016)

Menambahkan pengujian domain untuk fungsi atau aturan penunjukan pengganti tugas (LV-016), memastikan karyawan lain dapat ditunjuk sebagai pengganti dan menolak jika pemohon menunjuk dirinya sendiri.

- Test gagal jika pemohon menunjuk dirinya sendiri sebagai pengganti tugas
- Test berhasil saat karyawan lain ditunjuk sebagai pengganti

```go
func TestDesignateSubstitute(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(24), "Liburan panjang", now)
	if err := req.AssignSubstitute(rina.ID); !errors.Is(err, ErrSubstituteSelf) {
		t.Fatalf("want ErrSubstituteSelf, got %v", err)
	}
	if err := req.AssignSubstitute(budi.ID); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.SubstituteID != budi.ID {
		t.Fatalf("want substitute %s, got %s", budi.ID, req.SubstituteID)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestLongLeaveWorkflowAndHRVerification

Tambah pengujian application service untuk alur cuti > 5 hari dan verifikasi HRD

Menambahkan unit test pada service_test.go untuk memverifikasi alur cuti lebih dari 5 hari (GW-LV-LAMA branching) yang memerlukan verifikasi HRD (LV-015) dan penunjukan pengganti (LV-016).

- Pengajuan cuti lebih dari 5 hari memicu kebutuhan verifikasi HRD dan penunjukan pengganti
- Verifikasi cuti oleh non-HRD ditolak dengan error yang sesuai

```go
func TestLongLeaveRequiresHRAndSubstitute(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Cuti 6 hari (> 5 hari)
	got, err := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-22", Reason: "Keperluan penting"})
	if err != nil {
		t.Fatalf("unexpected submit error: %v", err)
	}
	if got.Days <= 5 {
		t.Fatalf("expected > 5 days, got %d", got.Days)
	}
	// Verifikasi peran HRD pada LV-015
	err = svc.VerifyHR(context.Background(), "e-rina", got.ID)
	if !errors.Is(err, ErrForbiddenRole) {
		t.Fatalf("non-HR should be rejected, got %v", err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestHRVerificationAndSubstituteEndpoints

Tambah pengujian HTTP handler untuk aksi verifikasi HRD dan penunjukan pengganti

Menambahkan integration/handler test pada handler_test.go untuk endpoint verifikasi HRD (/api/v1/leave-requests/:id/verify-hr) dan penunjukan pengganti (/api/v1/leave-requests/:id/substitute).

- Akses verifikasi HR oleh pengguna tanpa wewenang mengembalikan 403 Forbidden
- Akses verifikasi HR oleh petugas HR yang valid mengembalikan 200 OK dan mencatat status/trace

```go
func TestHRVerificationEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	// submit cuti > 5 hari
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-17","endDate":"2026-11-23","reason":"Cuti panjang"}`)
	if code != http.StatusCreated { t.Fatalf("submit failed: %d %v", code, body) }
	id := body["data"].(map[string]any)["id"].(string)

	// verifikasi HR oleh user non-hr gagal
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-rina", `{}`)
	if code != http.StatusForbidden { t.Fatalf("want 403, got %d", code) }

	// verifikasi HR oleh HR berhasil
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "hr-dewi", `{}`)
	if code != http.StatusOK { t.Fatalf("want 200, got %d: %v", code, body) }
}
```

## S14 [test] CREATE frontend/features/leave/leave-short-tasks.test.tsx

Tambah pengujian UI komponen tugas cuti singkat (LV-017, LV-018)

Menambahkan unit test React Testing Library untuk memastikan tampilan dan aksi konfirmasi 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) berfungsi saat kondisi cuti singkat terpenuhi.

- Form konfirmasi menampilkan opsi 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' jika kondisi terpenuhi
- Callback penyelesaian dipanggil saat aksi diselesaikan oleh pengguna

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { LeaveShortTasks } from "./leave-short-tasks";

describe("LeaveShortTasks", () => {
  it("renders notify colleague and handover checkboxes when conditions met", async () => {
    const onComplete = vi.fn();
    render(<LeaveShortTasks impactedTeammates={true} ongoingTasks={true} onComplete={onComplete} />);

    const notifyCheckbox = screen.getByLabelText(/Kabari rekan satu tim/i);
    const handoverCheckbox = screen.getByLabelText(/Titipkan pekerjaan ke rekan/i);
    expect(notifyCheckbox).toBeInTheDocument();
    expect(handoverCheckbox).toBeInTheDocument();

    await userEvent.click(notifyCheckbox);
    await userEvent.click(handoverCheckbox);
    await userEvent.click(screen.getByRole("button", { name: /Selesai/i }));

    expect(onComplete).toHaveBeenCalled();
  });
});
```

## Risiko

- BPMN tidak mendefinisikan secara eksplisit status transisi khusus untuk tugas verifikasi HRD dan penunjukan pengganti tugas (apakah tetap 'SUBMITTED' atau memiliki status tersendiri seperti 'PENDING_HR' / 'PENDING_SUBSTITUTE'). Perlu konfirmasi apakah status CHECK constraint di tabel leave_requests perlu status baru.
- Kapan tepatnya tugas LV-017 (Kabari rekan satu tim) dan LV-018 (Titipkan pekerjaan ke rekan) diselesaikan dalam sistem? Apakah memerlukan aksi konfirmasi terpisah di aplikasi atau hanya checklist/informasional saat pengajuan?
- Apakah verifikasi HR (LV-015) dapat menolak pengajuan cuti secara langsung atau hanya menandai verifikasi sebelum tinjauan atasan (LV-002)?
- Bagaimana antarmuka penunjukan pengganti tugas (LV-016) dan pemilihan karyawan pengganti akan ditampilkan ke atasan: apakah terintegrasi langsung di dalam ReviewItem atau panel terpisah?
- Bagaimana verifikasi HRD (LV-015) direpresentasikan dalam enum status cuti (apakah ada status perantara seperti WAITING_HR sebelum disetujui atasan)?
- Kriteria evaluasi kondisi 'rekan_terdampak' dan 'pekerjaan_berjalan' pada inclusive gateway GW-LV-SINGKAT-SPLIT belum didefinisikan secara rinci di BPMN (apakah input form dari pemohon atau diturunkan dari data sistem lain).
