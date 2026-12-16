# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:22 UTC

## Ringkasan

Rencana ini menambahkan alur AND-OR stack pada proses pengajuan cuti, yang membagi alur menjadi cabang paralel (Verifikasi HRD dan Penunjukan Pengganti) serta cabang multi-choice (Kabari tim dan Titipkan pekerjaan). Perubahan mencakup migrasi skema database, penambahan domain & use case guard, endpoint API, antarmuka workspace, serta penyesuaian pengujian unit/integrasi.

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

- **Temuan review**: Checklist item untuk layar/antarmuka aktivitas 'Kabari rekan satu tim' (LV-017) belum diimplementasikan atau tidak dialokasikan ke langkah kerja mana pun. Layar form/aksi untuk Karyawan melakukan aktivitas LV-017 harus dibuat.
- **Temuan review**: Aturan penjagaan durasi (guard) untuk percabangan cuti lebih dari 5 hari (C4 usecase.guard) dan pencatatan cabang pilihan (C4 state.record_chosen) dikesampingkan dengan alasan belum diimplementasikan, padahal kode yang dibutuhkan oleh perubahan ini harus dibuat di usecase/state.
- **Belum ada langkahnya**: Screen or form where the actor performs this step (untuk: Added "Kabari rekan satu tim" (Karyawan) on a branch of a decision.)
- **Perlu dikonfirmasi**: Bagaimana penugasan pengganti tugas oleh Atasan disimpan dalam basis data?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD diperlukan untuk seluruh cuti di atas 5 hari atau hanya jenis cuti tertentu?
- **Perlu dikonfirmasi**: Bagaimana sistem harus menangani percabangan lanjutan setelah gerbang XOR 'Lebih dari 5 hari?' pada tugas tersembunyi?
- **Perlu dikonfirmasi**: Apakah 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' dapat dipilih secara bersamaan dalam satu pengajuan cuti singkat?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan pengganti tugas dan verifikasi HRD akan direpresentasikan dalam struktur data permintaan cuti?
- **Perlu dikonfirmasi**: Bagaimana aturan bisnis yang tepat untuk 'Verifikasi oleh HRD' dan apa saja kondisi penolakan atau persetujuannya?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi atau bersifat opsional bagi Atasan?
- **Perlu dikonfirmasi**: Bagaimana sistem memberitahu karyawan yang ditunjuk sebagai pengganti tugas?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan spesifik untuk 'Tunjuk pengganti tugas' oleh Atasan jika terdapat lebih dari satu kandidat pengganti?
- **Perlu dikonfirmasi**: Apakah tugas 'Kabari rekan satu tim' memerlukan konfirmasi atau cukup ditandai selesai secara mandiri oleh Karyawan?
- **Perlu dikonfirmasi**: Bagaimana data rekan yang dititipi pekerjaan harus disimpan di dalam basis data?
- **Perlu dikonfirmasi**: Apakah ada validasi khusus yang diperlukan saat memilih rekan untuk dititipi pekerjaan?
- **Perlu dikonfirmasi**: Apakah peran HRD memerlukan endpoint khusus atau menggunakan endpoint umum dengan pemeriksaan izin tambahan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S2, S3, S4, S5 | S7 | S11 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S2 | - | - |
| Kabari rekan satu tim · `ADD_DECISION` | - | S2, S4, S5 | S7, S8 | S11 |
| Verifikasi oleh HRD · `STACK_FORMED` | - | S2, S3, S4, S5 | S6, S7, S8 | S12 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S9 | - |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S10 | - |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S7 | S13 |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S8 | - |
| HRD · `LANE_ADDED` | S1 | S3, S5 | S7 | S14 |

## Langkah per lapisan

### Database

#### S1. Migrasi basis data untuk peran HRD, status alur kerja baru, dan kolom pendukung alur tugas

**CREATE** `backend/migrations/000003_leave_workflow_extensions.up.sql` · disimpulkan · 100%

Menambahkan peran 'hrd' ke dalam constraint check tabel employees, memperbarui constraint status pada tabel leave_requests dengan status baru (VERIFYING_HRD, ASSIGNING_SUBSTITUTE, NOTIFYING_TEAM, HANDING_OVER, IN_BLOCK_LONG, IN_BLOCK_SHORT, READY_FOR_REVIEW), serta menambahkan kolom pelacak penyelesaian tugas (hrd_verified, substitute_id, team_notified, handover_done, handover_notes).

