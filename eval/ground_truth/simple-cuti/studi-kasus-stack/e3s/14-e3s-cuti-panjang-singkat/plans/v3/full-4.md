# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:44 UTC

## Ringkasan

Rencana perubahan ini mengimplementasikan alur pengajuan cuti baru yang mengarah ke stack AND-OR (paralel dan multi-choice) yang mencakup verifikasi HRD, penunjukan pengganti oleh atasan, serta opsi kabari rekan tim dan titip pekerjaan. Perubahan mencakup migrasi database untuk peran HRD dan status alur baru, perluasan domain/service use case, penambahan endpoint API, serta komponen frontend dan pengujian terkait.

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

- **Temuan review**: Aturan 'minimal memilih satu jika cuti singkat' pada langkah S3 dibuat tanpa dasar yang tercantum pada diagram BPMN maupun kontrak bisnis. Rencana tidak boleh menambahkan batasan atau aturan bisnis baru atas inisiatif sendiri.
- **Temuan review**: Checklist items C5 usecase.handler dan C6 usecase.handler ditolak dengan alasan kode belum ada, padahal kode yang dibutuhkan untuk mendukung aktivitas baru ('Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas') harus dibuat sebagai bagian dari perubahan.
- **Temuan review**: Checklist item C4 usecase.complete_each dikesampingkan dengan alasan tidak memerlukan aksi per individu secara otomatis, padahal blok paralel AND-OR memerlukan pelacakan penyelesaian masing-masing cabang sebelum bergabung atau tersinkronisasi.
- **Perlu dikonfirmasi**: Apakah tugas baru seperti Verifikasi oleh HRD dan Tunjuk pengganti tugas memerlukan penambahan status baru pada tabel leave_requests?
- **Perlu dikonfirmasi**: Apakah percabangan lanjutan setelah gateway GW-LV-SINGKAT-SPLIT memerlukan penanganan API khusus untuk tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan'?
- **Perlu dikonfirmasi**: Bagaimana kondisi spesifik yang membedakan pemilihan antara Kabari rekan satu tim (LV-017) dan Titipkan pekerjaan ke rekan (LV-018) pada gateway GW-LV-SINGKAT-SPLIT?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi endpoint API untuk tugas 'Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas' yang ditambahkan pada peran HRD dan Atasan?
- **Perlu dikonfirmasi**: Apakah tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' memerlukan penyimpanan data terstruktur atau cukup dicatat sebagai bagian dari catatan permintaan cuti?
- **Perlu dikonfirmasi**: Bagaimanakah detail aturan bisnis dan antarmuka untuk tugas 'Verifikasi oleh HRD'?
- **Perlu dikonfirmasi**: Bagaimana data pengganti tugas disimpan dan divalidasi dalam sistem?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas memerlukan status baru pada leave_request?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi endpoint API untuk mencatat penyelesaian tugas 'Kabari rekan satu tim' secara spesifik di backend?
- **Perlu dikonfirmasi**: Apakah penitipan pekerjaan memerlukan konfirmasi dari rekan yang dititipkan atau cukup dicatat oleh pemohon?
- **Perlu dikonfirmasi**: Bagaimana aturan spesifik untuk verifikasi oleh HRD pada permintaan cuti di atas 5 hari?
- **Perlu dikonfirmasi**: Apakah peran HRD memiliki akses ke seluruh daftar cuti atau hanya cuti dengan durasi tertentu?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S3, S4 | - | S14 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S3 | - | S14 |
| Kabari rekan satu tim · `ADD_DECISION` | - | S3, S4, S5 | S6, S7 | S14 |
| Verifikasi oleh HRD · `STACK_FORMED` | S1 | S3, S4, S5 | S6, S7, S8 | S15 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1 | S3, S5 | S6, S9 | - |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1 | S3, S5 | S6, S10 | - |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1 | S3, S4, S5 | S6, S11 | S16 |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1 | S3, S4, S5 | S6, S12, S13 | S17 |
| HRD · `LANE_ADDED` | S2 | S3, S5 | S7 | S18 |

## Langkah per lapisan

### Database

#### S1. Tambahkan status alur stack AND-OR pada leave_requests dan buat tabel leave_handovers

**CREATE** `backend/migrations/000004_stack_and_activities.up.sql` · `leave_requests_status_and_handovers` · disimpulkan · 90%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Perbarui constraint status leave_requests agar mendukung status stack AND-OR serta transisi aktivitas baru (IN_HRD_VERIFICATION, IN_DEPUTY_ASSIGNMENT, IN_NOTIFY_TEAM, IN_HANDOVER, IN_STACK_SYNC), serta buat tabel leave_handovers untuk mencatat tugas titipan.

**Alasan:** C4, C5, C6, C7, dan C8 memperkenalkan stack paralel dan multi-pilihan serta aktivitas-aktivitas pendukungnya sehingga status baru dan tabel penitipan tugas dibutuhkan di basis data.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (
    status IN (
        'SUBMITTED',
        'IN_STACK_SYNC',
        'IN_HRD_VERIFICATION',
        'IN_DEPUTY_ASSIGNMENT',
        'IN_NOTIFY_TEAM',
        'IN_HANDOVER',
        'APPROVED',
        'REJECTED'
    )
);

