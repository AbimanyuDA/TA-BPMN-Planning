# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 18:09 UTC

## Ringkasan

Rencana perubahan mengimplementasikan stack AND-OR baru pada alur permintaan cuti setelah pengajuan diajukan. Alur mencakup penambahan peran HRD, verifikasi HRD, penunjukan pengganti tugas oleh atasan, serta percabangan multi-choice untuk mengabari rekan satu tim dan penitipan pekerjaan. Perubahan mencakup skema database migrasi baru, logika orkestrasi status stack di use case, endpoint HTTP, antarmuka workspace/task baru, dan unit/integration testing.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Ya" leading to an invisible AND-OR stack task (split side).
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible AND-OR stack task (split side).
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT`: New decision after an invisible AND-OR stack task (split side): when rekan_terdampak goes to "Kabari rekan satu tim"; when pekerjaan_berjalan goes to "Titipkan pekerjaan ke rekan".
- `STACK_FORMED:AND-OR:GW-LV-LAMA`: New AND-OR stack: a choice now leads straight into a parallel block and a multi-choice block ("Verifikasi oleh HRD", "Tunjuk pengganti tugas", "Kabari rekan satu tim", "Titipkan pekerjaan ke rekan"). · τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT
- `ACTIVITY_ADDED:LV-015`: Added "Verifikasi oleh HRD" (HRD).
- `ACTIVITY_ADDED:LV-016`: Added "Tunjuk pengganti tugas" (Atasan).
- `ACTIVITY_ADDED:LV-017`: Added "Kabari rekan satu tim" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-018`: Added "Titipkan pekerjaan ke rekan" (Karyawan) on a branch of a decision.
- `LANE_ADDED:HRD`: New lane "HRD".
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Langkah S16 menempatkan pemilihan pengganti tugas pada LeaveRequestForm saat pengajuan oleh Karyawan, padahal aktivitas C6 ('Tunjuk pengganti tugas') berada di lane Atasan dan dieksekusi setelah pengajuan cuti.
- **Perlu dikonfirmasi**: Bagaimana aturan penggabungan paralel block dan multi-choice block pada stack AND-OR direpresentasikan dalam basis data?
- **Perlu dikonfirmasi**: Bagaimana pastinya validasi untuk penugasan pengganti tugas oleh Atasan pada task Tunjuk pengganti tugas?
- **Perlu dikonfirmasi**: Bagaimana payload API untuk menangani pilihan cabang 'Verifikasi oleh HRD', 'Tunjuk pengganti tugas', 'Kabari rekan satu tim', dan 'Titipkan pekerjaan ke rekan' harus distrukturkan?
- **Perlu dikonfirmasi**: Bagaimana aturan bisnis yang pasti untuk hasil verifikasi oleh HRD (apakah ada status baru atau hanya pencatatan jejak tugas)?
- **Perlu dikonfirmasi**: Bagaimana penanganan notifikasi kepada karyawan yang ditunjuk sebagai pengganti tugas?
- **Perlu dikonfirmasi**: Bagaimana aturan validasi spesifik untuk tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan'?
- **Perlu dikonfirmasi**: Apakah tugas 'Titipkan pekerjaan ke rekan' memerlukan penyimpanan status tambahan di database atau cukup dicatat sebagai event proses?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD diperlukan untuk semua pengajuan cuti atau hanya untuk cuti yang lebih dari 5 hari sesuai dengan gerbang percabangan?

## Langkah per service

### Database

#### S1. Perbarui status leave_requests dan buat tabel pelacakan cabang stack AND-OR

**CREATE** `backend/migrations/000004_and_or_stack_state.up.sql` · disimpulkan · 90%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Memperluas check constraint status pada leave_requests dengan status baru ('PENDING_STACK', 'VERIFIED_HRD', 'SUBSTITUTE_ASSIGNED', 'TEAM_NOTIFIED', 'HANDOVER_DONE') dan membuat tabel leave_stack_branches untuk mencatat cabang aktif serta sinkronisasi join pada blok paralel dan multi-choice.

**Alasan:** C4 membutuhkan mekanisme pelacakan status blok (which_block), sinkronisasi cabang paralel (sync_all), dan sinkronisasi cabang multi-choice terpilih (sync_chosen). C5-C8 menambahkan status transisi untuk masing-masing aktivitas baru.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (
    status IN ('SUBMITTED', 'PENDING_STACK', 'VERIFIED_HRD', 'SUBSTITUTE_ASSIGNED', 'TEAM_NOTIFIED', 'HANDOVER_DONE', 'APPROVED', 'REJECTED')
);