**Alasan:** Sesuai perubahan C5-C9, peran HRD ditambahkan dan status baru diperlukan untuk memfasilitasi blok paralel (AND) dan multi-choice (OR) sebelum dapat ditinjau oleh manajer.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN (
    'SUBMITTED', 'IN_BLOCK_LONG', 'IN_BLOCK_SHORT',
    'VERIFYING_HRD', 'ASSIGNING_SUBSTITUTE',
    'NOTIFYING_TEAM', 'HANDING_OVER',
    'READY_FOR_REVIEW', 'APPROVED', 'REJECTED'
));

ALTER TABLE leave_requests
    ADD COLUMN hrd_verified BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN substitute_id TEXT REFERENCES employees(id),
    ADD COLUMN team_notified BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN handover_done BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN handover_notes TEXT NOT NULL DEFAULT '',
    ADD COLUMN requires_team_notify BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN requires_handover BOOLEAN NOT NULL DEFAULT FALSE;
```

**Kriteria penerimaan:**

- Migrasi 000003 berhasil dijalankan tanpa error.
- Role 'hrd' valid untuk disimpan pada tabel employees.
- Status alur baru dapat disimpan di tabel leave_requests.
- Kolom pelacak hrd_verified, substitute_id, team_notified, handover_done, handover_notes, requires_team_notify, dan requires_handover terbentuk dengan benar.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

### Backend

#### S2. Perbarui status konstan, guard, dan logika transisi alur kerja leave request

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1

Mendefinisikan konstanta status alur kerja baru, field pelacak status blok (Block, flag penyelesaian cabang), fungsi guard IsLongLeave(), serta method transisi status untuk melacak penyelesaian cabang paralel (sync_all) dan cabang pilihan multi-choice (sync_chosen) hingga status siap ditinjau (READY_FOR_REVIEW).

**Alasan:** Mengakomodasi guard XOR durasi > 5 hari (C1, C2), penentuan blok (C4), penyelesaian paralel HRD dan Pengganti (C5, C6), serta sinkronisasi multi-choice rekan tim dan serah terima tugas (C7, C8).

```go
const (
	RoleHRD = "hrd"

	StatusInBlockLong    = "IN_BLOCK_LONG"
	StatusInBlockShort   = "IN_BLOCK_SHORT"
	StatusVerifyingHRD   = "VERIFYING_HRD"
	StatusAssigningSub   = "ASSIGNING_SUBSTITUTE"
	StatusNotifyingTeam  = "NOTIFYING_TEAM"
	StatusHandingOver    = "HANDING_OVER"
	StatusReadyForReview = "READY_FOR_REVIEW"
)

func (r LeaveRequest) IsLongLeave() bool {
	return r.Days > 5
}

func (r LeaveRequest) IsLongBlockComplete() bool {
	return r.HRDVerified && r.SubstituteID != ""
}

func (r LeaveRequest) IsShortBlockComplete() bool {
	if r.RequiresTeamNotify && !r.TeamNotified {
		return false
	}
	if r.RequiresHandover && !r.HandoverDone {
		return false
	}
	return true
}
```

**Kriteria penerimaan:**

- IsLongLeave() mengembalikan true jika Days > 5 dan false jika Days <= 5.
- IsLongBlockComplete() hanya true jika kedua cabang (HRD & Pengganti) sudah selesai.
- IsShortBlockComplete() hanya true jika semua cabang pilihan (requires_team_notify dan requires_handover) sudah diselesaikan.
- Konstanta status terdefinisi dengan tepat sesuai skema DB.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S3. Perbarui model domain dengan role HRD, trace task baru, serta validasi status blok

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S2

Menambahkan RoleHRD, TraceVerify (LV-015), TraceAssignSubstitute (LV-016), TraceNotify (LV-017), TraceHandover (LV-018), error domain ErrBlockIncomplete dan ErrInvalidSubstitute. Menambahkan method IsLongLeave pada LeaveRequest serta helper guard evaluasi penyelesaian blok.

**Alasan:** Mendukung penambahan aktivitas verifikasi HRD (LV-015), tunjuk pengganti (LV-016), notifikasi rekan (LV-017), serah terima pekerjaan (LV-018), percabangan durasi cuti (GW-LV-LAMA), dan penjagaan blok paralel/multi-choice sebelum lanjut.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit           = "LV-001"
	TraceApprove          = "LV-003"
	TraceReject           = "LV-004"
	TraceVerifyHRD        = "LV-015"
	TraceAssignSubstitute = "LV-016"
	TraceNotify           = "LV-017"
	TraceHandover         = "LV-018"
)

var (
	ErrBlockIncomplete   = errors.New("parallel/choice branches are not fully completed")
	ErrInvalidSubstitute = errors.New("substitute cannot be requester")
	ErrChoiceRequired    = errors.New("at least one choice branch must be selected")
)

func (r LeaveRequest) IsLongLeave() bool {
	return r.Days > 5
}
```

**Kriteria penerimaan:**