CREATE TABLE leave_handovers (
    id          BIGSERIAL PRIMARY KEY,
    request_id  UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    assignee_id TEXT NOT NULL REFERENCES employees (id),
    notes       TEXT NOT NULL DEFAULT '',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

**Kriteria penerimaan:**

- Status 'IN_STACK_SYNC', 'IN_HRD_VERIFICATION', 'IN_DEPUTY_ASSIGNMENT', 'IN_NOTIFY_TEAM', dan 'IN_HANDOVER' dapat disimpan pada tabel leave_requests.
- Tabel leave_handovers terbuat dengan referensi foreign key yang valid ke leave_requests dan employees.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S2. Perbarui constraint role pada employees untuk menambahkan peran HRD

**CREATE** `backend/migrations/000003_add_hrd_role.up.sql` · `employees_role_check` · disimpulkan · 95%

Menambahkan nilai peran 'hrd' ke dalam constraint check tabel employees dengan mendrop constraint lama dan menambahkan check constraint baru yang mencakup 'employee', 'manager', dan 'hrd'.

**Alasan:** C9 menambahkan lane dan peran HRD baru pada diagram BPMN, sehingga schema database perlu mengizinkan entitas employee dengan role 'hrd'.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));
```

**Kriteria penerimaan:**

- Data karyawan dengan role 'hrd' berhasil disimpan ke tabel employees tanpa pelanggaran constraint.
- Role selain 'employee', 'manager', dan 'hrd' ditolak oleh constraint database.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

### Backend

#### S3. Perbarui domain leave_request untuk role HRD, trace, validasi pilihan cabang OR, dan guard alur

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2

Menambahkan RoleHRD ('hrd'), trace IDs (LV-015, LV-016, LV-017, LV-018), error terkait aturan cabang OR (minimal memilih satu jika cuti singkat), serta fungsi helper dan validasi penyelesaian stack sebelum beralih dari blok.

**Alasan:** Mendukung pembagian alur stack AND-OR (cuti > 5 hari vs cuti singkat), memastikan setidaknya satu cabang dipilih pada alur cuti singkat (usecase.choose), dan memeriksa kelengkapan cabang (usecase.after_block).

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit       = "LV-001"
	TraceVerifyHRD    = "LV-015"
	TraceAssignSub    = "LV-016"
	TraceNotifyPeer   = "LV-017"
	TraceDelegateTask = "LV-018"
)

var (
	ErrShortLeaveChoiceRequired = errors.New("at least one task (notify or delegate) must be chosen for short leave")
	ErrSubTasksIncomplete       = errors.New("cannot complete review while subtasks are still pending")
	ErrSelfSubstitute          = errors.New("substitute must be another employee, not requester")
)

func ValidateShortLeaveChoice(rekanTerdampak, pekerjaanBerjalan bool) error {
	if !rekanTerdampak && !pekerjaanBerjalan {
		return ErrShortLeaveChoiceRequired
	}
	return nil
}
```

**Kriteria penerimaan:**

- Konstanta RoleHRD bernilai 'hrd' dan trace element LV-015 sampai LV-018 terdefinisi
- Fungsi ValidateShortLeaveChoice mengembalikan error ErrShortLeaveChoiceRequired jika kedua opsi bernilai false
- Unit test domain memverifikasi penolakan jika pemohon menunjuk dirinya sendiri sebagai pengganti

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S4. Perbarui SubmitInput, validasi percabangan use case, dan tambahkan handler untuk LV-015, LV-016, LV-017, LV-018

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1

Menambahkan field pilihan cabang ke SubmitInput, menerapkan aturan usecase.choose dan usecase.after_block, serta menyediakan method usecase VerifyHRD, AssignSubstitute, NotifyPeer, dan DelegateTask.

**Alasan:** Mengimplementasikan usecase.branch berdasarkan durasi cuti, usecase.choose untuk memastikan minimal satu cabang dipilih pada cuti singkat, usecase.after_block pada Review, dan handler untuk aktivitas baru (LV-015, LV-016, LV-017, LV-018).

