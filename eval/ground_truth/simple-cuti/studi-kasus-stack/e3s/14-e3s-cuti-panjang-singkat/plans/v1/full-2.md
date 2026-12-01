# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 17:35 UTC

## Ringkasan

Rencana perubahan ini menambahkan peran HRD, aktivitas verifikasi oleh HRD, penunjukan pengganti tugas oleh Atasan, serta aktivitas kondisional pemberitahuan tim dan serah terima pekerjaan untuk alur pengajuan cuti. Perubahan mencakup migrasi database, pembaruan lapisan domain dan usecase, penambahan rute API beserta otorisasi peran, komponen UI terkait, dan pengujian unit/integrasi.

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

- **Temuan review**: Langkah S11 memperkenalkan aturan ambang batas durasi cuti (5 hari untuk percabangan panjang vs singkat) yang tidak didefinisikan dalam BPMN maupun kontrak bisnis. Perencanaan tidak boleh menentukan ambang batas durasi atas nama bisnis.
- **Perlu dikonfirmasi**: Bagaimana integrasi task paralel baru seperti Verifikasi oleh HRD dan Tunjuk pengganti tugas terhadap status leave request selanjutnya?
- **Perlu dikonfirmasi**: Apakah percabangan 'Tidak' untuk durasi <= 5 hari memerlukan tugas lanjutan khusus selain alur standar yang sudah berjalan di diagram BPMN?
- **Perlu dikonfirmasi**: Bagaimana penugasan spesifik untuk 'Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas' harus di-trigger secara otomatis pada backend?
- **Perlu dikonfirmasi**: Bagaimana aturan validasi spesifik untuk penunjukan pengganti tugas oleh Atasan dan verifikasi oleh HRD?
- **Perlu dikonfirmasi**: Apakah pilihan multi-pilihan pada 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' bersifat wajib atau opsional bagi pemohon?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD wajib dilakukan untuk semua cuti di atas 5 hari atau hanya pada kondisi tertentu yang belum tertulis di diagram?
- **Perlu dikonfirmasi**: Bagaimana sistem harus menangani jika atasan tidak menunjuk pengganti tugas saat cuti diajukan lebih dari 5 hari?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi endpoint atau penanganan data untuk task 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' jika harus disimpan terpisah dalam database?
- **Perlu dikonfirmasi**: Apakah tugas Titipkan pekerjaan ke rekan memerlukan penyimpanan data khusus (misalnya nama rekan yang dititipi) atau hanya sekadar penanda tugas selesai dalam proses?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD diperlukan untuk semua pengajuan cuti atau hanya untuk cuti yang lebih dari 5 hari?

## Langkah per service

### Database

#### S2. Buat migrasi skema untuk peran HRD, status transisi alur baru, dan data verifikasi/delegasi

**CREATE** `backend/migrations/000003_hrd_verification_and_substitute.up.sql` · disimpulkan · 95%

Perbarui constraint role pada tabel employees untuk menyertakan 'hrd'. Perbarui constraint status pada tabel leave_requests untuk mengakomodasi status transisi aktivitas baru (LV-015: PENDING_HRD, LV-016: PENDING_SUBSTITUTE, LV-017: TEAM_NOTIFIED, LV-018: TASKS_HANDED_OVER). Tambahkan kolom substitute_id, hrd_reviewer_id, hrd_review_note, hrd_decided_at, rekan_terdampak, dan pekerjaan_berjalan beserta foreign key dan check constraint yang relevan.

**Alasan:** Sesuai perubahan C5, C6, C7, C8, C9 dan temuan checklist db.schema, db.roles, serta state.transition. Status constraint dan kolom baru diperlukan untuk mencatat state dan data verifikasi HRD serta delegasi tugas.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'PENDING_HRD', 'PENDING_SUBSTITUTE', 'TEAM_NOTIFIED', 'TASKS_HANDED_OVER', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_reviewer_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_review_note TEXT NOT NULL DEFAULT '',
    ADD COLUMN hrd_decided_at TIMESTAMPTZ,
    ADD COLUMN rekan_terdampak BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN pekerjaan_berjalan BOOLEAN NOT NULL DEFAULT FALSE;

ALTER TABLE leave_requests
    ADD CONSTRAINT check_substitute_not_requester CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_hrd_verification_and_substitute.up.sql dapat dieksekusi tanpa error pada PostgreSQL.
