# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_add_hr_and_pre_review_fields.up.sql

Buat migrasi skema untuk peran HR, status verifikasi/delegasi, dan kolom terkait

Perbarui constraint check peran pada tabel employees agar mendukung role 'hr'. Tambahkan kolom pengganti tugas (delegate_id) yang merujuk ke tabel employees pada leave_requests dengan pengecekan bahwa pengganti bukan pemohon. Tambahkan kolom boolean atau status verifikasi HR (hr_verified_at, hr_verifier_id) serta kolom tracking flag/task seperti pekerjaan_berjalan dan rekan_terdampak jika diperlukan.

- Migrasi 000003_add_hr_and_pre_review_fields.up.sql dapat dijalankan tanpa error pada PostgreSQL.
- Role 'hr' dapat dimasukkan ke tabel employees.
- Mencoba mengisi delegate_id sama dengan employee_id akan melanggar constraint check leave_requests_delegate_check.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hr'));

ALTER TABLE leave_requests
    ADD COLUMN delegate_id TEXT REFERENCES employees(id),
    ADD COLUMN hr_verified_at TIMESTAMPTZ,
    ADD COLUMN hr_verifier_id TEXT REFERENCES employees(id),
    ADD COLUMN team_notified BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN handover_completed BOOLEAN NOT NULL DEFAULT FALSE,
    ADD CONSTRAINT leave_requests_delegate_check CHECK (delegate_id IS NULL OR delegate_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_add_hr_and_pre_review_fields.down.sql

Buat rollback skema migrasi 000003

Hapus constraint dan kolom tambahan pada leave_requests serta kembalikan check constraint role pada employees.

- Migrasi 000003_add_hr_and_pre_review_fields.down.sql dapat dieksekusi setelah up migration tanpa error.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_delegate_check,
    DROP COLUMN IF EXISTS delegate_id,
    DROP COLUMN IF EXISTS hr_verified_at,
    DROP COLUMN IF EXISTS hr_verifier_id,
    DROP COLUMN IF EXISTS team_notified,
    DROP COLUMN IF EXISTS handover_completed;

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · scan

Perbarui fungsi scan dan query penyimpan entitas permintaan cuti di Postgres adapter

Perbarui pemetaan kolom baru (delegate_id, hr_verified_at, hr_verifier_id, team_notified, handover_completed) pada fungsi scan dan penanganan query terkait di adapter postgres.

- Fungsi scan membaca field-field baru tanpa mismatch tipe data atau jumlah kolom.
- Unit test `store_test.go` berhasil melewati proses scan data leave_requests.

```go
func scan(row pgx.Row) (domain.LeaveRequest, error) {
	var r domain.LeaveRequest
	err := row.Scan(
		&r.ID, &r.EmployeeID, &r.EmployeeName, &r.StartDate, &r.EndDate, &r.Days, &r.Reason,
		&r.Status, &r.ReviewerID, &r.ReviewNote, &r.CreatedAt, &r.DecidedAt,
		&r.DelegateID, &r.HRVerifiedAt, &r.HRVerifierID, &r.TeamNotified, &r.HandoverCompleted,
	)
	return r, err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · Role

Tambah peran HRD dan trace ID tugas baru pada domain

Menambahkan konstanta RoleHR (`hr`) sesuai penambahan lane HRD (NOTE-LV-015), serta menambahkan konstanta trace ID untuk tugas LV-015, LV-016, LV-017, dan LV-018.

- Konstanta domain.RoleHR terdefinisi dengan nilai 'hr'
- Konstanta trace BPMN TraceHRVerify, TraceAssignReplacement, TraceNotifyTeam, dan TraceHandoverWork terdefinisi

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHR       Role = "hr"
)

const (
	TraceSubmit            = "LV-001"
	TraceHRVerify          = "LV-015"
	TraceAssignReplacement = "LV-016"
	TraceNotifyTeam        = "LV-017"
	TraceHandoverWork      = "LV-018"
	TraceApprove           = "LV-003"
	TraceReject            = "LV-004"
)
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Dukung verifikasi HRD dan penunjukan pengganti tugas untuk cuti panjang

Menambahkan metode VerifyHR (LV-015) dan AssignReplacement (LV-016) pada struct Service, dengan validasi role HRD untuk LV-015 dan validasi bahwa pengganti bukan pemohon cuti untuk LV-016 sesuai NOTE-LV-016.

- VerifyHR mengembalikan ErrForbidden jika aktor bukan RoleHR
- AssignReplacement menolak permintaan jika ReplacementID sama dengan EmployeeID pemohon

```go
type AssignReplacementInput struct {
	ReplacementID string `json:"replacement_id"`
}

func (s Service) VerifyHR(ctx context.Context, actorID, requestID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	if actor.Role != domain.RoleHR {
		return domain.ErrForbidden
	}
	return s.Store.RecordHRVerification(ctx, requestID, actor.ID, domain.TraceHRVerify)
}

func (s Service) AssignReplacement(ctx context.Context, actorID, requestID string, in AssignReplacementInput) error {
	req, err := s.Store.FindByID(ctx, requestID)
	if err != nil {
		return err
	}
	if in.ReplacementID == "" || in.ReplacementID == req.EmployeeID {
		return domain.ErrInvalidReplacement
	}
	return s.Store.RecordReplacement(ctx, requestID, in.ReplacementID, domain.TraceAssignReplacement)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler.Register

Daftarkan endpoint verifikasi HRD dan penunjukan pengganti

Menambahkan route POST `/api/v1/leave-requests/{id}/verify-hr` dan POST `/api/v1/leave-requests/{id}/assign-replacement` ke mux serta mengimplementasikan handler-nya.

- Endpoint POST /api/v1/leave-requests/{id}/verify-hr terdaftar dan mengembalikan status 200 saat berhasil
- Endpoint POST /api/v1/leave-requests/{id}/assign-replacement mem-parsing input replacement_id dan merespon 200 saat berhasil

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hr", h.verifyHR)                     // LV-015
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/assign-replacement", h.assignReplacement) // LV-016
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

func (h Handler) verifyHR(w http.ResponseWriter, r *http.Request) {
	err := h.Service.VerifyHR(r.Context(), actor(r), r.PathValue("id"))
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Verified by HR"})
}

func (h Handler) assignReplacement(w http.ResponseWriter, r *http.Request) {
	var in application.AssignReplacementInput
	if !decode(w, r, &in) {
		return
	}
	err := h.Service.AssignReplacement(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Replacement assigned"})
}
```

## S7 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui formulir pengajuan cuti untuk mendukung input kondisi transisi baru

Tambahkan opsi checkbox untuk rekan terdampak (rekan_terdampak) dan pekerjaan berjalan (pekerjaan_berjalan) sesuai jalur gateway inklusif GW-LV-SINGKAT-SPLIT yang dievaluasi saat durasi cuti 5 hari atau kurang.

- Formulir pengajuan cuti menampilkan opsi checkbox untuk rekan terdampak dan pekerjaan berjalan.
- Nilai checkbox dapat diubah dan disertakan pada pemanggilan pengajuan cuti.

```tsx
const [rekanTerdampak, setRekanTerdampak] = useState(false);
const [pekerjaanBerjalan, setPekerjaanBerjalan] = useState(false);

// di dalam JSX form sebelum tombol submit:
<div className="leave-form__checkboxes">
  <label className="leave-checkbox">
    <input type="checkbox" checked={rekanTerdampak} onChange={(e) => setRekanTerdampak(e.target.checked)} />
    Ada rekan satu tim yang terdampak
  </label>
  <label className="leave-checkbox">
    <input type="checkbox" checked={pekerjaanBerjalan} onChange={(e) => setPekerjaanBerjalan(e.target.checked)} />
    Ada pekerjaan berjalan yang perlu dititipkan
  </label>
</div>
```

## S8 [ui] CREATE frontend/features/leave/leave-hr-panel.tsx · LeaveHrPanel

Buat komponen panel verifikasi HRD

Buat komponen UI baru untuk tugas pengguna LV-015 (Verifikasi oleh HRD) yang menampilkan daftar permohonan cuti lebih dari 5 hari yang membutuhkan verifikasi HRD beserta aksi konfirmasi/verifikasi.

- Komponen LeaveHrPanel merender daftar pengajuan yang membutuhkan verifikasi HRD.
- Komponen menyediakan tombol aksi verifikasi yang memanggil callback onVerified.

```tsx
import { useState } from "react";
import { LeaveRequest } from "@/lib/types";

interface LeaveHrPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: (request: LeaveRequest) => void;
}

export function LeaveHrPanel({ actorId, requests, onVerified }: LeaveHrPanelProps) {
  const waiting = requests.filter((r) => r.status === "WAITING_HR");
  return (
    <section className="leave-card" aria-labelledby="leave-hr-title">
      <h2 id="leave-hr-title">Verifikasi HRD</h2>
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((r) => (
            <li key={r.id} className="leave-review__item">
              <p className="leave-review__who">{r.employeeName} · {r.days} hari</p>
              <p className="leave-muted">{r.reason}</p>
              <button type="button" className="leave-btn" onClick={() => onVerified(r)}>Verifikasi Cuti</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S9 [ui] CREATE frontend/features/leave/leave-tasks-panel.tsx · LeaveTasksPanel

Buat panel tugas operasional delegasi dan koordinasi cuti

Buat panel antarmuka untuk menangani tugas pengguna LV-016 (Tunjuk pengganti tugas oleh Atasan), LV-017 (Kabari rekan satu tim), dan LV-018 (Titipkan pekerjaan ke rekan).

- Tugas penggantian LV-016, komunikasi tim LV-017, dan serah terima pekerjaan LV-018 dapat dilihat dan diselesaikan pengguna terkait.
- Tombol aksi memicu penyelesaian tugas ke sistem.

```tsx
import { useState } from "react";
import { LeaveRequest } from "@/lib/types";

interface LeaveTasksPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onTaskCompleted: (request: LeaveRequest) => void;
}

export function LeaveTasksPanel({ actorId, requests, onTaskCompleted }: LeaveTasksPanelProps) {
  return (
    <section className="leave-card" aria-labelledby="leave-tasks-title">
      <h2 id="leave-tasks-title">Tugas & Tindak Lanjut Cuti</h2>
      <ul className="leave-review">
        {requests.map((r) => (
          <li key={r.id} className="leave-review__item">
            <p className="leave-review__who">{r.employeeName} · {r.days} hari</p>
            <p className="leave-muted">{r.reason}</p>
            <button type="button" className="leave-btn" onClick={() => onTaskCompleted(r)}>Selesaikan Tugas</button>
          </li>
        ))}
      </ul>
    </section>
  );
}
```

## S10 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya CSS untuk form checkbox dan status baru

Tambahkan styling untuk kontainer checkbox input (.leave-form__checkboxes, .leave-checkbox) dan kelas status styling badge baru seperti status peninjauan HRD.

- Checkbox pada formulir permohonan tertata rapi sejajar secara vertikal.
- Badge status baru memiliki visual yang konsisten dengan badge status sebelumnya.

```css
.leave-form__checkboxes {
  display: grid;
  gap: 8px;
  margin-top: 4px;
}

.leave-checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  color: var(--color-ink-muted);
  cursor: pointer;
}

.leave-status--waiting_hr {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestWorkflowBranching

Tambah unit test domain untuk alur verifikasi cuti panjang dan persiapan cuti singkat

Menambahkan unit test di domain/leave_request_test.go untuk memverifikasi transisi status baru atau fungsi pembantu domain yang memvalidasi kondisi pengajuan cuti lebih dari 5 hari (verifikasi HRD LV-015 dan penunjukan pengganti LV-016) serta pengajuan cuti <= 5 hari (kabari rekan LV-017 / titipkan pekerjaan LV-018).

- Test memastikan bahwa cuti dengan durasi > 5 hari dapat mendeteksi kondisi verifikasi HRD dan penunjukan delegasi pengganti
- Test memvalidasi aturan NOTE-LV-016 bahwa karyawan pengganti tidak boleh merupakan pemohon itu sendiri

```go
func TestLeaveRequestBranchingConditions(t *testing.T) {
	longLeave, err := NewRequest(rina, day(1), day(7), "Liburan panjang", now)
	if err != nil || longLeave.Days <= 5 {
		t.Fatalf("expected leave > 5 days, got %d, err %v", longLeave.Days, err)
	}
	// Pengganti tugas bukan pemohon (NOTE-LV-016)
	if err := longLeave.AssignSubstitute(rina.ID); !errors.Is(err, ErrInvalidSubstitute) {
		t.Fatalf("want ErrInvalidSubstitute when assignee is requester")
	}
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitWorkflowRouting

Tambah unit test di application layer untuk penanganan cuti panjang dan cuti singkat

Menambahkan skenario pengetesan pada service_test.go untuk pengajuan cuti dengan durasi lebih dari 5 hari (melalui LV-015 dan LV-016) serta pengajuan kurang dari atau sama dengan 5 hari dengan kondisi rekan terdampak / pekerjaan berjalan (LV-017 dan LV-018) sebelum masuk ke peninjauan atasan (LV-002).

- `go test ./backend/internal/leave/application/...` berjalan tanpa galat
- Pengajuan cuti > 5 hari dipastikan memicu alur verifikasi panjang sebelum persetujuan akhir atasan

```go
func TestSubmitLongLeaveRouting(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	longInput := SubmitInput{StartDate: "2026-11-01", EndDate: "2026-11-08", Reason: "Cuti panjang"}
	got, err := svc.Submit(context.Background(), "e-rina", longInput)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days <= 5 {
		t.Fatalf("expected > 5 days, got %d", got.Days)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestHRVerificationAndSubstituteEndpoints

Tambah integration test HTTP untuk verifikasi HRD dan penunjukan tugas pengganti

Menambahkan integration test HTTP untuk endpoint verifikasi HRD (LV-015) yang hanya boleh diakses oleh pengguna dengan peran HRD (NOTE-LV-015) serta endpoint penunjukan rekan pengganti (LV-016).

- Pengguna non-HR mendapatkan status 403 Forbidden saat mengakses endpoint verifikasi HR
- Pengguna HR mendapatkan status 200 OK saat melakukan verifikasi cuti panjang

```go
func TestHRVerificationRequiresHRRole(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	// Mencoba verifikasi menggunakan akun non-HR
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/r1/verify-hr", "e-rina", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 Forbidden for non-HR user, got %d", code)
	}
}
```

## S14 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestFormTests

Perbarui unit test form pengajuan cuti untuk mendukung input kondisi cuti singkat dan cuti panjang

Menambahkan pengujian pada form pengajuan cuti saat durasi cuti > 5 hari (misal input pengganti) atau saat durasi <= 5 hari jika terdapat pilihan rekan terdampak / pekerjaan berjalan.

- Test form pengajuan cuti berhasil lolos pada vitest
- Validasi input form cuti mencakup durasi lebih dari 5 hari

```tsx
it("handles leave submission with long duration requirements", async () => {
  const created = { id: "r2", days: 6 } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  await fill("2026-11-01", "2026-11-08", "Libur panjang proyek selesai");
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    startDate: "2026-11-01",
    endDate: "2026-11-08",
  }));
});
```

## Risiko

- Apakah transisi status pengajuan cuti memerlukan nilai status enum baru di database (misalnya 'PENDING_HR', 'PENDING_DELEGATE') sebelum mencapai 'SUBMITTED' ke atasan, ataukah task-task tersebut dimodelkan sebagai task terpisah / flag boolean pada request yang sama?
- Bagaimana evaluasi kondisi 'rekan_terdampak' dan 'pekerjaan_berjalan' pada inclusive gateway disimpan atau ditentukan dari data form pemohon?
- Kapan kondisi 'rekan_terdampak' dan 'pekerjaan_berjalan' pada gateway inklusif GW-LV-SINGKAT-SPLIT dievaluasi atau ditentukan oleh sistem/pengguna belum didefinisikan secara spesifik di BPMN.
- BPMN tidak mendefinisikan secara eksplisit apakah input 'rekan_terdampak' dan 'pekerjaan_berjalan' dimasukkan pemohon saat pengajuan LV-001 atau ditentukan otomatis oleh sistem.
- BPMN tidak merinci bentuk form penunjukan pengganti tugas pada LV-016 (misalnya pemilihan nama karyawan pengganti dari daftar anggota tim atau teks bebas).
- Apakah tugas LV-017 (Kabari rekan satu tim) dan LV-018 (Titipkan pekerjaan ke rekan) memerlukan aksi checklist di sistem atau hanya notifikasi otomatis?
- Apakah penunjukan pengganti tugas (LV-016) wajib diisi sebelum atasan meninjau cuti atau dapat berjalan paralel tanpa memblokir peninjauan?
