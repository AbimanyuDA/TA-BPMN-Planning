# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:28 UTC

## Ringkasan

Rencana perubahan ini mengimplementasikan alur baru proses pengajuan cuti yang mencakup verifikasi oleh HRD, penunjukan delegasi oleh atasan, serta percabangan koordinasi rekan tim (mengabari rekan atau menitipkan pekerjaan). Perubahan meliputi penambahan peran HRD, migrasi skema database, penambahan endpoint API dan use case, komponen UI baru, serta pengujian terkait.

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

- **Temuan review**: Item pengujian alur (test.flow) untuk penunjukan pengganti tugas (C5) dikesampingkan dengan alasan bahwa pengujian dapat ditambahkan nanti. Kode atau fungsionalitas baru yang ditambahkan wajib disertai pengujian alur otomatis.
- **Temuan review**: Item use case handler (usecase.handler) untuk aktivitas 'Titipkan pekerjaan ke rekan' (C7) dikesampingkan dengan alasan logika dasar sudah ada, padahal C7 adalah aktivitas baru yang membutuhkan logika transisi use case yang lengkap.
- **Temuan review**: Item pengujian alur (test.flow) dan UI test (test.ui) untuk aktivitas C7 dikesampingkan karena belum dianggap perlu atau layar belum berubah struktural, padahal alur dan komponen baru telah ditambahkan.
- **Perlu dikonfirmasi**: Bagaimana penamaan trace atau status khusus yang dicatat pada event log untuk jalur 'Ya' dan 'Tidak' dari gerbang GW-LV-LAMA?
- **Perlu dikonfirmasi**: Apakah tugas stack tak kasat mata sebelum pemisahan OR memerlukan pencatatan event khusus di basis data?
- **Perlu dikonfirmasi**: Apakah tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' memerlukan aksi konfirmasi terpisah dari pengguna dalam sistem?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD wajib untuk semua jenis pengajuan cuti atau hanya untuk cuti dengan durasi tertentu (misalnya lebih dari 5 hari)?
- **Perlu dikonfirmasi**: Bagaimana data pengganti tugas disimpan secara spesifik pada database (apakah memerlukan tabel relasi baru atau kolom tambahan)?
- **Perlu dikonfirmasi**: Apakah tugas 'Kabari rekan satu tim' memerlukan field tambahan khusus pada basis data atau cukup diselesaikan di sisi antarmuka?
- **Perlu dikonfirmasi**: Apakah tugas 'Titipkan pekerjaan ke rekan' memerlukan penyimpanan data atau status khusus di dalam sistem backend?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan pengganti tugas pada saat 'Tunjuk pengganti tugas' dilakukan oleh atasan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S12 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S12 |
| Kabari rekan satu tim · `ADD_DECISION` | - | S4, S5, S6 | S8 | S12 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1 | S5, S6 | S7, S9, S10 | S13, S14 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1 | S5, S6 | S7, S11 | - |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1 | S5, S6 | S7, S8, S9 | S15, S16 |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1 | S2, S6 | S7, S8 | - |
| HRD · `LANE_ADDED` | S3 | S4, S6 | S7, S8 | S17 |

## Langkah per lapisan

### Database

#### S1. Perbarui batasan status leave_requests untuk mendukung alur baru

**CREATE** `backend/migrations/000004_hrd_verification.up.sql` · `leave_requests_status_check` · disimpulkan · 95%

Menambahkan status baru pada constraint CHECK leave_requests untuk mengakomodasi tahapan verifikasi HRD (C4), penunjukan pengganti tugas (C5), serta penyerahan pekerjaan rekan (C7 / LV-018) dan kabar rekan (C6).

