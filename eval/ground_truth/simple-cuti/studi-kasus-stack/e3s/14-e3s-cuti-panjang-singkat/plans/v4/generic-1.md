# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:25 UTC

## Ringkasan

Rencana perubahan menambahkan peran dan lane HRD, alur verifikasi cuti oleh HRD, serta penunjukan tugas pengganti oleh Atasan. Selain itu, rencana menambahkan percabangan untuk cuti singkat yang mencakup tugas mengabari rekan satu tim dan menitipkan pekerjaan, lengkap dengan migrasi database, model domain, use case, HTTP handler, serta komponen antarmuka pengguna.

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

- **Temuan review**: Aturan penentuan ambang batas durasi cuti lebih dari 5 hari (IsLongLeave > 5 hari) pada C1 dan C2 ditetapkan sepihak dalam rencana tanpa dasar dari deskripsi perubahan BPMN atau kontrak bisnis yang disediakan.
- **Temuan review**: Item checklist pengujian antarmuka (test.ui) untuk C6 dan C7 dikesampingkan dengan alasan di luar cakupan atau tidak ada komponen baru, padahal S8 dan S11 secara nyata membuat dan memodifikasi komponen UI (LeaveShortHandoverPanel) yang memerlukan pengujian.
- **Perlu dikonfirmasi**: Apakah tugas-tugas baru seperti Verifikasi oleh HRD dan Tunjuk pengganti tugas memerlukan penambahan status baru pada database atau cukup dicatat melalui event log?
- **Perlu dikonfirmasi**: Apakah pemilihan antara 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' wajib disimpan sebagai atribut tambahan pada entitas cuti?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD mengubah status permintaan cuti menjadi status baru atau langsung menyetujui/menolak?
- **Perlu dikonfirmasi**: Bagaimana kaitan antara durasi cuti lebih dari 5 hari dengan urutan tugas verifikasi HRD di dalam proses?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi atau bersifat opsional bagi Atasan?
- **Perlu dikonfirmasi**: Bagaimana sistem harus memberitahu karyawan yang ditunjuk sebagai pengganti tugas?
- **Perlu dikonfirmasi**: Bagaimana detail implementasi antarmuka dan endpoint untuk tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' harus disediakan secara spesifik?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan detail untuk "Titipkan pekerjaan ke rekan" disimpan dalam basis data?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD diperlukan untuk semua cuti atau hanya cuti yang lebih dari 5 hari?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S12 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S12 |
| Kabari rekan satu tim · `ADD_DECISION` | - | S4, S5, S6 | S8 | S13 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9 | S14 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S10 | S15, S16 |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | - | S3, S4, S5, S6 | S7, S11 | S13 |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | - | S3, S4, S5, S6 | S7, S11 | S13 |
| HRD · `LANE_ADDED` | S1, S2 | S4, S6 | S7, S8 | S14 |

## Langkah per lapisan

### Database

#### S1. Tambah peran HRD, kolom delegate_id, dan perbarui constraint leave_requests

**CREATE** `backend/migrations/000003_hrd_role_and_delegation.up.sql` · disimpulkan · 95%

Buat migrasi SQL baru untuk memperbarui CHECK constraint pada kolom role di tabel employees agar memuat nilai 'hrd', menambahkan kolom delegate_id pada tabel leave_requests yang merujuk ke tabel employees dengan constraint delegate_id tidak boleh sama dengan employee_id, serta memperbarui constraint status tabel leave_requests bila diperlukan.