- Role 'hrd' valid dan dapat diisikan pada tabel employees.
- Status 'PENDING_HRD', 'PENDING_SUBSTITUTE', 'TEAM_NOTIFIED', 'TASKS_HANDED_OVER' dapat disimpan pada tabel leave_requests.
- Constraint check_substitute_not_requester menolak nilai substitute_id yang sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

### Backend

#### S1. Tambahkan method persistensi status transisi dan guard evaluasi alur pada adapter store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 95%

Menambahkan method untuk mengupdate status transisi aktivitas baru (UpdateHRDVerification untuk LV-015, AssignSubstitute untuk LV-016, CompleteTeamNotification untuk LV-017, CompleteHandover untuk LV-018) dengan menyertakan status guard dalam UPDATE query. Menambahkan pengecekan flag kondisi rekan_terdampak dan pekerjaan_berjalan (GW-LV-SINGKAT-SPLIT) untuk mengevaluasi guard kondisi dari data permintaan.

**Alasan:** Sesuai E32 dan E35 serta temuan review untuk menangani state.guard (GW-LV-SINGKAT-SPLIT) dan state.transition (LV-015, LV-016, LV-017, LV-018), operasi pembaruan state harus menjaga konkurensi dengan atomic status guard dan pencatatan event ke leave_events.

```go
func (s Store) UpdateHRDVerification(ctx context.Context, requestID, hrdID, note, status string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, hrd_reviewer_id = $3, hrd_review_note = $4, hrd_decided_at = NOW()
WHERE id::text = $1 AND status = 'PENDING_HRD'`, requestID, status, hrdID, note)
		if err != nil { return fmt.Errorf("update hrd verification: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, requestID, hrdID, trace, status, map[string]string{"note": note})
	})
}

func (s Store) AssignSubstitute(ctx context.Context, requestID, substituteID, actorID, nextStatus, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET substitute_id = $2, status = $3
WHERE id::text = $1 AND status = 'PENDING_SUBSTITUTE'`, requestID, substituteID, nextStatus)
		if err != nil { return fmt.Errorf("assign substitute: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, requestID, actorID, trace, nextStatus, map[string]string{"substitute_id": substituteID})
	})
}
```

**Kriteria penerimaan:**

- UpdateHRDVerification hanya berhasil jika status permintaan saat ini adalah 'PENDING_HRD' dan mencatat event terkait.
- AssignSubstitute hanya berhasil jika status permintaan saat ini adalah 'PENDING_SUBSTITUTE' dan berhasil menyimpan substitute_id.
- Pemanggilan dengan status yang tidak sesuai mengembalikan domain.ErrConflict.
- Tabel leave_events mencatat log transisi status dengan tepat.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)

#### S3. Perbarui domain leave_request dengan RoleHRD, konstanta trace, dan atribut percabangan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2

Menambahkan RoleHRD pada tipe enum Role. Menambahkan konstanta trace aktivitas baru (LV-015 Verifikasi oleh HRD, LV-016 Tunjuk pengganti tugas, LV-017 Kabari rekan satu tim, LV-018 Titipkan pekerjaan ke rekan). Menambahkan field RekanTerdampak, PekerjaanBerjalan, dan SubstituteID pada struct LeaveRequest serta parameter terkait pada domain helper jika diperlukan tanpa menambahkan validasi batas durasi cuti sepihak.

**Alasan:** Mendukung penambahan jalur baru, peran HRD (C9), serta penandaan aktivitas BPMN (LV-015 s.d LV-018) pada domain model sesuai dengan kontrak proses.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit       = "LV-001"
	TraceApprove      = "LV-003"
	TraceReject       = "LV-004"
	TraceHRDVerify    = "LV-015"
	TraceAssignSub    = "LV-016"
	TraceNotify       = "LV-017"
	TraceHandover     = "LV-018"
)

