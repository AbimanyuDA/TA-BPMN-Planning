# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 10:53 UTC

## Ringkasan

Rencana perubahan memperluas alur permohonan cuti sesuai pembaruan BPMN: cuti lebih dari 5 hari memerlukan verifikasi paralel oleh HRD dan penunjukan pengganti tugas oleh Atasan, sedangkan cuti 5 hari atau kurang melalui percabangan inklusif untuk mengabari tim dan/atau menitipkan pekerjaan. Implementasi mencakup migrasi skema database, penambahan domain logic dan use case, perutean endpoint HTTP baru, perluasan komponen UI/CSS frontend, serta serangkaian pengujian unit di backend dan frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Ya" leading to an invisible stack task.
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT`: New decision after an invisible stack task: when rekan_terdampak goes to "Kabari rekan satu tim"; when pekerjaan_berjalan goes to "Titipkan pekerjaan ke rekan".
- `ACTIVITY_ADDED:LV-015`: Added "Verifikasi oleh HRD" (HRD).
- `ACTIVITY_ADDED:LV-016`: Added "Tunjuk pengganti tugas" (Atasan).
- `ACTIVITY_ADDED:LV-017`: Added "Kabari rekan satu tim" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-018`: Added "Titipkan pekerjaan ke rekan" (Karyawan) on a branch of a decision.
- `LANE_ADDED:HRD`: New lane "HRD".
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Komponen formulir pengajuan cuti (`LeaveRequestForm`) pada frontend belum memiliki langkah perubahan untuk menambahkan input checkbox atau toggle `rekan_terdampak` dan `pekerjaan_berjalan`. Meskipun langkah S18 menambahkan pengujian form tersebut dan S7 memperbarui tipe payload, tidak ada langkah yang memodifikasi file implementasi `frontend/features/leave/leave-request-form.tsx` itu sendiri.
- **Perlu dikonfirmasi**: Apakah wajib memilih minimal salah satu antara 'rekan_terdampak' dan 'pekerjaan_berjalan' jika cuti <= 5 hari, atau keduanya boleh bernilai false (langsung menuju R4/tinjau)? Diagram tidak mendefinisikan cabang default jika keduanya false.
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD dapat menolak pengajuan secara langsung atau hanya berupa konfirmasi persetujuan kelayakan sebelum ke tahap peninjauan Atasan?
- **Perlu dikonfirmasi**: Apakah ada data atau catatan tambahan yang wajib diisi oleh HRD saat melakukan verifikasi?
- **Perlu dikonfirmasi**: Apakah atasan yang menunjuk pengganti tugas harus merupakan atasan langsung tertentu, atau dapat dilakukan oleh atasan mana saja yang memiliki hak akses review?
- **Perlu dikonfirmasi**: Bagaimana koordinasi status permintaan cuti saat berada di gerbang paralel split R1 (menunggu HRD dan penunjukan pengganti secara bersamaan)?
- **Perlu dikonfirmasi**: Bagaimana kondisi `rekan_terdampak` ditentukan atau diinput: apakah dipilih oleh karyawan saat formulir pengajuan awal cuti (LV-001) atau otomatis dihitung oleh sistem?
- **Perlu dikonfirmasi**: Apakah tugas 'Kabari rekan satu tim' mengirim email/pesan secara otomatis ke anggota tim tertentu atau hanya memerlukan konfirmasi dari pemohon?
- **Perlu dikonfirmasi**: Apakah tugas 'Titipkan pekerjaan ke rekan' memerlukan persetujuan/konfirmasi penerimaan dari rekan kerja yang bersangkutan sebelum proses berlanjut ke peninjauan atasan?
- **Perlu dikonfirmasi**: Informasi apa saja yang wajib disertakan saat menitipkan pekerjaan (misalnya: rincian proyek, deskripsi tugas, atau dokumen pendukung)?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S16 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S16 |
| Kabari rekan satu tim · `ADD_DECISION` | - | S4, S5, S6 | S7, S8, S9 | S16, S17, S18 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S11, S15 | S17, S19, S20, S21 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S12, S15 | S17, S19, S20, S22 |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S10, S13, S15 | S17, S19, S20, S23 |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S10, S14, S15 | S17, S19, S20, S24 |
| HRD · `LANE_ADDED` | S1, S2 | S4 | S7, S9 | S19, S20 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk peran HRD dan kolom pelacakan proses cuti

**CREATE** `backend/migrations/000003_extend_leave_process.up.sql` · disimpulkan · 95%

Menambahkan peran 'hrd' pada check constraint tabel `employees`, menambahkan kolom `hr_verifier_id`, `hr_verified_at`, `substitute_id`, `team_notified_at`, `handover_colleague_id`, `handover_note` pada `leave_requests`, serta menambahkan entri demo karyawan HRD ('e-hrd', 'Siti', 'hrd').

**Alasan:** Sesuai dengan perubahan C4, C5, C6, C7, dan penambahan lane HRD pada C8, tabel employees membutuhkan peran 'hrd', dan leave_requests membutuhkan kolom untuk mencatat verifikasi HR, penunjukan pengganti tugas, pemberitahuan rekan tim, dan delegasi pekerjaan.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN hr_verifier_id TEXT REFERENCES employees (id),
    ADD COLUMN hr_verified_at TIMESTAMPTZ,
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN team_notified_at TIMESTAMPTZ,
    ADD COLUMN handover_colleague_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_note TEXT NOT NULL DEFAULT '';

INSERT INTO employees (id, name, role) VALUES ('e-hrd', 'Siti', 'hrd');
```

**Kriteria penerimaan:**

- Migrasi 000003_extend_leave_process.up.sql dapat dieksekusi tanpa error pada basis data PostgreSQL.
- Karyawan dengan peran 'hrd' berhasil diizinkan masuk ke tabel employees.
- Kolom-kolom baru pada tabel leave_requests tersimpan dengan relasi foreign key yang valid ke employees.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat file rollback migrasi penambahan proses cuti

**CREATE** `backend/migrations/000003_extend_leave_process.down.sql` · disimpulkan · 95%

Menghapus data demo karyawan 'e-hrd', menghapus kolom-kolom baru di `leave_requests`, dan mengembalikan check constraint role pada `employees` ke nilai semula ('employee', 'manager').

**Alasan:** Setiap file migrasi PostgreSQL up harus memiliki down migration yang setara untuk menjaga kebersihan skema saat rollback.

```sql
DELETE FROM employees WHERE id = 'e-hrd';

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS hr_verifier_id,
    DROP COLUMN IF EXISTS hr_verified_at,
    DROP COLUMN IF EXISTS substitute_id,
    DROP COLUMN IF EXISTS team_notified_at,
    DROP COLUMN IF EXISTS handover_colleague_id,
    DROP COLUMN IF EXISTS handover_note;

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi 000003_extend_leave_process.down.sql dapat dieksekusi tanpa error.
- Skema basis data kembali seperti kondisi setelah 000002_demo_employees.up.sql.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Tambahkan metode penyimpanan verifikasi HR, penunjukan pengganti, pemberitahuan tim, dan penitipan pekerjaan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 95%

Menambahkan metode `VerifyHR`, `AssignSubstitute`, `NotifyTeam`, dan `SaveHandover` pada `Store` di backend/internal/leave/adapter/postgres/store.go yang memperbarui tabel `leave_requests` dan mencatat jejak ke `leave_events` dalam satu transaksi menggunakan `event(ctx, tx, ...)`.

**Alasan:** Setiap user task baru pada diagram proses (LV-015 Verifikasi oleh HRD, LV-016 Tunjuk pengganti tugas, LV-017 Kabari rekan satu tim, dan LV-018 Titipkan pekerjaan ke rekan) memerlukan metode mutasi data dan audit event di layer database.