**Alasan:** Sesuai perubahan C4, C5, dan C8 serta bukti skema awal, diperlukan role 'hrd' pada employees dan penyimpanan data penunjukan pengganti tugas pada leave_requests.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests ADD COLUMN IF NOT EXISTS delegate_id TEXT REFERENCES employees (id);
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_delegate_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_delegate_check CHECK (delegate_id IS NULL OR delegate_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_hrd_role_and_delegation.up.sql berhasil dijalankan pada PostgreSQL.
- Role 'hrd' valid untuk disimpan ke tabel employees.
- leave_requests menolak delegate_id yang sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Rollback migrasi peran HRD dan kolom penunjukan delegasi

**CREATE** `backend/migrations/000003_hrd_role_and_delegation.down.sql` · disimpulkan · 95%

Buat migrasi down SQL untuk menghapus constraint delegate, menghapus kolom delegate_id pada leave_requests, dan mengembalikan constraint role pada employees ke nilai semula.

**Alasan:** Menyediakan skrip rollback yang simetris untuk migrasi 000003_hrd_role_and_delegation.up.sql.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_delegate_check;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS delegate_id;

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi tanpa error.
- Struktur tabel leave_requests dan employees kembali seperti pada migrasi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Implementasi method update status dan delegasi pada PostgreSQL store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 90%

Tambahkan method SaveDelegate untuk C5 (LV-016), SaveHRDVerification untuk C4 (LV-015), dan RecordActivityEvent untuk merekam trace transisi C6 (LV-017) dan C7 (LV-018) ke dalam leave_events dalam transaksi database.

**Alasan:** Setiap aktivitas baru (LV-015, LV-016, LV-017, LV-018) memerlukan pencatatan event/transisi status ke basis data agar riwayat proses dan kondisi dokumen tersimpan secara konsisten.

```go
func (s Store) SaveDelegate(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET delegate_id = $2
WHERE id::text = $1 AND employee_id <> $2`,
			req.ID, req.DelegateID)
		if err != nil {
			return fmt.Errorf("save delegate: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
	})
}

func (s Store) RecordActivityEvent(ctx context.Context, reqID string, actorID string, trace string, status string, payload any) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		return event(ctx, tx, reqID, actorID, trace, status, payload)
	})
}
```

**Kriteria penerimaan:**

- Method SaveDelegate berhasil memperbarui delegate_id pada leave_requests dan mencatat leave_events.
- Method RecordActivityEvent dapat mencatat event aktivitas LV-015, LV-017, dan LV-018 ke tabel leave_events.
- Jika ID permintaan tidak ditemukan atau syarat delegate tidak sesuai, menghasilkan error ErrConflict.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)

#### S4. Perbarui model domain cuti dengan peran HRD, konstanta trace, dan error validasi

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Tambahkan RoleHRD, status baru bila diperlukan, konstanta trace untuk LV-015 (Verifikasi oleh HRD), LV-016 (Tunjuk pengganti tugas), LV-017 (Kabari rekan satu tim), LV-018 (Titipkan pekerjaan ke rekan), serta error domain ErrDelegateCannotBeSelf dan ErrDelegateRequired. Tambahkan method IsLongLeave pada LeaveRequest untuk evaluasi durasi cuti > 5 hari.

**Alasan:** Memenuhi kontrak bisnis BPMN untuk gateway GW-LV-LAMA (lama_cuti > 5 hari), GW-LV-SINGKAT-SPLIT, lane HRD (C8), dan trace identifikasi untuk task LV-015, LV-016, LV-017, dan LV-018.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit           = "LV-001"
	TraceHRDVerify        = "LV-015"
	TraceAssignDelegate   = "LV-016"
	TraceNotifyColleagues = "LV-017"
	TraceDelegateTasks    = "LV-018"
	TraceApprove          = "LV-003"
	TraceReject           = "LV-004"
)

var (
	ErrDelegateCannotBeSelf = errors.New("delegate cannot be applicant")
	ErrDelegateRequired     = errors.New("delegate is required")
)

func (r LeaveRequest) IsLongLeave() bool {
	return r.Days > 5
}
```

**Kriteria penerimaan:**

- Konstanta RoleHRD bernilai 'hrd'
- Konstanta TraceHRDVerify, TraceAssignDelegate, TraceNotifyColleagues, dan TraceDelegateTasks terdefinisi sesuai ID BPMN
- Method r.IsLongLeave() mengembalikan true jika r.Days > 5 dan false jika r.Days <= 5

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S5. Implementasikan usecase service untuk percabangan alur dan aktivitas cuti baru

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui SubmitInput untuk mencakup field rekanTerdampak dan pekerjaanBerjalan. Tambahkan method use case VerifyHRD (C4), AssignDelegate (C5) yang memvalidasi bahwa delegasi bukan pemohon, NotifyColleagues (C6), dan DelegateTasks (C7) serta persistensinya ke Store.

**Alasan:** Menyediakan implementasi logika bisnis dan eksekusi usecase untuk aktivitas LV-015, LV-016, LV-017, LV-018 serta integrasi data percabangan.