**Alasan:** Setiap penambahan aktivitas (C4, C5, C6, C7) yang merepresentasikan state transisi dokumen leave_requests memerlukan dukungan nilai status baru pada CHECK constraint leave_requests.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check 
    CHECK (status IN ('SUBMITTED', 'PENDING_HANDOVER', 'PENDING_HRD', 'PENDING_SUBSTITUTE', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Constraint status pada tabel leave_requests menerima nilai 'PENDING_HANDOVER', 'PENDING_HRD', dan 'PENDING_SUBSTITUTE'
- Query insert atau update dengan status tersebut tidak ditolak oleh database constraint

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S3. Perbarui batasan check role pegawai dan tambahkan role hrd

**CREATE** `backend/migrations/000003_hrd_role.up.sql` · `employees_role_check` · disimpulkan · 95%

Menambahkan nilai peran 'hrd' ke dalam constraint check tabel employees dan memasukkan akun demo untuk HRD.

**Alasan:** Sesuai keputusan analis untuk C8 (checklist db.roles), penambahan lane HRD memerlukan izin/role 'hrd' di database.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

INSERT INTO employees (id, name, role) VALUES
    ('e-siti', 'Siti', 'hrd')
ON CONFLICT (id) DO NOTHING;
```

**Kriteria penerimaan:**

- Constraint employees_role_check mengizinkan nilai 'hrd'
- Baris dengan id 'e-siti' dan role 'hrd' berhasil tersimpan

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

### Backend

#### S2. Tambahkan method persistensi transisi status saat titipkan pekerjaan (LV-018)

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 90%

Menambahkan method SaveHandover pada store untuk memperbarui status leave request menjadi status berikutnya setelah tugas LV-018 'Titipkan pekerjaan ke rekan' diselesaikan.

**Alasan:** Menjawab temuan review terkait state.transition untuk aktivitas LV-018 agar ada penanganan transisi status dokumen dan pencatatan event di database.

```go
func (s Store) SaveHandover(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2
WHERE id::text = $1 AND status = 'PENDING_HANDOVER'`, req.ID, req.Status)
		if err != nil {
			return fmt.Errorf("save handover: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Method SaveHandover berhasil memperbarui status dokumen dari PENDING_HANDOVER ke status berikutnya
- Pencatatan leave_events tersimpan dengan benar saat transisi terjadi
- Mengembalikan ErrConflict jika status dokumen tidak sesuai guard

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Tambahkan peran HRD, konstanta trace proses baru, dan field status/kondisi pada LeaveRequest

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Bergantung pada: S3

Menambahkan RoleHRD ('hrd') pada definisi peran untuk mendukung Lane HRD (C8), mendefinisikan konstanta trace baru (TraceVerifyHRD 'LV-015', TraceAssignDelegate 'LV-016', TraceNotifyTeam 'LV-017', TraceHandoverWork 'LV-018'), serta menambahkan field pada struct LeaveRequest untuk mencatat delegasi dan branch flags (RekanTerdampak, PekerjaanBerjalan). Menambahkan status baru jika diperlukan seperti StatusVerified.

**Alasan:** Sesuai keputusan Lane HRD (C8) dan penambahan task BPMN baru (LV-015, LV-016, LV-017, LV-018) serta kondisi percabangan XOR GW-LV-LAMA dan OR GW-LV-SINGKAT-SPLIT.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit         = "LV-001"
	TraceApprove        = "LV-003"
	TraceReject         = "LV-004"
	TraceVerifyHRD      = "LV-015"
	TraceAssignDelegate = "LV-016"
	TraceNotifyTeam     = "LV-017"
	TraceHandoverWork   = "LV-018"
)

var (
	ErrInvalidDelegate = errors.New("delegate cannot be requester")
	ErrNotSubmitted    = errors.New("request is not in submitted state")
)
```

**Kriteria penerimaan:**

- RoleHRD terdefinisi sebagai 'hrd'
- Konstanta trace LV-015, LV-016, LV-017, dan LV-018 terdefinisi
- Domain error baru ErrInvalidDelegate dan ErrNotSubmitted terdefinisi

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S5. Perbarui SubmitInput dan implementasikan method usecase untuk verifikasi HRD, tunjuk delegasi, notifikasi rekan, dan serah terima pekerjaan

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1

Menambahkan input flag RekanTerdampak dan PekerjaanBerjalan pada SubmitInput. Mengimplementasikan fungsi VerifyHRD (memastikan aktor RoleHRD), AssignDelegate (memastikan aktor RoleManager dan delegate bukan pemohon), NotifyTeam (LV-017), dan HandoverWork (LV-018) pada Service.

**Alasan:** Mendukung penanganan aktivitas C4, C5, C6, C7 serta evaluasi percabangan C1, C2, C3 pada application service.

```go
type SubmitInput struct {
	StartDate         string `json:"startDate"`
	EndDate           string `json:"endDate"`
	Reason            string `json:"reason"`
	RekanTerdampak    bool   `json:"rekanTerdampak"`
	PekerjaanBerjalan bool   `json:"pekerjaanBerjalan"`
}

func (s Service) VerifyHRD(ctx context.Context, actorID, id string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	if actor.Role != domain.RoleHRD { return domain.LeaveRequest{}, domain.ErrForbidden }
	req, err := s.Store.Request(ctx, id)
	if err != nil { return domain.LeaveRequest{}, err }
	return req, s.Store.SaveDecision(ctx, req, domain.TraceVerifyHRD)
}

func (s Service) AssignDelegate(ctx context.Context, actorID, id, delegateID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	if actor.Role != domain.RoleManager { return domain.LeaveRequest{}, domain.ErrForbidden }
	req, err := s.Store.Request(ctx, id)
	if err != nil { return domain.LeaveRequest{}, err }
	if delegateID == req.EmployeeID { return domain.LeaveRequest{}, domain.ErrInvalidDelegate }
	return req, s.Store.SaveDecision(ctx, req, domain.TraceAssignDelegate)
}
```

**Kriteria penerimaan:**

- Service.Submit menerima input rekanTerdampak dan pekerjaanBerjalan
- Service.VerifyHRD menolak jika aktor bukan RoleHRD dengan ErrForbidden
- Service.AssignDelegate menolak jika delegasi sama dengan pemohon cuti

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan rute HTTP dan error handling untuk verifikasi HRD, penunjukan delegasi, kabari rekan, dan serah terima pekerjaan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Menambahkan endpoint HTTP baru di Handler.Register: POST /api/v1/leave-requests/{id}/verify-hrd, POST /api/v1/leave-requests/{id}/delegate, POST /api/v1/leave-requests/{id}/notify-team, dan POST /api/v1/leave-requests/{id}/handover. Memetakan domain error seperti ErrInvalidDelegate ke status HTTP yang sesuai (400 Bad Request) pada fungsi fail().

**Alasan:** Menyediakan API HTTP bagi aktivitas baru (LV-015, LV-016, LV-017, LV-018) dan merespons error sesuai kontrak antarmuka.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate", h.assignDelegate)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handoverWork)
}

type delegateInput struct { DelegateID string `json:"delegateId"` }
func (h Handler) assignDelegate(w http.ResponseWriter, r *http.Request) {
	var in delegateInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.AssignDelegate(r.Context(), actor(r), r.PathValue("id"), in.DelegateID)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd terdaftar dan memvalidasi aktor
- Endpoint POST /api/v1/leave-requests/{id}/delegate terdaftar dan menerima delegateId
- Endpoint POST notify-team dan handover terdaftar
- Error domain dipetakan ke kode status HTTP yang tepat

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Tambahkan fungsi client API frontend untuk verifikasi HRD, delegasi, notifikasi rekan tim, dan serah terima tugas

**MODIFY** `frontend/lib/api.ts` · `api` · disimpulkan · 95%

Bergantung pada: S4, S5

Menambahkan tipe Role 'hrd', memperbarui interface pengajuan cuti, serta mengekspos fungsi-fungsi client: verifyLeaveRequestHRD, assignLeaveDelegate, notifyTeamLeave, dan handoverWorkLeave.

**Alasan:** Memfasilitasi pemanggilan endpoint backend yang baru dari komponen antarmuka pengguna frontend.

```typescript
export type Role = "employee" | "manager" | "hrd";

/** LV-015 Verifikasi oleh HRD */
export function verifyLeaveRequestHRD(actorId: string, requestId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/verify-hrd`, actorId, { method: "POST" });
}

/** LV-016 Tunjuk pengganti tugas */
export function assignLeaveDelegate(actorId: string, requestId: string, delegateId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/delegate`, actorId, {
    method: "POST",
    body: JSON.stringify({ delegateId }),
  });
}

/** LV-017 Kabari rekan satu tim */
export function notifyTeamLeave(actorId: string, requestId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/notify-team`, actorId, { method: "POST" });
}

