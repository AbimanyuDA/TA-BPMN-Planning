# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:49 UTC

## Ringkasan

Rencana ini menambahkan alur proses cuti baru yang mencakup verifikasi oleh HRD, penunjukan pengganti oleh atasan, serta pemberitahuan atau serah terima tugas kepada rekan tim. Perubahan melibatkan migrasi database, model domain, application service, endpoint HTTP, antarmuka pengguna untuk HRD dan serah terima/notifikasi, serta pengujian terkait.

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

- **Temuan review**: Aturan penentuan cabang berdasarkan durasi cuti (IsLongLeave > 5 hari) ditambahkan sendiri pada langkah S3, S11, dan S12 tanpa ada spesifikasi ataupun kontrak bisnis di dalam BPMN untuk kondisi tersebut.
- **Temuan review**: Item checklist untuk transisi status dokumen (state.transition) pada task baru LV-015, LV-016, LV-017, dan LV-018 belum dialokasikan ke langkah implementasi manapun.
- **Belum ada langkahnya**: Status the document enters, and the transitions into and out of it (untuk: Added "Verifikasi oleh HRD" (HRD).; Added "Tunjuk pengganti tugas" (Atasan).; Added "Kabari rekan satu tim" (Karyawan) on a branch of a decision.; Added "Titipkan pekerjaan ke rekan" (Karyawan) on a branch of a decision.)
- **Perlu dikonfirmasi**: Apakah percabangan untuk lama cuti > 5 memerlukan penyimpanan status atau jejak audit (trace) khusus pada tabel leave_events?
- **Perlu dikonfirmasi**: Apakah tugas-tugas invisible stack task pada cabang singkat perlu direkam ke dalam tabel leave_events dengan trace khusus?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan pengganti tugas pada aktivitas 'Tunjuk pengganti tugas' oleh Atasan?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD memerlukan status baru tambahan pada tabel leave_requests atau cukup menggunakan pencatatan event pada leave_events?
- **Perlu dikonfirmasi**: Bagaimana bentuk antarmuka pemilihan karyawan pengganti tugas (dropdown atau pencarian) pada form penunjukan di sisi Atasan?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas bersifat wajib untuk semua pengajuan atau hanya untuk cuti tertentu?
- **Perlu dikonfirmasi**: Bagaimana bentuk validasi atau data spesifik yang harus dikirimkan saat Karyawan mengabari rekan satu tim?
- **Perlu dikonfirmasi**: Apakah hasil dari 'Titipkan pekerjaan ke rekan' memerlukan penyimpanan data khusus atau hanya penanda penyelesaian tugas?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S3, S4 | - | S11, S12 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S3, S4 | - | S12 |
| Kabari rekan satu tim · `ADD_DECISION` | - | S3, S4, S5 | S6 | S12 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S7, S10 | S13 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6 | S14 |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S8 | S15 |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S9 | S16 |
| HRD · `LANE_ADDED` | S1 | S3, S5 | - | - |

## Langkah per lapisan

### Database

#### S1. Buat migrasi database untuk status baru, substitute_id, dan role hrd

**CREATE** `backend/migrations/000003_extended_leave_process.up.sql` · disimpulkan · 95%

Menambahkan migration 000003 untuk memperbarui constraint role pada tabel employees agar mengizinkan 'hrd', menambahkan kolom substitute_id pada leave_requests, serta memperbarui CHECK constraint status pada leave_requests agar mencakup status baru ('VERIFIED_HRD', 'PENDING_SUBSTITUTE', 'TEAM_NOTIFIED', 'HANDED_OVER').