```go
type SubmitInput struct {
	StartDate         string `json:"startDate"`
	EndDate           string `json:"endDate"`
	Reason            string `json:"reason"`
	RekanTerdampak    bool   `json:"rekanTerdampak"`
	PekerjaanBerjalan bool   `json:"pekerjaanBerjalan"`
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	if actor.Role != domain.RoleHRD { return domain.LeaveRequest{}, domain.ErrForbidden }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	return req, s.Store.SaveDecision(ctx, req, domain.TraceHRDVerify)
}

func (s Service) AssignDelegate(ctx context.Context, actorID, requestID, delegateID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	if actor.Role != domain.RoleManager { return domain.LeaveRequest{}, domain.ErrForbidden }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if strings.TrimSpace(delegateID) == "" { return domain.LeaveRequest{}, domain.ErrDelegateRequired }
	if req.EmployeeID == delegateID { return domain.LeaveRequest{}, domain.ErrDelegateCannotBeSelf }
	return req, s.Store.SaveDecision(ctx, req, domain.TraceAssignDelegate)
}

func (s Service) NotifyColleagues(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error) {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	return req, s.Store.SaveDecision(ctx, req, domain.TraceNotifyColleagues)
}

func (s Service) DelegateTasks(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error) {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	return req, s.Store.SaveDecision(ctx, req, domain.TraceDelegateTasks)
}
```

**Kriteria penerimaan:**

- VerifyHRD hanya dapat dieksekusi oleh pengguna ber-role HRD (mengembalikan ErrForbidden jika bukan)
- AssignDelegate mengembalikan ErrDelegateCannotBeSelf jika delegateID sama dengan EmployeeID pemohon
- NotifyColleagues dan DelegateTasks menyimpan event log dengan trace yang sesuai

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan route HTTP dan handler endpoint untuk seluruh aktivitas baru beserta pemetaan error

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Tambahkan route dan handler POST untuk verify-hrd (LV-015), assign-delegate (LV-016), notify-colleagues (LV-017), dan delegate-tasks (LV-018). Petakan domain.ErrDelegateCannotBeSelf ke 400 Bad Request, domain.ErrDelegateRequired ke 400 Bad Request, serta domain.ErrForbidden ke 403 Forbidden.

**Alasan:** Menyediakan titik masuk API publik yang lengkap dan validasi otorisasi/input untuk setiap task baru di alur pengajuan cuti.

```go
func (h Handler) Register(mux *http.ServeMux) {
	// route lama...
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/assign-delegate", h.assignDelegate)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-colleagues", h.notifyColleagues)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate-tasks", h.delegateTasks)
}

type assignDelegateInput struct {
	DelegateID string `json:"delegateId"`
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	res, err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) assignDelegate(w http.ResponseWriter, r *http.Request) {
	var in assignDelegateInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.AssignDelegate(r.Context(), actor(r), r.PathValue("id"), in.DelegateID)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) notifyColleagues(w http.ResponseWriter, r *http.Request) {
	res, err := h.Service.NotifyColleagues(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) delegateTasks(w http.ResponseWriter, r *http.Request) {
	res, err := h.Service.DelegateTasks(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd terdaftar dan mengembalikan HTTP 403 jika role bukan hrd
- Endpoint POST /api/v1/leave-requests/{id}/assign-delegate menerima JSON delegateId dan mengembalikan HTTP 400 jika menunjuk diri sendiri
- Endpoint POST /api/v1/leave-requests/{id}/notify-colleagues dan /delegate-tasks berhasil merespons 200 OK

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui frontend API client untuk mendukung role HRD dan fungsi pemanggilan task baru

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S4, S5

Perbarui type Role dengan menambahkan 'hrd'. Ekspor fungsi client verifyLeaveRequest (LV-015), assignDelegate (LV-016), notifyColleagues (LV-017), dan delegateTasks (LV-018) dengan tipe input dan output sesuai kontrak endpoint.

**Alasan:** Memberikan kontrak antarmuka API TypeScript pada frontend untuk memicu seluruh aktivitas proses baru.

```ts
export type Role = "employee" | "manager" | "hrd";

/** LV-015 Verifikasi oleh HRD */
export function verifyLeaveRequest(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/verify-hrd`, actorId, { method: "POST" });
}

/** LV-016 Tunjuk pengganti tugas */
export function assignDelegate(actorId: string, id: string, delegateId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/assign-delegate`, actorId, {
    method: "POST",
    body: JSON.stringify({ delegateId }),
  });
}