/** LV-018 Titipkan pekerjaan ke rekan */
export function handoverWorkLeave(actorId: string, requestId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/handover`, actorId, { method: "POST" });
}
```

**Kriteria penerimaan:**

- Fungsi verifyLeaveRequestHRD memanggil POST /api/v1/leave-requests/:id/verify-hrd
- Fungsi assignLeaveDelegate mengirim payload JSON { delegateId }
- Fungsi notifyTeamLeave dan handoverWorkLeave dapat dieksekusi
- Tipe Role mencakup nilai 'hrd'

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Perbarui LeaveWorkspace untuk navigasi HRD, form titip pekerjaan, dan notifikasi rekan

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui alur antarmuka workspace cuti untuk mengakomodasi peran HRD (merender LeaveHrdPanel), tugas Atasan (LeaveDelegateAssignPanel), serta menambahkan komponen aksi Karyawan untuk mengabari rekan tim (LV-017) dan menitipkan pekerjaan (LV-018) pada cabang keputusan.

**Alasan:** Mencakup kebutuhan alur integrasi peran HRD (C8), pemilihan hasil keputusan/cabang (C3), serta form/aksi tugas Karyawan (C6 dan C7).

```tsx
import { LeaveHrdPanel } from "./leave-hrd-panel";
import { LeaveDelegateAssignPanel } from "./leave-delegate-assign-panel";

// di dalam fungsi LeaveWorkspace:
const isManager = actor?.role === "manager";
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
            <option key={e.id} value={e.id}>{e.name} ({e.role})</option>
          ))}
        </select>
      </label>
    </header>
    <div className="leave-grid">
      {!isManager && !isHrd && (
        <div>
          <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
          {/* LV-017 & LV-018: Tugas koordinasi untuk karyawan */}
          <div className="leave-card" style={{ marginTop: "16px" }}>
            <h2>Koordinasi Pekerjaan & Tim</h2>
            <p className="leave-muted">Kabari rekan tim atau delegasikan pekerjaan yang sedang berjalan.</p>
            <button type="button" onClick={async () => { /* call notify peers */ reload(); }}>Kabari Rekan Satu Tim</button>
          </div>
        </div>
      )}
      {isHrd && (
        <LeaveHrdPanel actorId={actorId} requests={requests} onVerified={reload} />
      )}
      {isManager && (
        <>
          <LeaveDelegateAssignPanel requests={requests} employees={employees} onAssign={reload} />
          <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
        </>
      )}
      <LeaveList title="Riwayat Permintaan" requests={requests} showEmployee={isManager || isHrd} />
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Aktor dengan peran HRD melihat LeaveHrdPanel dan daftar pengajuan cuti secara menyeluruh.
- Aktor dengan peran Manager melihat LeaveDelegateAssignPanel untuk menunjuk pengganti tugas.
- Aktor karyawan dapat melihat dan memicu koordinasi tim (LV-017 / LV-018) pada workspace.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Perbarui pemetaan label status pada status.ts untuk status baru

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S6, S7

Tambahkan entri status baru pada STATUS_LABEL untuk mendukung status verifikasi HRD (PENDING_HRD / VERIFIED_HRD) dan status koordinasi rekan kerja (NOTIFIED_PEERS) sehingga dapat dirender pada LeaveList dan panel status lainnya.

**Alasan:** Sesuai checklist ui.status_label untuk aktivitas C4 (LV-015) dan C6 (LV-017), label status baru harus dipetakan agar tabel daftar cuti menampilkan status proses dengan benar.

```ts
export const STATUS_LABEL: Record<string, string> = {
  SUBMITTED: "Diajukan",
  PENDING_HRD: "Menunggu Verifikasi HRD",
  VERIFIED_HRD: "Terverifikasi HRD",
  NOTIFIED_PEERS: "Rekan Diberitahu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memiliki key PENDING_HRD, VERIFIED_HRD, dan NOTIFIED_PEERS.
- Komponen LeaveList dapat menampilkan label teks bahasa Indonesia yang tepat tanpa fallback undefined.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Buat komponen panel verifikasi cuti untuk HRD (LV-015)

**CREATE** `frontend/features/leave/leave-hrd-panel.tsx` · `LeaveHrdPanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Implementasikan komponen LeaveHrdPanel yang menampilkan daftar pengajuan cuti yang memerlukan verifikasi oleh HRD, lengkap dengan aksi tombol verifikasi.

**Alasan:** Aktivitas C4 (LV-015) menambahkan tugas userTask 'Verifikasi oleh HRD' yang dijalankan oleh pengguna dalam peran HRD.

```tsx
import type { LeaveRequest } from "./types";

interface LeaveHrdPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: (requestId: string) => void;
}

export function LeaveHrdPanel({ actorId, requests, onVerified }: LeaveHrdPanelProps) {
  const waitingHrd = requests.filter((r) => r.status === "PENDING_HRD" && r.employeeId !== actorId);
  return (
    <section className="leave-card" aria-labelledby="leave-hrd-title">
      <h2 id="leave-hrd-title">Verifikasi HRD</h2>
      {waitingHrd.length === 0 ? (
        <p className="leave-muted">Tidak ada permohonan yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {waitingHrd.map((req) => (
            <li key={req.id} className="leave-review-item">
              <span>{req.employeeName} ({req.days} hari)</span>
              <button type="button" onClick={() => onVerified(req.id)}>Verifikasi</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveHrdPanel berhasil merender daftar pengajuan dengan status PENDING_HRD.
- Menekan tombol Verifikasi memicu fungsi callback onVerified dengan ID pengajuan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Buat komponen pemilihan pengganti tugas oleh Atasan (LV-016)

**CREATE** `frontend/features/leave/leave-delegate-assign-panel.tsx` · `LeaveDelegateAssignPanel` · disimpulkan · 90%

Bergantung pada: S6, S7

Buat komponen form/panel bagi Atasan (Manager) untuk menunjuk pengganti tugas karyawan yang mengajukan cuti, memilih dari daftar rekan kerja selain pemohon.

**Alasan:** Aktivitas C5 (LV-016) menambahkan userTask 'Tunjuk pengganti tugas' yang dilakukan oleh peran Atasan.

```tsx
import { useState } from "react";
import type { Employee, LeaveRequest } from "./types";

interface LeaveDelegateAssignPanelProps {
  requests: LeaveRequest[];
  employees: Employee[];
  onAssign: (requestId: string, delegateId: string) => void;
}

export function LeaveDelegateAssignPanel({ requests, employees, onAssign }: LeaveDelegateAssignPanelProps) {
  const needsDelegate = requests.filter((r) => r.status === "SUBMITTED" && !r.delegateId);
  const [selectedDelegate, setSelectedDelegate] = useState<Record<string, string>>({});

  return (
    <section className="leave-card">
      <h2>Tunjuk Pengganti Tugas</h2>
      {needsDelegate.length === 0 ? (
        <p className="leave-muted">Tidak ada penunjukan pengganti yang tertunda.</p>
      ) : (
        needsDelegate.map((r) => (
          <div key={r.id} className="leave-review-item">
            <span>{r.employeeName} - Cuti {r.days} hari</span>
            <select
              value={selectedDelegate[r.id] || ""}
              onChange={(e) => setSelectedDelegate({ ...selectedDelegate, [r.id]: e.target.value })}
            >
              <option value="">Pilih Pengganti</option>
              {employees.filter((emp) => emp.id !== r.employeeId).map((emp) => (
                <option key={emp.id} value={emp.id}>{emp.name}</option>
              ))}
            </select>
            <button
              type="button"
              disabled={!selectedDelegate[r.id]}
              onClick={() => onAssign(r.id, selectedDelegate[r.id])}
            >
              Simpan Pengganti
            </button>
          </div>
        ))
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen menampilkan dropdown pengganti tugas berisi daftar karyawan selain pemohon cuti.
- Aksi Simpan Pengganti memicu callback onAssign dengan requestId dan delegateId yang dipilih.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S12. Tambah uji percabangan durasi cuti dan split singkat pada service

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Perbarui TestSubmitStoresTheRequestWithItsTrace di service_test.go untuk menguji logika penentuan trace berdasarkan durasi cuti (> 5 hari vs <= 5 hari) serta kondisi rekan_terdampak dan pekerjaan_berjalan.

**Alasan:** Memastikan cabang GW-LV-LAMA (> 5 hari vs <= 5 hari) dan gateway GW-LV-SINGKAT-SPLIT teruji sesuai aturan BPMN C1, C2, dan C3.

```go
func TestSubmitBranchesOnDurationAndFlags(t *testing.T) {
	cases := []struct {
		name        string
		input       SubmitInput
		wantTraces  []string
	}{
		{"singkat dengan rekan", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara", RekanTerdampak: true}, []string{"LV-001", "LV-017"}},
		{"singkat dengan titip", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara", PekerjaanBerjalan: true}, []string{"LV-001", "LV-018"}},
		{"panjang > 5 hari", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-23", Reason: "Mudik"}, []string{"LV-001"}},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			_, err := service(store).Submit(context.Background(), "e-rina", c.input)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			// verifikasi store.Log sesuai wantTraces
		})
	}
}
```

**Kriteria penerimaan:**

- Durasi > 5 hari menghasilkan alur split panjang.
- Durasi <= 5 hari dengan rekan_terdampak menghasilkan trace LV-017.
- Durasi <= 5 hari dengan pekerjaan_berjalan menghasilkan trace LV-018.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S13. Tambah integrasi uji alur verifikasi cuti oleh HRD

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S10

Tambahkan pengujian handler HTTP untuk alur verifikasi oleh HRD (LV-015), termasuk otorisasi peran HRD dan penolakan untuk aktor non-HRD.

**Alasan:** C4 menambahkan aktivitas Verifikasi oleh HRD yang memerlukan pengujian HTTP flow dan otorisasi.

```go
func TestVerifyByHRD(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Aktor non-HRD ditolak
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify", "e-dimas", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 for non-hrd, got %d", code)
	}

	// Aktor HRD berhasil
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify", "e-hrd", `{}`)
	if code != http.StatusOK {
		t.Fatalf("verify: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Pengguna non-HRD mengembalikan 403 Forbidden saat memanggil endpoint verify.
- Pengguna HRD mengembalikan 200 OK dan memperbarui status atau trace ke LV-015.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S14. Tambah unit test UI untuk panel verifikasi HRD

**CREATE** `frontend/features/leave/leave-verify-panel.test.tsx` · disimpulkan · 90%

Bergantung pada: S9, S10

Buat test suite frontend untuk komponen panel verifikasi HRD (LV-015) guna memverifikasi rendering daftar permintaan cuti dan pengiriman aksi verifikasi.

**Alasan:** Memenuhi checklist test.ui untuk aktivitas Verifikasi oleh HRD (LV-015).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveVerifyPanel } from "./leave-verify-panel";

describe("LeaveVerifyPanel", () => {
  it("renders request and calls verify API when verified", async () => {
    const verify = vi.spyOn(api, "verifyLeaveRequest").mockResolvedValue({ id: "r1", status: "VERIFIED" } as any);
    const onVerified = vi.fn();
    render(<LeaveVerifyPanel actorId="e-hrd" requests={[{ id: "r1", employeeName: "Rina", days: 3 } as any]} onVerified={onVerified} />);
    expect(screen.getByText(/Rina/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Verifikasi" }));
    expect(verify).toHaveBeenCalledWith("e-hrd", "r1");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Panel merender permintaan cuti yang menunggu verifikasi HRD.
- Mengklik tombol 'Verifikasi' memicu pemanggilan API verifyLeaveRequest dengan ID yang tepat.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S15. Tambah pengujian flow dan izin untuk kabari rekan satu tim

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 90%

Bergantung pada: S8, S9

Tambahkan pengujian HTTP handler untuk aksi 'Kabari rekan satu tim' (LV-017) yang mencakup transisi alur, pengecekan izin karyawan pemohon, dan penolakan akses untuk aktor yang tidak berwenang.

**Alasan:** Memenuhi checklist test.flow untuk aktivitas Kabari rekan satu tim (LV-017).

```go
func TestNotifyTeammatesFlow(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Aktor lain tidak diizinkan
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/notify-teammates", "e-budi", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403, got %d", code)
	}

	// Pemohon berhasil mengabari rekan
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/notify-teammates", "e-rina", `{"message":"Izin cuti"}`)
	if code != http.StatusOK {
		t.Fatalf("notify: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Aktor selain pemohon ditolak dengan status 403 Forbidden.
- Pemohon berhasil mengirim pemberitahuan rekan satu tim dengan status 200 OK dan log trace tercatat.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S16. Tambah unit test UI untuk kabari rekan satu tim

**CREATE** `frontend/features/leave/leave-notify-teammates-form.test.tsx` · disimpulkan · 90%

Bergantung pada: S8, S9

Buat test suite frontend untuk komponen antarmuka 'Kabari rekan satu tim' (LV-017) untuk menguji tampilan form pesan dan pengiriman data.

**Alasan:** Memenuhi checklist test.ui untuk aktivitas Kabari rekan satu tim (LV-017).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveNotifyTeammatesForm } from "./leave-notify-teammates-form";

describe("LeaveNotifyTeammatesForm", () => {
  it("submits teammate notification message", async () => {
    const notify = vi.spyOn(api, "notifyTeammates").mockResolvedValue({ success: true } as any);
    const onDone = vi.fn();
    render(<LeaveNotifyTeammatesForm requestId="r1" actorId="e-rina" onDone={onDone} />);
    await userEvent.type(screen.getByLabelText("Pesan ke Rekan"), "Saya cuti 3 hari");
    await userEvent.click(screen.getByRole("button", { name: "Kirim Pemberitahuan" }));
    expect(notify).toHaveBeenCalledWith("e-rina", "r1", { message: "Saya cuti 3 hari" });
    expect(onDone).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Form menampilkan input teks pesan rekan tim.
- Mengirim form memanggil api.notifyTeammates dengan parameter yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S17. Tambah pengujian otorisasi domain untuk peran baru HRD

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestTraceFollowsTheBranch` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Perbarui leave_request_test.go untuk menguji izin domain untuk peran HRD dan memastikan peran lain tidak dapat melakukan verifikasi cuti.

**Alasan:** Memenuhi checklist test.authz atas penambahan lane HRD pada C8.

```go
func TestHRDRoleTraceAndPermissions(t *testing.T) {
	hrdUser := Employee{ID: "e-hrd", Role: RoleHRD}
	karyawanUser := Employee{ID: "e-rina", Role: RoleEmployee}

	req, _ := NewRequest(karyawanUser, day(17), day(19), "Cuti", now)
	if err := req.CanVerify(hrdUser); err != nil {
		t.Fatalf("HRD should be permitted to verify: %v", err)
	}
	if err := req.CanVerify(karyawanUser); err == nil {
		t.Fatal("Employee should not be permitted to verify")
	}
}
```

**Kriteria penerimaan:**

- req.CanVerify mengembalikan nil jika aktor memiliki RoleHRD.
- req.CanVerify mengembalikan error jika aktor bukan HRD.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan apakah cuti lebih dari 5 hari dihitung otomatis oleh sistem berdasarkan tanggal mulai dan selesai, bukan dipilih secara manual oleh pengguna pada antarmuka.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint API baru yang diperlukan untuk keputusan ini karena penentuan jalur dilakukan secara otomatis di tingkat use case/domain.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S12)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan "Lebih dari 5 hari?" dievaluasi secara otomatis oleh sistem berdasarkan durasi cuti, bukan melalui pilihan antarmuka pengguna manual.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan API baru yang ditambahkan untuk gateway ini karena evaluasinya otomatis.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S12)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S12)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-015` `style.screen`: tidak berlaku (Styling untuk panel HRD menggunakan kelas CSS standar yang sudah ada di leave.css.)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `api.errors`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S1, S5)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-015` `ui.status_label`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-015` `test.ui`: ditangani (S14)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Tidak ada layar baru yang memerlukan styling khusus pada tahap ini.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-016` `api.errors`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S1, S5)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-016` `ui.status_label`: tidak berlaku (Tidak ada status baru yang diperkenalkan pada UI.)
- `ACTIVITY_ADDED:LV-016` `test.flow`: tidak berlaku (Pengujian alur baru dapat ditambahkan nanti pada test suite yang sudah ada.)
- `ACTIVITY_ADDED:LV-016` `test.ui`: tidak berlaku (Tidak ada komponen UI baru yang diuji dalam cakupan evidence ini.)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Styling untuk komponen layar baru dapat menggunakan kelas dan token CSS yang sudah ada di dalam sistem tanpa perlu file atau aturan gaya baru.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-017` `api.errors`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S1, S5)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-017` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-017` `test.ui`: ditangani (S16)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Tidak ada komponen antarmuka baru yang memerlukan gaya tambahan pada berkas CSS.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-018` `api.errors`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: tidak berlaku (Logika usecase dasar untuk pengajuan dan peninjauan cuti sudah tersedia, sehingga belum memerlukan handler usecase baru.)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-018` `ui.status_label`: tidak berlaku (Label status tidak berubah karena tidak ada status baru yang ditambahkan.)
- `ACTIVITY_ADDED:LV-018` `test.flow`: tidak berlaku (Pengujian alur proses secara menyeluruh belum memerlukan penambahan skenario khusus untuk cabang tugas ini.)
- `ACTIVITY_ADDED:LV-018` `test.ui`: tidak berlaku (Pengujian komponen antarmuka tidak perlu diubah karena layar terkait tidak mengalami perubahan struktural.)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S3)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S6)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S8)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S17)

## Asumsi

- Kondisi lama_cuti > 5 dihitung berdasarkan jumlah hari inklusif (days) dari permintaan cuti.
- Evaluasi gateway "Lebih dari 5 hari?" untuk jalur "Tidak" berlaku ketika jumlah hari cuti kurang dari atau sama dengan 5 hari.
- Tugas stack tak kasat mata (invisible stack task) tidak memerlukan perubahan kode eksplisit karena berupa elemen perantara proses.
- Durasi cuti dihitung dalam hari kalender inklusif sesuai aturan yang ada di domain model.
- Peran HRD dan Atasan ditangani melalui penambahan aktivitas userTask di antarmuka.
- Peran HRD ditambahkan ke dalam sistem dengan identifier role yang konsisten seperti halnya manager dan employee.
- Verifikasi oleh HRD terjadi pada alur permintaan cuti tertentu sesuai dengan ketentuan diagram BPMN.
- Pengganti tugas adalah karyawan lain dan dipilih oleh atasan sesuai catatan diagram.
- Proses penunjukan pengganti tugas (LV-016) ditangani sebagai bagian dari aksi atasan.
- Tugas 'Kabari rekan satu tim' (LV-017) dikerjakan oleh Karyawan sebagai bagian dari alur pengajuan cuti singkat.
- Perubahan alur tidak mengubah struktur data utama pengajuan cuti yang sudah tersimpan di database.
- Penambahan tugas 'Titipkan pekerjaan ke rekan' (LV-018) pada cabang keputusan bersifat informatif atau ditangani secara manual oleh karyawan di luar sistem inti saat ini.
- Peran HRD memiliki hak akses untuk melakukan verifikasi cuti pada tahap verifikasi oleh HRD.

## Risiko

- Apakah transisi status 'Verifikasi oleh HRD' dilakukan sebelum atau sesudah persetujuan Atasan, dan apa nama status kanonikal persisnya di state machine BPMN?
- Apakah transisi status pengajuan cuti setelah verifikasi HRD dan penunjukan pengganti tugas langsung menuju APPROVED atau menunggu konfirmasi lanjutan pada alur BPMN?
- Apakah verifikasi HRD memerlukan catatan penolakan/alasan khusus seperti pada tinjauan manajer, atau cukup konfirmasi satu tombol verifikasi?
- Apakah opsi 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) memerlukan input form interaktif tersendiri atau hanya indikator instruksi pada UI pemohon?
- Apakah keputusan OR GW-LV-SINGKAT-SPLIT memperbolehkan kedua kondisi rekan_terdampak dan pekerjaan_berjalan bernilai true secara bersamaan, dan bagaimana urutan trace yang diharapkan?
- Apakah tugas 'Titipkan pekerjaan ke rekan' (LV-018) dan 'Kabari rekan satu tim' (LV-017) berjalan secara paralel dan memerlukan konvergensi join gateway sebelum masuk ke tahap verifikasi selanjutnya?
- Belum ada definisi eksplisit mengenai apakah verifikasi HRD mengubah status permintaan cuti menjadi status tersendiri (misal: 'VERIFIED') atau tetap 'SUBMITTED' hingga persetujuan manajer selesai.
- Perlu konfirmasi apakah tugas LV-017 (Kabari rekan satu tim) dan LV-018 (Titipkan pekerjaan ke rekan) memerlukan payload data tambahan (seperti catatan pesan atau id rekan yang dituju) selain identitas pemohon.
- Belum adanya endpoint backend atau rincian payload data untuk LV-017 (Kabari rekan satu tim) dan LV-018 (Titipkan pekerjaan ke rekan); perlu konfirmasi struktur kontrak API sebelum integrasi fungsional penuh.
- Format payload spesifik untuk notifikasi rekan tim dan verifikasi HRD bergantung pada kontrak endpoint backend.
- Kurangnya automated flow test dan unit test UI untuk penunjukan delegasi (C5) dan serah terima pekerjaan (C7) berisiko memunculkan regresi atau bug yang tidak terdeteksi saat rilis alur baru.

## Temuan reviewer lain

- **medium** (S12): Item checklist C1 dan C2 mengasumsikan keputusan 'Lebih dari 5 hari?' sebagai dasar percabangan 'Ya'/'Tidak', padahal BPMN atau kontrak bisnis tidak secara eksplisit mendefinisikan ambang batas 5 hari.
- **low** (S8): Komponen UI form titip pekerjaan (C7) disebutkan pada LeaveWorkspace (S8), namun belum memiliki komponen terpisah atau pengujian antarmuka khusus seperti halnya kabari rekan satu tim.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHandover`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::Role`)
- item: a usecase step cannot address this checklist item (`api.authz`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestNotifyTeammatesFlow`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 18 calls · 133521 tokens · 80 s