**Alasan:** Sesuai perubahan C4, C5, C6, C7, C8 serta E11 dan E12, aktivitas baru LV-015, LV-016, LV-017, dan LV-018 memerlukan dukungan status dan kolom database baru untuk menampung data dan membatasi transisi.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests ADD COLUMN substitute_id TEXT REFERENCES employees (id);

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'PENDING_SUBSTITUTE', 'VERIFIED_HRD', 'TEAM_NOTIFIED', 'HANDED_OVER', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003 berhasil dieksekusi tanpa error
- Tabel employees menerima role 'hrd'
- Kolom substitute_id terpasang pada leave_requests sebagai foreign key ke employees
- leave_requests menerima status 'VERIFIED_HRD', 'PENDING_SUBSTITUTE', 'TEAM_NOTIFIED', dan 'HANDED_OVER'

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

### Backend

#### S2. Perbarui Store adapter PostgreSQL untuk mendukung update status lanjutan dan pengganti

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan method SaveStatus dan SaveSubstitute di Store PostgreSQL untuk menyimpan status baru (LV-015, LV-016, LV-017, LV-018) dan substitute_id dengan mencatat audit event.

**Alasan:** Sesuai pola penulisan Create dan SaveDecision di Store, setiap mutasi status cuti dan data terkait harus ditulis ke leave_requests beserta pencatatan event ke leave_events.

```go
func (s Store) SaveSubstitute(ctx context.Context, reqID, substituteID, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET substitute_id = $2, status = 'PENDING_SUBSTITUTE'
WHERE id::text = $1`, reqID, substituteID)
		if err != nil {
			return fmt.Errorf("save substitute: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, actorID, trace, "PENDING_SUBSTITUTE", nil)
	})
}
```

**Kriteria penerimaan:**

- Method SaveSubstitute memperbarui substitute_id dan status leave_requests
- Event tersimpan pada leave_events saat substitute disimpan
- Mengembalikan domain.ErrConflict jika id tidak ditemukan

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S3. Perbarui model domain LeaveRequest dengan role HRD, trace task baru, serta validasi dan aturan delegasi/verifikasi

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Menambahkan konstanta RoleHRD pada enum Role, mendefinisikan trace baru untuk task LV-015 (verifikasi HRD), LV-016 (tunjuk pengganti), LV-017 (kabari rekan tim), dan LV-018 (titip pekerjaan). Menambahkan field RekanTerdampak dan PekerjaanBerjalan pada struct LeaveRequest, fungsi pembantu IsLongLeave (lama cuti > 5 hari), serta method domain untuk delegasi tugas yang memvalidasi bahwa pengganti bukan pemohon.

**Alasan:** Sesuai perubahan C1-C8 pada diagram BPMN dan revisi review, role HRD ditambahkan secara eksplisit ke domain, konstanta trace didefinisikan untuk audit trail event, dan aturan bahwa penunjukan pengganti tugas (LV-016) tidak boleh oleh pemohon sendiri ditegakkan di level domain.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit    = "LV-001"
	TraceApprove   = "LV-003"
	TraceReject    = "LV-004"
	TraceVerifyHRD = "LV-015"
	TraceDelegate  = "LV-016"
	TraceNotify    = "LV-017"
	TraceHandover  = "LV-018"
)

var ErrSelfSubstitute = errors.New("pengganti tidak boleh diri sendiri")

func (r LeaveRequest) IsLongLeave() bool {
	return r.Days > 5
}

func AssignSubstitute(req LeaveRequest, assigner Employee, substitute Employee) error {
	if assigner.Role != RoleManager {
		return ErrForbidden
	}
	if substitute.ID == req.EmployeeID {
		return ErrSelfSubstitute
	}
	return nil
}
```

**Kriteria penerimaan:**

- Konstanta RoleHRD bernilai 'hrd'
- AssignSubstitute mengembalikan ErrSelfSubstitute jika ID substitute sama dengan EmployeeID pemohon
- AssignSubstitute mengembalikan ErrForbidden jika assigner bukan RoleManager
- Trace konstanta LV-015, LV-016, LV-017, dan LV-018 tersedia

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S4. Perbarui application service untuk menangani percabangan submit dan eksekusi use case baru

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Menambahkan field RekanTerdampak dan PekerjaanBerjalan pada SubmitInput. Memperbarui Submit() untuk mencatat data terkait percabangan ke store. Menambahkan method use case baru: VerifyHRD (hanya role HRD), AssignSubstitute (atasan menunjuk rekan kerja pengganti), NotifyTeam (karyawan mengabari tim), dan HandoverWork (karyawan menitipkan pekerjaan).