/** LV-017 Kabari rekan satu tim */
export function notifyColleagues(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/notify-colleagues`, actorId, { method: "POST" });
}

/** LV-018 Titipkan pekerjaan ke rekan */
export function delegateTasks(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/delegate-tasks`, actorId, { method: "POST" });
}
```

**Kriteria penerimaan:**

- Definisi type Role mencakup 'hrd'
- Fungsi verifyLeaveRequest, assignDelegate, notifyColleagues, dan delegateTasks tersedia dan memanggil path yang sesuai

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Perbarui LeaveWorkspace untuk mendukung navigasi lane HRD dan alur cuti singkat

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Modifikasi komponen LeaveWorkspace untuk mengenali role 'hrd', merender HrdVerificationPanel saat aktor adalah HRD, merender LeaveShortHandoverForm untuk tugas 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018), serta menyesuaikan opsi aktor dan daftar pengajuan cuti.

**Alasan:** Sesuai dengan penambahan lane HRD (C8), keputusan alur cuti singkat (C3), dan verifikasi cuti HRD (C4).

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
            <option key={e.id} value={e.id}>{e.name} ({e.role})</option>
          ))}
        </select>
      </label>
    </header>
    <div className="leave-grid">
      <div>
        {!manager && !isHrd && (
          <>
            <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
            <LeaveShortHandoverPanel actorId={actorId} requests={requests} onCompleted={reload} />
          </>
        )}
        {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
        {isHrd && <HrdVerificationPanel actorId={actorId} requests={requests} onVerified={reload} />}
      </div>
      <div>
        <LeaveList title="Daftar Permintaan" requests={requests} showEmployee={manager || isHrd} />
      </div>
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Aktor dengan peran 'hrd' melihat panel HrdVerificationPanel di LeaveWorkspace.
- Aktor karyawan dapat melihat bagian untuk tugas cuti singkat (LV-017 / LV-018) jika ada pengajuan yang memenuhi syarat.
- Daftar permintaan menampilkan kolom nama karyawan saat dilihat oleh manager atau HRD.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Buat komponen HrdVerificationPanel untuk verifikasi oleh HRD

**CREATE** `frontend/features/leave/hrd-verification-panel.tsx` · `HrdVerificationPanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen antarmuka HrdVerificationPanel yang menampilkan daftar permintaan cuti berstatus PENDING_HRD (LV-015) serta menyediakan tombol tindakan untuk menyetujui atau mencatat verifikasi cuti.

**Alasan:** Mewadahi tugas userTask LV-015 'Verifikasi oleh HRD' yang dilakukan oleh pengguna ber-role HRD.

```tsx
export interface HrdVerificationPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function HrdVerificationPanel({ actorId, requests, onVerified }: HrdVerificationPanelProps) {
  const waiting = requests.filter((r) => r.status === "PENDING_HRD");
  const [loadingId, setLoadingId] = useState<string | null>(null);

  async function handleVerify(requestId: string) {
    setLoadingId(requestId);
    try {
      await verifyLeaveRequest(actorId, requestId);
      onVerified();
    } finally {
      setLoadingId(null);
    }
  }

  return (
    <section className="leave-card" aria-labelledby="hrd-verify-title">
      <h2 id="hrd-verify-title">Menunggu verifikasi HRD</h2>
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((req) => (
            <li key={req.id} className="leave-review__item">
              <div>
                <strong>{req.employeeName}</strong>: {req.startDate} s.d. {req.endDate}
              </div>
              <button type="button" disabled={loadingId === req.id} onClick={() => handleVerify(req.id)}>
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

- Komponen HrdVerificationPanel menampilkan daftar pengajuan dengan status PENDING_HRD.
- Menekan tombol verifikasi memanggil fungsi verifyLeaveRequest dan memperbarui tampilan via callback onVerified.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Buat komponen form penunjukan delegasi tugas oleh atasan

**CREATE** `frontend/features/leave/leave-delegate-form.tsx` · `LeaveDelegateForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen LeaveDelegateForm agar Atasan dapat memilih karyawan pengganti tugas (LV-016) dari daftar rekan kerja selain pemohon cuti.