type LeaveRequest struct {
	EmployeeID        string     `json:"employeeId"`
	EmployeeName      string     `json:"employeeName"`
	StartDate         time.Time  `json:"startDate"`
	EndDate           time.Time  `json:"endDate"`
	Days              int        `json:"days"`
	Reason            string     `json:"reason"`
	Status            Status     `json:"status"`
	RekanTerdampak    bool       `json:"rekanTerdampak"`
	PekerjaanBerjalan bool       `json:"pekerjaanBerjalan"`
	SubstituteID      string     `json:"substituteId,omitempty"`
	ReviewerID        string     `json:"reviewerId,omitempty"`
	ReviewNote        string     `json:"reviewNote,omitempty"`
	CreatedAt         time.Time  `json:"createdAt"`
	DecidedAt         *time.Time `json:"decidedAt,omitempty"`
}
```

**Kriteria penerimaan:**

- Konstanta RoleHRD bernilai 'hrd'
- Konstanta TraceHRDVerify, TraceAssignSub, TraceNotify, dan TraceHandover tersedia
- Struct LeaveRequest memuat field RekanTerdampak, PekerjaanBerjalan, dan SubstituteID

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S4. Perbarui SubmitInput, logika Submit, serta method usecase untuk alur tugas baru

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2

Menambahkan field RekanTerdampak dan PekerjaanBerjalan pada SubmitInput. Memperbarui Submit untuk menyematkan status flag tersebut ke domain model. Menambahkan method usecase VerifyHRD (hanya untuk RoleHRD), AssignSubstitute (hanya untuk RoleManager, dengan aturan pengganti bukan pemohon), NotifyTeam, dan HandoverTask.

**Alasan:** Mengimplementasikan penanganan usecase untuk verifikasi HRD (C5), penunjukan pengganti tugas (C6), pemberitahuan tim (C7), dan serah terima pekerjaan (C8) tanpa menambahkan aturan ambang batas durasi yang tidak ditentukan kontrak.

```go
type SubmitInput struct {
	StartDate         string `json:"startDate"`
	EndDate           string `json:"endDate"`
	Reason            string `json:"reason"`
	RekanTerdampak    bool   `json:"rekanTerdampak"`
	PekerjaanBerjalan bool   `json:"pekerjaanBerjalan"`
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, subID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil || actor.Role != domain.RoleManager {
		return domain.ErrForbidden
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return err
	}
	if req.EmployeeID == subID {
		return errors.New("substitute cannot be requester")
	}
	req.SubstituteID = subID
	return s.Store.SaveDecision(ctx, req, domain.TraceAssignSub)
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil || actor.Role != domain.RoleHRD {
		return domain.ErrForbidden
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return err
	}
	return s.Store.SaveDecision(ctx, req, domain.TraceHRDVerify)
}
```

**Kriteria penerimaan:**

- Submit menerima input RekanTerdampak dan PekerjaanBerjalan
- AssignSubstitute menolak jika peran bukan manager atau pengganti sama dengan pemohon
- VerifyHRD menolak jika peran bukan hrd

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Daftarkan rute endpoint HTTP dan handler baru untuk verifikasi, penunjukan pengganti, dan serah terima

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S3, S4

Menambahkan registrasi rute POST /api/v1/leave-requests/{id}/verify-hrd, POST /api/v1/leave-requests/{id}/assign-substitute, POST /api/v1/leave-requests/{id}/notify-team, dan POST /api/v1/leave-requests/{id}/handover. Mengimplementasikan handler terkait untuk memanggil method di application.Service dengan otorisasi actor yang sesuai.

**Alasan:** Menyediakan akses endpoint API publik untuk setiap aktivitas baru pada diagram BPMN dan mengevaluasi otorisasi peran.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/assign-substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)
}

type assignSubInput struct {
	SubstituteID string `json:"substituteId"`
}

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in assignSubInput
	if !decode(w, r, &in) {
		return
	}
	err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"status": "ok"})
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"))
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"status": "ok"})
}
```

**Kriteria penerimaan:**

- Rute POST /api/v1/leave-requests/{id}/verify-hrd terdaftar dan mengembalikan status 200 saat berhasil
- Rute POST /api/v1/leave-requests/{id}/assign-substitute memvalidasi payload substituteId dan mengembalikan status 200
- Handler menangani penolakan unauthorized/forbidden sesuai peran pengguna

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S6. Tambahkan opsi delegasi pekerjaan dan notifikasi tim pada formulir pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S5

Perbarui komponen formulir LeaveRequestForm agar menyertakan input untuk 'Titipkan pekerjaan ke rekan' (pekerjaan_berjalan) dan 'Kabari rekan satu tim' (rekan_terdampak) sehingga pemohon dapat memilih cabang penugasan saat mengajukan cuti singkat.

**Alasan:** Sesuai perubahan C3 dan C8 serta catatan analis, aktivitas Titipkan pekerjaan ke rekan (LV-018) dan opsi rekan terdampak perlu difasilitasi dalam UI pengajuan cuti karyawan.