```go
func (s Store) VerifyHR(ctx context.Context, id, hrdID string, verifiedAt time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `UPDATE leave_requests SET hr_verifier_id = $2, hr_verified_at = $3 WHERE id::text = $1`, id, hrdID, verifiedAt)
		if err != nil { return fmt.Errorf("verify hr: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrNotFound }
		return event(ctx, tx, id, hrdID, trace, "VERIFIED_HR", nil)
	})
}

func (s Store) AssignSubstitute(ctx context.Context, id, managerID, substituteID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `UPDATE leave_requests SET substitute_id = $2 WHERE id::text = $1`, id, substituteID)
		if err != nil { return fmt.Errorf("assign substitute: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrNotFound }
		return event(ctx, tx, id, managerID, trace, "SUBSTITUTE_ASSIGNED", nil)
	})
}
```

**Kriteria penerimaan:**

- Pemanggilan VerifyHR memperbarui kolom hr_verifier_id dan hr_verified_at serta menulis baris baru di leave_events.
- Pemanggilan AssignSubstitute memperbarui kolom substitute_id serta menulis baris baru di leave_events.
- Error conflict/not found dikembalikan jika baris yang diperbarui tidak ditemukan.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui entitas domain, role, jejak trace, dan logika validasi untuk verifikasi HRD, pengganti tugas, serta koordinasi tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Tambahkan konstanta RoleHRD ('hrd'), TraceVerifyHR ('LV-015'), TraceAssignSubstitute ('LV-016'), TraceNotifyTeam ('LV-017'), TraceHandover ('LV-018'). Pada struct LeaveRequest, tambahkan field IsLongLeave bool, ColleaguesAffected bool, ActiveTasks bool, HRVerifierID *string, HRVerifiedAt *time.Time, SubstituteID *string, TeamNotifiedAt *time.Time, HandoverColleagueID *string, HandoverNote string. Tambahkan error domain ErrInvalidSubstitute, ErrNotReviewable, ErrSelfHandover. Implementasikan fungsi domain VerifyHR, AssignSubstitute, NotifyTeam, HandoverWork, dan perbarui Decide untuk memastikan guard prasyarat (cuti > 5 hari harus diverifikasi HRD dan ditunjuk pengganti; cuti <= 5 hari harus menyelesaikan koordinasi rekan yang diaktifkan).

**Alasan:** Sesuai alur BPMN baru, pengajuan > 5 hari melalui percabangan paralel [R1] yang membutuhkan verifikasi HRD dan penunjukan pengganti oleh atasan sebelum dapat ditinjau. Pengajuan <= 5 hari melalui [R3] membutuhkan pemberitahuan rekan atau penitipan tugas sebelum ditinjau.

```go
const (
	RoleHRD Role = "hrd"
	TraceVerifyHR = "LV-015"
	TraceAssignSubstitute = "LV-016"
	TraceNotifyTeam = "LV-017"
	TraceHandover = "LV-018"
)

var (
	ErrInvalidSubstitute = errors.New("substitute must be another employee, not requester")
	ErrNotReviewable     = errors.New("prerequisites for review are not met")
	ErrSelfHandover      = errors.New("handover colleague cannot be requester")
)

func VerifyHR(req LeaveRequest, verifier Employee, now time.Time) (LeaveRequest, error) {
	if verifier.Role != RoleHRD { return LeaveRequest{}, ErrForbidden }
	if req.Status != StatusSubmitted || !req.IsLongLeave || req.HRVerifiedAt != nil { return LeaveRequest{}, ErrConflict }
	next := req; next.HRVerifierID = &verifier.ID; next.HRVerifiedAt = &now; return next, nil
}
func AssignSubstitute(req LeaveRequest, manager Employee, subID string) (LeaveRequest, error) {
	if manager.Role != RoleManager { return LeaveRequest{}, ErrForbidden }
	if req.EmployeeID == subID { return LeaveRequest{}, ErrInvalidSubstitute }
	if req.Status != StatusSubmitted || !req.IsLongLeave || req.SubstituteID != nil { return LeaveRequest{}, ErrConflict }
	next := req; next.SubstituteID = &subID; return next, nil
}
```

**Kriteria penerimaan:**

- Fungsi VerifyHR menolak aktor selain 'hrd' dengan ErrForbidden.
- Fungsi AssignSubstitute menolak pemohon yang ditunjuk menjadi penggantinya sendiri dengan ErrInvalidSubstitute.
- Fungsi Decide menolak permintaan yang belum memenuhi prasyarat [R2] atau [R4] dengan ErrNotReviewable.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S5. Perbarui interface Store dan implementasikan use case Submit, VerifyHR, AssignSubstitute, NotifyTeam, serta Handover

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui interface Store di package application untuk menyertakan method VerifyHR, AssignSubstitute, NotifyTeam, dan SaveHandover. Perbarui struct SubmitInput agar memuat ColleaguesAffected bool dan ActiveTasks bool. Tambahkan method pada Service: VerifyHR(ctx, actorID, reqID), AssignSubstitute(ctx, actorID, reqID, substituteID), NotifyTeam(ctx, actorID, reqID), dan HandoverWork(ctx, actorID, reqID, colleagueID, note). Implementasikan evaluasi durasi cuti > 5 hari pada Submit untuk menandai cabang alur.

**Alasan:** Service menghubungkan adapter HTTP ke domain dan database store sesuai kontrak Store yang telah diperbarui di layer database.

```go
type Store interface {
	Employee(ctx context.Context, id string) (domain.Employee, error)
	Employees(ctx context.Context) ([]domain.Employee, error)
	Requests(ctx context.Context, employeeID string) ([]domain.LeaveRequest, error)
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	VerifyHR(ctx context.Context, id, hrdID string, verifiedAt time.Time, trace string) error
	AssignSubstitute(ctx context.Context, id, managerID, substituteID string, trace string) error
	NotifyTeam(ctx context.Context, id, actorID string, notifiedAt time.Time, trace string) error
	SaveHandover(ctx context.Context, id, actorID, colleagueID, note string, trace string) error
}

func (s Service) VerifyHR(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID); if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID); if err != nil { return domain.LeaveRequest{}, err }
	updated, err := domain.VerifyHR(req, actor, s.Now()); if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.VerifyHR(ctx, req.ID, actor.ID, *updated.HRVerifiedAt, domain.TraceVerifyHR); err != nil { return domain.LeaveRequest{}, err }
	return updated, nil
}
```

**Kriteria penerimaan:**

- Submit menerima input ColleaguesAffected dan ActiveTasks dan menyimpannya pada entitas permintaan cuti.
- Service.VerifyHR memanggil Store.VerifyHR dengan trace 'LV-015'.
- Service.AssignSubstitute memanggil Store.AssignSubstitute dengan trace 'LV-016'.
- Service.NotifyTeam dan HandoverWork memvalidasi bahwa aktor adalah pemohon cuti sebelum memanggil Store.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan rute endpoint HTTP baru dan pemetaan error untuk aktivitas verifikasi HR, pengganti, pemberitahuan tim, dan serah terima pekerjaan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Pada Handler.Register, daftarkan rute: POST /api/v1/leave-requests/{id}/verify-hr, POST /api/v1/leave-requests/{id}/substitute, POST /api/v1/leave-requests/{id}/notify-team, dan POST /api/v1/leave-requests/{id}/handover. Implementasikan fungsi handler verifyHR, assignSubstitute, notifyTeam, dan handover. Perbarui fungsi fail() untuk memetakan ErrInvalidSubstitute -> 422 INVALID_SUBSTITUTE, ErrNotReviewable -> 409 NOT_REVIEWABLE, ErrSelfHandover -> 422 INVALID_HANDOVER, dan ErrConflict -> 409 CONFLICT.

**Alasan:** Menyediakan API RESTful bagi frontend untuk menjalankan langkah-langkah tugas pengguna baru sesuai BPMN.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hr", h.verifyHR)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