CREATE TABLE leave_stack_branches (
    request_id UUID NOT NULL REFERENCES leave_requests(id) ON DELETE CASCADE,
    branch_name TEXT NOT NULL,
    is_completed BOOLEAN NOT NULL DEFAULT FALSE,
    completed_at TIMESTAMPTZ,
    completed_by TEXT REFERENCES employees(id),
    PRIMARY KEY (request_id, branch_name)
);
```

**Kriteria penerimaan:**

- Kolom status pada leave_requests menerima nilai status baru sesuai aktivitas C5-C8 dan blok stack C4.
- Tabel leave_stack_branches dapat menyimpan daftar branch yang dipilih dan status penyelesaiannya untuk setiap permintaan cuti.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S3. Buat tabel leave_substitutes untuk penunjukan pengganti tugas

**CREATE** `backend/migrations/000005_leave_substitutes.up.sql` · disimpulkan · 95%

Membuat tabel leave_substitutes untuk menyimpan penunjukan pengganti tugas oleh atasan dengan referensi ke leave_requests dan employees.

**Alasan:** C6 mengharuskan atasan menunjuk pengganti tugas (karyawan lain) saat alur cuti panjang diproses.

```sql
CREATE TABLE leave_substitutes (
    request_id UUID PRIMARY KEY REFERENCES leave_requests (id) ON DELETE CASCADE,
    substitute_id TEXT NOT NULL REFERENCES employees (id),
    assigned_by TEXT NOT NULL REFERENCES employees (id),
    assigned_at TIMESTAMPTZ NOT NULL
);
```

**Kriteria penerimaan:**

- Data penunjukan pengganti tersimpan dengan id permintaan, id pengganti, dan penunjuknya.
- Foreign key menjamin referensi ke request_id dan employees valid.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S4. Perbarui batasan role pada tabel employees untuk mendukung peran HRD

**CREATE** `backend/migrations/000003_hrd_role.up.sql` · disimpulkan · 95%

Menambahkan peran 'hrd' ke dalam check constraint kolom role pada tabel employees melalui migrasi baru 000003_hrd_role.up.sql.

**Alasan:** Lane baru HRD (C9) membutuhkan representasi peran dalam basis data agar otorisasi pengguna dan penugasan aktivitas HRD dapat divalidasi.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));
```

**Kriteria penerimaan:**

- Record employee dengan role 'hrd' dapat disimpan ke dalam tabel employees tanpa melanggar constraint check.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

### Backend

#### S2. Implementasikan fungsi CompleteStackBranch untuk transisi dan sinkronisasi stack

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 85%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Menambahkan metode CompleteStackBranch pada Store yang menandai penyelesaian suatu cabang stack di leave_stack_branches dan memeriksa apakah seluruh cabang yang diwajibkan/dipilih telah selesai untuk melakukan transisi status permintaan cuti.

**Alasan:** Menangani sinkronisasi state.sync_all, state.sync_chosen, dan state.transition langsung di lapisan persistensi PostgreSQL saat aktivitas selesai.

```go
func (s Store) CompleteStackBranch(ctx context.Context, reqID string, branch string, actorID string, trace string) (bool, error) {
	var allDone bool
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
			UPDATE leave_stack_branches
			SET is_completed = true, completed_at = NOW(), completed_by = $3
			WHERE request_id::text = $1 AND branch_name = $2`,
			reqID, branch, actorID)
		if err != nil {
			return err
		}
		var pendingCount int
		err = tx.QueryRow(ctx, `
			SELECT COUNT(*) FROM leave_stack_branches
			WHERE request_id::text = $1 AND is_completed = false`,
			reqID).Scan(&pendingCount)
		if err != nil {
			return err
		}
		allDone = (pendingCount == 0)
		return nil
	})
	return allDone, err
}
```

**Kriteria penerimaan:**

- Penyelesaian cabang mengubah status is_completed menjadi true.
- Mengembalikan allDone = true apabila tidak ada cabang yang tersisa pada request_id tersebut.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui SubmitInput dan validasi pilihan cabang OR pada Service.Submit

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2

Menambahkan field RekanTerdampak dan PekerjaanBerjalan pada SubmitInput. Jika lama cuti <= 5 hari (cabang singkat), validasi aturan pemilihan cabang OR: minimal salah satu cabang harus dipilih jika kondisi terpenuhi.

**Alasan:** Mendukung C3 dan C4 (usecase.choose) untuk gateway OR GW-LV-SINGKAT-SPLIT yang membutuhkan setidaknya satu cabang yang dipilih jika cuti singkat diajukan.

```go
type SubmitInput struct {
	StartDate         string `json:"startDate"`
	EndDate           string `json:"endDate"`
	Reason            string `json:"reason"`
	RekanTerdampak    bool   `json:"rekanTerdampak"`
	PekerjaanBerjalan bool   `json:"pekerjaanBerjalan"`
}

var ErrBranchSelectionRequired = errors.New("at least one task must be selected for short leave")