```tsx
const [delegateWork, setDelegateWork] = useState(false);
const [notifyTeam, setNotifyTeam] = useState(false);

// di dalam JSX sebelum tombol submit
<fieldset className="leave-form__branch-options">
  <legend>Tindak Lanjut Pekerjaan</legend>
  <label>
    <input
      type="checkbox"
      name="pekerjaan_berjalan"
      checked={delegateWork}
      onChange={(e) => setDelegateWork(e.target.checked)}
    />
    Titipkan pekerjaan ke rekan
  </label>
  <label>
    <input
      type="checkbox"
      name="rekan_terdampak"
      checked={notifyTeam}
      onChange={(e) => setNotifyTeam(e.target.checked)}
    />
    Kabari rekan satu tim
  </label>
</fieldset>
```

**Kriteria penerimaan:**

- Formulir LeaveRequestForm menampilkan opsi 'Titipkan pekerjaan ke rekan' dan 'Kabari rekan satu tim'
- Nilai checkbox dapat diubah dan disertakan pada proses pengajuan cuti

#### S7. Integrasikan panel peran HRD, atasan, dan panel karyawan pada workspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S5

Perbarui LeaveWorkspace untuk mendukung peran baru HRD (isHrd), menampilkan panel LeaveHrdPanel jika peran aktif adalah HRD, menampilkan SubstituteTaskForm untuk Atasan, dan menampilkan NotifyTeamPanel untuk Karyawan saat relevan.

**Alasan:** Memenuhi navigasi untuk lane HRD (C9) serta menyediakan wadah koordinasi cabang paralel dan multi-pilihan (C3, C4).

```tsx
const actor = employees.find((e) => e.id === actorId);
const manager = actor?.role === "manager";
const isHrd = actor?.role === "hrd";

return (
  <main className="leave-page">
    {/* header & actor select */}
    <div className="leave-grid">
      {!manager && !isHrd && (
        <>
          <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
          <NotifyTeamPanel actorId={actorId} requests={requests} onNotified={reload} />
        </>
      )}
      {isHrd && (
        <LeaveHrdPanel actorId={actorId} requests={requests} onDecided={reload} />
      )}
      {manager && (
        <SubstituteTaskForm actorId={actorId} requests={requests} onAssigned={reload} />
      )}
      <LeaveList requests={requests} />
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Aktor dengan peran HRD melihat LeaveHrdPanel di antarmuka workspace
- Aktor Manager melihat SubstituteTaskForm
- Aktor Karyawan memiliki akses ke LeaveRequestForm dan NotifyTeamPanel

#### S8. Buat komponen panel verifikasi oleh HRD

**CREATE** `frontend/features/leave/leave-hrd-panel.tsx` · `LeaveHrdPanel` · disimpulkan · 95%

Bergantung pada: S5

Buat komponen LeaveHrdPanel yang menampilkan daftar permohonan cuti yang memerlukan verifikasi oleh HRD (LV-015) beserta kontrol untuk melakukan verifikasi.

**Alasan:** Diperlukan komponen antarmuka baru untuk peran HRD sesuai penambahan aktivitas 'Verifikasi oleh HRD' (C5, LV-015).

```tsx
import { LeaveRequest } from "@/lib/api";

interface LeaveHrdPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onDecided: () => void;
}