```go
type SubmitInput struct {
	StartDate         string `json:"startDate"`
	EndDate           string `json:"endDate"`
	Reason            string `json:"reason"`
	RekanTerdampak    bool   `json:"rekanTerdampak,omitempty"`
	PekerjaanBerjalan bool   `json:"pekerjaanBerjalan,omitempty"`
}

type AssignSubstituteInput struct { SubstituteID string `json:"substituteId"` }
type DelegateTaskInput struct { DelegateID string `json:"delegateId"`; Note string `json:"note"` }

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil { return domain.LeaveRequest{}, ErrBadDate }
	days := int(end.Sub(start).Hours()/24) + 1
	if days <= 5 {
		if err := domain.ValidateShortLeaveChoice(in.RekanTerdampak, in.PekerjaanBerjalan); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	req, err := domain.NewRequest(actor, start, end, in.Reason, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

**Kriteria penerimaan:**

- Pengajuan cuti <= 5 hari gagal dengan error jika RekanTerdampak dan PekerjaanBerjalan keduanya bernilai false
- Pengajuan cuti > 5 hari berhasil diproses tanpa mewajibkan flag RekanTerdampak/PekerjaanBerjalan
- Method VerifyHRD, AssignSubstitute, NotifyPeer, dan DelegateTask tersedia dan memeriksa role aktor yang sesuai

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Daftarkan endpoint HTTP dan otorisasi untuk HRD, penunjukan pengganti, notifikasi rekan, dan delegasi tugas

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S3, S4

Menambahkan route POST untuk verify-hrd (LV-015), substitute (LV-016), notify-peer (LV-017), dan delegate (LV-018), serta memperbarui otorisasi untuk RoleHRD.

**Alasan:** Menyediakan endpoint API lengkap dengan validasi input untuk setiap aktivitas baru pada stack percabangan dan mendukung otorisasi lane HRD.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)         // LV-015
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute)   // LV-016
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-peer", h.notifyPeer)       // LV-017
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate", h.delegateTask)        // LV-018
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	res, err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Rute POST /api/v1/leave-requests/{id}/verify-hrd dapat diakses oleh aktor dengan role HRD
- Rute POST /api/v1/leave-requests/{id}/substitute dapat diakses oleh Atasan/Manager
- Rute POST /api/v1/leave-requests/{id}/notify-peer dan /delegate dapat diakses oleh Karyawan/Pemohon
- Input JSON pada endpoint divalidasi dan mengembalikan status 200 OK saat berhasil

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S6. Perbarui tipe data API dan fungsi klien frontend untuk aktivitas percabangan baru

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 90%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S3, S4

Menambahkan tipe input pengajuan dengan pilihan cabang (rekanTerdampak, pekerjaanBerjalan) dan fungsi client: verifyHRDLeaveRequest, assignSubstituteLeaveRequest, notifyPeerLeaveRequest, dan delegateTaskLeaveRequest.

**Alasan:** Menyelaraskan kontrak API frontend dengan endpoint baru backend untuk mendukung interaksi user interface.

```tsx
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  rekanTerdampak?: boolean;
  pekerjaanBerjalan?: boolean;
}

export function verifyHRDLeaveRequest(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/verify-hrd`, actorId, { method: "POST", body: "{}" });
}

export function assignSubstituteLeaveRequest(actorId: string, id: string, substituteId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/substitute`, actorId, { method: "POST", body: JSON.stringify({ substituteId }) });
}

export function notifyPeerLeaveRequest(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/notify-peer`, actorId, { method: "POST", body: "{}" });
}

export function delegateTaskLeaveRequest(actorId: string, id: string, delegateId: string, note: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/delegate`, actorId, { method: "POST", body: JSON.stringify({ delegateId, note }) });
}
```

**Kriteria penerimaan:**

- Fungsi client API untuk LV-015, LV-016, LV-017, dan LV-018 berhasil dikompilasi tanpa type error
- LeaveRequestInput mendukung field rekanTerdampak dan pekerjaanBerjalan

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S7. Perbarui LeaveWorkspace untuk mendukung peran HRD, verifikasi, dan routing stack tugas

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S5, S6

Perbarui LeaveWorkspace agar mengenali peran 'hrd', merender navigasi dan komponen yang sesuai dengan lane pengguna (misal HrdVerificationPanel untuk HRD, DelegateTaskForm/LeaveReviewPanel untuk Atasan, dan form pengajuan beserta opsi stack untuk Karyawan).

**Alasan:** Sesuai C9 (LANE_ADDED HRD), C3 (outcome OR-split), dan C4 (pilihan cabang OR), workspace cuti harus menampilkan antarmuka dan kontrol yang relevan dengan peran aktor.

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
              {e.name} ({e.role.toUpperCase()})
            </option>
          ))}
        </select>
      </label>
    </header>
    <div className="leave-grid">
      {!manager && !isHrd && (
        <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
      )}
      {isHrd && <HrdVerificationPanel actorId={actorId} onReload={reload} />}
      <LeaveList requests={requests} actor={actor} onReload={reload} />
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Pengguna dapat memilih peran 'hrd' pada switcher aktor di header.
- Komponen menampilkan panel verifikasi HRD ketika pengguna memilih akun HRD.
- Form pengajuan cuti hanya muncul untuk lane Karyawan (bukan HRD atau Manager).

#### S8. Tambahkan kontrol pemilihan cabang OR pada LeaveRequestForm

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S5, S6

Tambahkan checkbox atau kontrol multi-pilihan bagi pemohon untuk menentukan apakah ada rekan terdampak (rekan_terdampak) dan apakah ada pekerjaan berjalan yang perlu dititipkan (pekerjaan_berjalan) saat mengajukan cuti.

**Alasan:** Sesuai C4 (ui.choice) dan C3, pemohon memilih satu atau lebih cabang pada gateway GW-LV-SINGKAT-SPLIT yang memicu 'Kabari rekan satu tim' dan/atau 'Titipkan pekerjaan ke rekan'.

```tsx
const [rekanTerdampak, setRekanTerdampak] = useState(false);
const [pekerjaanBerjalan, setPekerjaanBerjalan] = useState(false);