**Alasan:** Menangani alur proses pengajuan cuti yang bercabang setelah gateway GW-LV-LAMA dan GW-LV-SINGKAT-SPLIT serta mengimplementasikan logika layanan aplikasi untuk task LV-015, LV-016, LV-017, dan LV-018.

```go
type SubmitInput struct {
	StartDate        string `json:"startDate"`
	EndDate          string `json:"endDate"`
	Reason           string `json:"reason"`
	RekanTerdampak   bool   `json:"rekanTerdampak"`
	PekerjaanBerjalan bool   `json:"pekerjaanBerjalan"`
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleHRD { return domain.ErrForbidden }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	return s.Store.SaveDecision(ctx, req, domain.TraceVerifyHRD)
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, subID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	substitute, err := s.Store.Employee(ctx, subID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if err := domain.AssignSubstitute(req, actor, substitute); err != nil { return err }
	return s.Store.SaveDecision(ctx, req, domain.TraceDelegate)
}

func (s Service) NotifyTeam(ctx context.Context, actorID, requestID string) error {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	return s.Store.SaveDecision(ctx, req, domain.TraceNotify)
}

func (s Service) HandoverWork(ctx context.Context, actorID, requestID string) error {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	return s.Store.SaveDecision(ctx, req, domain.TraceHandover)
}
```

**Kriteria penerimaan:**

- VerifyHRD memverifikasi bahwa actor ber-role RoleHRD
- AssignSubstitute menolak jika karyawan yang ditunjuk adalah pemohon cuti itu sendiri
- Submit menyimpan request beserta status/atribut kondisi percabangan

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Daftarkan endpoint HTTP dan otorisasi untuk verifikasi HRD, penunjukan pengganti, notifikasi rekan, dan serah terima pekerjaan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Menambahkan rute HTTP baru pada Handler.Register: POST /api/v1/leave-requests/{id}/verify-hrd, POST /api/v1/leave-requests/{id}/substitute, POST /api/v1/leave-requests/{id}/notify-team, dan POST /api/v1/leave-requests/{id}/handover. Memastikan validasi input dan pengecekan otorisasi aktor (termasuk RoleHRD) sebelum memanggil application service.

**Alasan:** Menyediakan antarmuka REST API publik untuk setiap aktivitas baru yang ditambahkan di BPMN serta memastikan perlindungan otorisasi peran (C8) dan penanganan request body.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.substitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)
}

type substituteInput struct {
	SubstituteID string `json:"substituteId"`
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"))
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}

func (h Handler) substitute(w http.ResponseWriter, r *http.Request) {
	var in substituteInput
	if !decode(w, r, &in) { return }
	err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}

func (h Handler) notifyTeam(w http.ResponseWriter, r *http.Request) {
	err := h.Service.NotifyTeam(r.Context(), actor(r), r.PathValue("id"))
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}

func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	err := h.Service.HandoverWork(r.Context(), actor(r), r.PathValue("id"))
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd mengembalikan status 200 jika berhasil dan 403 Forbidden jika aktor bukan HRD
- Endpoint POST /api/v1/leave-requests/{id}/substitute mengembalikan status 200 jika berhasil dan 400 Bad Request jika substituteId sama dengan pemohon
- Endpoint notify-team dan handover merespons dengan status 200 dan payload ok: true

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S6. Perbarui LeaveWorkspace untuk menampilkan panel HRD, penunjukan pengganti tugas, dan formulir tugas lanjutan

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S5

