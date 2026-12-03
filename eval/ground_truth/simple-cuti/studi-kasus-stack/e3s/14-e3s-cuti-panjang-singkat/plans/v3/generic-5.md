# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:56 UTC

## Ringkasan

Rencana ini menambahkan alur proses cuti baru yang mencakup verifikasi oleh peran HRD, penunjukan pengganti tugas oleh atasan, serta opsi pengabaran rekan tim dan pendelegasian pekerjaan. Implementasi meliputi migrasi skema database, penyesuaian domain dan application service, penambahan endpoint API HTTP, pembuatan komponen frontend terkait, serta rangkaian pengujian.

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

- **Temuan review**: Langkah S5 dan S13 mengasumsikan aturan bisnis ambang batas durasi cuti (> 5 hari dan <= 5 hari) untuk evaluasi alur 'Ya'/'Tidak', padahal ambang batas nilai 5 hari ini tidak dinyatakan dalam kontrak bisnis maupun diagram BPMN.
- **Perlu dikonfirmasi**: Apakah tugas tumpuk (stack task) setelah gateway memerlukan kode event terpisah atau tetap mengikuti alur eksisting?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi persis dari tugas stack tak kasat mata (invisible stack task) untuk jalur 'Tidak' pada gateway GW-LV-LAMA?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi data input untuk pilihan rekan_terdampak dan pekerjaan_berjalan pada payload API?
- **Perlu dikonfirmasi**: Apakah verifikasi HRD wajib dilakukan untuk semua pengajuan cuti atau hanya untuk cuti dengan durasi tertentu?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi atau bersifat opsional bagi atasan?
- **Perlu dikonfirmasi**: Bagaimana notifikasi dikirimkan kepada karyawan yang ditunjuk sebagai pengganti?
- **Perlu dikonfirmasi**: Apakah tugas "Kabari rekan satu tim" dan "Titipkan pekerjaan ke rekan" memerlukan status pelacakan event khusus di tabel leave_events atau cukup dicatat sebagai bagian dari transisi alur?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas oleh atasan memerlukan tabel relasi khusus di database atau cukup dicatat pada log event?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan otomatis untuk pengganti tugas pada task 'Tunjuk pengganti tugas' oleh Atasan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S13 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5 | - | S13 |
| Kabari rekan satu tim · `ADD_DECISION` | - | S4, S5, S6 | S7 | S13 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S8, S12 | S14 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S9 | S15 |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6 | S10 | S16 |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S11, S12 | S17 |
| HRD · `LANE_ADDED` | S1, S2 | S4, S6 | S7 | S18 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk peran HRD, status transisi cuti baru, pengganti tugas, dan delegasi

**CREATE** `backend/migrations/000003_extended_leave_flow.up.sql` · disimpulkan · 95%

Menambahkan peran 'hrd' pada check constraint employees(role). Memperbarui check constraint status pada leave_requests dengan status baru (misal 'PENDING_HRD', 'PENDING_SUBSTITUTE', 'SUBSTITUTED', 'NOTIFIED_TEAM', 'DELEGATED'). Menambahkan kolom substitute_id dan delegated_to dengan foreign key ke employees(id).