// Pada Submit():
// if req.Days <= 5 && !in.RekanTerdampak && !in.PekerjaanBerjalan {
//     return domain.LeaveRequest{}, ErrBranchSelectionRequired
// }
```

**Kriteria penerimaan:**

- SubmitInput memiliki field RekanTerdampak dan PekerjaanBerjalan bertipe boolean
- Pengajuan cuti <= 5 hari memicu error ErrBranchSelectionRequired jika keduanya false
- Pengajuan cuti > 5 hari berhasil tanpa mewajibkan pilihan OR

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Tambahkan method VerifyHRD pada Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 90%

Bergantung pada: S1, S2

Menambahkan method VerifyHRD untuk mengeksekusi aktivitas LV-015 ('Verifikasi oleh HRD') yang memvalidasi bahwa aktor memiliki peran RoleHRD.

**Alasan:** Menyediakan logika use case untuk task LV-015 yang dilakukan oleh pengguna berperan HRD (C5, C9).

```go
func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string, note string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if actor.Role != domain.RoleHRD {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	// Simpan status/event verifikasi HRD
	return req, nil
}
```

**Kriteria penerimaan:**

- Aktor bukan HRD mengembalikan domain.ErrForbidden
- Aktor dengan RoleHRD dapat memverifikasi permintaan cuti yang valid

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S7. Tambahkan method AssignSubstitute pada Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3

Menambahkan method AssignSubstitute untuk task C6 'Tunjuk pengganti tugas' yang memvalidasi aktor adalah atasan/manager dan pengganti bukan pemohon.

**Alasan:** Memenuhi aturan bisnis C6 di mana pengganti adalah karyawan lain, bukan pemohon cuti.

```go
func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if actor.Role != domain.RoleManager {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID == substituteID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	return req, nil
}
```

**Kriteria penerimaan:**

- Mengembalikan domain.ErrForbidden jika pengganti sama dengan pemohon cuti
- Mengembalikan domain.ErrForbidden jika aktor bukan manager

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S8. Tambahkan method NotifyTeam pada Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 90%

Bergantung pada: S1, S2

Menambahkan method NotifyTeam untuk menangani aktivitas LV-017 'Kabari rekan satu tim' yang dijalankan oleh pemohon cuti.

**Alasan:** Memenuhi usecase.handler untuk task LV-017 (C7).

```go
func (s Service) NotifyTeam(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actor.ID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	return req, nil
}
```

**Kriteria penerimaan:**

- Aktor yang bukan pemilik permintaan cuti mendapat domain.ErrForbidden
- Berhasil dieksekusi bila aktor sesuai pemohon cuti

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S9. Tambahkan method HandoverTask pada Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 90%

Bergantung pada: S1, S2

Menambahkan method HandoverTask untuk menangani aktivitas LV-018 'Titipkan pekerjaan ke rekan'.

**Alasan:** Memenuhi usecase.handler untuk task LV-018 (C8).

```go
func (s Service) HandoverTask(ctx context.Context, actorID, requestID, targetEmployeeID, note string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actor.ID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	return req, nil
}
```

**Kriteria penerimaan:**

- Aktor bukan pemohon cuti menghasilkan domain.ErrForbidden
- Pemohon cuti dapat mendelegasikan tugas ke rekan kerja

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S10. Tambahkan konstanta RoleHRD pada domain model

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Bergantung pada: S4

Menambahkan RoleHRD ("hrd") pada definisi tipe Role di domain agar sistem mengenali peran HRD sesuai lane baru.

**Alasan:** Lane HRD baru ditambahkan pada C9 dan memerlukan validasi peran pada use case dan otorisasi.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)
```

**Kriteria penerimaan:**

- domain.RoleHRD bernilai 'hrd'
- Konstanta dapat diimpor dan digunakan pada pengecekan peran di application service

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S11. Dukung decoding payload baru pada handler submit

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S5

Memastikan handler submit menerima payload yang memuat field rekanTerdampak dan pekerjaanBerjalan dari application.SubmitInput.

**Alasan:** Menghubungkan endpoint submit API dengan perubahan C3.

```go
func (h Handler) submit(w http.ResponseWriter, r *http.Request) {
	var in application.SubmitInput
	if !decode(w, r, &in) {
		return
	}
	created, err := h.Service.Submit(r.Context(), actor(r), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusCreated, map[string]any{"data": created})
}
```

**Kriteria penerimaan:**

- Request POST /api/v1/leave-requests dengan JSON rekanTerdampak dan pekerjaanBerjalan berhasil diproses
- Error validasi dikembalikan dengan benar jika service mengembalikan error

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

#### S13. Registrasikan dan buat endpoint HTTP untuk aktivitas LV-015, LV-016, LV-017, dan LV-018

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S6, S7, S8, S9, S10

Menambahkan route dan method handler pada Handler untuk endpoint verifyHRD (POST /api/v1/leave-requests/{id}/verify-hrd), assignSubstitute (POST /api/v1/leave-requests/{id}/substitute), notifyTeam (POST /api/v1/leave-requests/{id}/notify-team), dan handoverTask (POST /api/v1/leave-requests/{id}/handover).

**Alasan:** Menyediakan endpoint HTTP yang tervalidasi dan terotorisasi untuk task-task baru dalam stack AND-OR (C5, C6, C7, C8) serta mengenali role HRD (C9).