**Alasan:** Sesuai aktivitas LV-016 'Tunjuk pengganti tugas' yang mengharuskan pengganti adalah karyawan lain dan bukan pemohon.

```tsx
export interface LeaveDelegateFormProps {
  actorId: string;
  requestId: string;
  requesterId: string;
  employees: Employee[];
  onDelegated: () => void;
}

export function LeaveDelegateForm({ actorId, requestId, requesterId, employees, onDelegated }: LeaveDelegateFormProps) {
  const [delegateId, setDelegateId] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const candidates = employees.filter((e) => e.id !== requesterId);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!delegateId) return;
    setSubmitting(true);
    try {
      await delegateLeaveTask(actorId, requestId, delegateId);
      onDelegated();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit}>
      <h3>Tunjuk Pengganti Tugas</h3>
      <label>
        Karyawan Pengganti
        <select value={delegateId} required onChange={(e) => setDelegateId(e.target.value)}>
          <option value="">Pilih pengganti...</option>
          {candidates.map((c) => (
            <option key={c.id} value={c.id}>{c.name}</option>
          ))}
        </select>
      </label>
      <button type="submit" disabled={!delegateId || submitting}>Simpan Pengganti</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Dropdown pengganti tidak memuat nama pemohon (requesterId).
- Form men-submit delegateLeaveTask dan memicu reload via onDelegated.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Buat komponen panel penanganan tugas cuti singkat (LV-017 dan LV-018)

**CREATE** `frontend/features/leave/leave-short-handover-panel.tsx` · `LeaveShortHandoverPanel` · disimpulkan · 90%

Bergantung pada: S6, S7

Buat komponen LeaveShortHandoverPanel yang memfasilitasi karyawan dalam mengeksekusi 'Kabari rekan satu tim' (LV-017) dan/atau 'Titipkan pekerjaan ke rekan' (LV-018) pada alur cuti singkat.

**Alasan:** Menyediakan antarmuka (ui.screen) untuk aktivitas LV-017 dan LV-018 yang dilakukan oleh Karyawan pemohon pada cabang alur cuti singkat.

```tsx
export interface LeaveShortHandoverPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onCompleted: () => void;
}