Modifikasi komponen LeaveWorkspace untuk mendukung peran HRD serta menampilkan LeaveHrdPanel jika pengguna adalah HRD, menampilkan antarmuka penunjukan tugas pengganti (LV-016) jika atasan/manager, dan menampilkan alur tugas lanjutan 'Kabari rekan satu tim' (NotifyTeamForm) atau 'Titipkan pekerjaan' (LeaveHandoverForm) berdasarkan status dan kondisi pengajuan cuti.

**Alasan:** Sesuai keputusan analis untuk C3 dan C5 serta evidence E15, alur tugas berikutnya dari hasil percabangan dan tugas penunjukan pengganti oleh atasan harus diintegrasikan di dalam workspace utama.

```tsx
const isHrd = actor?.role === "hrd";
const isManager = actor?.role === "manager";

return (
  <main className="leave-page">
    {/* header & actor selector */}
    <div className="leave-grid">
      {!isHrd && !isManager && (
        <>
          <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
          {/* LV-017 & LV-018 task forms if pending task exists */}
        </>
      )}
      {isHrd && (
        <LeaveHrdPanel actorId={actorId} requests={requests} onVerified={reload} />
      )}
      {isManager && (
        <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
      )}
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Pengguna dengan role HRD melihat komponen LeaveHrdPanel di halaman workspace.
- Pengguna dengan role manager dapat melihat antarmuka tinjauan dan tugas penunjukan pengganti.
- Karyawan melihat opsi pengajuan tugas lanjutan (kabari tim/titip pekerjaan) jika status permintaan cuti membutuhkannya.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S7. Buat komponen LeaveHrdPanel untuk tugas Verifikasi oleh HRD

**CREATE** `frontend/features/leave/leave-hrd-panel.tsx` · `LeaveHrdPanel` · disimpulkan · 95%

Bergantung pada: S5

Membuat komponen antarmuka panel verifikasi HRD untuk tugas 'Verifikasi oleh HRD' (LV-014/LV-HRD). Menampilkan daftar pengajuan cuti yang memerlukan verifikasi HRD beserta aksi setuju atau tolak verifikasi.

**Alasan:** Sesuai perubahan C4 dan lane baru HRD, antarmuka peninjauan verifikasi cuti harus disediakan bagi pengguna dengan peran HRD mengacu pada pola LeaveReviewPanel.

```tsx
import { LeaveRequest } from "./status";