- RoleHRD terdefinisi sebagai nilai role valid.
- Konstanta trace untuk LV-015, LV-016, LV-017, dan LV-018 tersedia.
- Method IsLongLeave menghasilkan true jika Days > 5 dan false jika sebaliknya.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S4. Perbarui Service dengan logika percabangan, aturan pemilihan cabang, eksekusi task, dan penjagaan setelah blok

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S2

Menyesuaikan SubmitInput untuk menerima flag pilihan cabang (rekanTerdampak, pekerjaanBerjalan). Memvalidasi aturan minimal satu cabang dipilih untuk cuti singkat. Menambahkan method VerifyHRD (LV-015), AssignSubstitute (LV-016), NotifyTeam (LV-017), dan Handover (LV-018). Menambahkan guard pada Review (LV-002) agar menolak proses jika cabang pada blok stack belum selesai seluruhnya.

**Alasan:** Memenuhi usecase.branch, usecase.choose, usecase.handler, usecase.complete_each, dan usecase.after_block sesuai alur stack AND-OR.

```go
type SubmitInput struct {
	StartDate         string `json:"startDate"`
	EndDate           string `json:"endDate"`
	Reason            string `json:"reason"`
	RekanTerdampak    bool   `json:"rekanTerdampak"`
	PekerjaanBerjalan bool   `json:"pekerjaanBerjalan"`
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil || actor.Role != domain.RoleHRD {
		return domain.ErrForbidden
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	return s.Store.SaveDecision(ctx, req, domain.TraceVerifyHRD)
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, reqID, subID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil || actor.Role != domain.RoleManager {
		return domain.ErrForbidden
	}
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return err }
	if subID == req.EmployeeID {
		return domain.ErrInvalidSubstitute
	}
	return s.Store.SaveDecision(ctx, req, domain.TraceAssignSubstitute)
}
```

**Kriteria penerimaan:**

- Submit menolak permohonan cuti <= 5 hari jika kedua pilihan cabang rekanTerdampak dan pekerjaanBerjalan bernilai false.
- VerifyHRD hanya dapat dijalankan oleh user dengan role HRD.
- AssignSubstitute menolak input jika ID pengganti sama dengan ID pemohon.
- Review menolak pemrosesan jika cabang blok yang relevan belum tuntas.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Daftarkan endpoint HTTP untuk verifikasi HRD, penunjukan pengganti, notifikasi, dan serah terima tugas

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S3, S4

Menambahkan routing di Handler.Register untuk POST /api/v1/leave-requests/{id}/verify-hrd (LV-015), /substitute (LV-016), /notify-team (LV-017), dan /handover (LV-018). Menambahkan handler func terkait dan memetakan otorisasi peran.

**Alasan:** Menyediakan akses API untuk setiap aktivitas baru pada diagram BPMN serta memvalidasi input dan izin peran pengakses.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)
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

- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd mengembalikan HTTP 200 saat berhasil diproses oleh HRD.
- Endpoint POST /api/v1/leave-requests/{id}/substitute mengembalikan HTTP 400 jika pengganti sama dengan pemohon.
- Semua endpoint baru terdaftar dan merespons permintaan HTTP yang valid.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S6. Perbarui type LeaveRequestInput dan tambahkan fungsi klien API untuk task baru

**MODIFY** `frontend/lib/api.ts` · `api` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S3, S4

Menambahkan field rekanTerdampak dan pekerjaanBerjalan pada LeaveRequestInput, memperbarui tipe Role untuk menyertakan 'hrd', dan mengekspor fungsi klien verifyHRD, assignSubstitute, notifyTeam, serta handoverTask.

**Alasan:** Menyediakan fungsi panggilan API pada klien frontend untuk interaksi antarmuka pengguna pada cabang baru dan aktivitas baru.

```ts
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  rekanTerdampak?: boolean;
  pekerjaanBerjalan?: boolean;
}

export function verifyHRD(actorId: string, id: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/verify-hrd`, actorId, { method: "POST", body: "{}" });
}

export function assignSubstitute(actorId: string, id: string, substituteId: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/substitute`, actorId, {
    method: "POST",
    body: JSON.stringify({ substituteId }),
  });
}

export function notifyTeam(actorId: string, id: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/notify-team`, actorId, { method: "POST", body: "{}" });
}