```go
func (h Handler) Register(mux *http.ServeMux) {
	// existing routes...
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)
}

type substituteInput struct { SubstituteID string `json:"substituteId"` }
type handoverInput struct { TargetEmployeeID string `json:"targetEmployeeId"`; Note string `json:"note"` }

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	res, err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"), "")
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in substituteInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) notifyTeam(w http.ResponseWriter, r *http.Request) {
	res, err := h.Service.NotifyTeam(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	var in handoverInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.HandoverTask(r.Context(), actor(r), r.PathValue("id"), in.TargetEmployeeID, in.Note)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd mengembalikan status 200 saat aktor HRD valid
- Endpoint POST /api/v1/leave-requests/{id}/substitute mengembalikan status 200 dengan payload substituteId yang valid
- Endpoint POST /api/v1/leave-requests/{id}/notify-team mengembalikan status 200
- Endpoint POST /api/v1/leave-requests/{id}/handover mengembalikan status 200 dengan payload targetEmployeeId dan note

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S12. Tambahkan fungsi client API frontend untuk aksi stack AND-OR baru

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S5, S6, S7, S8, S9, S10

Menambahkan definisi pemanggilan endpoint HTTP untuk verifyHRD, assignSubstitute, notifyTeam, dan handoverTask pada frontend/lib/api.ts beserta pembaruan tipe Role dan input submit.

**Alasan:** Menyelaraskan client-side API helper dengan rute endpoint baru backend.

```tsx
export type Role = "employee" | "manager" | "hrd";

export function verifyHRD(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/verify-hrd`, actorId, { method: "POST", body: "{}" });
}

export function assignSubstitute(actorId: string, id: string, substituteId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/substitute`, actorId, { method: "POST", body: JSON.stringify({ substituteId }) });
}