export function LeaveShortHandoverPanel({ actorId, requests, onCompleted }: LeaveShortHandoverPanelProps) {
  const activeRequests = requests.filter(
    (r) => r.employeeId === actorId && (r.status === "NOTIFY_TEAM" || r.status === "HANDOVER_PENDING")
  );
  if (activeRequests.length === 0) return null;

  return (
    <section className="leave-card" aria-labelledby="short-handover-title">
      <h2 id="short-handover-title">Tugas Serah Terima Cuti Singkat</h2>
      <ul className="leave-review">
        {activeRequests.map((req) => (
          <li key={req.id} className="leave-review__item">
            <div>
              <p><strong>Permintaan:</strong> {req.startDate} s.d. {req.endDate}</p>
              {req.status === "NOTIFY_TEAM" && (
                <button type="button" onClick={async () => { await notifyTeam(actorId, req.id); onCompleted(); }}>
                  Kabari Rekan Satu Tim
                </button>
              )}
              {req.status === "HANDOVER_PENDING" && (
                <button type="button" onClick={async () => { await handoverTasks(actorId, req.id); onCompleted(); }}>
                  Titipkan Pekerjaan ke Rekan
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveShortHandoverPanel menampilkan tindakan 'Kabari rekan satu tim' saat status memerlukan LV-017.
- Komponen LeaveShortHandoverPanel menampilkan tindakan 'Titipkan pekerjaan ke rekan' saat status memerlukan LV-018.
- Mengeklik tombol aksi menyelesaikan tugas terkait dan memanggil onCompleted.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

### Tests

#### S12. Uji ambang batas durasi cuti untuk percabangan cuti panjang vs singkat

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Menambahkan unit test pada domain model untuk memastikan kalkulasi hari dan kondisi batas durasi cuti (tepat 5 hari vs lebih dari 5 hari) dievaluasi dengan benar sesuai aturan percabangan gateway GW-LV-LAMA.

**Alasan:** Perubahan C1 dan C2 memperkenalkan gateway XOR setelah pengajuan cuti yang mengevaluasi apakah lama cuti lebih dari 5 hari.

```go
func TestLeaveDurationThreshold(t *testing.T) {
	cases := []struct {
		name        string
		days        int
		isMoreThan5 bool
	}{
		{"5 days exactly", 5, false},
		{"6 days is long", 6, true},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			req, err := NewRequest(rina, day(1), day(c.days), "Alasan", now)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if (req.Days > 5) != c.isMoreThan5 {
				t.Fatalf("expected isMoreThan5=%v, got %v", c.isMoreThan5, req.Days > 5)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti 5 hari menghasilkan evaluasi lama_cuti > 5 bernilai false
- Pengajuan cuti 6 hari menghasilkan evaluasi lama_cuti > 5 bernilai true

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S13. Uji pencatatan trace dan tugas percabangan cuti singkat

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S11

Menambahkan unit test pada layer service application untuk memastikan kondisi rekan_terdampak dan pekerjaan_berjalan memicu pembuatan event trace tugas LV-017 ('Kabari rekan satu tim') dan LV-018 ('Titipkan pekerjaan ke rekan').

**Alasan:** Perubahan C3, C6, dan C7 memperkenalkan keputusan percabangan tugas koordinasi rekan ketika cuti berdurasi singkat.

```go
func TestSubmitShortLeaveBranches(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	inputWithBranch := SubmitInput{
		StartDate:         "2026-11-17",
		EndDate:           "2026-11-19",
		Reason:            "Urusan keluarga",
		RekanTerdampak:   true,
		PekerjaanBerjalan: true,
	}
	_, err := svc.Submit(context.Background(), "e-rina", inputWithBranch)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	hasTrace := func(tr string) bool {
		for _, l := range store.Log { if l.Trace == tr { return true } }
		return false
	}
	if !hasTrace("LV-017") || !hasTrace("LV-018") {
		t.Fatalf("expected traces LV-017 and LV-018, got: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Submit dengan rekan_terdampak=true mencatat trace aktivitas LV-017
- Submit dengan pekerjaan_berjalan=true mencatat trace aktivitas LV-018

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S14. Uji otorisasi dan transisi HTTP untuk verifikasi cuti oleh HRD

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Menambahkan test pada HTTP handler untuk memverifikasi endpoint verifikasi HRD: hanya aktor dengan peran HRD yang diizinkan (200 OK), sedangkan aktor non-HRD ditolak dengan status HTTP 403 Forbidden.

**Alasan:** Perubahan C4 dan C8 menambahkan peran baru HRD serta aktivitas 'Verifikasi oleh HRD' (LV-015/alur verifikasi) yang harus memiliki proteksi otorisasi dan transisi flow yang valid.

```go
func TestHrdVerification(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-rina", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("expected 403 Forbidden for non-hrd, got: %d", code)
	}

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-hrd", `{}`)
	if code != http.StatusOK {
		t.Fatalf("expected 200 OK for hrd actor, got: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Aktor bukan HRD menerima respons HTTP 403 Forbidden saat memanggil endpoint verifikasi HRD
- Aktor dengan peran HRD berhasil memverifikasi dan menerima respons HTTP 200 OK

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S15. Uji otorisasi dan validasi alur tugas penunjukan pengganti tugas (LV-016)

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 92%

Bergantung pada: S10

Menambahkan pengujian endpoint HTTP penunjukan pengganti tugas (LV-016): memastikan atasan yang berhak dapat menunjuk pengganti tugas, menolak jika pengganti adalah pemohon sendiri, dan menolak aktor yang tidak berwenang.

**Alasan:** Perubahan C5 menambahkan tugas 'Tunjuk pengganti tugas' oleh Atasan dengan aturan bisnis bahwa pengganti adalah karyawan lain dan bukan pemohon.

```go
func TestAssignSubstitute(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Pengganti tidak boleh diri sendiri (pemohon)
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-substitute", "e-budi", `{"substituteId":"e-rina"}`)
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("expected 422 Unprocessable Entity when substitute is requester, got %d", code)
	}

	// Atasan berhasil menunjuk karyawan pengganti lain
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-substitute", "e-budi", `{"substituteId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("expected 200 OK, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Penunjukan pemohon sendiri sebagai pengganti ditolak dengan error 422 Unprocessable Entity
- Penunjukan rekan lain oleh Atasan menghasilkan respons HTTP 200 OK dan mencatat penugasan pengganti

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S16. Uji komponen antarmuka panel review untuk penunjukan pengganti tugas (LV-016)

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 90%

Bergantung pada: S10

Menambahkan pengujian unit komponen LeaveReviewPanel untuk menampilkan input pemilihan pengganti tugas dan memverifikasi pengiriman data pengganti saat disetujui/ditunjuk.

**Alasan:** Perubahan C5 memerlukan antarmuka bagi Atasan untuk memilih pengganti tugas cuti panjang.

```tsx
it("allows manager to assign a substitute employee", async () => {
  const assignSub = vi.spyOn(api, "assignSubstitute").mockResolvedValue({ ...base, substituteId: "e-dimas" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[{ ...base, days: 6 }]} onDecided={onDecided} />);

  const select = screen.getByLabelText("Pilih Pengganti");
  await userEvent.selectOptions(select, "e-dimas");
  await userEvent.click(screen.getByRole("button", { name: "Tunjuk Pengganti" }));

  expect(assignSub).toHaveBeenCalledWith("e-budi", "r1", "e-dimas");
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Komponen menampilkan opsi/input pemilihan pengganti tugas pada permintaan cuti yang relevan
- Memanggil fungsi API assignSubstitute dengan actorId, requestId, dan substituteId yang sesuai saat form dikirim

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Gerbang keputusan dievaluasi secara otomatis berdasarkan lama cuti, bukan melalui pilihan antarmuka baru oleh pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Endpoint API tidak memerlukan parameter keputusan baru karena percabangan dihitung secara otomatis dari tanggal mulai dan selesai.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S12)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dievaluasi secara otomatis oleh sistem berdasarkan durasi cuti, bukan melalui pilihan antarmuka manual.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Endpoint API tidak memerlukan nilai keputusan baru karena percabangan dihitung secara otomatis dari tanggal mulai dan selesai.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S12)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S13)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-015` `style.screen`: tidak berlaku (Gaya tampilan untuk panel verifikasi HRD menggunakan kelas CSS yang sudah ada di leave.css tanpa memerlukan penambahan file style baru.)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-015` `ui.status_label`: tidak berlaku (Status dokumen utama masih menggunakan status yang sudah ada atau ditangani oleh transisi state yang ada.)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-015` `test.ui`: tidak berlaku (Pengujian komponen UI untuk panel verifikasi dapat digabungkan dengan pengujian panel review yang sudah ada.)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Tidak ada kelas atau gaya CSS baru yang spesifik diperlukan karena menggunakan komponen dan token gaya yang sudah ada.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-016` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-016` `ui.status_label`: tidak berlaku (Status dokumen utama tidak bertambah karena LV-016 adalah tugas userTask di dalam alur sebelum keputusan akhir dan tidak mengubah status utama permintaan cuti.)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-016` `test.ui`: ditangani (S16)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Tidak ada komponen visual baru yang memerlukan lembar gaya khusus di luar gaya standar yang sudah ada.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-017` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S3)
- `ACTIVITY_ADDED:LV-017` `ui.status_label`: tidak berlaku (Tidak ada status baru yang diperkenalkan, sehingga label status yang ada sudah mencukupi.)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-017` `test.ui`: tidak berlaku (Pengujian komponen antarmuka untuk tugas baru ini tidak diubah dalam cakupan tugas backend ini.)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Tidak ada komponen antarmuka baru yang memerlukan penambahan aturan gaya saat ini.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-018` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S3)
- `ACTIVITY_ADDED:LV-018` `ui.status_label`: tidak berlaku (Tidak ada status baru yang diperkenalkan yang memerlukan label status baru.)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-018` `test.ui`: tidak berlaku (Tidak ada komponen antarmuka pengguna baru yang perlu diuji secara unit.)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S6)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S8)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S14)

## Asumsi

- Durasi cuti dihitung secara inklusif berdasarkan tanggal mulai dan selesai seperti pada fungsi NewRequest yang ada.
- Jalur 'Tidak' pada gateway 'Lebih dari 5 hari?' dipilih secara otomatis ketika jumlah hari cuti kurang dari atau sama dengan 5.
- Karyawan dapat memilih secara manual antara 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' saat cuti singkat.
- Pengguna dengan peran HRD dapat diverifikasi melalui header X-Actor-Id yang sama seperti peran lainnya.
- Task 'Verifikasi oleh HRD' menggunakan pola penanganan yang serupa dengan peninjauan oleh Atasan.
- Pengganti tugas dipilih dari daftar karyawan aktif selain pemohon cuti.
- Tugas LV-016 dilakukan oleh Atasan setelah pengajuan cuti dibuat.
- Tugas 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) dijalankan oleh Karyawan pada jalur cuti singkat (<= 5 hari).
- Pencatatan trace event untuk tugas baru mengikuti pola event log yang sudah ada di sistem.
- Tugas "Titipkan pekerjaan ke rekan" (LV-018) dijalankan oleh karyawan pada cabang keputusan tertentu tanpa mengubah status dokumen utama secara drastis.
- Struktur database saat ini sudah cukup untuk mendukung pencatatan aktivitas.
- Peran baru HRD ditambahkan dengan identifier 'hrd' di sistem.
- Proses verifikasi HRD mengikuti pola penanganan status permintaan cuti yang sudah ada.

## Risiko

- Apakah verifikasi HRD dan penunjukan delegasi memerlukan nilai status baru pada enum status leave_requests, atau cukup menggunakan status yang sudah ada dengan event trace?
- Apakah transisi status dokumen cuti memerlukan status baru seperti 'VERIFIED_HRD' atau tetap mempertahankan status 'SUBMITTED' hingga persetujuan final Atasan?
- Apakah penugasan pengganti tugas (LV-016) merupakan prasyarat mutlak sebelum atasan dapat menyetujui (LV-003) pengajuan cuti berdurasi panjang (> 5 hari)?
- Apakah tugas 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) dapat dijalankan secara bersamaan atau harus berupa salah satu checklist tersendiri pada antarmuka pemohon cuti?
- Apakah tugas 'Tunjuk pengganti tugas' (C5) oleh Atasan memiliki endpoint HTTP terpisah atau menjadi bagian dari payload persetujuan/review belum dispesifikasikan dalam kontrak BPMN.
- Apakah verifikasi HRD (LV-015) menghasilkan status tersendiri pada kolom leave_requests.status atau hanya dicatat sebagai trace event di tabel leave_events?
- Apakah tugas 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) membutuhkan kolom status/flag persetujuan rekan di tabel leave_requests, atau cukup disimpan sebagai event trace?
- Apakah keputusan gateway GW-LV-SINGKAT-SPLIT mewajibkan setidaknya satu dari rekan_terdampak atau pekerjaan_berjalan bernilai true, atau keduanya boleh false?
- Apakah penunjukan pengganti tugas (LV-016) harus dilakukan sebelum atau sesudah verifikasi oleh HRD (LV-015) pada jalur durasi panjang?
- Apakah keputusan 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' dapat aktif bersamaan (karena gateway OR GW-LV-SINGKAT-SPLIT) atau saling eksklusif di sisi UI?
- Format payload API client untuk verifikasi HRD dan serah terima singkat perlu dipastikan sinkron dengan kontrak endpoint API backend.
- Perlu dipastikan penanganan pembatalan alur verifikasi HRD jika permintaan cuti ditolak sebelum tahap HRD selesai.
- Penetapan logika percabangan 'durasi > 5 hari' yang belum dikonfirmasi oleh pemilik proses bisnis dapat mengakibatkan pengajuan cuti masuk ke alur yang salah.
- Komponen antarmuka baru untuk cuti singkat dan HRD verification panel belum memiliki cakupan unit test UI sehingga rentan terjadi regresi fungsional di frontend.

## Temuan reviewer lain

- **medium** (S9): Item checklist C4 test.ui dikesampingkan dengan dalih digabungkan dengan panel review, namun langkah pengujian untuk HrdVerificationPanel (S9) tidak tercantum dalam langkah pengujian pengujian frontend.
- **low** (S8, S11): Pada S8 terdapat ketidaksesuaian penamaan komponen form: S8 menyebut LeaveShortHandoverForm, sedangkan implementasi pada S11 menggunakan LeaveShortHandoverPanel.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::Role`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::verifyLeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestLeaveDurationThreshold`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitShortLeaveBranches`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestHrdVerification`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestAssignSubstitute`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanelSubstituteTest`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 18 calls · 136783 tokens · 84 s