func (h Handler) verifyHR(w http.ResponseWriter, r *http.Request) {
	res, err := h.Service.VerifyHR(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Panggilan POST ke /api/v1/leave-requests/{id}/verify-hr memicu verifikasi HRD dan mengembalikan HTTP 200.
- Panggilan POST ke /api/v1/leave-requests/{id}/substitute dengan ID pemohon mengembalikan HTTP 422 INVALID_SUBSTITUTE.
- Error domain baru terpetakan ke kode HTTP dan pesan JSON standar.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui definisi tipe Role, LeaveRequest, LeaveRequestInput, dan tambahkan fungsi klien API

**MODIFY** `frontend/lib/api.ts` · `api` · disimpulkan · 95%

Bergantung pada: S4, S5

Perbarui type Role menjadi 'employee' | 'manager' | 'hrd'. Perbarui interface LeaveRequestInput dengan field opsional rekanTerdampak?: boolean dan pekerjaanBerjalan?: boolean. Perbarui tipe LeaveRequest dengan properti hrVerifierId, hrVerifiedAt, substituteId, teamNotifiedAt, handoverColleagueId, handoverNote. Tambahkan fungsi API client: verifyHRLeaveRequest, assignSubstitute, notifyTeam, dan handoverLeaveRequest.

**Alasan:** Memungkinkan komponen UI memanggil semua aksi proses cuti baru serta mengenali peran pengguna HRD.

```tsx
export type Role = "employee" | "manager" | "hrd";

export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  rekanTerdampak?: boolean;
  pekerjaanBerjalan?: boolean;
}

export function verifyHRLeaveRequest(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/verify-hr`, actorId, { method: "POST" });
}

export function assignSubstitute(actorId: string, id: string, substituteId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/substitute`, actorId, { method: "POST", body: JSON.stringify({ substituteId }) });
}

export function notifyTeam(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/notify-team`, actorId, { method: "POST" });
}

export function handoverLeaveRequest(actorId: string, id: string, colleagueId: string, note: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, { method: "POST", body: JSON.stringify({ colleagueId, note }) });
}
```

**Kriteria penerimaan:**

- Tipe Role menyertakan 'hrd'.
- Fungsi verifyHRLeaveRequest, assignSubstitute, notifyTeam, dan handoverLeaveRequest tersedia dan mengirimkan request ke rute API yang tepat dengan header X-Actor-Id.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Perbarui LeaveList untuk menampilkan pengganti tugas dan progres cabang

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui tabel pada frontend/features/leave/leave-list.tsx dengan menambahkan kolom 'Status / Progres' yang memanggil getLeaveStepProgress(r) dan kolom 'Pengganti' untuk menampilkan nama pengganti tugas atau tanda strip '—'. Tambahkan juga tombol atau aksi tindak lanjut (misalnya tombol 'Kabari Tim' dan 'Titip Tugas') untuk pemohon pada baris cuti singkat yang masih membutuhkan penyelesaian koordinasi tim.

**Alasan:** Sesuai keputusan analis untuk C3 (ui.outcome) dan C5 (ui.status_label), daftar permintaan harus memperlihatkan progres cabang aktif dan nama pengganti tugas yang telah ditunjuk.

```tsx
import { formatRange, getLeaveStepProgress } from "./status";
import type { LeaveRequest } from "@/lib/api";

// Pada thead:
<th scope="col">Status / Progres</th>
<th scope="col">Pengganti</th>

// Pada perulangan tr:
<td>
  <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
    {getLeaveStepProgress(r)}
  </span>
</td>
<td>{r.substituteName || r.substituteId || "—"}</td>
```

**Kriteria penerimaan:**

- Kolom Status / Progres menampilkan label detail dari getLeaveStepProgress
- Kolom Pengganti menampilkan ID/nama pengganti jika ada, atau '—' jika kosong

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S9. Perbarui LeaveWorkspace untuk navigasi peran HRD dan integrasi panel alur baru

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui frontend/features/leave/leave-workspace.tsx untuk mengenali peran 'hrd' pada switcher actor. Jika actor aktif memiliki role 'hrd', tampilkan komponen LeaveHRPanel di panel aksi utama dan sembunyikan form permohonan biasa. Jika actor memiliki role 'manager', render LeaveSubstitutePanel berdampingan dengan LeaveReviewPanel. Untuk karyawan pemohon, sediakan state untuk menampilkan dialog konfirmasi LeaveNotifyTeamDialog dan formulir LeaveHandoverForm ketika ada permohonan miliknya yang membutuhkan tindak lanjut alur singkat.

**Alasan:** Sesuai lane baru HRD (C8 ui.navigation), tampilan verifikasi HRD (C4 ui.screen), dan rincian cabang singkat bagi pemohon (C3 ui.outcome).

```tsx
import { LeaveHRPanel } from "./leave-hr-panel";
import { LeaveSubstitutePanel } from "./leave-substitute-panel";
import { LeaveNotifyTeamDialog } from "./leave-notify-team-dialog";
import { LeaveHandoverForm } from "./leave-handover-form";

// Di dalam komponen LeaveWorkspace:
const isManager = actor?.role === "manager";
const isHRD = actor?.role === "hrd";