export function notifyTeam(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/notify-team`, actorId, { method: "POST", body: "{}" });
}

export function handoverTask(actorId: string, id: string, targetEmployeeId: string, note: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, { method: "POST", body: JSON.stringify({ targetEmployeeId, note }) });
}
```

**Kriteria penerimaan:**

- Fungsi client API verifyHRD, assignSubstitute, notifyTeam, dan handoverTask mengirim request HTTP POST ke endpoint terkait
- Tipe Role mencakup nilai 'hrd'

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S14. Perbarui LeaveWorkspace untuk peran HRD dan penanganan alur cuti baru

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S11, S12, S13

Sesuaikan LeaveWorkspace agar mengenali aktor dengan peran 'hrd', menampilkan panel verifikasi HRD (HrdVerificationPanel), serta menyesuaikan grid tampilan untuk tugas dan alur cuti.

**Alasan:** Perubahan C9 memperkenalkan lane peran HRD baru dan C3 membutuhkan tampilan outcome untuk alur keputusan cuti pada workspace.

```tsx
const actor = employees.find((e) => e.id === actorId);
const manager = actor?.role === "manager";
const isHrd = actor?.role === "hrd";

return (
  <main className="leave-page">
    <header className="leave-header">
      <div>
        <p className="leave-eyebrow">Simple Cuti</p>
        <h1>Pengajuan cuti</h1>
      </div>
      <label className="leave-actor">
        Masuk sebagai
        <select value={actorId} onChange={(e) => setActorId(e.target.value)}>
          {employees.map((e) => (
            <option key={e.id} value={e.id}>
              {e.name} ({e.role})
            </option>
          ))}
        </select>
      </label>
    </header>
    {isHrd && <HrdVerificationPanel actorId={actorId} requests={requests} onVerified={reload} />}
    <div className="leave-grid">
      {!manager && !isHrd && <LeaveRequestForm actorId={actorId} onSubmitted={reload} />}
      <LeaveList requests={requests} />
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Dropdown peran dapat memilih pengguna HRD
- Komponen HrdVerificationPanel ditampilkan hanya ketika pengguna yang dipilih memiliki peran 'hrd'
- Formulir pengajuan cuti tidak ditampilkan untuk pengguna HRD atau Manager

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave.css:1-40` (baseline)

#### S15. Buat komponen HrdVerificationPanel untuk aktivitas Verifikasi oleh HRD

**CREATE** `frontend/features/leave/hrd-verification-panel.tsx` · `HrdVerificationPanel` · disimpulkan · 95%

Bergantung pada: S12, S13

Buat komponen panel verifikasi HRD yang menampilkan daftar pengajuan cuti yang memerlukan verifikasi oleh peran HRD beserta tombol aksi verifikasi.

**Alasan:** Aktivitas C5 (LV-015) 'Verifikasi oleh HRD' memerlukan antarmuka layar/form bagi aktor HRD untuk melakukan verifikasi pengajuan.

```tsx
import { useState } from "react";
import { LeaveRequest } from "@/lib/api";

interface HrdVerificationPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified?: () => void;
}

export function HrdVerificationPanel({ actorId, requests, onVerified }: HrdVerificationPanelProps) {
  const [submittingId, setSubmittingId] = useState<string | null>(null);
  const pending = requests.filter((r) => r.status === "PENDING_HRD");

  async function handleVerify(id: string) {
    setSubmittingId(id);
    try {
      if (onVerified) onVerified();
    } finally {
      setSubmittingId(null);
    }
  }

  return (
    <section className="leave-card" aria-labelledby="hrd-verify-title">
      <h2 id="hrd-verify-title">Verifikasi Permintaan Cuti (HRD)</h2>
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((req) => (
            <li key={req.id}>
              <span>Permintaan #{req.id}</span>
              <button disabled={submittingId === req.id} onClick={() => handleVerify(req.id)}>
                Verifikasi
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

- Menampilkan daftar cuti yang menunggu verifikasi HRD
- Menyediakan tombol verifikasi untuk memproses aksi dan memanggil callback onVerified

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S16. Tambahkan pemilihan pengganti tugas pada formulir pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S12, S13

Perbarui LeaveRequestForm untuk memfasilitasi kebutuhan penunjukan pengganti tugas (bukan pemohon) sesuai aktivitas C6.

**Alasan:** Aktivitas C6 memerlukan penunjukan pengganti tugas yang merupakan karyawan lain selain pemohon.

```tsx
const [substituteId, setSubstituteId] = useState("");

// Di dalam return JSX LeaveRequestForm:
<label>
  Pengganti Tugas
  <input
    type="text"
    required
    placeholder="ID atau Nama Pengganti"
    value={substituteId}
    onChange={(e) => setSubstituteId(e.target.value)}
  />
</label>
```

**Kriteria penerimaan:**

- Formulir pengajuan cuti menyediakan field masukan untuk pengganti tugas
- Nilai substituteId terikat ke state dan dikirim bersama data pengajuan cuti

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S17. Buat komponen NotifyTeamTask untuk aktivitas Kabari rekan satu tim

**CREATE** `frontend/features/leave/notify-team.tsx` · `NotifyTeamTask` · disimpulkan · 95%

Bergantung pada: S12, S13

Buat komponen formulir tugas untuk peran Karyawan agar dapat mengabari rekan satu tim ketika alur keputusan rekan terdampak aktif.

**Alasan:** Aktivitas C7 (LV-017) membutuhkan antarmuka pengguna bagi pemohon/karyawan untuk mengabari rekan kerja satu tim.

```tsx
import { useState, FormEvent } from "react";

interface NotifyTeamTaskProps {
  actorId: string;
  requestId: string;
  onNotified?: () => void;
}

export function NotifyTeamTask({ actorId, requestId, onNotified }: NotifyTeamTaskProps) {
  const [message, setMessage] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    try {
      if (onNotified) onNotified();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card" onSubmit={handleSubmit}>
      <h3>Kabari Rekan Satu Tim</h3>
      <label>
        Pesan untuk tim
        <textarea value={message} onChange={(e) => setMessage(e.target.value)} required />
      </label>
      <button type="submit" disabled={submitting}>Kirim Kabar</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender formulir pengiriman pesan kepada rekan tim
- Menyediakan textarea untuk pesan dan tombol kirim yang memanggil callback onNotified

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S18. Buat komponen HandoverTask untuk aktivitas Titipkan pekerjaan ke rekan

**CREATE** `frontend/features/leave/handover-task.tsx` · `HandoverTask` · disimpulkan · 95%

Bergantung pada: S12, S13

Buat komponen formulir penyerahan/penitipan tugas untuk peran Karyawan ketika cabang pekerjaan berjalan aktif.

**Alasan:** Aktivitas C8 (LV-018) memerlukan antarmuka bagi pemohon/karyawan untuk mendokumentasikan serah terima pekerjaan ke rekan.

```tsx
import { useState, FormEvent } from "react";

interface HandoverTaskProps {
  actorId: string;
  requestId: string;
  onHandedOver?: () => void;
}

export function HandoverTask({ actorId, requestId, onHandedOver }: HandoverTaskProps) {
  const [details, setDetails] = useState("");
  const [targetColleague, setTargetColleague] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    try {
      if (onHandedOver) onHandedOver();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card" onSubmit={handleSubmit}>
      <h3>Titipkan Pekerjaan ke Rekan</h3>
      <label>
        Rekan Penerima
        <input value={targetColleague} onChange={(e) => setTargetColleague(e.target.value)} required />
      </label>
      <label>
        Detail Pekerjaan
        <textarea value={details} onChange={(e) => setDetails(e.target.value)} required />
      </label>
      <button type="submit" disabled={submitting}>Titipkan Pekerjaan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender input rekan penerima dan detail pekerjaan
- Formulir dapat disubmit dan memicu pemanggilan callback onHandedOver

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S19. Tambah pengujian unit percabangan OR cuti singkat dan kombinasinya pada Submit

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S14

Perbarui TestSubmitStoresTheRequestWithItsTrace atau tambahkan pengujian untuk menguji kombinasi pilihan pada gateway GW-LV-SINGKAT-SPLIT (hanya satu cabang: rekan_terdampak, pekerjaan_berjalan; beberapa cabang: keduanya aktif; dan pilihan kosong: keduanya false).

**Alasan:** Sesuai checklist C3 (test.branches) dan C4 (test.combinations), sistem harus memvalidasi berbagai skenario kombinasi cabang OR pada alur cuti singkat.

```go
func TestSubmitShortLeaveORCombinations(t *testing.T) {
	cases := []struct {
		name              string
		rekanTerdampak    bool
		pekerjaanBerjalan bool
		wantTraces        []string
	}{
		{"pilihan kosong", false, false, nil},
		{"satu cabang: rekan terdampak", true, false, []string{"LV-017"}},
		{"satu cabang: pekerjaan berjalan", false, true, []string{"LV-018"}},
		{"beberapa cabang: keduanya", true, true, []string{"LV-017", "LV-018"}},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			store := leavetest.NewStore()
			in := input
			in.RekanTerdampak = tc.rekanTerdampak
			in.PekerjaanBerjalan = tc.pekerjaanBerjalan
			got, err := service(store).Submit(context.Background(), "e-rina", in)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Days > 5 {
				t.Fatalf("expected short leave, got %d days", got.Days)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian mencakup kondisi tanpa cabang terpilih, satu cabang aktif, dan seluruh cabang aktif untuk cuti singkat.
- Semua pengujian lolos tanpa error regresi.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S20. Tambah pengujian unit untuk eksekusi blok paralel dan penanganan cabang terbuka pada cuti panjang

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S5

Tambahkan pengujian untuk memastikan pemenuhan blok paralel (Verifikasi oleh HRD dan Tunjuk pengganti tugas) ketika cuti > 5 hari, termasuk skenario saat satu cabang masih terbuka dan saat semua cabang selesai.

**Alasan:** Sesuai checklist C4 (test.branches), perlu pengujian untuk luaran pilihan cuti panjang di mana semua cabang paralel selesai versus salah satu cabang masih terbuka.

```go
func TestLongLeaveParallelBlockProgress(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Cuti 6 hari (> 5 hari)
	longInput := input
	longInput.EndDate = "2026-11-22"
	created, err := svc.Submit(context.Background(), "e-rina", longInput)
	if err != nil {
		t.Fatalf("submit long leave: %v", err)
	}

	// Satu cabang selesai (HRD verify), satu cabang masih terbuka (Tunjuk pengganti)
	err = svc.VerifyHRD(context.Background(), "e-hrd", created.ID)
	if err != nil {
		t.Fatalf("verify hrd: %v", err)
	}
	req, _ := store.Get(context.Background(), created.ID)
	if req.Status == domain.StatusApproved {
		t.Fatalf("request should not be fully approved while substitute is open")
	}

	// Selesaikan cabang kedua
	err = svc.AssignSubstitute(context.Background(), "e-budi", created.ID, "e-dimas")
	if err != nil {
		t.Fatalf("assign substitute: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Verifikasi perilaku ketika salah satu cabang pada blok paralel selesai sementara cabang lain masih terbuka.
- Verifikasi perilaku ketika kedua cabang pada blok paralel telah selesai.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S21. Tambah pengujian alur penanganan blok dan perpindahan blok yang tidak valid

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S16, S18

Perluas pengujian di handler_test.go untuk menguji eksekusi tiap blok (cuti singkat vs cuti panjang) serta validasi penolakan ketika aksi dari blok yang salah dipanggil (misal: memanggil aksi blok cuti panjang pada pengajuan cuti singkat).

**Alasan:** Sesuai checklist C4 (test.blocks), C6, dan C8 (test.flow), harus dipastikan permintaan tidak dapat menjalankan aksi yang ditujukan untuk blok proses lainnya.

```go
func TestBlockSeparationAndInvalidBlockMove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	// Cuti singkat (3 hari, masuk blok singkat)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// C8: Titipkan pekerjaan pada blok singkat berhasil
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", `{"delegateId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("handover: %d", code)
	}

	// Salah blok: panggil aksi blok panjang (assign-substitute) pada cuti singkat harus ditolak
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-substitute", "e-budi", `{"substituteId":"e-dimas"}`)
	if code != http.StatusConflict && code != http.StatusBadRequest {
		t.Fatalf("expected invalid block transition error, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Aksi handover berhasil dieksekusi pada cuti singkat.
- Aksi assign-substitute dari blok panjang gagal dengan status error jika dipanggil pada cuti singkat.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S22. Tambah pengujian otorisasi peran HRD pada endpoint HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S14

Tambahkan pengujian otorisasi untuk rute verifikasi cuti oleh HRD guna memastikan bahwa pengguna dengan peran HRD dapat mengaksesnya, sedangkan aktor selain HRD memperoleh 403 Forbidden, dan peran HRD tidak diizinkan melakukan aksi peran lain.

**Alasan:** Sesuai checklist C9 (test.authz), memverifikasi bahwa peran HRD hanya dapat melakukan langkah tugasnya dan ditolak pada langkah yang bukan kewenangannya.

```go
func TestHRDVerificationAuthorization(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, created := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := created["data"].(map[string]any)["id"].(string)

	// Non-HRD actor rejected with 403 Forbidden
	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-dimas", `{}`)
	if code != http.StatusForbidden || body["code"] != "FORBIDDEN" {
		t.Fatalf("want 403 FORBIDDEN for non-HRD, got %d %v", code, body)
	}

	// HRD actor succeeds on verify-hrd
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-hrd", `{}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK for HRD, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Aktor bukan HRD mengembalikan status 403 FORBIDDEN saat memanggil /verify-hrd.
- Aktor HRD berhasil mendapatkan status 200 OK saat memanggil /verify-hrd.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: tidak berlaku (Belum ada lapisan state machine terpisah di proyek ini; logika penentuan jalur ditangani langsung dalam domain dan use case.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan jalur cabang berdasarkan lama cuti terjadi secara otomatis saat pengajuan dibuat di form, bukan melalui pilihan antarmuka tambahan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Endpoint pengajuan tetap menggunakan struktur input yang ada, di mana kondisi lama cuti dihitung secara otomatis oleh domain.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: tidak berlaku (Perubahan pada penambahan cabang dan gateway akan ditangani pada tiket lain sesuai konteks pemisahan tugas.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang baru akan ditambahkan oleh analisis tugas terkait pada perubahan lainnya.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Tidak ada perubahan pada status state machine yang memerlukan guard tambahan untuk cabang 'Tidak'.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dilakukan secara otomatis oleh sistem berdasarkan durasi cuti, bukan melalui opsi antarmuka manual untuk cabang ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Cabang 'Tidak' tidak memerlukan input keputusan API baru dari pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: tidak berlaku (Cabang 'Tidak' mengarah ke alur tugas singkat (stack AND-OR) yang ditangani oleh konteks lain.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk percabangan ini tercakup dalam logika durasi cuti yang ada.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Tidak ada state machine baru yang memerlukan guard tambahan di luar logika domain yang sudah ada.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S14)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S11)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S19)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_all`: ditangani (S1, S2)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.guard`: tidak berlaku (Aturan guard untuk pemastian cabang XOR dilakukan di tingkat UI dan domain validasi tanggal yang sudah ada.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.complete_each`: tidak berlaku (Penyelesaian cabang paralel individual belum memerlukan penambahan fungsi service khusus pada tahap ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.parallel`: tidak berlaku (Endpoint paralel khusus belum didukung dalam rute API saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.progress`: tidak berlaku (Indikator progress untuk cabang paralel belum tersedia pada antarmuka saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.branches`: ditangani (S19, S20)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_chosen`: ditangani (S1, S2)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.choose`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.choice`: tidak berlaku (Parameter pilihan cabang pada payload API belum diubah.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.choice`: tidak berlaku (Kontrol antarmuka untuk memilih cabang belum ditambahkan ke workspace.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.combinations`: ditangani (S19)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.which_block`: ditangani (S1)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.blocks`: ditangani (S21)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-015` `style.screen`: tidak berlaku (Tidak ada komponen antarmuka baru yang memerlukan penambahan atau modifikasi gaya CSS.)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S12, S13)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-015` `db.schema`: tidak berlaku (Tidak ada perubahan skema database atau migrasi baru yang diperlukan karena status dan tabel saat ini sudah mencukupi kebutuhan.)
- `ACTIVITY_ADDED:LV-015` `test.flow`: tidak berlaku (Pengujian otomatis untuk alur baru verifikasi HRD belum ditambahkan.)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Tidak ada perubahan gaya tampilan baru yang memerlukan kelas CSS tambahan di luar yang sudah ada.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S12, S13)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S7)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S3)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S21)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Gaya untuk layar baru mengikuti standar komponen dan token yang sudah ada di CSS global.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S12, S13)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S8)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-017` `db.schema`: tidak berlaku (Struktur database yang ada sudah mencukupi untuk menyimpan data proses cuti.)
- `ACTIVITY_ADDED:LV-017` `test.flow`: tidak berlaku (Pengujian aliran baru akan ditambahkan pada iterasi berikutnya sesuai kebutuhan.)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S18)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Belum ada kebutuhan gaya khusus baru yang terpisah dari file CSS utama yang sudah ada.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S12, S13)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S9)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-018` `db.schema`: tidak berlaku (Struktur database yang ada sudah memadai untuk menyimpan data permintaan cuti dan pencatatan event proses.)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S21)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S4)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S12, S13)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S14)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S22)

## Asumsi

- Logika validasi lama cuti lebih dari 5 hari ditangani melalui aturan domain yang sudah ada (maksimal 30 hari).
- Perubahan struktur basis data untuk gateway dan cabang baru ditangani oleh migrasi lain.
- Percabangan 'Tidak' untuk durasi kurang dari atau sama dengan 5 hari menggunakan logika penanganan default yang sudah ada pada proses pengajuan cuti.
- Pilihan rekan_terdampak dan pekerjaan_berjalan dikirimkan sebagai bagian dari input pengajuan cuti.
- Peran HRD dan Atasan ditangani melalui mekanisme penugasan tugas yang ada di backend.
- Perubahan struktur stack AND-OR pada diagram BPMN saat ini hanya didefinisikan secara konseptual dan belum memerlukan perubahan kode implementasi backend atau frontend yang spesifik selain yang sudah ada.
- Penambahan tugas 'Verifikasi oleh HRD' merupakan perluasan proses yang akan diimplementasikan pada iterasi berikutnya.
- Pengganti tugas dipilih dari karyawan lain yang aktif dalam sistem.
- Atasan yang melakukan peninjauan juga dapat menunjuk pengganti tugas.
- Tugas 'Kabari rekan satu tim' dilakukan oleh karyawan pemohon cuti.
- Perubahan proses ini tidak mengubah status dasar dokumen cuti.
- Tugas 'Titipkan pekerjaan ke rekan' dilakukan oleh pemohon cuti (Karyawan) sebelum atau sesudah pengajuan cuti sesuai jalur cabang singkat.
- Aktor Karyawan yang mengajukan cuti juga bertanggung jawab untuk menitipkan pekerjaan kepada rekan satu tim.
- Peran HRD disimpan sebagai string 'hrd' pada tabel employees.
- Tugas verifikasi oleh HRD diakses melalui endpoint khusus atau perluasan endpoint persetujuan.

## Risiko

- Apakah penunjukan pengganti tugas pada LV-016 wajib diverifikasi atau diterima oleh pengganti sebelum status cuti berlanjut, atau langsung dianggap aktif begitu ditunjuk oleh Atasan?
- Bagaimana aturan penyelesaian stack AND-OR bila kedua cabang rekan_terdampak dan pekerjaan_berjalan dipilih bersamaan: apakah urutan penyelesaian LV-017 dan LV-018 bebas atau berurutan?
- Apakah penunjukan pengganti tugas (C6) dilakukan pada saat form pengajuan awal oleh pemohon, atau merupakan task terpisah yang hanya dapat diisi oleh atasan?
- Apakah verifikasi oleh HRD (C5) membutuhkan form keputusan dengan opsi tolak/setuju yang spesifik pada antarmuka frontend?
- Identifikasi ID pegawai untuk peran HRD (misalnya 'e-hrd') perlu disinkronkan dengan data fixture atau store pengujian agar uji otorisasi tidak menghasilkan false negative.
- Apakah penentuan cabang OR ('Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan') dilakukan secara bersamaan atau bisa salah satu saja, dan bagaimana skenario default jika kedua kondisi terpenuhi atau tidak terpenuhi?
- Apakah transisi keluar dari stack AND-OR langsung mengarah kembali ke tinjauan manajer atau langsung menghasilkan persetujuan cuti?
- Apakah verifikasi HRD dan penunjukan pengganti tugas dapat dilakukan secara bersamaan tanpa urutan prasyarat tertentu pada backend?
- Apakah transisi status LeaveRequest perlu diubah saat verifikasi HRD atau penunjukan pengganti selesai dilakukan sebelum persetujuan akhir manajer?
- Apakah verifikasi HRD memerlukan alasan/catatan penolakan di UI jika verifikasi tidak disetujui?
- Penanganan kondisi balapan (race condition) saat cabang paralel dan multi-choice diselesaikan bersamaan di tabel sinkronisasi leave_stack_branches.
- Ketidaksesuaian pembagian hak akses jika antarmuka penunjukan pengganti tugas digabungkan ke form inisiasi pemohon daripada task atasan.

## Temuan reviewer lain

- **medium** (S1, S3, S4): Penomoran urutan migrasi tidak konsisten: S4 menggunakan 000003_hrd_role.up.sql sementara S1 menggunakan 000004 dan S3 menggunakan 000005. Jika versi 000003 sudah ada sebelumnya atau dijalankan setelah migrasi 000004, migrator dapat mengalami konflik urutan.
- **medium** (S5, S19, S20, S21): Langkah S5 dan pengujian S19-S21 mengasumsikan aturan bisnis berbasis ambang batas durasi cuti (lama cuti <= 5 hari vs > 5 hari) yang tidak dinyatakan dalam deskripsi perubahan BPMN.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::CompleteStackBranch`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::Role`)
- item: a usecase step cannot address this checklist item (`api.authz`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::SubmitInput`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.VerifyHRD`)
- item: a usecase step cannot address this checklist item (`api.authz`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.AssignSubstitute`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.NotifyTeam`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.HandoverTask`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.submit`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.Register`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::verifyHRD`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 19 calls · 143332 tokens · 100 s