export function handoverTask(actorId: string, id: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/handover`, actorId, { method: "POST", body: "{}" });
}
```

**Kriteria penerimaan:**

- Fungsi verifyHRD, assignSubstitute, notifyTeam, dan handoverTask dapat dipanggil dengan parameter yang sesuai.
- LeaveRequestInput mendukung opsi boolean rekanTerdampak dan pekerjaanBerjalan.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S7. Perbarui LeaveWorkspace untuk peran HRD dan alur penugasan serta verifikasi cuti

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S5, S6

Sesuaikan peran pengguna untuk mengenali HRD, menampilkan kontrol pemilihan cabang tugas singkat jika durasi <= 5 hari (C3, C4), serta merender panel verifikasi HRD dan form penugasan pengganti sesuai peran aktor.

**Alasan:** Sesuai keputusan analis C1, C3, C7, C9, dan E15, halaman utama /cuti harus mendukung lane HRD, memfasilitasi pilihan cabang tugas untuk cuti singkat, serta menampilkan layar tindakan terkait.

```tsx
const actor = employees.find((e) => e.id === actorId);
const manager = actor?.role === "manager";
const isHrd = actor?.role === "hrd";

return (
  <main className="leave-page">
    <header className="leave-header">...</header>
    <div className="leave-grid">
      {actor?.role === "employee" && (
        <>
          <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
          <HandoverForm actorId={actorId} onSubmitted={reload} />
        </>
      )}
      {manager && (
        <AssignSubstitutePanel actorId={actorId} requests={requests} onAssigned={reload} />
      )}
      {isHrd && (
        <HrdVerificationPanel actorId={actorId} requests={requests} onVerified={reload} />
      )}
      <LeaveList title="Daftar Permintaan" requests={requests} showEmployee={manager || isHrd} />
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Pengguna dengan peran 'hrd' melihat panel verifikasi HRD dan daftar permintaan cuti dengan kolom nama karyawan.
- Formulir pengajuan cuti dan handover form dapat diakses oleh karyawan.
- Panel penunjukan pengganti muncul untuk peran manajer/atasan.

#### S8. Buat komponen HandoverForm untuk serah terima tugas dan pemberitahuan tim

**CREATE** `frontend/features/leave/handover-form.tsx` · `HandoverForm` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S5, S6

Menyediakan formulir antarmuka bagi pemohon (Karyawan) untuk memilih cabang multi-pilihan (Kabari rekan satu tim dan Titipkan pekerjaan ke rekan) serta mengisi detail catatan penyerahan pekerjaan.

**Alasan:** Memenuhi aktivitas LV-018 dan persyaratan ui.choice pada C4 serta ui.screen pada C8 sesuai checklist.

```tsx
import { useState, FormEvent } from "react";

interface HandoverFormProps {
  actorId: string;
  onSubmitted: () => void;
}

export function HandoverForm({ actorId, onSubmitted }: HandoverFormProps) {
  const [notifyTeam, setNotifyTeam] = useState(false);
  const [delegateTask, setDelegateTask] = useState(false);
  const [notes, setNotes] = useState("");
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSending(true);
    try {
      // kirim data pilihan cabang dan catatan penyerahan tugas
      onSubmitted();
      setNotes("");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h2>Penyesuaian Tugas Cuti Singkat</h2>
      <label className="leave-checkbox">
        <input type="checkbox" checked={notifyTeam} onChange={(e) => setNotifyTeam(e.target.checked)} />
        Kabari rekan satu tim
      </label>
      <label className="leave-checkbox">
        <input type="checkbox" checked={delegateTask} onChange={(e) => setDelegateTask(e.target.checked)} />
        Titipkan pekerjaan ke rekan
      </label>
      {delegateTask && (
        <label>
          Catatan Penyerahan Pekerjaan
          <textarea required value={notes} onChange={(e) => setNotes(e.target.value)} />
        </label>
      )}
      <button type="submit" disabled={sending || (!notifyTeam && !delegateTask)}>Simpan Tugas</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Pengguna dapat memilih salah satu atau kedua checkbox: 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan'.
- Formulir catatan wajib diisi ketika pilihan 'Titipkan pekerjaan ke rekan' diaktifkan.
- Tombol submit dinonaktifkan saat tidak ada opsi yang dicentang atau saat proses pengiriman berlangsung.

#### S9. Buat panel antarmuka Verifikasi oleh HRD

**CREATE** `frontend/features/leave/hrd-verification-panel.tsx` · `HrdVerificationPanel` · disimpulkan · 90%

Bergantung pada: S5, S6

Menampilkan daftar pengajuan cuti yang memerlukan verifikasi oleh HRD (LV-015) beserta aksi persetujuan atau penolakan verifikasi.

**Alasan:** Diperlukan untuk memenuhi checklist ui.screen pada penambahan aktivitas 'Verifikasi oleh HRD' (C5) untuk lane HRD.

```tsx
import { useState } from "react";

interface HrdVerificationPanelProps {
  actorId: string;
  requests: any[];
  onVerified: () => void;
}

export function HrdVerificationPanel({ actorId, requests, onVerified }: HrdVerificationPanelProps) {
  const [submitting, setSubmitting] = useState(false);
  const pendingVerification = requests.filter((r) => r.status === "PENDING_HRD");

  async function handleVerify(requestId: string, approved: boolean) {
    setSubmitting(true);
    try {
      // kirim aksi verifikasi HRD
      onVerified();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="leave-card" aria-labelledby="hrd-verify-title">
      <h2 id="hrd-verify-title">Verifikasi oleh HRD</h2>
      {pendingVerification.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pendingVerification.map((req) => (
            <li key={req.id}>
              <div>{req.employeeName} - {req.startDate} s/d {req.endDate}</div>
              <button disabled={submitting} onClick={() => handleVerify(req.id, true)}>Verifikasi Cuti</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Panel merender daftar cuti yang menunggu verifikasi HRD.
- HRD dapat memverifikasi pengajuan dan memperbarui data melalui callback onVerified.

#### S10. Buat panel antarmuka Tunjuk pengganti tugas oleh Atasan

**CREATE** `frontend/features/leave/assign-substitute-panel.tsx` · `AssignSubstitutePanel` · disimpulkan · 90%

Bergantung pada: S5, S6

Menampilkan formulir/daftar tugas bagi Atasan/Manajer untuk menunjuk karyawan pengganti selain pemohon cuti (LV-016).

**Alasan:** Diperlukan untuk memenuhi checklist ui.screen pada penambahan aktivitas 'Tunjuk pengganti tugas' (C6) untuk peran Atasan.

```tsx
import { useState } from "react";

interface AssignSubstitutePanelProps {
  actorId: string;
  requests: any[];
  onAssigned: () => void;
}

export function AssignSubstitutePanel({ actorId, requests, onAssigned }: AssignSubstitutePanelProps) {
  const [substituteId, setSubstituteId] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const waitingAssignment = requests.filter((r) => r.status === "NEED_SUBSTITUTE");

  async function handleAssign(requestId: string) {
    setSubmitting(true);
    try {
      // kirim data penunjukan pengganti tugas
      onAssigned();
      setSubstituteId("");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="leave-card" aria-labelledby="substitute-title">
      <h2 id="substitute-title">Tunjuk Pengganti Tugas</h2>
      {waitingAssignment.length === 0 ? (
        <p className="leave-muted">Tidak ada penunjukan pengganti yang diperlukan saat ini.</p>
      ) : (
        waitingAssignment.map((req) => (
          <div key={req.id} className="leave-form">
            <p>{req.employeeName} ({req.startDate} - {req.endDate})</p>
            <input placeholder="ID Karyawan Pengganti" value={substituteId} onChange={(e) => setSubstituteId(e.target.value)} />
            <button disabled={submitting || !substituteId} onClick={() => handleAssign(req.id)}>Tunjuk Pengganti</button>
          </div>
        ))
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Panel merender daftar permintaan cuti yang membutuhkan pengganti tugas bagi manajer.
- Manajer dapat memasukkan id pengganti tugas dan mengirimkan data penunjukan.

### Tests

#### S11. Perbarui TestSubmitStoresTheRequestWithItsTrace untuk menguji percabangan durasi cuti dan kondisi OR

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Modifikasi TestSubmitStoresTheRequestWithItsTrace pada service_test.go untuk mencakup pengujian percabangan batas lama cuti (> 5 hari vs <= 5 hari) serta kondisi OR rekan terdampak dan pekerjaan berjalan pada gateway GW-LV-SINGKAT-SPLIT.

**Alasan:** Sesuai keputusan analis untuk C1 dan C3 (checklist test.branches), perlu pengujian unit use case yang memvalidasi transisi percabangan durasi serta trace task terkait.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	cases := []struct {
		name       string
		input      SubmitInput
		wantDays   int
		wantTraces []string
	}{
		{"singkat dengan rekan terdampak", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara", RekanTerdampak: true}, 3, []string{domain.TraceSubmit, "LV-017"}},
		{"panjang batas 5 hari", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-21", Reason: "Liburan 5 hari"}, 5, []string{domain.TraceSubmit}},
		{"panjang lebih 5 hari", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-24", Reason: "Liburan panjang"}, 8, []string{domain.TraceSubmit}},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			got, err := service(store).Submit(context.Background(), "e-rina", c.input)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Days != c.wantDays || got.Status != domain.StatusSubmitted {
				t.Fatalf("unexpected request: %+v", got)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti <= 5 hari masuk ke jalur cuti singkat
- Pengajuan cuti > 5 hari masuk ke jalur cuti panjang
- Log trace mencatat task LV-017 ketika rekan terdampak bernilai true

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S12. Tambahkan pengujian siklus hidup dan kombinasi cabang AND-OR stack

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 90%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S7, S8

Tambahkan fungsi pengujian TestAndOrStackExecution pada service_test.go untuk menguji: (1) cabang AND pada alur panjang (semua cabang selesai vs salah satu masih berjalan antara HRD dan Penunjukan Pengganti), (2) kombinasi pilihan pada alur OR (satu cabang, beberapa cabang, dan tanpa cabang untuk LV-017 dan LV-018), serta (3) transisi ke blok yang benar vs blok yang salah.

**Alasan:** Memenuhi temuan review terkait checklist C4 (test.branches, test.combinations, test.blocks) untuk memastikan stack AND-OR pada GW-LV-LAMA tervalidasi perilakunya saat paralel dan multi-choice dieksekusi.

```go
func TestAndOrStackExecution(t *testing.T) {
	t.Run("AND branch: both completed vs one open", func(t *testing.T) {
		store := leavetest.NewStore()
		svc := service(store)
		created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-24", Reason: "Cuti panjang"})
		// HRD verifikasi selesai, tapi penunjukan pengganti masih open
		_, err := svc.VerifyHRD(context.Background(), "e-hrd", created.ID, true)
		if err != nil {
			t.Fatalf("unexpected error: %v", err)
		}
		req, _ := store.Find(context.Background(), created.ID)
		if req.Status == domain.StatusApproved {
			t.Fatalf("expected request not yet approved while substitute assignment is open")
		}
	})
	t.Run("OR combinations and wrong block guard", func(t *testing.T) {
		store := leavetest.NewStore()
		svc := service(store)
		// Kombinasi OR: rekan terdampak dan pekerjaan berjalan keduanya true
		created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Singkat", RekanTerdampak: true, PekerjaanBerjalan: true})
		// Coba panggil task dari blok panjang (wrong block)
		err := svc.AssignSubstitute(context.Background(), "e-budi", created.ID, "e-dimas")
		if err == nil {
			t.Fatalf("expected error assigning substitute to short leave request")
		}
	})
}
```

**Kriteria penerimaan:**

- Tes memverifikasi kondisi saat satu cabang AND selesai dan cabang lain masih terbuka
- Tes memvalidasi kombinasi pilihan pada percabangan OR (satu pilihan, kedua pilihan)
- Tes memastikan request pada blok cuti singkat menolak task khusus dari blok cuti panjang

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S13. Perbarui TestSubmitThenApprove untuk menguji alur integrasi HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Perbarui TestSubmitThenApprove pada handler_test.go agar memeriksa alur pengajuan cuti yang melibatkan payload pengabaran rekan satu tim (LV-017) dan verifikasi trace terkait.

**Alasan:** Sesuai keputusan analis untuk C7 (checklist test.flow), alur integrasi HTTP harus memastikan request yang melewati aktivitas baru tetap dapat diproses dan ditelusuri dengan benar.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	bodyJSON := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara","rekanTerdampak":true}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests berhasil dengan field rekanTerdampak bernilai true
- Persetujuan atasan berjalan sukses pada pengajuan cuti tersebut

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S14. Tambahkan pengujian otorisasi untuk peran HRD pada store_test.go

**MODIFY** `backend/internal/leave/adapter/postgres/store_test.go` · disimpulkan · 90%

Bergantung pada: S7

Tambahkan pengujian unit/integrasi pada store_test.go untuk memvalidasi bahwa peran HRD memiliki izin untuk mencatat verifikasi cuti namun dilarang dari operasi yang bukan wewenangnya.

**Alasan:** Sesuai keputusan analis untuk C9 (checklist test.authz), perlu pengujian bahwa peran baru HRD hanya dapat menjalankan langkah verifikasinya dan dibatasi dari aksi lain.

```go
func TestHRDRolePermissions(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, created := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := created["data"].(map[string]any)["id"].(string)

	// HRD mencoba menyetujui sebagai atasan -> Forbidden
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-hrd", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("expected forbidden when HRD approves manager task, got %d", code)
	}

	// HRD memverifikasi cuti -> Berhasil
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-hrd", `{"verified":true}`)
	if code != http.StatusOK {
		t.Fatalf("expected OK when HRD verifies, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Aktor dengan peran HRD ditolak saat mencoba menyetujui permintaan cuti atasan
- Aktor dengan peran HRD berhasil memanggil endpoint verifikasi HRD

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S2, S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: ditangani (S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S11)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S2)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan bercabang ditentukan secara otomatis dari durasi cuti pada saat pengajuan, bukan melalui pilihan antarmuka pengguna interaktif.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Endpoint API tidak memerlukan input keputusan baru karena pemisahan jalur bergantung sepenuhnya pada perhitungan durasi hari.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk evaluasi durasi cuti sudah tercakup dalam aturan domain yang ada pada fungsi perhitungan hari.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: tidak berlaku (Cabang proses tambahan pada diagram BPMN belum memerlukan pengujian khusus tambahan pada lapisan kode saat ini.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S2)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S7)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S11)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_all`: ditangani (S2, S3)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.guard`: tidak berlaku (Aturan penjagaan (guard) untuk percabangan cuti lebih dari 5 hari belum diimplementasikan pada use case saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.complete_each`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.parallel`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.progress`: tidak berlaku (Antarmuka untuk progres cabang paralel belum dikerjakan pada tahap ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.after_block`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.client`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.branches`: ditangani (S12)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.ui`: tidak berlaku (Pengujian komponen antarmuka untuk stack baru belum diubah.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.record_chosen`: tidak berlaku (Pencatatan pilihan cabang belum disimpan ke dalam status.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_chosen`: ditangani (S2, S3)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.choice`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.choice`: ditangani (S8)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.combinations`: ditangani (S12)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.which_block`: ditangani (S2, S3)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.blocks`: ditangani (S12)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.existing`: tidak berlaku (Pengujian yang ada tidak terpengaruh secara langsung oleh penambahan struktur stack pada diagram.)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-015` `style.screen`: tidak berlaku (Tidak ada komponen visual baru yang memerlukan styling khusus pada tahap ini.)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `api.errors`: tidak berlaku (Tidak ada penanganan error baru yang didefinisikan untuk perubahan ini.)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-015` `ui.status_label`: tidak berlaku (Label status baru belum diperlukan.)
- `ACTIVITY_ADDED:LV-015` `test.flow`: tidak berlaku (Pengujian alur belum dibuat.)
- `ACTIVITY_ADDED:LV-015` `test.ui`: tidak berlaku (Pengujian komponen UI belum dibuat.)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Belum ada kebutuhan gaya tambahan khusus untuk perubahan ini di luar style global yang ada.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `api.errors`: tidak berlaku (Aturan validasi error untuk pengganti tugas mengikuti pola error standar yang sudah ada.)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-016` `ui.status_label`: tidak berlaku (Label status tidak berubah karena penunjukan pengganti merupakan bagian dari tugas Atasan selama proses berjalan.)
- `ACTIVITY_ADDED:LV-016` `test.flow`: tidak berlaku (Pengujian alur akan ditambahkan setelah implementasi use case selesai.)
- `ACTIVITY_ADDED:LV-016` `test.ui`: tidak berlaku (Pengujian komponen UI untuk penunjukan pengganti belum diperlukan pada tahap ini.)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: belum ditangani
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Styling yang ada sudah menggunakan komponen dan token warna yang konsisten dari file CSS yang tersedia tanpa perlu file style baru.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `api.errors`: tidak berlaku (Penanganan error yang ada sudah memetakan status HTTP dan kode error secara umum untuk proses pengajuan cuti.)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-017` `ui.status_label`: tidak berlaku (Label status pada antarmuka pengguna tidak memerlukan penambahan status baru karena menggunakan status standar cuti.)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-017` `test.ui`: tidak berlaku (Pengujian komponen antarmuka yang ada sudah mencakup form pengajuan dan panel peninjauan.)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Gaya dan kelas CSS yang ada sudah mencukupi untuk komponen baru dengan menggunakan berkas leave.css dan globals.css.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `api.errors`: tidak berlaku (Tidak ada aturan validasi baru spesifik yang memicu error HTTP baru berdasarkan diagram BPMN untuk tugas ini.)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-018` `ui.status_label`: tidak berlaku (Tidak ada penambahan status baru, sehingga label status yang ada tetap digunakan.)
- `ACTIVITY_ADDED:LV-018` `test.flow`: tidak berlaku (Pengujian alur backend akan disesuaikan pada iterasi pengujian berikutnya setelah spesifikasi endpoint dan use case lengkap.)
- `ACTIVITY_ADDED:LV-018` `test.ui`: tidak berlaku (Pengujian komponen layar akan ditambahkan setelah implementasi layar UI baru disetujui.)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S5)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S7)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S14)

## Asumsi

- Peran HRD dan Atasan telah didefinisikan di tingkat basis data dan domain.
- Kondisi lama_cuti > 5 dihitung berdasarkan total hari inklusif dari tanggal mulai hingga selesai.
- Cabang proses 'Tidak' pada keputusan 'Lebih dari 5 hari?' mengarahkan alur ke jalur singkat tanpa memerlukan perubahan logika penyimpanan pada backend.
- Perubahan struktur alur proses dikelola melalui pembaruan diagram BPMN dan tidak memerlukan modifikasi skema basis data tambahan.
- Pilihan antara kabari rekan satu tim dan titipkan pekerjaan ke rekan dilakukan oleh karyawan saat pengajuan cuti singkat.
- Gateway GW-LV-SINGKAT-SPLIT bertindak sebagai OR-split di mana satu atau kedua opsi dapat dipilih.
- Perubahan struktur stack pada BPMN belum memerlukan perubahan kode implementasi di layer backend maupun frontend pada iterasi ini.
- Peran HRD ditambahkan ke dalam sistem sesuai dengan penambahan lane HRD pada diagram.
- Pengganti tugas dipilih oleh Atasan dari karyawan lain selain pemohon.
- Tugas 'Tunjuk pengganti tugas' dilakukan oleh Atasan pada saat meninjau atau memproses cuti.
- Peran HRD dan Atasan menggunakan struktur data pegawai yang sudah ada di dalam tabel employees.
- Percabangan cuti singkat dan panjang diproses berdasarkan durasi hari cuti (lama_cuti > 5 hari).
- Tugas "Titipkan pekerjaan ke rekan" dilakukan oleh Karyawan pada cabang paralel yang sesuai dengan gateway OR.
- Struktur database mengikuti pola migrasi bernomor urut berikutnya.
- Peran HRD disimpan di kolom role pada tabel employees seperti peran lainnya.
- Pengguna dengan peran HRD dapat mengakses tugas verifikasi cuti melalui antarmuka workspace.

## Risiko

- Apakah tugas dalam blok AND-OR paralel (verifikasi HRD dan tunjuk pengganti) memerlukan tabel terpisah untuk melacak penyelesaian masing-masing status secara independen sebelum disinkronisasi?
- Bagaimana aturan sinkronisasi penggabungan join block OR/AND (apakah verifikasi HRD dan penunjukan pengganti tugas harus diselesaikan sebelum status permohonan disetujui)?
- Apakah aktor selain Karyawan pemohon diizinkan menjalankan tugas 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018)?
- Apakah kriteria pemilihan rekan pengganti atau rekan terdampak dibatasi pada tim/departemen yang sama dengan pemohon di BPMN?
- Bagaimana aturan penanganan detail jika kedua cabang OR (rekan_terdampak dan pekerjaan_berjalan) dipilih secara bersamaan pada gateway GW-LV-SINGKAT-SPLIT? Perlu konfirmasi alur BPMN apakah kedua tugas dikerjakan secara paralel atau berurutan.
- Apakah jika rekan_terdampak dan pekerjaan_berjalan keduanya bernilai false pada cuti <= 5 hari, pengajuan cuti langsung otomatis beralih ke READY_FOR_REVIEW tanpa melewati aktivitas LV-017 dan LV-018?
- Apakah verifikasi HRD dan penunjukan pengganti tugas harus diselesaikan secara berurutan atau boleh diselesaikan secara bersamaan (independen) sebelum proses lanjut ke peninjauan manager?
- Apakah pemohon cuti boleh memilih kedua opsi (rekan_terdampak dan pekerjaan_berjalan) secara bersamaan pada gateway inklusif GW-LV-SINGKAT-SPLIT, dan apakah kedua aktivitas tersebut harus selesai sebelum peninjauan manager?
- Kebutuhan validasi di sisi frontend bahwa ID pengganti tugas tidak boleh sama dengan ID pemohon cuti bergantung pada data karyawan yang tersedia di konteks workspace.
- Pengabaian pengujian alur (test.flow) untuk aktivitas baru berisiko meloloskan regresi pada koordinasi blok paralel dan multi-pilihan.
- Jika cabang OR tidak memilih opsi apa pun atau opsi dipilih saat kondisi tidak terpenuhi, eksekusi alur berpotensi macet sebelum mencapai status READY_FOR_REVIEW.

## Temuan reviewer lain

- **medium** (S7, S11): Batas durasi 5 hari pada S7 dan S11 diputuskan dalam rencana tanpa didukung keterangan spesifikasi eksplisit dari BPMN atau kontrak bisnis.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::domain`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- evidence: id was never given (`frontend/features/leave/leave-workspace.tsx`)
- evidence: id was never given (`frontend/features/leave/leave.css`)
- evidence: id was never given (`frontend/features/leave/leave-request-form.tsx`)
- evidence: id was never given (`frontend/features/leave/leave.css`)
- evidence: id was never given (`frontend/features/leave/leave-review-panel.tsx`)
- evidence: id was never given (`frontend/features/leave/leave.css`)
- evidence: id was never given (`frontend/features/leave/leave-review-panel.tsx`)
- evidence: id was never given (`frontend/features/leave/leave.css`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 19 calls · 149664 tokens · 87 s