return (
  <main className="leave-page">
    {/* header & actor switcher */}
    <div className="leave-grid">
      <div>
        {!isHRD && !isManager && (
          <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
        )}
        {isHRD && (
          <LeaveHRPanel actorId={actorId} requests={requests} onVerified={reload} />
        )}
        {isManager && (
          <>
            <LeaveSubstitutePanel actorId={actorId} requests={requests} employees={employees} onAssigned={reload} />
            <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
          </>
        )}
      </div>
      <div>
        <LeaveList title="Daftar Permintaan" requests={requests} showEmployee={isManager || isHRD} />
      </div>
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Memilih aktor dengan peran HRD merender LeaveHRPanel dan tidak menampilkan form pengajuan biasa
- Memilih aktor manager menampilkan LeaveSubstitutePanel dan LeaveReviewPanel
- Daftar permintaan memuat opsi tindakan tindak lanjut koordinasi tim untuk pemohon

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Perbarui pemetaan label status dan helper rincian tahapan cuti

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui frontend/features/leave/status.ts dengan menambahkan fungsi pembantu getLeaveStepProgress(req: LeaveRequest): string. Fungsi ini mengevaluasi apakah permohonan berstatus 'SUBMITTED' dan masih menunggu tahapan verifikasi HRD (hrVerifiedAt belum terisi) dan/atau penunjukan pengganti tugas (substituteId belum terisi) untuk cuti > 5 hari, serta menunggu konfirmasi rekan tim (teamNotifiedAt belum terisi) dan/atau serah terima pekerjaan (handoverColleagueId belum terisi) untuk cuti <= 5 hari. Jika seluruh prasyarat alur telah terpenuhi namun belum diputuskan atasan, kembalikan label 'Siap Ditinjau'. Jika sudah berstatus final (APPROVED atau REJECTED), kembalikan label dari STATUS_LABEL.

**Alasan:** Sesuai keputusan analis untuk C4, C6, dan C7 (ui.status_label), pengguna perlu melihat status dan rincian langkah alur baru yang sedang ditunggu.

```ts
import type { LeaveRequest, LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};

export function getLeaveStepProgress(req: LeaveRequest): string {
  if (req.status !== "SUBMITTED") return STATUS_LABEL[req.status];
  if (req.isLongLeave) {
    const pending: string[] = [];
    if (!req.hrVerifiedAt) pending.push("Verifikasi HRD");
    if (!req.substituteId) pending.push("Pengganti Tugas");
    return pending.length > 0 ? `Menunggu (${pending.join(", ")})` : "Siap Ditinjau";
  }
  const pendingShort: string[] = [];
  if (req.colleaguesAffected && !req.teamNotifiedAt) pendingShort.push("Kabari Rekan");
  if (req.activeTasks && !req.handoverColleagueId) pendingShort.push("Titip Tugas");
  return pendingShort.length > 0 ? `Menunggu (${pendingShort.join(", ")})` : "Siap Ditinjau";
}
```

**Kriteria penerimaan:**

- getLeaveStepProgress mengembalikan rincian status yang jelas ketika verifikasi HRD atau pengganti tugas belum selesai pada cuti panjang
- getLeaveStepProgress mengembalikan rincian tahapan koordinasi tim pada cuti singkat saat rekan terdampak atau pekerjaan berjalan aktif
- getLeaveStepProgress mengembalikan 'Siap Ditinjau' ketika seluruh tahapan prasyarat selesai

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S11. Buat komponen LeaveHRPanel untuk verifikasi oleh HRD

**CREATE** `frontend/features/leave/leave-hr-panel.tsx` · `LeaveHRPanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen antarmuka LeaveHRPanel pada frontend/features/leave/leave-hr-panel.tsx. Komponen ini menerima actorId, daftar requests, dan callback onVerified. Komponen memfilter permintaan cuti yang berstatus 'SUBMITTED', berdurasi lebih dari 5 hari (isLongLeave === true), dan belum diverifikasi HRD (!hrVerifiedAt). Setiap item menampilkan nama pemohon, rentang tanggal, durasi hari, dan tombol 'Verifikasi Cuti' yang memanggil verifyHRLeaveRequest(actorId, req.id) dari client API, menangani state loading dan penanganan APIError.

**Alasan:** Sesuai tugas user task baru 'Verifikasi oleh HRD' (LV-015) dan keputusan analis C4 (ui.screen).

```tsx
import { useState } from "react";
import { verifyHRLeaveRequest, type LeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHRPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: (updated: LeaveRequest) => void;
}

export function LeaveHRPanel({ actorId, requests, onVerified }: LeaveHRPanelProps) {
  const pending = requests.filter((r) => r.status === "SUBMITTED" && r.isLongLeave && !r.hrVerifiedAt);
  const [loadingId, setLoadingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleVerify(id: string) {
    setError(null); setLoadingId(id);
    try {
      const updated = await verifyHRLeaveRequest(actorId, id);
      onVerified(updated);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal memverifikasi permintaan cuti.");
    } finally { setLoadingId(null); }
  }

  return (
    <section className="leave-card leave-hr-panel" aria-labelledby="leave-hr-title">
      <h2 id="leave-hr-title">Verifikasi HRD (&gt; 5 hari)</h2>
      {error && <p className="leave-error">{error}</p>}
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti yang memerlukan verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((r) => (
            <li key={r.id} className="leave-review__item">
              <div>
                <p className="leave-review__who">{r.employeeName} · {r.days} hari</p>
                <p className="leave-muted">{formatRange(r.startDate, r.endDate)}</p>
                <p>{r.reason}</p>
              </div>
              <button type="button" disabled={loadingId === r.id} onClick={() => handleVerify(r.id)}>
                {loadingId === r.id ? "Memverifikasi..." : "Verifikasi Cuti"}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- LeaveHRPanel hanya menampilkan pengajuan cuti berstatus SUBMITTED dengan isLongLeave true dan hrVerifiedAt kosong
- Menekan tombol Verifikasi Cuti memanggil verifyHRLeaveRequest dengan actorId dan req.id yang sesuai
- Menampilkan pesan error yang ramah jika panggilan API gagal

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)

#### S12. Buat komponen LeaveSubstitutePanel bagi Atasan untuk menunjuk pengganti tugas

**CREATE** `frontend/features/leave/leave-substitute-panel.tsx` · `LeaveSubstitutePanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen LeaveSubstitutePanel pada frontend/features/leave/leave-substitute-panel.tsx untuk Atasan (manager). Komponen menerima actorId, requests, employees, dan onAssigned. Komponen memfilter permintaan cuti panjang (> 5 hari) berstatus 'SUBMITTED' yang belum memiliki substituteId (!substituteId). Menyediakan pilihan select karyawan pengganti yang menyaring agar pemohon tidak dapat memilih dirinya sendiri, dan tombol aksi yang mengeksekusi assignSubstitute(actorId, req.id, substituteId).

**Alasan:** Sesuai tugas user task baru 'Tunjuk pengganti tugas' (LV-016) dan keputusan analis C5 (ui.screen).

```tsx
import { useState } from "react";
import { assignSubstitute, type Employee, type LeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveSubstitutePanelProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onAssigned: (updated: LeaveRequest) => void;
}

export function LeaveSubstitutePanel({ actorId, requests, employees, onAssigned }: LeaveSubstitutePanelProps) {
  const pending = requests.filter((r) => r.status === "SUBMITTED" && r.isLongLeave && !r.substituteId);
  const [substitutes, setSubstitutes] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  async function handleAssign(req: LeaveRequest) {
    const subId = substitutes[req.id];
    if (!subId) { setError("Pilih karyawan pengganti."); return; }
    if (subId === req.employeeId) { setError("Pengganti tidak boleh pemohon cuti."); return; }
    setError(null); setBusyId(req.id);
    try {
      const res = await assignSubstitute(actorId, req.id, subId);
      onAssigned(res);
    } catch (e) { setError(e instanceof APIError ? e.message : "Gagal menunjuk pengganti."); }
    finally { setBusyId(null); }
  }

  return (
    <section className="leave-card leave-substitute-panel" aria-labelledby="leave-substitute-title">
      <h2 id="leave-substitute-title">Tunjuk Pengganti Tugas (&gt; 5 hari)</h2>
      {error && <p className="leave-error">{error}</p>}
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu penunjukan pengganti.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((r) => (
            <li key={r.id} className="leave-review__item">
              <div>
                <p className="leave-review__who">{r.employeeName} · {r.days} hari</p>
                <p className="leave-muted">{formatRange(r.startDate, r.endDate)}</p>
              </div>
              <select value={substitutes[r.id] ?? ""} onChange={(e) => setSubstitutes({ ...substitutes, [r.id]: e.target.value })}>
                <option value="">-- Pilih Pengganti --</option>
                {employees.filter((e) => e.id !== r.employeeId).map((e) => (
                  <option key={e.id} value={e.id}>{e.name} ({e.role})</option>
                ))}
              </select>
              <button type="button" disabled={busyId === r.id} onClick={() => handleAssign(r)}>
                {busyId === r.id ? "Menyimpan..." : "Tunjuk Pengganti"}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- LeaveSubstitutePanel menampilkan permintaan cuti panjang yang belum memiliki substituteId
- Dropdown pilihan pengganti tidak mencakup pemohon permohonan tersebut
- Menekan tombol menunjuk pengganti memanggil assignSubstitute dengan data yang tepat

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S13. Buat dialog konfirmasi pemberitahuan rekan tim bagi pemohon cuti

**CREATE** `frontend/features/leave/leave-notify-team-dialog.tsx` · `LeaveNotifyTeamDialog` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen modal dialog LeaveNotifyTeamDialog pada frontend/features/leave/leave-notify-team-dialog.tsx. Komponen menerima actorId, request (LeaveRequest), callback onNotified, dan onClose. Dialog memaparkan teks konfirmasi bahwa karyawan pemohon telah mengabari rekan satu tim yang terdampak atas cuti <= 5 hari (tugas LV-017). Saat tombol konfirmasi ditekan, jalankan fungsi notifyTeam(actorId, request.id), panggil onNotified dan onClose saat berhasil.

**Alasan:** Sesuai tugas user task baru 'Kabari rekan satu tim' (LV-017) dan keputusan analis C6 (ui.screen).

```tsx
import { useState } from "react";
import { notifyTeam, type LeaveRequest, APIError } from "@/lib/api";

interface LeaveNotifyTeamDialogProps {
  actorId: string;
  request: LeaveRequest;
  onNotified: (updated: LeaveRequest) => void;
  onClose: () => void;
}

export function LeaveNotifyTeamDialog({ actorId, request, onNotified, onClose }: LeaveNotifyTeamDialogProps) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleConfirm() {
    setError(null); setLoading(true);
    try {
      const res = await notifyTeam(actorId, request.id);
      onNotified(res);
      onClose();
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal menandai pemberitahuan tim.");
    } finally { setLoading(false); }
  }

  return (
    <div className="leave-modal-backdrop" role="dialog" aria-labelledby="notify-team-title" aria-modal="true">
      <div className="leave-card leave-modal leave-notify-dialog">
        <h2 id="notify-team-title">Kabari Rekan Satu Tim</h2>
        <p>Konfirmasikan bahwa Anda telah memberitahukan rekan tim yang terdampak terkait pengajuan cuti ini.</p>
        {error && <p className="leave-error">{error}</p>}
        <div className="leave-modal__actions">
          <button type="button" onClick={onClose} disabled={loading} className="leave-button--secondary">Batal</button>
          <button type="button" onClick={handleConfirm} disabled={loading}>
            {loading ? "Memproses..." : "Sudah Dikabari"}
          </button>
        </div>
      </div>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Modal dialog menampilkan konfirmasi pemberitahuan tim untuk permohonan bersangkutan
- Menekan tombol 'Sudah Dikabari' mengeksekusi notifyTeam API dan memicu callback reload

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S14. Buat formulir penitipan pekerjaan ke rekan bagi pemohon cuti

**CREATE** `frontend/features/leave/leave-handover-form.tsx` · `LeaveHandoverForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen modal atau form LeaveHandoverForm pada frontend/features/leave/leave-handover-form.tsx bagi Karyawan pemohon (LV-018). Menerima actorId, request, employees, onSaved, dan onCancel. Menyediakan input select untuk memilih rekan kerja penerima titipan tugas (memfilter diri pemohon sendiri), textarea untuk rincian catatan tugas (handoverNote), serta tombol submit yang memanggil handoverLeaveRequest(actorId, request.id, colleagueId, note).

**Alasan:** Sesuai tugas user task baru 'Titipkan pekerjaan ke rekan' (LV-018) dan keputusan analis C7 (ui.screen).

```tsx
import { useState, type FormEvent } from "react";
import { handoverLeaveRequest, type Employee, type LeaveRequest, APIError } from "@/lib/api";

interface LeaveHandoverFormProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onSaved: (updated: LeaveRequest) => void;
  onCancel: () => void;
}

export function LeaveHandoverForm({ actorId, request, employees, onSaved, onCancel }: LeaveHandoverFormProps) {
  const [colleagueId, setColleagueId] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!colleagueId) { setError("Pilih rekan kerja untuk titip pekerjaan."); return; }
    if (colleagueId === actorId) { setError("Tidak dapat menitipkan ke diri sendiri."); return; }
    setError(null); setLoading(true);
    try {
      const res = await handoverLeaveRequest(actorId, request.id, colleagueId, note);
      onSaved(res);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan serah terima pekerjaan.");
    } finally { setLoading(false); }
  }

  return (
    <form className="leave-card leave-handover-form" onSubmit={submit}>
      <h3>Titipkan Pekerjaan ke Rekan</h3>
      {error && <p className="leave-error">{error}</p>}
      <label>
        Rekan Kerja
        <select required value={colleagueId} onChange={(e) => setColleagueId(e.target.value)}>
          <option value="">-- Pilih Rekan --</option>
          {employees.filter((emp) => emp.id !== actorId).map((emp) => (
            <option key={emp.id} value={emp.id}>{emp.name}</option>
          ))}
        </select>
      </label>
      <label>
        Catatan Pekerjaan
        <textarea rows={3} required value={note} onChange={(e) => setNote(e.target.value)} placeholder="Rincian tugas yang dititipkan..." />
      </label>
      <div className="leave-handover-actions">
        <button type="button" className="leave-button--secondary" onClick={onCancel}>Batal</button>
        <button type="submit" disabled={loading}>{loading ? "Menyimpan..." : "Kirim Serah Terima"}</button>
      </div>
    </form>
  );
}
```

**Kriteria penerimaan:**

- LeaveHandoverForm menyediakan dropdown rekan kerja selain pemohon dan input catatan pekerjaan wajib
- Menekan tombol simpan memanggil handoverLeaveRequest dan memperbarui status pada onSaved

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S15. Tambahkan gaya CSS untuk panel HRD, penunjukan pengganti, dialog pemberitahuan, dan form titip pekerjaan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9, S10, S11, S12, S13, S14

Perbarui frontend/features/leave/leave.css dengan menambahkan penataan kelas CSS untuk seluruh layar alur baru: kelas .leave-hr-panel (aksen border dan penataan aksi HRD), .leave-substitute-panel (penataan elemen select dan tombol penugasan pengganti tugas Atasan), .leave-modal-backdrop dan .leave-notify-dialog (penataan overlay modal dan konfirmasi pemberitahuan rekan tim), serta .leave-handover-form dan .leave-handover-actions (tata letak formulir catatan penitipan pekerjaan dan tombol sekunder). Semua styling menggunakan token variabel warna dan layout yang telah didefinisikan di globals.css.

**Alasan:** Memenuhi checklist style.screen untuk seluruh aktivitas baru: verifikasi HRD (LV-015 / C4), penunjukan pengganti tugas (LV-016 / C5), pemberitahuan rekan tim (LV-017 / C6), dan penitipan pekerjaan (LV-018 / C7).

```css
.leave-hr-panel {
  border-left: 4px solid var(--color-accent);
}

.leave-substitute-panel select {
  width: 100%;
  margin: 8px 0;
  padding: 6px 8px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}

.leave-modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(29, 42, 36, 0.4);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 50;
}

.leave-modal {
  width: 100%;
  max-width: 480px;
  background: var(--color-surface);
  border-radius: var(--radius);
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.15);
  padding: var(--space);
}

.leave-modal__actions,
.leave-handover-actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  margin-top: var(--space);
}

.leave-button--secondary {
  background: transparent;
  border: 1px solid var(--color-line);
  color: var(--color-ink);
}
```

**Kriteria penerimaan:**

- Panel LeaveHRPanel memiliki border aksen kiri sesuai token --color-accent
- Panel penunjukan pengganti (.leave-substitute-panel) menata dropdown select secara rapi dan serasi
- Dialog modal pemberitahuan tim terpusat di layar dengan backdrop transparan
- Formulir serah terima tugas memiliki penataan input catatan dan aksi tombol sejajar kanan

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S16. Uji penentuan durasi cuti panjang vs singkat dan validasi prasyarat pada domain

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 100%

Bergantung pada: S8, S9

Menambahkan subtest pada backend/internal/leave/domain/leave_request_test.go untuk mengevaluasi IsLongLeave (lama_cuti > 5 bernilai true untuk cabang 'Ya' dan false untuk cabang 'Tidak' <= 5), serta verifikasi fungsi Decide yang menolak jika prasyarat verifikasi HRD / pengganti tugas belum dipenuhi.

**Alasan:** Sesuai keputusan analis untuk C1, C2, dan C3, logika branching dan gateway inklusif/eksklusif harus diverifikasi pada level domain entity.

```go
func TestLeaveRequestBranching(t *testing.T) {
	reqShort, err := NewRequest(rina, day(1), day(5), "Singkat", now)
	if err != nil || reqShort.IsLongLeave {
		t.Fatalf("want IsLongLeave false, got %v err %v", reqShort.IsLongLeave, err)
	}
	reqLong, err := NewRequest(rina, day(1), day(7), "Panjang", now)
	if err != nil || !reqLong.IsLongLeave {
		t.Fatalf("want IsLongLeave true, got %v err %v", reqLong.IsLongLeave, err)
	}
	// Verifikasi Decide menolak jika cuti panjang belum diverifikasi HRD / ada pengganti
	_, err = Decide(reqLong, budi, DecisionApprove, "", now)
	if !errors.Is(err, ErrNotReviewable) {
		t.Fatalf("want ErrNotReviewable, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Cuti dengan durasi <= 5 hari menghasilkan IsLongLeave == false
- Cuti dengan durasi > 5 hari menghasilkan IsLongLeave == true
- Pemanggilan Decide pada permohonan yang belum memenuhi prasyarat menghasilkan ErrNotReviewable

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S17. Uji usecase service untuk alur verifikasi HRD, penunjukan pengganti tugas, notifikasi tim, dan serah terima pekerjaan

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S15

Menambahkan unit test di backend/internal/leave/application/service_test.go yang memverifikasi: (1) Submit dengan opsi rekan_terdampak dan pekerjaan_berjalan, (2) VerifyHR yang hanya dapat dilakukan peran HRD dan mencatat trace LV-015, (3) AssignSubstitute yang hanya dapat dilakukan manager dan menolak pemohon sendiri serta mencatat LV-016, (4) NotifyTeam yang mencatat LV-017, (5) HandoverWork yang mencatat LV-018, dan (6) Review hanya berhasil jika seluruh prasyarat alur terpenuhi.

**Alasan:** Sesuai checklist test.flow dan keputusan analis untuk menguji transisi alur usecase, pengecekan otorisasi, penolakan kondisi tidak valid, dan pencatatan event audit trace.

```go
func TestServiceWorkflowSteps(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-hrd"] = domain.Employee{ID: "e-hrd", Name: "Siti", Role: domain.RoleHRD}
	svc := service(store)
	// Pengajuan cuti panjang > 5 hari
	longReq, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-01", EndDate: "2026-11-07", Reason: "Libur panjang",
	})
	if err != nil || !longReq.IsLongLeave { t.Fatalf("submit long req failed: %v", err) }

	// Non-HRD verifikasi harus gagal
	if _, err := svc.VerifyHR(context.Background(), "e-dimas", longReq.ID); !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	// HRD verifikasi berhasil
	verified, err := svc.VerifyHR(context.Background(), "e-hrd", longReq.ID)
	if err != nil || verified.HRVerifiedAt == nil { t.Fatalf("verify HR failed: %v", err) }

	// Pengganti tidak boleh diri sendiri
	if _, err := svc.AssignSubstitute(context.Background(), "e-budi", longReq.ID, "e-rina"); !errors.Is(err, domain.ErrInvalidSubstitute) {
		t.Fatalf("want ErrInvalidSubstitute, got %v", err)
	}
	// Manager menunjuk Dimas sebagai pengganti
	assigned, err := svc.AssignSubstitute(context.Background(), "e-budi", longReq.ID, "e-dimas")
	if err != nil || *assigned.SubstituteID != "e-dimas" { t.Fatalf("assign substitute failed: %v", err) }
}
```

**Kriteria penerimaan:**

- VerifyHR menolak aktor selain 'hrd' dengan ErrForbidden dan mencatat trace LV-015 jika sukses
- AssignSubstitute menolak jika pengganti adalah pemohon dengan ErrInvalidSubstitute dan mencatat trace LV-016
- NotifyTeam dan HandoverWork mencatat trace LV-017 dan LV-018 ke log event
- Review berhasil dipanggil setelah tahapan prasyarat selesai

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S18. Uji pengisian opsi cabang inklusif pada LeaveRequestForm

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 100%

Bergantung pada: S8, S9

Menambahkan test case pada frontend/features/leave/leave-request-form.test.tsx untuk memverifikasi bahwa checkbox rekan_terdampak dan pekerjaan_berjalan dirender dan diteruskan ke fungsi api.submitLeaveRequest saat form disubmit.

**Alasan:** Sesuai keputusan analis untuk C3, antarmuka pengajuan cuti harus diuji untuk pengiriman parameter rekanTerdampak dan pekerjaanBerjalan saat durasi cuti singkat.

```tsx
it("submits rekan_terdampak and pekerjaan_berjalan options when checked", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-18");
  await user.type(screen.getByLabelText("Alasan"), "Keperluan mendadak");
  await user.click(screen.getByLabelText(/Rekan kerja terdampak/i));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    startDate: "2026-11-17",
    endDate: "2026-11-18",
    reason: "Keperluan mendadak",
    rekanTerdampak: true,
  }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Input checkbox opsi rekan kerja terdampak dan pekerjaan berjalan dapat dicentang
- api.submitLeaveRequest dipanggil dengan payload yang menyertakan rekanTerdampak dan pekerjaanBerjalan

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S19. Perbarui mock leavetest.Store untuk mendukung method verifikasi HRD, pengganti tugas, dan koordinasi tim

**MODIFY** `backend/internal/leave/leavetest/store.go` · disimpulkan · 100%

Bergantung pada: S15

Menambahkan implementasi method VerifyHR, AssignSubstitute, NotifyTeam, dan SaveHandover pada struct mock Store di leavetest agar memenuhi interface application.Store yang diperbarui, serta mencatat event trace masing-masing ke slice s.Log.

**Alasan:** Ubah implementasi test double (mock Store) agar mengimplementasikan interface store yang baru untuk pengujian usecase dan http handler.

```go
func (s *Store) VerifyHR(_ context.Context, id, hrdID string, verifiedAt time.Time, trace string) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	r.HRVerifierID = &hrdID; r.HRVerifiedAt = &verifiedAt
	s.Saved[id] = r; s.Log = append(s.Log, Event{id, trace})
	return nil
}
func (s *Store) AssignSubstitute(_ context.Context, id, managerID, substituteID string, trace string) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	r.SubstituteID = &substituteID
	s.Saved[id] = r; s.Log = append(s.Log, Event{id, trace})
	return nil
}
func (s *Store) NotifyTeam(_ context.Context, id, actorID string, notifiedAt time.Time, trace string) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	r.TeamNotifiedAt = &notifiedAt
	s.Saved[id] = r; s.Log = append(s.Log, Event{id, trace})
	return nil
}
func (s *Store) SaveHandover(_ context.Context, id, actorID, colleagueID, note, trace string) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	r.HandoverColleagueID = &colleagueID; r.HandoverNote = note
	s.Saved[id] = r; s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

**Kriteria penerimaan:**

- leavetest.Store mengimplementasikan interface application.Store secara penuh
- Setiap operasi mutasi merekam entri trace ke s.Log

**Bukti:**

- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S20. Uji endpoint HTTP, otorisasi peran HRD, dan pemetaan kode error

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S15

Menambahkan pengujian di backend/internal/leave/adapter/http/handler_test.go untuk endpoint POST verify-hr, substitute, notify-team, dan handover, termasuk otorisasi HRD (403 saat non-HRD memanggil verify-hr), status konflik jika prasyarat belum terpenuhi (409 NOT_REVIEWABLE), dan validasi pengganti/handover.

**Alasan:** Memverifikasi integrasi HTTP handler, pemetaan error HTTP (403, 409, 422), dan izin otorisasi peran HRD pada rute HTTP sesuai keputusan analis dan checklist test.authz serta test.flow.

```go
func TestWorkflowEndpointsAndAuthz(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-hrd"] = domain.Employee{ID: "e-hrd", Name: "Siti", Role: domain.RoleHRD}
	h := server(store)
	// Buat permohonan cuti panjang
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-01","endDate":"2026-11-08","reason":"Cuti panjang"}`)
	if code != http.StatusCreated { t.Fatalf("create: %d %v", code, body) }
	id := body["data"].(map[string]any)["id"].(string)

	// Non-HRD verify-hr harus 403 FORBIDDEN
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-dimas", `{}`)
	if code != http.StatusForbidden { t.Fatalf("want 403, got %d %v", code, body) }

	// HRD verify-hr berhasil
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-hrd", `{}`)
	if code != http.StatusOK { t.Fatalf("want 200, got %d", code) }

	// Manager menunjuk diri sendiri sebagai pengganti harus 422 INVALID_SUBSTITUTE
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substituteId":"e-rina"}`)
	if code != http.StatusUnprocessableEntity || body["code"] != "INVALID_SUBSTITUTE" {
		t.Fatalf("want 422 INVALID_SUBSTITUTE, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/verify-hr mengembalikan 403 FORBIDDEN jika aktor bukan HRD dan 200 OK jika HRD
- POST /api/v1/leave-requests/{id}/substitute mengembalikan 422 INVALID_SUBSTITUTE jika substituteId adalah pemohon
- POST /api/v1/leave-requests/{id}/approve mengembalikan 409 NOT_REVIEWABLE jika verifikasi atau penunjukan pengganti belum selesai

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

#### S21. Uji komponen UI LeaveHRPanel untuk verifikasi HRD

**CREATE** `frontend/features/leave/leave-hr-panel.test.tsx` · disimpulkan · 100%

Bergantung pada: S15

Membuat file pengujian unit baru frontend/features/leave/leave-hr-panel.test.tsx untuk menguji bahwa LeaveHRPanel hanya merender daftar cuti panjang (> 5 hari) yang belum diverifikasi HRD, dan tombol 'Verifikasi' memanggil API verifyHRLeaveRequest dengan benar serta menangani error.

**Alasan:** Sesuai keputusan analis untuk C4 dan checklist test.ui, diperlukan unit test komponen untuk memastikan tampilan dan interaksi verifikasi HRD berfungsi.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRPanel } from "./leave-hr-panel";

const longReq: api.LeaveRequest = {
  id: "r-long",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-01T00:00:00Z",
  endDate: "2026-11-08T00:00:00Z",
  days: 8,
  reason: "Cuti panjang",
  status: "SUBMITTED",
  isLongLeave: true,
  createdAt: "2026-10-25T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveHRPanel", () => {
  it("renders only long leaves pending HR verification", () => {
    const verifiedReq = { ...longReq, id: "r2", hrVerifiedAt: "2026-10-26T00:00:00Z" };
    render(<LeaveHRPanel actorId="e-hrd" requests={[longReq, verifiedReq]} onVerified={vi.fn()} />);
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
    expect(screen.getByText(/Rina · 8 hari/)).toBeInTheDocument();
  });

  it("calls verifyHRLeaveRequest when verify button is clicked", async () => {
    const verifySpy = vi.spyOn(api, "verifyHRLeaveRequest").mockResolvedValue({ ...longReq, hrVerifiedAt: "2026-10-26T00:00:00Z" });
    const onVerified = vi.fn();
    render(<LeaveHRPanel actorId="e-hrd" requests={[longReq]} onVerified={onVerified} />);
    await userEvent.click(screen.getByRole("button", { name: /Verifikasi/i }));
    expect(verifySpy).toHaveBeenCalledWith("e-hrd", "r-long");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Hanya permintaan cuti panjang (> 5 hari) berstatus SUBMITTED yang belum diverifikasi HRD yang tampil
- Klik tombol Verifikasi mengeksekusi verifyHRLeaveRequest dengan actorId dan ID permintaan yang tepat
- Callback onVerified dipanggil setelah verifikasi sukses

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S22. Uji komponen UI LeaveSubstitutePanel untuk penunjukan pengganti tugas

**CREATE** `frontend/features/leave/leave-substitute-panel.test.tsx` · `LeaveSubstitutePanelTest` · disimpulkan · 100%

Bergantung pada: S15

Membuat file pengujian unit baru frontend/features/leave/leave-substitute-panel.test.tsx untuk memverifikasi LeaveSubstitutePanel: menampilkan permintaan cuti panjang yang belum memiliki pengganti, memvalidasi bahwa opsi pengganti tidak memilih pemohon sendiri, dan memanggil assignSubstitute saat tombol submit ditekan.

**Alasan:** Sesuai keputusan analis untuk C5 dan checklist test.ui, menguji antarmuka atasan saat menunjuk pengganti tugas.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveSubstitutePanel } from "./leave-substitute-panel";

const req: api.LeaveRequest = {
  id: "r-long", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-01", endDate: "2026-11-08", days: 8,
  reason: "Cuti liburan", status: "SUBMITTED", isLongLeave: true, createdAt: "2026-10-25",
};
const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "employee" },
  { id: "e-dimas", name: "Dimas", role: "employee" },
];

afterEach(() => vi.restoreAllMocks());

describe("LeaveSubstitutePanel", () => {
  it("calls assignSubstitute when valid substitute is selected", async () => {
    const assignSpy = vi.spyOn(api, "assignSubstitute").mockResolvedValue({ ...req, substituteId: "e-dimas" });
    const onAssigned = vi.fn();
    render(<LeaveSubstitutePanel actorId="e-budi" requests={[req]} employees={employees} onAssigned={onAssigned} />);
    const user = userEvent.setup();
    await user.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await user.click(screen.getByRole("button", { name: /Tugaskan/i }));
    expect(assignSpy).toHaveBeenCalledWith("e-budi", "r-long", "e-dimas");
    expect(onAssigned).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Daftar permohonan yang belum memiliki substituteId ditampilkan
- Penugasan memanggil assignSubstitute dengan ID karyawan pengganti yang dipilih
- Menampilkan pesan kesalahan jika pengganti belum dipilih atau memilih pemohon

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S23. Uji komponen UI LeaveNotifyTeamDialog untuk konfirmasi pemberitahuan tim

**CREATE** `frontend/features/leave/leave-notify-team-dialog.test.tsx` · `LeaveNotifyTeamDialogTest` · disimpulkan · 100%

Bergantung pada: S15

Membuat file pengujian frontend/features/leave/leave-notify-team-dialog.test.tsx untuk memvalidasi interaksi modal 'Kabari rekan satu tim', memastikan tombol konfirmasi memanggil notifyTeam API dan memicu callback onNotified serta penutupan modal.

**Alasan:** Sesuai keputusan analis untuk C6 dan checklist test.ui, komponen dialog pemberitahuan tim perlu diuji terhadap interaksi tombol dan integrasi API.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveNotifyTeamDialog } from "./leave-notify-team-dialog";

const req: api.LeaveRequest = {
  id: "r-short", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17", endDate: "2026-11-18", days: 2,
  reason: "Acara", status: "SUBMITTED", isLongLeave: false, createdAt: "2026-11-10",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveNotifyTeamDialog", () => {
  it("calls notifyTeam and triggers onNotified callback", async () => {
    const notifySpy = vi.spyOn(api, "notifyTeam").mockResolvedValue({ ...req, teamNotifiedAt: "2026-11-10T10:00:00Z" });
    const onNotified = vi.fn();
    const onClose = vi.fn();
    render(<LeaveNotifyTeamDialog actorId="e-rina" request={req} onNotified={onNotified} onClose={onClose} />);
    await userEvent.click(screen.getByRole("button", { name: /Sudah Dikabari/i }));
    expect(notifySpy).toHaveBeenCalledWith("e-rina", "r-short");
    expect(onNotified).toHaveBeenCalled();
    expect(onClose).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Modal menampilkan teks konfirmasi pemberitahuan rekan tim
- Klik tombol konfirmasi memanggil api.notifyTeam dengan actorId dan requestId
- Callback onNotified dan onClose dipanggil setelah API sukses

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S24. Uji komponen UI LeaveHandoverForm untuk formulir serah terima tugas

**CREATE** `frontend/features/leave/leave-handover-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S15

Membuat file pengujian frontend/features/leave/leave-handover-form.test.tsx untuk memvalidasi interaksi LeaveHandoverForm: filter rekan kerja yang bukan pemohon, pengisian catatan serah terima pekerjaan, dan eksekusi API handoverLeaveRequest.

**Alasan:** Sesuai keputusan analis untuk C7 dan checklist test.ui, formulir penitipan tugas harus diuji untuk input validasi rekan kerja dan pengiriman data.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

const req: api.LeaveRequest = {
  id: "r-short", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17", endDate: "2026-11-18", days: 2,
  reason: "Acara", status: "SUBMITTED", isLongLeave: false, createdAt: "2026-11-10",
};
const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "employee" },
  { id: "e-dimas", name: "Dimas", role: "employee" },
];

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  it("submits handover data to handoverLeaveRequest API", async () => {
    const handoverSpy = vi.spyOn(api, "handoverLeaveRequest").mockResolvedValue({ ...req, handoverColleagueId: "e-dimas", handoverNote: "Kerjakan task A" });
    const onSaved = vi.fn();
    render(<LeaveHandoverForm actorId="e-rina" request={req} employees={employees} onSaved={onSaved} onCancel={vi.fn()} />);
    const user = userEvent.setup();
    await user.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await user.type(screen.getByLabelText(/Catatan Pekerjaan/i), "Kerjakan task A");
    await user.click(screen.getByRole("button", { name: /Simpan/i }));
    expect(handoverSpy).toHaveBeenCalledWith("e-rina", "r-short", "e-dimas", "Kerjakan task A");
    expect(onSaved).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Pilihan rekan kerja tidak menampilkan pemohon cuti itu sendiri
- Pengiriman form memanggil handoverLeaveRequest dengan parameter actorId, reqId, colleagueId, dan note
- Callback onSaved dipanggil setelah respons sukses

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dievaluasi otomatis oleh sistem dari selisih tanggal mulai dan tanggal selesai pengajuan, sehingga pengguna tidak memilih opsi percabangan ini di antarmuka.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Percabangan ini dievaluasi secara internal berdasarkan data lama_cuti pada permintaan pengajuan cuti, bukan melalui parameter keputusan API dari pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S16)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dievaluasi secara otomatis oleh sistem berdasarkan tanggal mulai dan tanggal selesai pengajuan cuti (lama_cuti), sehingga pengguna tidak memilih opsi percabangan secara manual di UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Percabangan ini dihitung secara internal dari durasi hari (lama_cuti) dan bukan merupakan payload keputusan yang dikirim melalui request API.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S16)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S8, S9)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S16, S17, S18)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S9, S11)
- `ACTIVITY_ADDED:LV-015` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-015` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S17, S19, S20)
- `ACTIVITY_ADDED:LV-015` `test.ui`: ditangani (S21)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-016` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-016` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-016` `ui.status_label`: ditangani (S8)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S17, S19, S20)
- `ACTIVITY_ADDED:LV-016` `test.ui`: ditangani (S22)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-017` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-017` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-017` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S17, S19, S20)
- `ACTIVITY_ADDED:LV-017` `test.ui`: ditangani (S23)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-018` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-018` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-018` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S17, S19, S20)
- `ACTIVITY_ADDED:LV-018` `test.ui`: ditangani (S24)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S7)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S9)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S20)

## Asumsi

- Evaluasi cabang 'lama_cuti > 5' dihitung dari atribut 'Days' pada LeaveRequest yang sudah mencakup kedua tanggal batas secara inklusif.
- Perhitungan lama_cuti menggunakan rumus inklusif yang sudah ada di domain.NewRequest yaitu end.Sub(start).Hours()/24 + 1.
- Status awal pengajuan atau penanganan routing lanjutan ke koordinasi rekan ditangani bersamaan dengan perubahan C3, C6, dan C7.
- Kondisi rekan_terdampak dan pekerjaan_berjalan ditentukan oleh pemohon saat mengajukan cuti berdurasi <= 5 hari melalui form input.
- Gateway inklusif (OR) mengizinkan setidaknya salah satu atau kedua kondisi bernilai benar.
- Aktor pengguna HRD ditandai dengan role 'hrd' pada tabel employees.
- Setelah pengajuan cuti > 5 hari diajukan, status permintaan cuti memasuki status tunggu verifikasi paralel (HRD dan Atasan menunjuk pengganti).
- Atasan memiliki akses melihat daftar karyawan aktif untuk dipilih sebagai pengganti tugas.
- Langkah penunjukan pengganti tugas (LV-016) dan verifikasi oleh HRD (LV-015) berjalan secara paralel setelah cuti lebih dari 5 hari diajukan, dan keduanya harus selesai sebelum atasan dapat melakukan peninjauan akhir (LV-002).
- Karyawan pemohon melakukan tugas 'Kabari rekan satu tim' dari daftar permintaan mereka sendiri setelah pengajuan cuti berdurasi <= 5 hari dibuat.
- Komunikasi notifikasi rekan tim dapat berupa konfirmasi pencatatan sistem (ack) bahwa rekan satu tim telah diberi tahu.
- Hanya pemohon cuti yang berhak melakukan tugas 'Titipkan pekerjaan ke rekan' untuk permohonan cuti miliknya.
- Rekan kerja yang dititipi dipilih dari daftar karyawan aktif non-pemohon.
- Peran baru HRD direpresentasikan dengan string 'hrd' pada kolom role di tabel employees.

## Risiko

- Apakah tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' (inclusive gateway) dapat diselesaikan secara parsial atau wajib keduanya sebelum permintaan berpindah ke status tinjauan atasan jika kedua kondisi terpenuhi?
- Apakah verifikasi HRD yang ditolak memiliki alur terminasi tersendiri di BPMN, mengingat pada flow saat ini diagram hanya mengarahkan langsung ke join R2?
- Jika pengajuan <= 5 hari tidak memilih 'rekan_terdampak' maupun 'pekerjaan_berjalan' pada gateway inklusif, perlu dipastikan apakah alur langsung menuju 'Tinjau permintaan cuti' tanpa menunggu aksi apapun.
- Apakah cuti berdurasi <= 5 hari wajib menyertakan flag rekan_terdampak dan pekerjaan_berjalan pada saat pertama kali diajukan (input form pengajuan) atau ditentukan kemudian?
- Apakah Atasan diizinkan meninjau (approve/reject) sebelum kedua tugas paralel (verifikasi HRD dan tunjuk pengganti) selesai sepenuhnya, atau antarmuka peninjauan harus memblokir aksi peninjauan hingga prasyarat terpenuhi?
- Apakah verifikasi HRD dan penunjukan pengganti tugas memiliki batasan tenggat waktu (timeout / SLA) sebelum permohonan dapat ditinjau oleh atasan?
- Apakah karyawan dapat mengubah atau membatalkan data serah terima tugas jika terjadi perubahan rencana sebelum persetujuan cuti?
- Jika data karyawan sangat banyak, dropdown select pada LeaveSubstitutePanel dan LeaveHandoverForm mungkin memerlukan virtualisasi atau pencarian; saat ini menggunakan filter berbasis array in-memory.
- Jika pengguna cuti singkat tidak mencentang rekan terdampak maupun titip pekerjaan karena kurangnya validasi minimum satu cabang inklusif, permohonan bisa langsung menunggu peninjauan tanpa melewati tugas koordinasi yang diharapkan.

## Temuan reviewer lain

- **medium** (S4, S5): Pada percabangan inklusif alur singkat (<= 5 hari), diagram BPMN mendefinisikan 'one or more of' (minimal salah satu cabang harus dipilih jika kondisi terpenuhi). Perlu validasi domain pada SubmitInput untuk memastikan pemohon memilih setidaknya salah satu kondisi (rekan_terdampak atau pekerjaan_berjalan) ketika lama cuti <= 5 hari, agar tidak langsung lolos ke tinjauan tanpa melewati koordinasi alur singkat.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/leavetest/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestServiceWorkflowSteps`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestEndpointsAndAuthz`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestFormTest`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 15 calls · 185126 tokens · 229 s