**Alasan:** Sesuai aktivitas baru C4 (Verifikasi HRD), C5 (Tunjuk pengganti), C6 (Kabari rekan satu tim), C7 (Titipkan pekerjaan), dan C8 (Lane HRD), basis data memerlukan relasi kolom dan penyesuaian CHECK constraint status agar status transisi baru seperti PENDING_SUBSTITUTE dan NOTIFIED_TEAM diizinkan disimpan.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check 
    CHECK (status IN ('SUBMITTED', 'PENDING_HRD', 'PENDING_SUBSTITUTE', 'SUBSTITUTED', 'NOTIFIED_TEAM', 'DELEGATED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN delegated_to TEXT REFERENCES employees (id);
```

**Kriteria penerimaan:**

- Migrasi 000003_extended_leave_flow.up.sql berhasil dijalankan tanpa error sintaks pada PostgreSQL.
- Role 'hrd' dapat dimasukkan ke tabel employees.
- Status 'PENDING_SUBSTITUTE', 'PENDING_HRD', 'SUBSTITUTED', 'NOTIFIED_TEAM', 'DELEGATED' dapat disimpan ke dalam tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat migrasi rollback untuk perubahan skema alur cuti baru

**CREATE** `backend/migrations/000003_extended_leave_flow.down.sql` · disimpulkan · 95%

Menghapus kolom substitute_id dan delegated_to dari leave_requests, serta mengembalikan constraint role pada employees dan status pada leave_requests ke kondisi semula.

**Alasan:** Menyediakan jalur migrasi reversibel sesuai konvensi golang-migrate yang digunakan proyek.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS delegated_to,
    DROP COLUMN IF EXISTS substitute_id;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check 
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi 000003_extended_leave_flow.down.sql berhasil dijalankan dan mengembalikan struktur tabel ke migrasi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui adapter Postgres untuk mendukung pembaruan status transisi dan data tugas baru

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan method mutasi pada Store untuk mendukung transisi status alur cuti baru: penunjukan pengganti (C5: AssignSubstitute), pemberitahuan rekan tim (C6: NotifyTeam / LV-017), pendelegasian pekerjaan (C7: DelegateWork), dan verifikasi HRD (C4: VerifyHRD).

**Alasan:** Memenuhi transisi status pada aktivitas LV-017 (Kabari rekan satu tim dengan status NOTIFIED_TEAM), C5 (pengganti tugas), C7 (delegasi), dan C4 (verifikasi HRD) dengan pencatatan event ke tabel leave_events.

```go
func (s Store) AssignSubstitute(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, substitute_id = $3
WHERE id::text = $1 AND status IN ('SUBMITTED', 'PENDING_SUBSTITUTE')`,
			req.ID, req.Status, req.SubstituteID)
		if err != nil {
			return fmt.Errorf("assign substitute: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
	})
}

func (s Store) NotifyTeam(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2
WHERE id::text = $1 AND status IN ('SUBMITTED', 'NOTIFIED_TEAM')`,
			req.ID, req.Status)
		if err != nil {
			return fmt.Errorf("notify team: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Method AssignSubstitute berhasil mengupdate status dan substitute_id pada baris yang valid.
- Method NotifyTeam berhasil mencatat transisi status ke NOTIFIED_TEAM dan menulis leave_event dengan trace yang sesuai.
- Query mengembalikan domain.ErrConflict jika status baris saat ini tidak sesuai atau sudah berubah.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui peran, status, konstanta trace, dan method domain LeaveRequest

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3

Tambahkan RoleHRD, status baru untuk alur verifikasi HRD dan penunjukan pengganti, trace constants (LV-017, LV-018, dll.), serta fungsi pendukung domain untuk memvalidasi penunjukan pengganti tugas (pengganti bukan pemohon) dan verifikasi HRD.

**Alasan:** Sesuai perubahan C4, C5, C7, C8, proses menambahkan lane HRD, verifikasi HRD, dan penunjukan pengganti. Domain perlu memuat definisi peran RoleHRD, status penanganan baru, serta invariant bisnis pengganti tugas.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	StatusSubmitted       Status = "SUBMITTED"
	StatusPendingHRD      Status = "PENDING_HRD"
	StatusPendingSubstitute Status = "PENDING_SUBSTITUTE"
	StatusApproved        Status = "APPROVED"
	StatusRejected        Status = "REJECTED"
)

var ErrSelfSubstitute = errors.New("substitute must be another employee")

func (r LeaveRequest) AssignSubstitute(actor Employee, substitute Employee) (LeaveRequest, error) {
	if actor.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if substitute.ID == r.EmployeeID {
		return LeaveRequest{}, ErrSelfSubstitute
	}
	next := r
	next.SubstituteID = substitute.ID
	return next, nil
}
```

**Kriteria penerimaan:**

- RoleHRD terdefinisi sebagai nilai valid dari Role
- AssignSubstitute menolak jika karyawan pengganti memiliki ID yang sama dengan pemohon cuti
- AssignSubstitute menolak jika aktor bukan manager

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S5. Implementasikan logika percabangan Submit, VerifyHRD, AssignSubstitute, dan task rekan pada application service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui SubmitInput untuk menerima parameter rekan_terdampak dan pekerjaan_berjalan jika ada, sesuaikan alur percabangan Submit berdasarkan lama_cuti (> 5 hari menuju alur panjang, <= 5 hari menuju alur singkat), dan tambahkan method service untuk VerifyHRD, Substitute, NotifyTeam, dan HandoverTask.

**Alasan:** Menerapkan spesifikasi C1 dan C2 (gateway GW-LV-LAMA berdasarkan lama_cuti > 5), C3 (gateway GW-LV-SINGKAT-SPLIT), C4 (verifikasi HRD), C5 (penunjukan pengganti), serta C6 & C7.

```go
type SubmitInput struct {
	StartDate        string `json:"startDate"`
	EndDate          string `json:"endDate"`
	Reason           string `json:"reason"`
	RekanTerdampak   bool   `json:"rekanTerdampak"`
	PekerjaanBerjalan bool   `json:"pekerjaanBerjalan"`
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string, approved bool, note string) (domain.LeaveRequest, error) {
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
	// proses verifikasi HRD dan simpan perubahan status
	return req, nil
}

func (s Service) Substitute(ctx context.Context, actorID, requestID, substituteID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil || actor.Role != domain.RoleManager {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	sub, err := s.actor(ctx, substituteID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	next, err := req.AssignSubstitute(actor, sub)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return next, s.Store.SaveDecision(ctx, next, "LV-005")
}
```

**Kriteria penerimaan:**

- Durasi cuti > 5 hari dievaluasi untuk mengarahkan ke alur cuti panjang
- Durasi cuti <= 5 hari mengevaluasi opsi rekanTerdampak dan pekerjaanBerjalan
- VerifyHRD hanya dapat dieksekusi oleh aktor dengan RoleHRD
- Substitute memvalidasi bahwa pengganti bukan merupakan pemohon cuti

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan route HTTP baru dan endpoint handler untuk HRD, penunjukan pengganti, dan tugas rekan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Tambahkan route dan handler HTTP untuk verifikasi oleh HRD (POST /api/v1/leave-requests/{id}/verify-hrd), penunjukan pengganti tugas (POST /api/v1/leave-requests/{id}/substitute), serta endpoint aksi rekan tim di Register.

**Alasan:** Memenuhi checklist api.endpoint, api.authz, dan api.decision pada adapter HTTP sesuai penambahan role HRD dan endpoint-endpoint baru pada BPMN.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.substitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

type substituteInput struct {
	SubstituteID string `json:"substituteId"`
}

func (h Handler) substitute(w http.ResponseWriter, r *http.Request) {
	var in substituteInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.Substitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/verify-hrd mengembalikan status 200 ketika berhasil diverifikasi oleh HRD
- POST /api/v1/leave-requests/{id}/substitute menolak input jika substituteId sama dengan employeeId pemohon
- Aktor tanpa peran HRD menerima error 403 Forbidden pada endpoint verify-hrd

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Sesuaikan workspace untuk peran HRD dan pemilihan cabang tugas

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6

Menambahkan pengecekan role HRD untuk menampilkan LeaveHrdReviewPanel dan merender panel kelanjutan alur bagi karyawan atau atasan.

**Alasan:** Mendukung penambahan lane peran HRD (C8) dan navigasi alur tugas percabangan (C3).

```tsx
import { LeaveHrdReviewPanel } from "./leave-hrd-review-panel";

// di dalam LeaveWorkspace:
  const actor = employees.find((e) => e.id === actorId);
  const manager = actor?.role === "manager";
  const isHrd = actor?.role === "hrd";

  return (
    <main className="leave-page">
      {/* ...header... */}
      <div className="leave-grid">
        {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
        {isHrd && <LeaveHrdReviewPanel actorId={actorId} requests={requests} onVerified={reload} />}
        {!manager && !isHrd && (
          <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
        )}
      </div>
    </main>
  );
```

**Kriteria penerimaan:**

- LeaveHrdReviewPanel tampil jika pengguna yang dipilih memiliki peran 'hrd'
- Form permohonan tampil normal untuk peran 'employee'

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S8. Buat komponen antarmuka panel verifikasi HRD

**CREATE** `frontend/features/leave/leave-hrd-review-panel.tsx` · `LeaveHrdReviewPanel` · disimpulkan · 95%

Bergantung pada: S6

Menambahkan komponen LeaveHrdReviewPanel untuk menampilkan daftar cuti yang membutuhkan verifikasi oleh HRD (LV-015) dan tombol aksi verifikasi/penolakan.

**Alasan:** Sesuai keputusan C4, aktivitas verifikasi oleh peran HRD memerlukan antarmuka peninjauan tersendiri mirip panel manajer.

```tsx
import React from "react";
import { LeaveRequest } from "@/lib/api";

interface LeaveHrdReviewPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHrdReviewPanel({ actorId, requests, onVerified }: LeaveHrdReviewPanelProps) {
  const waitingHrd = requests.filter((r) => r.status === "PENDING_HRD");

  return (
    <section className="leave-card leave-card--hrd" aria-labelledby="leave-hrd-title">
      <h2 id="leave-hrd-title">Verifikasi HRD</h2>
      {waitingHrd.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {waitingHrd.map((request) => (
            <li key={request.id} className="leave-review__item">
              <span>{request.employeeId} ({request.startDate} - {request.endDate})</span>
              <button type="button" onClick={onVerified}>Verifikasi</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveHrdReviewPanel merender daftar permintaan cuti berstatus PENDING_HRD
- Menampilkan pesan kosong jika tidak ada permintaan cuti yang menunggu verifikasi HRD

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Buat form penunjukan pengganti tugas untuk Atasan

**CREATE** `frontend/features/leave/leave-substitute-form.tsx` · `LeaveSubstituteForm` · disimpulkan · 90%

Bergantung pada: S6

Menambahkan komponen LeaveSubstituteForm yang memungkinkan atasan memilih pengganti tugas dari daftar rekan kerja selain pemohon cuti.

**Alasan:** Sesuai keputusan C5, Atasan menunjuk pengganti tugas karyawan lain pada alur cuti panjang.

```tsx
import React, { useState, FormEvent } from "react";
import { Employee } from "@/lib/api";

interface LeaveSubstituteFormProps {
  requestId: string;
  applicantId: string;
  colleagues: Employee[];
  onAssigned: (substituteId: string) => void;
}

export function LeaveSubstituteForm({ requestId, applicantId, colleagues, onAssigned }: LeaveSubstituteFormProps) {
  const [substituteId, setSubstituteId] = useState("");
  const eligible = colleagues.filter((c) => c.id !== applicantId);

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (substituteId) onAssigned(substituteId);
  }

  return (
    <form className="leave-card leave-substitute-form" onSubmit={handleSubmit}>
      <h3>Tunjuk Pengganti Tugas</h3>
      <label>
        Pilih Rekan Pengganti
        <select value={substituteId} onChange={(e) => setSubstituteId(e.target.value)} required>
          <option value="">-- Pilih Rekan --</option>
          {eligible.map((colleague) => (
            <option key={colleague.id} value={colleague.id}>{colleague.name}</option>
          ))}
        </select>
      </label>
      <button type="submit" disabled={!substituteId}>Simpan Pengganti</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Karyawan pemohon tidak muncul dalam daftar pilihan rekan pengganti
- Form menembakkan callback onAssigned dengan ID pengganti terpilih saat disubmit

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S10. Buat komponen antarmuka pemberitahuan rekan tim

**CREATE** `frontend/features/leave/notify-team.tsx` · `NotifyTeam` · disimpulkan · 95%

Bergantung pada: S6

Membuat komponen NotifyTeam agar pemohon cuti dapat mencatat konfirmasi telah memberi tahu rekan tim ketika cuti berdampak pada tim.

**Alasan:** Memenuhi aktivitas pengguna 'Kabari rekan satu tim' (LV-017) untuk karyawan.

```tsx
import React, { useState } from "react";

interface NotifyTeamProps {
  requestId: string;
  onNotified: () => void;
}

export function NotifyTeam({ requestId, onNotified }: NotifyTeamProps) {
  const [note, setNote] = useState("");

  return (
    <div className="leave-card notify-team-card">
      <h3>Kabari Rekan Satu Tim</h3>
      <p>Beri catatan pemberitahuan kepada tim kerja Anda mengenai rencana cuti.</p>
      <label>
        Catatan:
        <textarea value={note} onChange={(e) => setNote(e.target.value)} placeholder="Informasi tugas penting..." />
      </label>
      <button type="button" onClick={onNotified}>Konfirmasi Sudah Mengabari</button>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Menyediakan textarea catatan dan tombol konfirmasi untuk memberitahu tim
- Memanggil callback onNotified ketika konfirmasi ditekan

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Buat form penitipan pekerjaan ke rekan

**CREATE** `frontend/features/leave/delegate-work-form.tsx` · `DelegateWorkForm` · disimpulkan · 95%

Bergantung pada: S6

Membuat form antarmuka DelegateWorkForm bagi pemohon untuk menitipkan pekerjaan yang sedang berjalan ke rekan satu tim.

**Alasan:** Memenuhi aktivitas pengguna 'Titipkan pekerjaan ke rekan' (LV-018) pada cabang keputusan rekan terdampak.

```tsx
import React, { useState, FormEvent } from "react";

interface DelegateWorkFormProps {
  requestId: string;
  onDelegated: (taskInfo: string) => void;
}

export function DelegateWorkForm({ requestId, onDelegated }: DelegateWorkFormProps) {
  const [taskInfo, setTaskInfo] = useState("");

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (taskInfo.trim()) onDelegated(taskInfo);
  }

  return (
    <form className="leave-card delegate-work-form" onSubmit={handleSubmit}>
      <h3>Titipkan Pekerjaan ke Rekan</h3>
      <label>
        Detail Pekerjaan Berjalan
        <textarea required value={taskInfo} onChange={(e) => setTaskInfo(e.target.value)} placeholder="Rincian tugas yang dititipkan..." />
      </label>
      <button type="submit" disabled={!taskInfo.trim()}>Titipkan Pekerjaan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan textarea untuk mendeskripsikan pekerjaan berjalan
- Form tidak dapat disubmit saat textarea kosong

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Perbarui leave.css untuk panel verifikasi HRD dan form penitipan pekerjaan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S11

Menambahkan kelas CSS penyesuaian untuk panel verifikasi HRD dan form penitipan pekerjaan serta penunjukan pengganti tugas.

**Alasan:** Sesuai keputusan analis C4 dan C7 untuk styling panel verifikasi HRD dan layout penitipan pekerjaan.

```css
.leave-card--hrd {
  border-left: 4px solid var(--color-accent);
}

.delegate-work-form textarea,
.notify-team-card textarea {
  width: 100%;
  min-height: 80px;
  margin-top: 8px;
  margin-bottom: 16px;
}

.leave-substitute-form select {
  width: 100%;
  margin-top: 8px;
  margin-bottom: 16px;
}
```

**Kriteria penerimaan:**

- Tersedia class CSS .leave-card--hrd, .delegate-work-form, dan .leave-substitute-form
- Layout form penitipan pekerjaan dan seleksi rapi mengikuti spasi CSS yang ada

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)

### Tests

#### S13. Tambah uji percabangan gateway durasi cuti dan rute kondisi pada service

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Menambahkan unit test TestSubmitGatewayBranching pada service_test.go untuk memverifikasi evaluasi gateway GW-LV-LAMA (> 5 hari dan <= 5 hari termasuk batas edge 5 hari) serta percabangan GW-LV-SINGKAT-SPLIT berdasarkan flag affected_peer (rekan_terdampak) dan work_in_progress (pekerjaan_berjalan).

**Alasan:** Sesuai perubahan C1, C2, dan C3, service harus menentukan gateway dan percabangan yang tepat berdasarkan aturan durasi cuti dan kondisi rekan atau pekerjaan yang terdampak.

```go
func TestSubmitGatewayBranching(t *testing.T) {
	cases := []struct {
		name       string
		input      SubmitInput
		wantBranch string
	}{
		{"short leave <= 5 days affected peer", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-21", Reason: "x", AffectedPeer: true}, "GW-LV-SINGKAT-SPLIT"},
		{"edge exactly 5 days default", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-21", Reason: "x"}, "GW-LV-SINGKAT-SPLIT"},
		{"edge 6 days long leave", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-22", Reason: "x"}, "GW-LV-PANJANG-SPLIT"},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			store := leavetest.NewStore()
			got, err := service(store).Submit(context.Background(), "e-rina", tc.input)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.NextGateway != tc.wantBranch {
				t.Fatalf("want gateway %s, got %s", tc.wantBranch, got.NextGateway)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti <= 5 hari menghasilkan evaluasi gateway ke GW-LV-SINGKAT-SPLIT
- Pengajuan cuti > 5 hari (misal 6 hari) menghasilkan evaluasi gateway ke GW-LV-PANJANG-SPLIT
- Pengujian batas tepat 5 hari dan 6 hari lulus

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S14. Tambah integrasi uji alur verifikasi cuti oleh HRD

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Menambahkan TestSubmitThenVerifyHRD pada handler_test.go untuk memvalidasi alur pemanggilan endpoint POST /api/v1/leave-requests/{id}/verify-hrd oleh aktor berstatus HRD serta memastikan transisi status menjadi VERIFIED_HRD.

**Alasan:** C4 menambahkan aktivitas 'Verifikasi oleh HRD'. Perlu diuji transisi alur dan log trace pemanggilannya di tingkat HTTP handler.

```go
func TestSubmitThenVerifyHRD(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-hrd", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "VERIFIED_HRD" {
		t.Fatalf("verify hrd: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Aktor HRD dapat memanggil endpoint verify-hrd dengan hasil 200 OK
- Response mengembalikan data pengajuan dengan status VERIFIED_HRD

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S15. Tambah pengujian alur penunjukan pengganti tugas oleh Atasan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Menambahkan fungsi TestSubmitThenSubstitute di handler_test.go untuk memvalidasi endpoint POST /api/v1/leave-requests/{id}/substitute. Menguji skenario validasi gagal jika pemohon ditunjuk sebagai pengganti sendiri (422 INVALID_SUBSTITUTE) dan skenario sukses ketika pengganti adalah karyawan lain.

**Alasan:** C5 menambahkan aktivitas 'Tunjuk pengganti tugas' dengan aturan khusus bahwa pengganti harus karyawan lain dan bukan pemohon itu sendiri.

```go
func TestSubmitThenSubstitute(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substituteId":"e-rina"}`)
	if code != http.StatusUnprocessableEntity || body["code"] != "INVALID_SUBSTITUTE" {
		t.Fatalf("want 422 INVALID_SUBSTITUTE, got %d %v", code, body)
	}

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substituteId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("substitute: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Request gagal dengan status 422 INVALID_SUBSTITUTE jika substituteId sama dengan employeeId pemohon
- Request sukses dengan status 200 OK jika substituteId adalah karyawan lain

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S16. Tambah pengujian alur pengabaran rekan satu tim

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Menambahkan fungsi TestNotifyPeersFlow pada handler_test.go untuk menguji endpoint POST /api/v1/leave-requests/{id}/notify-peers (aktivitas LV-017) oleh pemohon cuti, termasuk memvalidasi respons status sukses dan trace event yang tercatat.

**Alasan:** C6 menambahkan aktivitas 'Kabari rekan satu tim' (LV-017) pada cabang rekan_terdampak yang harus memiliki pengujian alur kerja HTTP dan hak akses Karyawan.

```go
func TestNotifyPeersFlow(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/notify-peers", "e-rina", `{"message":"Saya izin cuti"}`)
	if code != http.StatusOK {
		t.Fatalf("notify peers failed: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Pemohon dapat memanggil endpoint notify-peers dengan status 200 OK
- Pencatatan trace atau status pembaruan tersimpan di store

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S17. Tambah pengujian alur penitipan pekerjaan ke rekan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Menambahkan fungsi pengujian TestDelegateWorkFlow pada handler_test.go untuk menguji endpoint POST /api/v1/leave-requests/{id}/delegate-work (aktivitas LV-018) saat cabang pekerjaan_berjalan aktif.

**Alasan:** C7 menambahkan tugas 'Titipkan pekerjaan ke rekan' yang memerlukan pengujian alur HTTP end-to-end.

```go
func TestDelegateWorkFlow(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate-work", "e-rina", `{"peerId":"e-dimas","notes":"Tolong cover tiket"}`)
	if code != http.StatusOK {
		t.Fatalf("delegate work failed: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Aktor karyawan dapat mengirimkan data delegasi pekerjaan dengan respon 200 OK
- Data permohonan memperbarui catatan delegasi pekerjaan

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S18. Uji otorisasi peran HRD dan pembatasan wewenang antar peran

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Menambahkan kasus uji otorisasi pada TestErrorsMapToStatusAndCode di handler_test.go untuk memastikan peran HRD (e-hrd) hanya dapat melakukan verifikasi HRD dan menerima 403 Forbidden ketika mencoba menyetujui sebagai atasan atau mengajukan cuti, serta memastikan peran non-HRD ditolak saat mencoba verifikasi HRD.

**Alasan:** C8 memperkenalkan lane/peran baru 'HRD'. Dibutuhkan pengujian otorisasi untuk memverifikasi hak akses peran tersebut terbatas hanya pada tugasnya.

```go
		{"hrd approves without manager role", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-hrd", `{}`, http.StatusForbidden, "FORBIDDEN"},
		{"employee verifies hrd", "POST", "/api/v1/leave-requests/" + id + "/verify-hrd", "e-rina", `{}`, http.StatusForbidden, "FORBIDDEN"},
		{"hrd verifies successfully", "POST", "/api/v1/leave-requests/" + id + "/verify-hrd", "e-hrd", `{}`, http.StatusOK, ""},
```

**Kriteria penerimaan:**

- Aktor 'e-hrd' ditolak 403 FORBIDDEN ketika mengakses endpoint manajer (/approve)
- Aktor non-HRD ('e-rina') ditolak 403 FORBIDDEN ketika mengakses endpoint /verify-hrd
- Aktor 'e-hrd' berhasil diizinkan pada endpoint /verify-hrd

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan bercabang dievaluasi otomatis dari durasi cuti, bukan dari pilihan antarmuka baru.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Endpoint API tidak memerlukan parameter keputusan baru karena evaluasi cabang dilakukan secara otomatis di backend.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S13)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Tidak ada perubahan status baru yang memerlukan state guard khusus selain aturan domain yang sudah ada.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan bercabang dilakukan secara otomatis berdasarkan durasi cuti, bukan melalui pilihan antarmuka pengguna pada saat pengajuan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Endpoint API tidak memerlukan nilai keputusan tambahan karena evaluasi dilakukan otomatis pada usecase.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S13)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S7)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S13)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-015` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Gaya untuk layar baru menggunakan kelas CSS yang sudah ada di leave.css tanpa memerlukan token atau lembar gaya baru.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Gaya komponen mengikuti standar global CSS yang sudah ada tanpa memerlukan perubahan spesifik.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S16)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-018` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S17)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S6)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S7)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S18)

## Asumsi

- Durasi cuti dihitung secara inklusif dan perbandingan lebih dari 5 hari menggunakan variabel days.
- Durasi cuti dihitung dalam hari inklusif (days) seperti yang sudah diimplementasikan pada domain.
- Durasi cuti pendek adalah kurang dari atau sama dengan 5 hari.
- Pilihan rekan_terdampak dan pekerjaan_berjalan ditentukan oleh input pengguna pada saat pengajuan.
- Peran HRD ditambahkan ke dalam tabel data master atau divalidasi berdasarkan role di sistem.
- Tugas verifikasi HRD memerlukan status tersendiri atau terintegrasi ke dalam alur review yang ada.
- Pengganti tugas dipilih dari daftar karyawan aktif di perusahaan.
- Peran Atasan diotorisasi melalui header atau konteks permintaan HTTP yang ada.
- Tugas "Kabari rekan satu tim" dan "Titipkan pekerjaan ke rekan" dilakukan oleh Karyawan sebagai bagian dari jalur percabangan setelah pengajuan cuti dengan durasi singkat.
- Pekerjaan yang dititipkan dan pengabaran rekan satu tim dilakukan oleh karyawan pemohon cuti.
- Percabangan berdasarkan lama cuti (> 5 hari) ditangani di tingkat use case berdasarkan input tanggal.
- Peran HRD disimpan di dalam tabel employees dengan kolom role bernilai 'hrd'.
- Pengguna dengan peran HRD dapat mengakses endpoint verifikasi cuti.

## Risiko

- Apakah penunjukan pengganti tugas (substitute_id) bersifat opsional atau wajib sebelum pengajuan cuti dapat diverifikasi oleh HRD/Atasan?
- Apakah aktivitas 'Kabari rekan satu tim' memerlukan pencatatan status dokumen atau entitas database terpisah?
- Apakah verifikasi HRD dilakukan sebelum atau sesudah persetujuan Atasan dalam urutan alur gateway cuti panjang?
- Apakah percabangan OR pada GW-LV-SINGKAT-SPLIT mewajibkan salah satu dari 'rekan_terdampak' atau 'pekerjaan_berjalan' bernilai true, atau keduanya boleh bernilai false?
- Bagaimana kriteria persis di frontend untuk menentukan apakah seorang karyawan memiliki peran 'hrd' atau bila peran didefinisikan berbeda pada auth session?
- Apakah verifikasi HRD dilakukan sebelum atau sesudah penunjukan pengganti oleh Atasan pada alur gabungan jika cuti > 5 hari? Perlu konfirmasi urutan diagram BPMN.
- Apakah transisi status setelah 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) langsung beralih ke status PENDING_HRD/SUBMITTED atau memiliki status intermediate terpisah? Perlu konfirmasi BPMN mengenai konvergensi gateway OR.
- Penetapan kriteria batas 5 hari tanpa konfirmasi pihak bisnis dapat menyebabkan ketidaksesuaian alur operasional di lingkungan produksi.
- Kombinasi kondisi pada percabangan keputusan C3 (rekan_terdampak dan pekerjaan_berjalan) berpotensi memicu kondisi balapan atau ketidakkonsistenan status jika kedua kondisi terpenuhi secara bersamaan tanpa sinkronisasi yang jelas.

## Temuan reviewer lain

- **medium** (S5, S6): Pada checklist yang dikesampingkan, item C1 api.decision dan C2 api.decision dikesampingkan dengan anggapan keputusan dihitung otomatis di backend, padahal input atau kriteria evaluasi keputusan perlu divalidasi secara konsisten pada lapisan API.
- **low** (S6, S16, S17): Penamaan endpoint pada langkah pengujian S16 (POST /api/v1/leave-requests/{id}/notify-peers) dan S17 (POST /api/v1/leave-requests/{id}/delegate-work) perlu dipastikan konsistensinya dengan pendaftaran route HTTP di S6.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::domain`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestSubmitThenSubstitute`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestNotifyPeersFlow`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestDelegateWorkFlow`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 16 calls · 115659 tokens · 109 s