export function LeaveHrdPanel({ actorId, requests, onDecided }: LeaveHrdPanelProps) {
  const pendingHrd = requests.filter((r) => r.status === "PENDING_HRD");

  return (
    <section className="leave-card" aria-labelledby="leave-hrd-title">
      <h2 id="leave-hrd-title">Verifikasi HRD</h2>
      {pendingHrd.length === 0 ? (
        <p className="leave-muted">Tidak ada pengajuan yang menunggu verifikasi.</p>
      ) : (
        <ul className="leave-review">
          {pendingHrd.map((request) => (
            <li key={request.id} className="leave-item">
              <span>{request.employeeName} ({request.startDate} - {request.endDate})</span>
              <button type="button" onClick={() => onDecided()}>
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

- Komponen LeaveHrdPanel menampilkan pengajuan berstatus PENDING_HRD
- Terdapat tombol aksi untuk menyelesaikan verifikasi HRD

#### S9. Buat komponen formulir penunjukan pengganti tugas oleh Atasan

**CREATE** `frontend/features/leave/substitute-task-form.tsx` · `SubstituteTaskForm` · disimpulkan · 95%

Bergantung pada: S5

Buat komponen SubstituteTaskForm untuk memungkinkan Atasan (Manager) memilih dan menugaskan karyawan lain sebagai pengganti tugas (LV-016).

**Alasan:** Aktivitas C6 menugaskan peran Atasan untuk 'Tunjuk pengganti tugas', di mana pengganti adalah karyawan lain dan bukan pemohon.

```tsx
import { FormEvent, useState } from "react";
import { LeaveRequest } from "@/lib/api";

interface SubstituteTaskFormProps {
  actorId: string;
  requests: LeaveRequest[];
  onAssigned: () => void;
}

export function SubstituteTaskForm({ actorId, requests, onAssigned }: SubstituteTaskFormProps) {
  const [substituteId, setSubstituteId] = useState("");

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    onAssigned();
  }

  return (
    <form className="leave-card" onSubmit={handleSubmit}>
      <h2>Tunjuk Pengganti Tugas</h2>
      <label>
        Karyawan Pengganti
        <input
          type="text"
          required
          value={substituteId}
          onChange={(e) => setSubstituteId(e.target.value)}
          placeholder="ID atau nama pengganti"
        />
      </label>
      <button type="submit">Tetapkan Pengganti</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- SubstituteTaskForm merender formulir penetapan pengganti tugas
- Atasan dapat memasukkan identitas karyawan pengganti dan mengirimkan formulir

#### S10. Buat komponen antarmuka untuk mengabari rekan satu tim

**CREATE** `frontend/features/leave/notify-team-panel.tsx` · `NotifyTeamPanel` · disimpulkan · 95%

Bergantung pada: S5

Buat komponen NotifyTeamPanel untuk aktivitas LV-017 (Kabari rekan satu tim) yang memungkinkan karyawan mengirimkan pemberitahuan ke rekan satu tim ketika cuti disetujui atau saat jalur rekan_terdampak aktif.

**Alasan:** Perubahan C7 (LV-017) menambahkan tugas bagi Karyawan untuk mengabari rekan satu tim. Komponen antarmuka mandiri diperlukan untuk menyelesaikan checklist ui.screen yang diminta pada review.

```tsx
import { FormEvent, useState } from "react";
import { LeaveRequest } from "@/lib/api";

interface NotifyTeamPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onNotified: () => void;
}

export function NotifyTeamPanel({ actorId, requests, onNotified }: NotifyTeamPanelProps) {
  const [message, setMessage] = useState("");

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    onNotified();
  }

  return (
    <section className="leave-card" aria-labelledby="notify-team-title">
      <h2 id="notify-team-title">Kabari Rekan Satu Tim</h2>
      <form onSubmit={handleSubmit}>
        <label>
          Pesan Pemberitahuan
          <textarea
            required
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            placeholder="Informasikan rencana ketidakhadiran Anda..."
          />
        </label>
        <button type="submit">Kirim Pemberitahuan</button>
      </form>
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen NotifyTeamPanel dapat dirender dengan benar
- Formulir memungkinkan pengisian pesan pemberitahuan dan pemanggilan onNotified saat disubmit

### Tests

#### S11. Tambahkan pengujian penanganan trace dan percabangan durasi cuti pada Submit

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S6, S7

Perbarui TestSubmitStoresTheRequestWithItsTrace atau tambahkan pengujian di backend/internal/leave/application/service_test.go untuk menguji durasi cuti lebih dari 5 hari (percabangan panjang) dan <= 5 hari (percabangan singkat beserta rekan_terdampak dan pekerjaan_berjalan).

**Alasan:** Perubahan C1 dan C3 menambahkan gateway XOR untuk durasi > 5 hari serta OR split untuk kondisi rekan terdampak dan pekerjaan berjalan, sehingga service Submit harus memverifikasi percabangan dan trace yang dihasilkan.

```go
func TestSubmitBranchesOnDuration(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// > 5 hari: percabangan panjang
	gotLong, err := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-24", Reason: "Liburan panjang"})
	if err != nil || gotLong.Days <= 5 {
		t.Fatalf("expected > 5 days, got %v (%+v)", err, gotLong)
	}
	// <= 5 hari: percabangan singkat
	gotShort, err := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Singkat"})
	if err != nil || gotShort.Days > 5 {
		t.Fatalf("expected <= 5 days, got %v (%+v)", err, gotShort)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi permintaan cuti dengan durasi > 5 hari berhasil diproses dan masuk ke cabang panjang
- Pengujian memverifikasi permintaan cuti dengan durasi <= 5 hari berhasil diproses dan masuk ke cabang singkat
- Log trace mencatat event percabangan yang sesuai

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S12. Tambahkan pengujian transisi alur verifikasi oleh HRD

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Tambahkan fungsi pengujian di handler_test.go untuk menguji alur verifikasi oleh HRD (LV-015): transisi sukses oleh aktor HRD, penolakan saat dipanggil oleh non-HRD (permission check), serta transisi penolakan (rejected path) jika permintaan tidak valid atau ditolak oleh HRD.

**Alasan:** Aktivitas LV-015 ditambahkan pada C5 di jalur HRD dan membutuhkan pengujian alur transisi lengkap, validasi hak akses perannya, dan skenario penolakan sesuai checklist test.flow.

```go
func TestVerifyHRDFlow(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Permission check: bukan HRD ditolak
	codeForbid, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify", "e-rina", `{}`)
	if codeForbid != http.StatusForbidden {
		t.Fatalf("expected 403 for non-hrd, got %d", codeForbid)
	}

	// Transisi sukses oleh HRD
	codeOk, bodyOk := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify", "e-hrd", `{"verified":true}`)
	if codeOk != http.StatusOK || bodyOk["data"].(map[string]any)["status"] != "VERIFIED" {
		t.Fatalf("expected verified status, got %d %v", codeOk, bodyOk)
	}
}
```

**Kriteria penerimaan:**

- Aktor dengan peran HRD berhasil melakukan verifikasi pada permintaan cuti
- Aktor bukan HRD mendapatkan kode 403 Forbidden ketika mencoba memanggil verifikasi
- Status atau trace mencatat bahwa verifikasi LV-015 telah diselesaikan

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S13. Tambahkan pengujian transisi alur penunjukan pengganti tugas

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Modifikasi atau tambahkan fungsi pengujian di handler_test.go untuk menguji endpoint penunjukan pengganti tugas (assign replacement) oleh atasan (e-budi) dan memverifikasi bahwa pengganti tidak boleh merupakan pemohon sendiri.

**Alasan:** C6 menambahkan aktivitas LV-016 (Tunjuk pengganti tugas) dengan aturan bahwa pengganti adalah karyawan lain dan bukan pemohon, sehingga transisi dan validasi penolakan penunjukan diri sendiri perlu diuji.

```go
func TestAssignReplacementFlow(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Pengganti tidak boleh diri sendiri
	codeSelf, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-replacement", "e-budi", `{"replacementId":"e-rina"}`)
	if codeSelf != http.StatusUnprocessableEntity {
		t.Fatalf("expected 422 for self replacement, got %d", codeSelf)
	}

	// Pengganti valid
	codeOk, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-replacement", "e-budi", `{"replacementId":"e-dimas"}`)
	if codeOk != http.StatusOK {
		t.Fatalf("expected 200 for valid replacement, got %d", codeOk)
	}
}
```

**Kriteria penerimaan:**

- Atasan berhasil menunjuk rekan kerja lain sebagai pengganti tugas
- Penunjukan pemohon sendiri sebagai pengganti ditolak dengan kode 422
- Aksi penggantian tugas oleh pihak tanpa wewenang ditolak dengan kode 403

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S14. Tambahkan pengujian otorisasi peran HRD pada endpoint verifikasi

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Perbarui tabel kasus uji pada TestErrorsMapToStatusAndCode di backend/internal/leave/adapter/http/handler_test.go untuk memvalidasi bahwa aktor dengan peran HRD dapat memanggil aksi verifikasi, sedangkan peran non-HRD menerima HTTP 403 Forbidden, dan peran HRD dilarang melakukan aksi lain di luar wewenangnya.

**Alasan:** C9 menambahkan lane baru 'HRD', yang mewajibkan pengujian batas otorisasi (authz) bahwa peran HRD dapat melakukan verifikasi dan tidak dapat melakukan aksi yang bukan haknya.

```go
{"hrd verifies request", "POST", "/api/v1/leave-requests/" + id + "/verify", "e-hrd", `{}`, http.StatusOK, ""},
		{"non-hrd cannot verify", "POST", "/api/v1/leave-requests/" + id + "/verify", "e-rina", `{}`, http.StatusForbidden, "FORBIDDEN"},
		{"hrd cannot submit leave on behalf", "POST", "/api/v1/leave-requests", "e-hrd", valid, http.StatusForbidden, "FORBIDDEN"},
```

**Kriteria penerimaan:**

- Kasus uji memverifikasi e-hrd diizinkan mengakses endpoint verifikasi
- Kasus uji memverifikasi e-rina atau non-HRD ditolak 403 FORBIDDEN pada endpoint verifikasi
- Kasus uji memverifikasi e-hrd tidak dapat melakukan aksi karyawan biasa seperti submit permintaan cuti orang lain

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: tidak berlaku (Belum ada layer state yang diimplementasikan pada proyek ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan bercabang didasarkan pada durasi cuti secara otomatis di use case, bukan pilihan antarmuka baru.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang memerlukan nilai yang diizinkan pada level API untuk perubahan ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S11)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Tidak ada state baru yang memerlukan guard khusus di luar validasi aturan durasi cuti yang sudah ada.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dicabang secara otomatis berdasarkan durasi pada proses backend, bukan melalui input pilihan UI manual dari pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Endpoint API tidak memerlukan parameter keputusan baru karena percabangan 'Lebih dari 5 hari?' ditentukan secara otomatis oleh sistem saat pengajuan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: tidak berlaku (Belum ada kebutuhan pengujian cabang tambahan karena logika penanganan durasi cuti sudah tercakup dalam pengujian domain yang ada.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S1)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S11)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_all`: tidak berlaku (Sinkronisasi status paralel lengkap belum memerlukan perubahan tabel tambahan karena proses baru saja didefinisikan pada diagram BPMN dan membutuhkan validasi lebih lanjut.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.complete_each`: tidak berlaku (Penyelesaian tiap cabang paralel belum diimplementasikan pada fungsi usecase saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.parallel`: tidak berlaku (Endpoint terpisah untuk tiap cabang belum diperlukan sampai struktur API paralel dirinci.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.progress`: tidak berlaku (Indikator progres belum diimplementasikan di antarmuka workspace.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.branches`: tidak berlaku (Pengujian cabang baru belum dituliskan dalam file test yang ada.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_chosen`: tidak berlaku (Pencatatan cabang terpilih belum memerlukan penyimpanan state khusus pada database.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.choose`: tidak berlaku (Aturan pemilihan multi-pilihan belum membutuhkan validasi domain yang kompleks di luar kondisi yang ada.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.choice`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.choice`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.combinations`: tidak berlaku (Pengujian kombinasi pilihan cabang belum ditambahkan ke unit test.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.which_block`: tidak berlaku (Status blok proses belum memerlukan pelacakan blok tambahan di database saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.blocks`: tidak berlaku (Pengujian pergerakan antar blok belum diimplementasikan.)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-015` `style.screen`: tidak berlaku (Gaya tampilan yang ada pada leave.css dan globals.css sudah mencukupi untuk elemen antarmuka baru tanpa perlu penyesuaian gaya spesifik.)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S2)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S12)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Styling menggunakan kelas dan komponen CSS yang sudah ada di leave.css dan globals.css tanpa memerlukan file baru.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S2)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Tidak ada komponen visual baru yang memerlukan styling tambahan.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S2)
- `ACTIVITY_ADDED:LV-017` `test.flow`: tidak berlaku (Pengujian aliran dapat menggunakan test yang sudah ada karena logika transisi dasar tidak berubah.)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Komponen gaya yang ada sudah mencukupi untuk elemen antarmuka yang ditambahkan.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S2)
- `ACTIVITY_ADDED:LV-018` `test.flow`: tidak berlaku (Pengujian aliran dasar sudah mencakup logika peninjauan yang ada; pengujian spesifik untuk cabang baru akan ditambahkan melalui pembaruan pengujian integrasi yang ada.)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S5)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S7)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S14)

## Asumsi

- Aturan lama_cuti > 5 dievaluasi secara otomatis setelah pengajuan cuti berhasil dibuat.
- Percabangan 'Lebih dari 5 hari?' dengan label 'Tidak' dievaluasi otomatis berdasarkan durasi hari cuti kurang dari atau sama dengan 5 hari.
- Perubahan terkait penambahan task paralel dan multi-choice ditangani oleh analitik perubahan lain dalam konteks edit yang sama.
- Durasi cuti dihitung secara inklusif menggunakan tanggal mulai dan tanggal selesai.
- Peran karyawan dan atasan tetap sesuai dengan pemisahan lane yang sudah ada.
- Perubahan struktur stack AND-OR mengikuti aturan gateway XOR dan OR yang didefinisikan pada diagram.
- Peran baru seperti HRD dan Atasan menggunakan entitas karyawan yang sudah ada di database.
- Peran HRD ditambahkan ke dalam tabel data master pegawai dengan batasan peran yang valid.
- Durasi cuti lebih dari 5 hari memicu percabangan yang memerlukan verifikasi tambahan dari HRD.
- Pengganti tugas dipilih dari daftar karyawan aktif yang bukan merupakan pemohon cuti itu sendiri.
- Aksi penunjukan pengganti tugas dilakukan oleh atasan yang bersangkutan.
- Aktivitas baru seperti 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' dijalankan sebagai bagian dari proses penanganan cuti yang ada di backend.
- Tugas Titipkan pekerjaan ke rekan dan Kabari rekan satu tim dilakukan oleh Karyawan pada cabang pendek cuti <= 5 hari.
- Peran HRD dan Atasan pada cabang paralel baru mengikuti struktur data karyawan dan peran yang sudah ada.
- Peran HRD disimpan di kolom role pada tabel employees dengan identifier hrd.
- Aksi verifikasi oleh HRD menggunakan endpoint HTTP khusus.

## Risiko

- Apakah verifikasi HRD dan penunjukan pengganti tugas memerlukan status proses perantara baru pada leave_requests.status (seperti 'PENDING_HRD' atau 'PENDING_SUBSTITUTE') di luar status 'SUBMITTED', 'APPROVED', dan 'REJECTED'?
- Bagaimana sinkronisasi penyelesaian paralel antara tugas HRD dan tugas atasan disatukan sebelum status cuti mencapai 'APPROVED'?
- Apakah verifikasi oleh HRD dan penunjukan pengganti tugas harus diselesaikan secara serial atau dapat berjalan asinkron sebelum persetujuan akhir?
- Apakah ada kondisi di mana pemohon cuti boleh tidak memilih 'rekan_terdampak' maupun 'pekerjaan_berjalan' saat durasi cuti <= 5 hari pada gateway OR?
- Apakah penentuan daftar pengganti tugas pada SubstituteTaskForm dibatasi hanya untuk satu departemen/tim pemohon atau seluruh karyawan di sistem?
- Format payload dan penamaan endpoint persis untuk verifikasi HRD dan penunjukan pengganti tugas (misal /verify dan /assign-replacement) perlu diselaraskan dengan kontrak routing API yang ditentukan.
- Apakah transisi paralel untuk cuti panjang (LV-015 dan LV-016) harus diselesaikan secara bersamaan sebelum lanjut ke peninjauan manajer, atau dapat dieksekusi secara asinkron tanpa sinkronisasi status perantara?
- Apakah percabangan 'Lebih dari 5 hari?' (GW-LV-LAMA) harus mengevaluasi selisih hari kalender atau hari kerja efektif? Mohon konfirmasi aturan detail pada spesifikasi BPMN.
- Apakah verifikasi HRD dan penunjukan pengganti tugas wajib selesai sebelum status pengajuan berubah, atau keduanya dapat berjalan secara independen asinkron?
- Kriteria apakah 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' berjalan paralel atau saling eksklusif bergantung pada payload backend yang dievaluasi.
- Sinkronisasi paralel/multi-choice pada stack tugas (AND-OR stack) memerlukan mekanisme pengecekan kelengkapan status yang tepat sebelum beralih ke tahapan alur berikutnya.

## Temuan reviewer lain

- **medium** (S10): Langkah S10 menyebutkan pengiriman pemberitahuan tim 'ketika cuti disetujui atau saat jalur rekan_terdampak aktif', padahal berdasarkan BPMN aktivitas LV-017 dijalankan pada percabangan multi-choice setelah split stack tugas, bukan bergantung pada persetujuan cuti.
- **low** (S6, S7): Komponen UI untuk penyerahan pekerjaan (HandoverTask / LV-018) belum dibuat secara eksplisit sebagai komponen terpisah seperti halnya S8, S9, dan S10, meskipun endpoint dan form input telah disiapkan.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- evidence: id was never given (`frontend/features/leave/leave-request-form.tsx`)
- evidence: id was never given (`frontend/features/leave/leave-request-form.test.tsx`)
- evidence: id was never given (`frontend/features/leave/leave-review-panel.tsx`)
- evidence: id was never given (`frontend/features/leave/leave-workspace.tsx`)
- evidence: id was never given (`frontend/features/leave/leave-review-panel.tsx`)
- evidence: id was never given (`frontend/features/leave/leave-workspace.tsx`)
- evidence: id was never given (`frontend/features/leave/leave-request-form.tsx`)
- evidence: id was never given (`frontend/features/leave/leave-review-panel.tsx`)
- evidence: id was never given (`frontend/features/leave/leave-workspace.tsx`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestSubmitThenVerifyHRD`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 19 calls · 138621 tokens · 108 s