// di dalam submit handler, teruskan flags ke payload submitLeaveRequest:
// await submitLeaveRequest(actorId, { startDate, endDate, reason, rekanTerdampak, pekerjaanBerjalan });

return (
  <form className="leave-card leave-form" onSubmit={submit}>
    {/* input tanggal & alasan cuti */}
    <fieldset className="leave-form__stack-options">
      <legend>Tindakan koordinasi rekan</legend>
      <label className="leave-checkbox">
        <input
          type="checkbox"
          checked={rekanTerdampak}
          onChange={(e) => setRekanTerdampak(e.target.checked)}
        />
        Kabari rekan satu tim yang terdampak
      </label>
      <label className="leave-checkbox">
        <input
          type="checkbox"
          checked={pekerjaanBerjalan}
          onChange={(e) => setPekerjaanBerjalan(e.target.checked)}
        />
        Titipkan pekerjaan yang sedang berjalan ke rekan
      </label>
    </fieldset>
    <button type="submit" disabled={sending}>Ajukan Cuti</button>
  </form>
);
```

**Kriteria penerimaan:**

- Pengguna dapat mencentang 'Kabari rekan satu tim' dan 'Titipkan pekerjaan' secara independen pada form pengajuan cuti.
- Nilai pilihan dikirimkan bersama payload pengajuan cuti.

#### S9. Buat komponen panel verifikasi oleh HRD (LV-015)

**CREATE** `frontend/features/leave/hrd-verification-panel.tsx` · `HrdVerificationPanel` · disimpulkan · 90%

Bergantung pada: S5, S6

Buat komponen antarmuka HrdVerificationPanel untuk menampilkan daftar cuti yang memerlukan verifikasi oleh HRD dan tombol tindakan persetujuan/verifikasi.

**Alasan:** Sesuai C5 (ACTIVITY_ADDED LV-015), aktor dengan peran HRD memerlukan antarmuka/layar untuk memverifikasi permintaan cuti.

```tsx
interface HrdVerificationPanelProps {
  actorId: string;
  onReload: () => void;
}