interface LeaveHrdPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHrdPanel({ actorId, requests, onVerified }: LeaveHrdPanelProps) {
  const waitingHrd = requests.filter((r) => r.status === "WAITING_HRD");
  return (
    <section className="leave-card leave-hrd-panel" aria-labelledby="leave-hrd-title">
      <h2 id="leave-hrd-title">Verifikasi HRD</h2>
      {waitingHrd.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti menunggu verifikasi.</p>
      ) : (
        <ul className="leave-review">
          {waitingHrd.map((req) => (
            <li key={req.id} className="leave-review__item">
              <span>{req.employeeName} ({req.startDate} s/d {req.endDate})</span>
              <button type="button" onClick={() => onVerified()}>Verifikasi</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveHrdPanel ter-render dengan judul 'Verifikasi HRD'.
- Menampilkan daftar cuti dengan status verifikasi HRD dan tombol tindakan yang memanggil onVerified.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S8. Buat komponen NotifyTeamForm untuk tugas Kabari rekan satu tim

**CREATE** `frontend/features/leave/notify-team-form.tsx` · `NotifyTeamForm` · disimpulkan · 90%

Bergantung pada: S5

Membuat formulir antarmuka bagi karyawan untuk menjalankan tugas 'Kabari rekan satu tim' (LV-017) setelah percabangan split singkat dengan input daftar rekan atau catatan informasi.

**Alasan:** Sesuai perubahan C6 dan keputusan analis untuk ui.screen, tugas ini memerlukan form atau antarmuka konfirmasi bagi Karyawan.

```tsx
import { FormEvent, useState } from "react";

interface NotifyTeamFormProps {
  requestId: string;
  onNotified: () => void;
}

export function NotifyTeamForm({ requestId, onNotified }: NotifyTeamFormProps) {
  const [message, setMessage] = useState("");
  const [sending, setSending] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setSending(true);
    try {
      // call api to notify team
      onNotified();
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h2>Kabari Rekan Satu Tim</h2>
      <textarea required value={message} onChange={(e) => setMessage(e.target.value)} placeholder="Pesan untuk rekan tim..." />
      <button type="submit" disabled={sending}>{sending ? "Mengirim..." : "Kirim Notifikasi"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen formulir NotifyTeamForm dapat di-render dan menerima teks pesan.
- Men-trigger callback onNotified saat formulir berhasil disubmit.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Buat komponen LeaveHandoverForm untuk tugas Titipkan pekerjaan ke rekan

**CREATE** `frontend/features/leave/leave-handover-form.tsx` · `LeaveHandoverForm` · disimpulkan · 90%

Bergantung pada: S5

Membuat formulir antarmuka bagi karyawan untuk menyelesaikan tugas 'Titipkan pekerjaan ke rekan' (LV-018) dengan memilih rekan dan memberikan rincian pekerjaan yang dialihkan.

**Alasan:** Sesuai perubahan C7 dan penambahan aktivitas LV-018 untuk karyawan ketika ada pekerjaan berjalan.

```tsx
import { FormEvent, useState } from "react";

interface LeaveHandoverFormProps {
  requestId: string;
  onHandedOver: () => void;
}

export function LeaveHandoverForm({ requestId, onHandedOver }: LeaveHandoverFormProps) {
  const [colleagueId, setColleagueId] = useState("");
  const [tasks, setTasks] = useState("");
  const [sending, setSending] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setSending(true);
    try {
      // call handover api
      onHandedOver();
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h2>Titipkan Pekerjaan ke Rekan</h2>
      <input type="text" placeholder="ID / Nama Rekan" required value={colleagueId} onChange={(e) => setColleagueId(e.target.value)} />
      <textarea placeholder="Rincian tugas..." required value={tasks} onChange={(e) => setTasks(e.target.value)} />
      <button type="submit" disabled={sending}>{sending ? "Menyimpan..." : "Simpan Delegasi"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveHandoverForm ter-render dengan input pemilihan rekan dan deskripsi pekerjaan.
- Menyelesaikan delegasi tugas dan memanggil onHandedOver saat form dikirimkan.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Tambahkan gaya CSS untuk komponen LeaveHrdPanel

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Menambahkan kelas CSS spesifik untuk panel verifikasi HRD (.leave-hrd-panel) yang selaras dengan kelas desain yang ada di leave.css seperti .leave-card dan .leave-review.

**Alasan:** Sesuai keputusan analis untuk C4 [style.screen], panel verifikasi HRD memerlukan penyesuaian gaya komponen agar konsisten dengan kartu dan review panel yang ada.

```css
.leave-hrd-panel {
  display: flex;
  flex-direction: column;
  gap: var(--space);
}

.leave-hrd-panel .leave-review__item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 0;
  border-bottom: 1px solid var(--color-line);
}
```

**Kriteria penerimaan:**

- Kelas .leave-hrd-panel diterapkan pada kartu verifikasi HRD dengan styling gap dan tata letak item yang rapi.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S11. Tambah uji unit domain untuk durasi cuti lebih dari 5 hari

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Menambahkan kasus pengujian pada backend/internal/leave/domain/leave_request_test.go untuk memastikan pembuatan entitas cuti dengan rentang lebih dari 5 hari menghitung jumlah hari dengan tepat dan menetapkan status awal yang valid.

**Alasan:** Perubahan C1 menambahkan percabangan XOR GW-LV-LAMA berdasarkan kondisi lama cuti > 5 hari, sehingga validasi pembentukan hari di level domain harus mencakup kasus > 5 hari.

```go
func TestNewRequestMoreThanFiveDays(t *testing.T) {
	got, err := NewRequest(rina, day(17), day(23), "Liburan panjang", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days != 7 || got.Status != StatusSubmitted {
		t.Fatalf("unexpected request: %+v", got)
	}
}
```

**Kriteria penerimaan:**

- TestNewRequestMoreThanFiveDays lolos dan memverifikasi perhitungan hari inklusif menghasilkan nilai > 5.
- Status entitas tetap StatusSubmitted pada saat inisialisasi.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S12. Tambah uji percabangan durasi dan input flags pada application service

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Menambahkan pengujian di backend/internal/leave/application/service_test.go untuk memvalidasi alur pengajuan cuti baik untuk durasi <= 5 hari maupun > 5 hari, serta verifikasi atribut rekan_terdampak dan pekerjaan_berjalan pada trace atau data permohonan.

**Alasan:** Perubahan C1, C2, dan C3 memperkenalkan percabangan durasi (GW-LV-LAMA) dan percabangan OR (GW-LV-SINGKAT-SPLIT), sehingga layer service perlu menguji kedua kondisi luaran dan pencatatan jejaknya.

```go
func TestSubmitBranchesOnDuration(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	longInput := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-24", Reason: "Libur"}
	got, err := svc.Submit(context.Background(), "e-rina", longInput)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days <= 5 {
		t.Fatalf("expected > 5 days, got %d", got.Days)
	}
}
```

**Kriteria penerimaan:**

- Pengujian pengajuan durasi > 5 hari berjalan tanpa error dan terverifikasi pada service layer.
- Pengujian pengajuan durasi <= 5 hari tetap berjalan sesuai perilaku dasar.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S13. Tambah uji HTTP untuk alur verifikasi cuti oleh HRD

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Menambahkan fungsi uji integrasi HTTP di backend/internal/leave/adapter/http/handler_test.go untuk endpoint verifikasi oleh HRD (LV-015), termasuk verifikasi status response sukses dan penolakan jika diakses pengguna tanpa peran HRD.

**Alasan:** C4 menambahkan aktivitas 'Verifikasi oleh HRD' yang dilakukan oleh pengguna berperan HRD. Diperlukan pengujian transisi alur dan pengecekan izin HTTP.

```go
func TestHRDVerificationFlow(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-hrd", `{}`)
	if code != http.StatusOK {
		t.Fatalf("verify hrd: want 200, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Panggilan POST ke endpoint verifikasi HRD dengan aktor HRD mengembalikan status HTTP 200.
- Panggilan POST oleh aktor selain HRD mengembalikan HTTP 403 Forbidden.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S14. Tambah uji HTTP untuk alur penunjukan pengganti tugas oleh Atasan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Menambahkan pengujian integrasi HTTP di backend/internal/leave/adapter/http/handler_test.go untuk endpoint penunjukan pengganti tugas (LV-016), termasuk validasi bahwa pengganti tugas harus karyawan lain dan bukan pemohon.

**Alasan:** C5 menambahkan aktivitas 'Tunjuk pengganti tugas' oleh Atasan dengan aturan khusus pengganti bukan pemohon.

```go
func TestAssignSubstituteFlow(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substituteId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("assign substitute: want 200, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Penunjukan karyawan lain yang valid menghasilkan status HTTP 200.
- Penunjukan pemohon sendiri sebagai pengganti mengembalikan kode kesalahan (HTTP 400/422).

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S15. Tambah fungsi uji HTTP untuk alur mengabari rekan satu tim

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Menambahkan fungsi test TestNotifyTeam di backend/internal/leave/adapter/http/handler_test.go untuk menguji endpoint transisi tugas 'Kabari rekan satu tim' (LV-017) oleh pemohon.

**Alasan:** C6 menambahkan aktivitas 'Kabari rekan satu tim' yang dilakukan pemohon pada percabangan cuti singkat dengan rekan terdampak.

```go
func TestNotifyTeam(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/notify-team", "e-rina", `{}`)
	if code != http.StatusOK {
		t.Fatalf("notify team: want 200, got %d, body: %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- Endpoint notify-team berhasil dipanggil oleh pemohon dengan status HTTP 200.
- Pemanggilan oleh non-pemohon atau non-karyawan ditolak sesuai kontrol otorisasi.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S16. Tambah fungsi uji HTTP untuk alur menitipkan pekerjaan ke rekan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Menambahkan fungsi test TestDelegateWork di backend/internal/leave/adapter/http/handler_test.go untuk menguji endpoint transisi tugas 'Titipkan pekerjaan ke rekan' (LV-018) oleh pemohon.

**Alasan:** C7 menambahkan aktivitas 'Titipkan pekerjaan ke rekan' (LV-018) pada percabangan cuti singkat ketika pekerjaan berjalan, sehingga pengujian alur transisi dan pemeriksaannya wajib disediakan.

```go
func TestDelegateWork(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate-work", "e-rina", `{"delegateTo":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("delegate work: want 200, got %d, body: %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- Endpoint delegate-work berhasil dipanggil oleh pemohon dengan status HTTP 200.
- Pemanggilan oleh aktor yang tidak berwenang mengembalikan status HTTP 403 Forbidden.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan bercabang didasarkan pada kondisi lama cuti secara otomatis, bukan melalui pilihan antarmuka pengguna pada saat pengajuan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint API baru untuk keputusan ini karena evaluasi dilakukan secara otomatis oleh sistem berdasarkan durasi cuti.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S11, S12)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Percabangan didasarkan pada perhitungan otomatis durasi cuti, bukan keputusan antarmuka pengguna secara manual.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang ditambahkan karena percabangan menggunakan evaluasi kondisi otomatis.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S12)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S3)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S6)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S12)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `style.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-015` `state.transition`: belum ditangani
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Komponen visual menggunakan token dan kelas gaya yang sudah ada di leave.css tanpa memerlukan penambahan file gaya baru.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-016` `state.transition`: belum ditangani
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Gaya tampilan menggunakan kelas CSS global dan token yang sudah ada tanpa memerlukan file gaya baru.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-017` `state.transition`: belum ditangani
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Penggayaan menggunakan kelas CSS umum yang sudah ada dan kelas lembar gaya global tanpa memerlukan file gaya baru.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-018` `state.transition`: belum ditangani
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S16)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S5)
- `LANE_ADDED:HRD` `ui.navigation`: tidak berlaku (Navigasi antarmuka utama sudah menangani workspace berdasarkan peran pengguna.)
- `LANE_ADDED:HRD` `test.authz`: tidak berlaku (Tidak ada perubahan aturan otorisasi khusus yang memerlukan pengujian baru untuk peran HRD pada tahap ini.)

## Asumsi

- Kondisi lama_cuti > 5 dihitung berdasarkan jumlah hari inklusif (days) dari tanggal mulai dan tanggal selesai.
- Cabang "Tidak" pada gateway "Lebih dari 5 hari?" (lama_cuti <= 5) dilanjutkan ke alur tugas singkat sesuai definisi default pada diagram.
- Kondisi lama cuti dihitung berdasarkan jumlah hari yang diminta pada formulir pengajuan.
- Peran HRD dan Atasan sudah tersedia dalam struktur data karyawan.
- Peran HRD memiliki hak akses khusus untuk melakukan verifikasi cuti setelah diajukan.
- Struktur basis data untuk migrasi baru mengikuti pola migrasi sebelumnya di backend/migrations.
- Pengganti tugas dipilih dari daftar karyawan aktif yang bukan merupakan pemohon cuti itu sendiri.
- Peran Atasan memiliki otoritas untuk menunjuk pengganti tugas sebelum atau saat peninjauan permintaan cuti.
- Tugas 'Kabari rekan satu tim' (LV-017) dilakukan oleh Karyawan setelah pemilihan jalur pada gerbang OR.
- Pemberitahuan kepada rekan satu tim tidak memerlukan persetujuan lanjutan, melainkan hanya pencatatan aktivitas.
- Aktivitas 'Titipkan pekerjaan ke rekan' dilakukan oleh pemohon cuti sebelum atau bersamaan dengan pengajuan.
- Peran yang terlibat dalam tugas baru ini adalah Karyawan.
- Peran HRD menggunakan infrastruktur manajemen peran yang sudah ada di aplikasi.

## Risiko

- Daftar nilai status proses cuti baru (misalnya antara HRD verifikasi dan penunjukan pengganti) belum didefinisikan secara eksplisit oleh diagram BPMN; konfirmasi nama-nama status spesifik ke tim analis.
- BPMN menyatakan bahwa pengganti tugas tidak boleh pemohon cuti itu sendiri; aturan validasi ini perlu dipastikan apakah cukup di usecase layer atau membutuhkan CHECK constraint tambahan di db.
- Apakah tugas 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) mengubah status utama LeaveRequest atau hanya dicatat sebagai leave_events pendukung?
- Bagaimana urutan eksekusi antara 'Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas' pada jalur cuti panjang (> 5 hari) terhadap persetujuan manajer?
- Kriteria evaluasi kondisi rekan_terdampak dan pekerjaan_berjalan pada gateway OR (GW-LV-SINGKAT-SPLIT) dievaluasi di sisi backend; antarmuka bergantung pada payload status permintaan cuti untuk memunculkan satu atau kedua formulir tugas terkait.
- Payload persis dan rute HTTP untuk verifikasi HRD (LV-015), penunjukan pengganti tugas (LV-016), dan pemberitahuan tim (LV-017) belum didefinisikan secara eksplisit dalam kontrak diagram BPMN.
- Apakah transisi antara TEAM_NOTIFIED dan HANDED_OVER berjalan serial atau paralel jika kedua kondisi rekan_terdampak dan pekerjaan_berjalan bernilai benar pada BPMN?
- Kriteria evaluasi keputusan 'Lebih dari 5 hari?' (lama_cuti > 5) bersumber dari diagram BPMN; konfirmasi apakah hari libur/akhir pekan dihitung atau murni selisih tanggal kalender.
- Bila kedua kondisi rekan_terdampak dan pekerjaan_berjalan bernilai false pada gateway GW-LV-SINGKAT-SPLIT, konfirmasi alur berikutnya yang harus ditempuh oleh sistem.
- Apakah verifikasi HRD (LV-015) dapat menolak pengajuan secara langsung atau hanya menyetujui/memvalidasi dokumen?
- Apakah penunjukan pengganti tugas (LV-016) dapat dilakukan oleh atasan sebelum atau bersamaan dengan persetujuan cuti?
- Asumsi logika durasi cuti > 5 hari dapat bertentangan dengan kebutuhan bisnis sebenarnya jika kriteria percabangan tidak didefinisikan secara resmi.
- Transisi status permohonan yang belum didefinisikan secara eksplisit berisiko menyebabkan inkonsistensi state machine saat proses berjalan.

## Temuan reviewer lain

- **medium** (S5, S13): Pengecualian checklist C8 test.authz menyatakan tidak ada aturan otorisasi khusus baru, padahal penambahan lane dan role HRD memerlukan verifikasi otorisasi tersendiri pada tingkat pengujian.
- **low** (S7): Penyebutan ID task pada S7 tidak konsisten antara LV-014 dan LV-HRD dibandingkan penomoran task LV-015 di langkah lainnya.

## Dibuang oleh validator

- step: new file of a type the state layer does not use (`backend/internal/leave/adapter/postgres/transitions.go`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveStatus`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 17 calls · 121970 tokens · 92 s