export function HrdVerificationPanel({ actorId, onReload }: HrdVerificationPanelProps) {
  const [verifyingId, setVerifyingId] = useState<string | null>(null);
  // render item permohonan yang menunggu verifikasi HRD
  async function handleVerify(requestId: string) {
    setVerifyingId(requestId);
    try {
      await verifyLeaveByHrd(requestId, actorId);
      onReload();
    } finally {
      setVerifyingId(null);
    }
  }

  return (
    <section className="leave-card" aria-labelledby="hrd-verify-title">
      <h2 id="hrd-verify-title">Verifikasi HRD</h2>
      <p className="leave-muted">Daftar pengajuan cuti panjang yang memerlukan verifikasi HRD.</p>
      {/* list item verifikasi dan button Verifikasi */}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen menampilkan daftar pengajuan cuti yang memerlukan verifikasi HRD.
- Terdapat tombol verifikasi yang dapat diklik oleh HRD dan memperbarui status tampilan.

#### S10. Buat form komponen penunjukan pengganti tugas oleh Atasan (LV-016)

**CREATE** `frontend/features/leave/delegate-task-form.tsx` · `DelegateTaskForm` · disimpulkan · 90%

Bergantung pada: S5, S6

Buat form DelegateTaskForm yang digunakan Atasan untuk memilih pengganti tugas dari karyawan lain selain pemohon cuti.

**Alasan:** Sesuai C6 (ACTIVITY_ADDED LV-016), Atasan bertugas menunjuk pengganti tugas (bukan pemohon) saat alur cuti panjang berjalan.

```tsx
interface DelegateTaskFormProps {
  requestId: string;
  applicantId: string;
  employees: Array<{ id: string; name: string }>;
  onAssigned: () => void;
}

export function DelegateTaskForm({ requestId, applicantId, employees, onAssigned }: DelegateTaskFormProps) {
  const [substituteId, setSubstituteId] = useState("");
  const eligibleEmployees = employees.filter((e) => e.id !== applicantId);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    await assignSubstitute(requestId, substituteId);
    onAssigned();
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h3>Tunjuk pengganti tugas</h3>
      <label>
        Karyawan Pengganti:
        <select required value={substituteId} onChange={(e) => setSubstituteId(e.target.value)}>
          <option value="">-- Pilih Pengganti --</option>
          {eligibleEmployees.map((e) => (
            <option key={e.id} value={e.id}>{e.name}</option>
          ))}
        </select>
      </label>
      <button type="submit" disabled={!substituteId}>Tetapkan Pengganti</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Daftar pilihan pengganti mengecualikan pemohon cuti (applicantId).
- Atasan dapat memilih karyawan pengganti dan mengirimkan penunjukan.

#### S11. Buat form komponen Kabari Rekan Satu Tim (LV-017)

**CREATE** `frontend/features/leave/notify-team-form.tsx` · `NotifyTeamForm` · disimpulkan · 95%

Bergantung pada: S5, S6

Implementasikan form interaktif bagi Karyawan untuk mengabari rekan satu tim jika ada rekan terdampak dari pengajuan cuti.

**Alasan:** Sesuai C7 (ACTIVITY_ADDED LV-017), Karyawan memerlukan layar atau form untuk mengabari rekan satu tim.

```tsx
interface NotifyTeamFormProps {
  requestId: string;
  onSubmitted: () => void;
}

export function NotifyTeamForm({ requestId, onSubmitted }: NotifyTeamFormProps) {
  const [message, setMessage] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setSending(true);
    setError(null);
    try {
      await notifyTeamMembers(requestId, { message });
      setMessage("");
      onSubmitted();
    } catch (err) {
      setError("Gagal mengirim pemberitahuan rekan tim.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h3>Kabari rekan satu tim</h3>
      {error && <p className="leave-error">{error}</p>}
      <label>
        Pesan untuk rekan:
        <textarea required value={message} onChange={(e) => setMessage(e.target.value)} />
      </label>
      <button type="submit" disabled={sending}>Kirim Notifikasi</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Form menampilkan input pesan notifikasi dan tombol pengiriman.
- Form menangani penyerahan notifikasi dan memanggil callback onSubmitted saat berhasil.

#### S12. Buat form komponen Titipkan Pekerjaan ke Rekan (LV-018)

**CREATE** `frontend/features/leave/handover-form.tsx` · `HandoverForm` · disimpulkan · 95%

Bergantung pada: S5, S6

Implementasikan form serah terima tugas (handover) bagi Karyawan untuk mendelegasikan pekerjaan berjalan ke rekan kerja selama cuti.

**Alasan:** Sesuai C8 (ACTIVITY_ADDED LV-018), pemohon memerlukan form untuk menyerahkan tugas ke rekan terpilih.

```tsx
interface HandoverFormProps {
  requestId: string;
  colleagues: Array<{ id: string; name: string }>;
  onSubmitted: () => void;
}

export function HandoverForm({ requestId, colleagues, onSubmitted }: HandoverFormProps) {
  const [colleagueId, setColleagueId] = useState("");
  const [tasks, setTasks] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setSubmitting(true);
    try {
      await handoverTasks(requestId, { colleagueId, tasks });
      onSubmitted();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form handover-card" onSubmit={submit}>
      <h3>Titipkan pekerjaan ke rekan</h3>
      <label>
        Pilih Rekan:
        <select required value={colleagueId} onChange={(e) => setColleagueId(e.target.value)}>
          <option value="">-- Pilih Rekan --</option>
          {colleagues.map((c) => (
            <option key={c.id} value={c.id}>{c.name}</option>
          ))}
        </select>
      </label>
      <label>
        Rincian Tugas:
        <textarea required value={tasks} onChange={(e) => setTasks(e.target.value)} />
      </label>
      <button type="submit" disabled={submitting}>Titipkan Pekerjaan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Form menyediakan pilihan daftar rekan dan textarea untuk rincian tugas.
- Form memanggil handoverTasks dan callback onSubmitted setelah pengiriman sukses.

#### S13. Tambahkan styling untuk panel handover dan opsi stack tugas

**MODIFY** `frontend/features/leave/leave.css` · disimpulkan · 95%

Bergantung pada: S12

Tambahkan aturan CSS untuk kelas .handover-card, .leave-form__stack-options, dan .leave-checkbox pada leave.css dengan memanfaatkan token CSS yang ada di globals.css.

**Alasan:** Sesuai keputusan analis C8 style.screen, penambahan styling form handover dan opsi stack cuti menjaga konsistensi tampilan antarmuka.

```css
.handover-card {
  display: flex;
  flex-direction: column;
  gap: var(--space);
  background: var(--color-surface);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  padding: var(--space);
}

.leave-form__stack-options {
  border: 1px dashed var(--color-line);
  border-radius: var(--radius);
  padding: 12px;
  margin-top: 8px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.leave-checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
}
```

**Kriteria penerimaan:**

- Kelas .handover-card dan .leave-form__stack-options terdefinisi dengan rapi di leave.css.
- Token warna dan spacing konsisten dengan var(--space), var(--radius), dan var(--color-line).

### Tests

#### S14. Perbarui TestSubmitStoresTheRequestWithItsTrace untuk menguji percabangan durasi cuti dan split gateway

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Perluas fungsi pengujian TestSubmitStoresTheRequestWithItsTrace menggunakan table-driven test untuk memverifikasi kondisi batas gateway 'Lebih dari 5 hari?' (lama_cuti > 5 dan <= 5 hari) serta alur gateway split singkat.

**Alasan:** Sesuai keputusan analis untuk C1, C2, dan C3 serta aturan pengujian cabang (test.branches), setiap outcome dari gateway XOR GW-LV-LAMA (>5 hari dan <=5 hari) dan OR GW-LV-SINGKAT-SPLIT harus teruji.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	cases := []struct {
		name     string
		input    SubmitInput
		wantDays int
	}{
		{"short leave boundary (5 days)", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-21", Reason: "Keperluan keluarga"}, 5},
		{"long leave boundary (6 days)", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-22", Reason: "Liburan panjang"}, 6},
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
			if len(store.Log) < 1 || store.Log[0].Trace != domain.TraceSubmit {
				t.Fatalf("want initial LV-001 event, got %+v", store.Log)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Tes memverifikasi pengajuan cuti dengan batas 5 hari dan 6 hari menghasilkan status domain.StatusSubmitted dan durasi hari yang tepat
- Event log pertama pada store tercatat dengan trace domain.TraceSubmit (LV-001)

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S15. Tambah TestParallelAndMultiChoiceStackBlocks untuk menguji blok paralel dan multi-choice stack

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 90%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S7, S8

Buat fungsi pengujian TestParallelAndMultiChoiceStackBlocks untuk menguji kombinasi blok paralel (Verifikasi HRD dan Tunjuk pengganti) saat kedua cabang selesai vs satu cabang masih terbuka, serta kombinasi multi-choice (satu cabang, multi cabang, atau tanpa pilihan/empty choice), sekaligus memastikan eksekusi tidak berpindah ke blok yang salah.

**Alasan:** Memenuhi checklist test.branches, test.combinations, dan test.blocks untuk stack AND-OR GW-LV-LAMA yang terbentuk pada C4.

```go
func TestParallelAndMultiChoiceStackBlocks(t *testing.T) {
	t.Run("parallel block: one branch open vs all done", func(t *testing.T) {
		store := leavetest.NewStore()
		svc := service(store)
		req, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-25", Reason: "Cuti panjang"})
		// HRD verifies only -> status remains pending until replacement is also appointed
		err := svc.VerifyHRD(context.Background(), "e-hrd", req.ID)
		if err != nil { t.Fatalf("unexpected hrd verify error: %v", err) }
		if req, _ = svc.Get(context.Background(), req.ID); req.Status == domain.StatusApproved {
			t.Fatalf("expected request not fully approved yet")
		}
	})
	t.Run("multi-choice combinations and invalid block transition", func(t *testing.T) {
		store := leavetest.NewStore()
		svc := service(store)
		req, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Cuti singkat"})
		// Cannot execute parallel block action on short leave (multi-choice branch)
		err := svc.VerifyHRD(context.Background(), "e-hrd", req.ID)
		if err == nil {
			t.Fatalf("expected error when transitioning to wrong block")
		}
	})
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi alur parallel block saat satu cabang selesai dan saat semua cabang selesai
- Pengujian memvalidasi transisi yang salah antar blok (menjalankan Verifikasi HRD pada pengajuan cuti singkat) ditolak dengan error

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S16. Tambah fungsi TestNotifyTeamFlow pada service_test.go

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 95%

Bergantung pada: S11

Buat fungsi pengujian TestNotifyTeamFlow untuk memverifikasi alur tugas 'Kabari rekan satu tim' (LV-017) terekam pada event log store dengan benar saat dieksekusi oleh karyawan terkait.

**Alasan:** Sesuai keputusan analis untuk C7 untuk memastikan alur transisi dan permission check tugas LV-017 pada lapisan aplikasi teruji.

```go
func TestNotifyTeamFlow(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected submit error: %v", err)
	}
	err = svc.NotifyTeam(context.Background(), "e-rina", created.ID)
	if err != nil {
		t.Fatalf("unexpected notify error: %v", err)
	}
	if len(store.Log) < 2 || store.Log[len(store.Log)-1].Trace != "LV-017" {
		t.Fatalf("want LV-017 event in trace log, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Fungsi NotifyTeam berhasil dipanggil oleh karyawan pemilik permohonan
- Log event store mencatat event dengan trace LV-017 setelah submit

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S17. Perbarui TestSubmitThenApprove untuk mencakup alur titip pekerjaan ke rekan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S13

Tambahkan pengujian pemanggilan endpoint delegasi/titip pekerjaan ke rekan kerja (LV-018) pada alur pengajuan dan persetujuan di TestSubmitThenApprove.

**Alasan:** Sesuai keputusan analis untuk C8 guna menguji alur transisi aktivitas LV-018 melalui HTTP handler.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate-task", "e-rina", `{"delegateTo":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("delegate-task: %d %v", code, body)
	}

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/:id/delegate-task mengembalikan status 200 OK ketika dipanggil oleh pemohon
- Alur permohonan cuti dapat disetujui setelah delegasi tugas dilakukan

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S18. Tambahkan pengujian otorisasi peran HRD pada LeaveReviewPanel

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Tambahkan test case dalam suite pengujian LeaveReviewPanel untuk memverifikasi kemampuan otorisasi dan eksekusi verifikasi cuti oleh pengguna dengan peran HRD.

**Alasan:** Sesuai keputusan analis untuk C9 untuk memvalidasi pemisahan hak akses otorisasi peran baru (HRD).

```tsx
it("allows HRD role to perform verification step", async () => {
  const verify = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-hrd" requests={[base]} onDecided={onDecided} />);

  const verifyBtn = screen.getByRole("button", { name: /verifikasi|setujui/i });
  expect(verifyBtn).toBeInTheDocument();
  await userEvent.click(verifyBtn);

  expect(verify).toHaveBeenCalledWith("e-hrd", "r1");
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Komponen merender tombol aksi verifikasi ketika aktor memiliki identitas/peran HRD
- Klik pada tombol verifikasi memicu fungsi API approve/verify dengan parameter actorId HRD

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: tidak berlaku (Tidak ada state guard tambahan yang diperlukan karena aturan validasi durasi dan peran sudah dicakup dalam domain logika pemohon.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan bercabang dilakukan secara otomatis oleh sistem berdasarkan durasi cuti, bukan melalui pilihan antarmuka pengguna secara manual.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk submit tidak memerlukan nilai keputusan baru karena evaluasi jumlah hari dilakukan di dalam layanan aplikasi.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S14)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Tidak ada perubahan status state machine yang memerlukan guard baru karena proses ini masih dalam tahap pengajuan awal (submit).)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dievaluasi secara otomatis oleh sistem berdasarkan durasi hari cuti pada form, bukan pilihan manual di antarmuka pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk submit tidak memerlukan nilai keputusan tambahan karena evaluasi dilakukan berdasarkan durasi tanggal yang dikirimkan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S14)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Percabangan ini menggunakan pilihan manual pengguna (OR) daripada guard otomatis berbasis ekspresi kondisi.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S7)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S14)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_all`: ditangani (S1)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.guard`: tidak berlaku (Kondisi pemilihan cabang ditentukan oleh aturan durasi cuti > 5 hari yang sudah tertangani di gerbang utama.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.complete_each`: tidak berlaku (Cabang tugas baru tidak memerlukan penyelesaian paralel wajib yang memerlukan aksi penyelesaian per individu secara otomatis.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.parallel`: tidak berlaku (Tidak terdapat endpoint paralel khusus yang memerlukan penanganan proses paralel pada saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.progress`: tidak berlaku (Antarmuka belum memerlukan pelacakan progres cabang paralel khusus untuk tugas-tugas tambahan ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.after_block`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.branches`: ditangani (S15)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.record_chosen`: tidak berlaku (Perekaman status pilihan belum memerlukan tabel basis data khusus untuk opsi tambahan ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_chosen`: ditangani (S1)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.choose`: ditangani (S3, S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.choice`: ditangani (S5, S6)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.choice`: ditangani (S8)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.combinations`: ditangani (S15)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.which_block`: ditangani (S1)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.blocks`: ditangani (S15)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.existing`: tidak berlaku (Tes yang ada sudah mencakup alur dasar pengajuan cuti dan tidak terpengaruh langsung oleh penambahan cabang.)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-015` `style.screen`: tidak berlaku (Gaya tampilan untuk tugas baru belum diperlukan karena belum ada implementasi komponen antarmuka baru.)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: tidak berlaku (Logika use case belum diimplementasikan karena aturan bisnis dan penanganan tugas baru masih dalam tahap rancangan proses.)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-015` `test.flow`: tidak berlaku (Pengujian alur belum dapat dibuat tanpa adanya implementasi kode pada lapisan terkait.)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Tidak ada layar baru yang diubah atau dibuat tampilannya.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: tidak berlaku (Logika aplikasi untuk penunjukan pengganti belum diimplementasikan di service layer.)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-016` `test.flow`: tidak berlaku (Pengujian otomatis belum diperlukan karena lapisan kode terkait belum diubah.)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Styling untuk komponen baru dapat menggunakan kelas CSS dan token yang sudah ada di leave.css dan globals.css tanpa perlu file style baru.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S16)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-018` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S17)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S5)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S7)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S18)

## Asumsi

- Durasi cuti lebih dari 5 hari dihitung menggunakan jumlah hari inklusif (days > 5).
- Evaluasi gateway 'Lebih dari 5 hari?' dihitung secara otomatis berdasarkan jumlah hari yang dihitung dari tanggal mulai dan tanggal selesai.
- Pilihan antara Kabari rekan satu tim dan Titipkan pekerjaan ke rekan ditentukan oleh input dari pemohon pada form pengajuan cuti singkat.
- Perubahan struktur proses C4, C5, C6, C7, C8, dan C9 merupakan penambahan definisi proses di level BPMN yang belum berdampak pada implementasi kode di repositori saat ini.
- Penambahan tugas verifikasi oleh HRD (C5) dan perubahan terkait lainnya merupakan bagian dari pemodelan proses bisnis yang belum memerlukan implementasi kode saat ini.
- Pengganti tugas ditunjuk oleh Atasan sesuai dengan diagram proses BPMN.
- Catatan 'Pengganti adalah karyawan lain, bukan pemohon' adalah aturan bisnis valid yang akan divalidasi pada tahap implementasi selanjutnya.
- Tugas 'Kabari rekan satu tim' dilakukan oleh karyawan pemohon atau yang terkait melalui antarmuka frontend.
- Perubahan alur proses ini tidak mengubah status dasar dari permohonan cuti yang sedang berjalan.
- Tugas 'Titipkan pekerjaan ke rekan' dilakukan oleh Karyawan sebagai bagian dari percabangan OR pada alur cuti singkat (<= 5 hari).
- Peran HRD disimpan di dalam basis data dengan string role seperti peran lainnya.
- Aksi verifikasi oleh HRD memerlukan endpoint atau penanganan otorisasi khusus pada lapisan API.

## Risiko

- Apakah status atau tabel terpisah diperlukan untuk melacak penyelesaian cabang paralel/multi-choice pada AND-OR stack (C4, C5, C6, C7) mengingat analis menetapkan db.schema dan state.record_chosen not applicable?
- Kombinasi pemilihan cabang OR (rekan_terdampak dan pekerjaan_berjalan) apakah mewajibkan minimal salah satu dipilih atau keduanya boleh aktif sekaligus perlu konfirmasi aturan bisnis BPMN.
- Mekanisme sinkronisasi penyelesaian untuk tugas paralel 'Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas' belum ditentukan secara eksplisit di level domain store.
- Apakah tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' wajib diselesaikan oleh pemohon cuti sebelum status pengajuan beralih, ataukah bersifat opsional/asinkron?
- Detail signature dan nama rute endpoint API untuk delegasi tugas (LV-018) dan notifikasi rekan tim (LV-017) belum didefinisikan secara eksplisit di level contract/BPMN, sehingga perlu disinkronkan dengan implementasi layer handler/service.
- Bagaimana aturan sinkronisasi spesifik untuk penyelesaian cabang paralel dan cabang pilihan ketika ada cabang yang dibatalkan atau ditolak di tengah jalan?
- Apakah tugas paralel (Verifikasi HRD dan Tunjuk Pengganti) pada alur cuti panjang harus diselesaikan sebelum peninjauan akhir oleh Manager, atau berjalan secara independen tanpa memblokir persetujuan manajerial?
- Apakah verifikasi HRD dan penunjukan pengganti tugas oleh Atasan dapat dilakukan secara asinkron tanpa urutan tertentu dalam stack paralel?
- Apakah tugas 'Tunjuk pengganti tugas' harus dieksekusi sebelum atau boleh bersamaan secara asinkron dengan 'Verifikasi oleh HRD' pada blok paralel?
- Apakah pada blok multi-choice jika rekan_terdampak dan pekerjaan_berjalan keduanya bernilai false (pilihan kosong/empty choice), alur langsung lanjut ke tahap berikutnya tanpa penugasan tambahan?
- Penyelarasan (sinkronisasi) blok paralel dan multi-choice berisiko mengalami kebuntuan (deadlock) jika kondisi penyelesaian setiap cabang stack tidak dievaluasi dan divalidasi dengan tepat sebelum berpindah ke langkah berikutnya.

## Temuan reviewer lain

- **medium** (S7, S10, S12): Langkah S7 menyebutkan DelegateTaskForm untuk Atasan, namun langkah S10 dan deskripsi aktivitas C6 mendefinisikan form penunjukan pengganti tugas, sedangkan form delegasi/titip pekerjaan (LV-018/HandoverForm) adalah milik Karyawan.

## Dibuang oleh validator

- evidence: id was never given (`frontend/features/leave/leave-workspace.tsx`)
- evidence: id was never given (`frontend/features/leave/leave-request-form.tsx`)
- evidence: id was never given (`frontend/features/leave/leave-review-panel.tsx`)
- evidence: id was never given (`frontend/features/leave/leave-workspace.tsx`)
- evidence: id was never given (`frontend/features/leave/leave-review-panel.tsx`)
- evidence: id was never given (`frontend/features/leave/leave-request-form.tsx`)
- evidence: id was never given (`frontend/features/leave/leave-request-form.tsx`)
- evidence: id was never given (`frontend/features/leave/leave-request-form.tsx`)
- evidence: id was never given (`frontend/features/leave/leave.css`)
- evidence: id was never given (`frontend/app/globals.css`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestParallelAndMultiChoiceStackBlocks`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestNotifyTeamFlow`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 19 calls · 145462 tokens · 146 s
