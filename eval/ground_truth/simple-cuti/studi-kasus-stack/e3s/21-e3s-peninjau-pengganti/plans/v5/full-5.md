# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 05:49 UTC

## Ringkasan

Rencana perubahan ini menambahkan alur peninjau pengganti saat atasan pemohon berhalangan melalui percabangan inklusif (OR) yang melibatkan Atasan Pengganti dan/atau HRD. Implementasi mencakup penambahan migrasi skema tabel review cabang, perluasan peran HRD, validasi logika konsensus persetujuan di layer domain dan service, serta penyesuaian UI dan form pengajuan cuti beserta pengujiannya.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Ya" leading to an invisible XOR-OR stack task (split side).
- `ADD_DECISION:GW-LV-WAKIL-SPLIT`: New decision after an invisible XOR-OR stack task (split side): when pilih_atasan_pengganti goes to "Tinjau sebagai atasan pengganti"; when pilih_hrd goes to "Tinjau oleh HRD".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `REMOVE_BRANCH:LV-002>LV-004`: "Tinjau permintaan cuti" lost the outcome "Ditolak" leading to "Catat penolakan cuti".
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT`: New XOR-OR stack: a choice now leads straight into a multi-choice block, one or more of which run ("Tinjau sebagai atasan pengganti", "Tinjau oleh HRD"). · τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT
- `ACTIVITY_ADDED:LV-032`: Added "Tinjau sebagai atasan pengganti" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-033`: Added "Tinjau oleh HRD" (HRD) on a branch of a decision.
- `NOTE_CHANGED:GW-LV-DECISION`: New note on the decision "Cuti disetujui?": "Bila ditinjau peninjau pengganti, cuti disetujui hanya jika semua peninjau yang dipilih menyetujui. Satu penolakan cukup untuk menolak."
- `LANE_ADDED:HRD`: New lane "HRD".
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION`: "Tinjau permintaan cuti" now leads to an invisible step between two gateways through an exclusive merge (XOR).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Jika karyawan memilih kedua peninjau (atasan pengganti dan HRD), apakah status intermediate permohonan cuti membutuhkan status khusus di database (misalnya PARTIALLY_APPROVED) sebelum keputusan akhir dibuat?
- **Perlu dikonfirmasi**: Bagaimana mekanisme penyimpanan sementara jika peninjau pengganti yang dipilih adalah keduanya (atasan pengganti dan HRD), apakah status intermediate atau tabel keputusan terpisah diperlukan sebelum status akhir APPROVED/REJECTED ditentukan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5, S6 | S8 | S12, S13, S14 |
| Tinjau sebagai atasan pengganti · `ADD_DECISION` | - | S4, S5, S6 | S7, S8, S9 | S12, S14 |
| Tinjau sebagai atasan pengganti · `STACK_FORMED` | S1, S2 | S3, S4, S5 | S7, S8 | S12, S13, S14 |
| Tinjau sebagai atasan pengganti · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S10, S11 | S13, S14, S15 |
| Tinjau oleh HRD · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S10, S11 | S13, S14, S15 |
| Cuti disetujui? · `NOTE_CHANGED` | S1, S2 | S3, S4, S5, S6 | S10 | S12 |
| HRD · `LANE_ADDED` | S1, S2 | - | S7, S9, S10 | S16 |
| Tinjau permintaan cuti · `SUCCESSOR_ADDED` | - | S4, S5 | - | S13 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk dukungan peninjau pengganti dan peran HRD

**CREATE** `backend/migrations/000003_alternative_reviewers.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Menambahkan peran 'hrd' pada batasan CHECK tabel employees, menambahkan kolom pemilihan atasan pengganti dan HRD pada tabel leave_requests, serta membuat tabel leave_reviews untuk mencatat peninjauan per cabang (atasan pengganti dan HRD) guna mendukung sinkronisasi konsensus keputusan persetujuan/penolakan.

**Alasan:** Sesuai keputusan BPMN untuk stack XOR-OR dan peninjauan alternatif (C5, C6, C7, C8, C9), sistem perlu mencatat apakah atasan berhalangan, cabang yang dipilih (substitute_manager_id, review_by_hrd), peran HRD, dan evaluasi hasil per cabang sebelum beralih ke status akhir.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN atasan_berhalangan BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN substitute_manager_id TEXT REFERENCES employees (id),
    ADD COLUMN review_by_hrd BOOLEAN NOT NULL DEFAULT FALSE;

CREATE TABLE leave_reviews (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    reviewer_role TEXT NOT NULL CHECK (reviewer_role IN ('substitute_manager', 'hrd')),
    reviewer_id TEXT NOT NULL REFERENCES employees (id),
    decision TEXT NOT NULL CHECK (decision IN ('APPROVED', 'REJECTED')),
    note TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT unique_request_reviewer_role UNIQUE (request_id, reviewer_role)
);

INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti', 'hrd') ON CONFLICT (id) DO NOTHING;
```

**Kriteria penerimaan:**

- Migrasi 000003_alternative_reviewers.up.sql berhasil dieksekusi tanpa error.
- Role 'hrd' diizinkan pada tabel employees dan pengguna demo HRD berhasil disimpan.
- Kolom atasan_berhalangan, substitute_manager_id, dan review_by_hrd dapat ditambahkan ke tabel leave_requests.
- Tabel leave_reviews terbentuk dengan batasan foreign key dan unique constraint yang valid.

#### S2. Buat rollback migrasi untuk dukungan peninjau pengganti dan peran HRD

**CREATE** `backend/migrations/000003_alternative_reviewers.down.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Menghapus tabel leave_reviews, menghapus kolom tambahan pada leave_requests, mengembalikan batasan CHECK pada employees.role, serta menghapus data seed pengguna HRD.

**Alasan:** Menjaga konsistensi proses rollback basis data sesuai konvensi migrasi proyek.

```sql
DROP TABLE IF EXISTS leave_reviews;

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS atasan_berhalangan,
    DROP COLUMN IF EXISTS substitute_manager_id,
    DROP COLUMN IF EXISTS review_by_hrd;

DELETE FROM employees WHERE id = 'e-siti';

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi 000003_alternative_reviewers.down.sql berjalan sukses mengembalikan skema ke versi 000002.

### Backend

#### S3. Perbarui Store Postgres untuk mendukung penyimpanan kolom peninjau pengganti dan review per cabang

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 90%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Sesuaikan query Create untuk menyimpan atasan_berhalangan, substitute_manager_id, dan review_by_hrd. Tambahkan fungsi query dan mutasi untuk membaca serta menyimpan review per cabang pada tabel leave_reviews, serta evaluasi sinkronisasi peninjauan sebelum status akhir diputuskan.

**Alasan:** Implementasi persistensi Store Postgres harus merefleksikan skema baru agar domain/usecase dapat merekam cabang peninjau pengganti dan mengelola persetujuan multi-reviewer.

```go
// In Create:
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, atasan_berhalangan, substitute_manager_id, review_by_hrd)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
RETURNING id::text

// SaveBranchReview records review from substitute manager or HRD
func (s Store) SaveBranchReview(ctx context.Context, reqID, reviewerRole, reviewerID, decision, note string) error {
	_, err := s.Pool.Exec(ctx, `
INSERT INTO leave_reviews (request_id, reviewer_role, reviewer_id, decision, note)
VALUES ($1::uuid, $2, $3, $4, $5)
ON CONFLICT (request_id, reviewer_role) DO NOTHING`, reqID, reviewerRole, reviewerID, decision, note)
	return err
}
```

**Kriteria penerimaan:**

- Method Create menyimpan nilai atasan_berhalangan, substitute_manager_id, dan review_by_hrd ke tabel leave_requests.
- Method SaveBranchReview berhasil menyimpan keputusan peninjau spesifik cabang tanpa mengubah status permintaan sebelum semua cabang selesai.
- Method membaca data leave request mengembalikan field tambahan terkait peninjau alternatif.

#### S4. Perbarui entitas domain, konstanta role, trace, error, dan logika validasi NewRequest serta Decide

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan konstanta RoleHRD ('hrd') serta trace id untuk langkah baru LV-032 (TraceReviewSubstitute = 'LV-032') dan LV-033 (TraceReviewHRD = 'LV-033'). Menambahkan error sentinel ErrMissingReviewerChoice dan ErrUnauthorizedReviewer. Memperluas struct LeaveRequest dengan field AtasanBerhalangan (bool), SubstituteManagerID (*string), dan ReviewByHRD (bool). Pada NewRequest, lakukan evaluasi percabangan (C1, C2, C5): jika AtasanBerhalangan true, wajib memilih minimal satu peninjau pengganti (antara SubstituteManagerID tidak nil atau ReviewByHRD true). Bila SubstituteManagerID diberikan, pastikan nilainya tidak kosong. Pada fungsi Decide (C6, C7, C8, C10), perbarui validasi peran peninjau agar mengizinkan RoleHRD jika pengajuan memerlukan tinjauan HRD atau atasan pengganti yang ditunjuk, serta memastikan pemohon tidak dapat meninjau permintaannya sendiri.

**Alasan:** Sesuai alur BPMN baru, saat atasan berhalangan (C1), proses masuk ke percabangan inklusif GW-LV-WAKIL-SPLIT (C2, C5) yang membutuhkan minimal satu peninjau pengganti (LV-032 dan/atau LV-033). Konstanta role baru HRD (C9) dan jejak audit trace LV-032/LV-033 perlu didefinisikan di domain.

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
	TraceReviewSubstitute = "LV-032"
	TraceReviewHRD        = "LV-033"
)

var (
	ErrMissingReviewerChoice = errors.New("missing reviewer choice")
	ErrUnauthorizedReviewer  = errors.New("unauthorized reviewer")
)

type LeaveRequest struct {
	// existing fields...
	AtasanBerhalangan   bool
	SubstituteManagerID *string
	ReviewByHRD         bool
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan ErrMissingReviewerChoice jika AtasanBerhalangan true tetapi SubstituteManagerID nil dan ReviewByHRD false.
- RoleHRD terdefinisi sebagai 'hrd'.
- TraceReviewSubstitute bernilai 'LV-032' dan TraceReviewHRD bernilai 'LV-033'.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S5. Perbarui SubmitInput dan implementasikan evaluasi peninjauan konsensus pada Service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan field AtasanBerhalangan (bool), PilihAtasanPengganti (bool), SubstituteManagerID (*string), dan PilihHRD (bool) pada SubmitInput. Pada Service.Submit, teruskan nilai tersebut ke domain NewRequest dan Store.Create. Pada Service.Review, tambahkan penanganan otorisasi peninjau: jika permohonan memiliki AtasanBerhalangan == true, periksa apakah peninjau adalah HRD (RoleHRD) jika ReviewByHRD aktif, atau atasan pengganti yang ditunjuk jika SubstituteManagerID cocok. Simpan review cabang via Store.SaveBranchReview dengan trace yang sesuai (LV-032 atau LV-033). Terapkan aturan C8: jika keputusan adalah reject, permohonan langsung ditolak (StatusRejected); jika keputusan approve, periksa apakah seluruh cabang yang dipilih telah menyetujui. Jika masih ada peninjau lain yang belum mereview, biarkan status tetap SUBMITTED (menunggu konsensus), dan jika semua telah menyetujui, mutasikan status menjadi APPROVED.

**Alasan:** Sinkronisasi XOR-OR stack (C5) dan aturan keputusan baru (C8) mengharuskan usecase Service mengelola penyimpanan review parsial per cabang dan hanya mengubah status final permohonan jika seluruh peninjau telah selesai atau ada penolakan.

```go
type SubmitInput struct {
	StartDate            string  `json:"start_date"`
	EndDate              string  `json:"end_date"`
	Reason               string  `json:"reason"`
	AtasanBerhalangan    bool    `json:"atasan_berhalangan"`
	PilihAtasanPengganti bool    `json:"pilih_atasan_pengganti"`
	SubstituteManagerID  *string `json:"substitute_manager_id"`
	PilihHRD             bool    `json:"pilih_hrd"`
}

// Di dalam Review():
if req.AtasanBerhalangan {
	reviewerRole := "substitute_manager"
	trace := domain.TraceReviewSubstitute
	if reviewer.Role == domain.RoleHRD {
		reviewerRole = "hrd"
		trace = domain.TraceReviewHRD
	}
	if err := s.Store.SaveBranchReview(ctx, req.ID, reviewerRole, reviewer.ID, string(decision), note); err != nil {
		return domain.LeaveRequest{}, err
	}
	// evaluasi aturan C8 konsensus cabang...
}
```

**Kriteria penerimaan:**

- Service.Submit menyimpan data atasan_berhalangan, substitute_manager_id, dan review_by_hrd.
- Peninjau yang bukan HRD atau bukan atasan pengganti yang ditunjuk ditolak dengan ErrUnauthorizedReviewer.
- Satu penolakan dari peninjau pengganti/HRD mengubah status permintaan menjadi REJECTED.
- Persetujuan dari satu cabang pada permohonan yang memilih kedua cabang tidak langsung menjadikan status APPROVED sampai cabang lainnya juga menyetujui.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S6. Perbarui decoding handler submit dan pemetaan error peninjau di HTTP adapter

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 100%

Bergantung pada: S4, S5

Menambahkan pemetaan error pada slice failures di handler.go: domain.ErrMissingReviewerChoice dipetakan ke http.StatusBadRequest dan domain.ErrUnauthorizedReviewer dipetakan ke http.StatusForbidden. Memastikan payload SubmitInput pada handler submit mendekode opsi peninjau pengganti. Handler approve dan reject yang sudah ada akan meneruskan identitas peninjau dan request ID ke Service.Review yang telah mendukung peran HRD dan atasan pengganti.

**Alasan:** Handler HTTP bertugas mendekode payload permintaan pengajuan cuti berhalangan serta mengembalikan status HTTP yang benar (400 untuk input tidak lengkap, 403 untuk reviewer yang tidak berwenang) kepada klien API.

```go
var failures = []struct {
	err     error
	status  int
	problem problem
}{
	// existing failures...
	{domain.ErrMissingReviewerChoice, http.StatusBadRequest, problem{"BAD_REQUEST", "Peninjau pengganti wajib dipilih minimal satu."}},
	{domain.ErrUnauthorizedReviewer, http.StatusForbidden, problem{"FORBIDDEN", "Pengguna tidak berhak meninjau permohonan ini."}},
}
```

**Kriteria penerimaan:**

- Pengajuan cuti tanpa memilih peninjau saat atasan berhalangan mengembalikan HTTP 400 Bad Request.
- Peninjauan oleh pengguna yang tidak berhak mengembalikan HTTP 403 Forbidden.
- Endpoint POST /api/v1/leave-requests/{id}/approve dan /reject dapat dipanggil oleh atasan pengganti dan HRD.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui tipe model, fungsi submit, dan sediakan fungsi review spesifik untuk atasan pengganti dan HRD

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S4, S5

Menambahkan 'hrd' ke dalam union type Role. Memperluas interface LeaveRequestInput dengan field atasan_berhalangan, pilih_atasan_pengganti, substitute_manager_id, dan pilih_hrd. Memperbarui interface LeaveRequest agar memuat field respons tersebut. Menambahkan fungsi client eksplisit reviewLeaveRequestBySubstitute (untuk LV-032) dan reviewLeaveRequestByHRD (untuk LV-033) dengan signature permintaan dan penanganan respon yang konsisten terhadap approve/reject leave request.

**Alasan:** Frontend membutuhkan definisi tipe role HRD yang valid, tipe payload input pengajuan cuti berhalangan, serta fungsi API client spesifik untuk mengeksekusi peninjauan oleh atasan pengganti (LV-032) dan HRD (LV-033).

```ts
export type Role = "employee" | "manager" | "hrd";

export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  atasan_berhalangan?: boolean;
  pilih_atasan_pengganti?: boolean;
  substitute_manager_id?: string | null;
  pilih_hrd?: boolean;
}

/** LV-032 Tinjau sebagai atasan pengganti */
export function reviewLeaveRequestBySubstitute(actorId: string, id: string, decision: "approve" | "reject", note: string = ""): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/${decision}`, actorId, { method: "POST", body: JSON.stringify({ note }) });
}

/** LV-033 Tinjau oleh HRD */
export function reviewLeaveRequestByHRD(actorId: string, id: string, decision: "approve" | "reject", note: string = ""): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/${decision}`, actorId, { method: "POST", body: JSON.stringify({ note }) });
}
```

**Kriteria penerimaan:**

- Type Role mencakup 'hrd'.
- submitLeaveRequest mengirimkan payload LeaveRequestInput dengan field atasan berhalangan dan peninjau pengganti.
- Tersedia fungsi reviewLeaveRequestBySubstitute dan reviewLeaveRequestByHRD yang memanggil endpoint /approve atau /reject dengan body note yang sesuai.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Perbarui LeaveRequestForm untuk mendukung input atasan berhalangan dan pilihan peninjau pengganti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S6, S7

Menambahkan state dan kontrol input untuk opsi 'Atasan berhalangan' (checkbox). Saat dicentang, form menampilkan pilihan peninjau pengganti berupa pilihan Atasan Pengganti (checkbox dan dropdown daftar atasan yang tersedia dari props employees) serta pilihan HRD (checkbox). Memvalidasi sebelum submit bahwa minimal satu peninjau pengganti dipilih jika opsi atasan berhalangan aktif, dan jika opsi atasan pengganti dicentang maka atasan pengganti wajib dipilih dari dropdown. Mengirim nilai atasan_berhalangan, pilih_atasan_pengganti, substitute_manager_id, dan pilih_hrd pada payload submitLeaveRequest.

**Alasan:** Sesuai perubahan BPMN C1 (keputusan GW-LV-HALANGAN 'Atasan berhalangan?'), C2 (percabangan GW-LV-WAKIL-SPLIT), dan C5 (stack XOR-OR), karyawan dapat menandai saat atasan berhalangan dan memilih peninjau pengganti (atasan pengganti, HRD, atau keduanya) minimal satu.

```tsx
const [atasanBerhalangan, setAtasanBerhalangan] = useState(false);
const [pilihPengganti, setPilihPengganti] = useState(false);
const [substituteId, setSubstituteId] = useState('');
const [pilihHRD, setPilihHRD] = useState(false);

// Di dalam submit():
if (atasanBerhalangan && !pilihPengganti && !pilihHRD) {
  setError('Pilih minimal satu peninjau pengganti (Atasan Pengganti atau HRD).');
  return;
}
if (atasanBerhalangan && pilihPengganti && !substituteId) {
  setError('Pilih atasan pengganti dari daftar.');
  return;
}
const created = await submitLeaveRequest(actorId, {
  startDate, endDate, reason,
  atasan_berhalangan: atasanBerhalangan,
  pilih_atasan_pengganti: pilihPengganti,
  substitute_manager_id: pilihPengganti ? substituteId : null,
  pilih_hrd: pilihHRD,
});
```

**Kriteria penerimaan:**

- Checkbox 'Atasan berhalangan' muncul di form pengajuan cuti.
- Saat 'Atasan berhalangan' dicentang, opsi checkbox 'Atasan pengganti' beserta pilihan manager dan checkbox 'HRD' muncul.
- Pesan kesalahan muncul jika 'Atasan berhalangan' dicentang tetapi tidak ada peninjau pengganti yang dipilih.
- Form mengirim payload `atasan_berhalangan`, `pilih_atasan_pengganti`, `substitute_manager_id`, dan `pilih_hrd` ke submitLeaveRequest.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S9. Perbarui LeaveWorkspace untuk mendukung peran HRD dan meneruskan daftar atasan ke form

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Menyesuaikan logika penentuan peran pada LeaveWorkspace agar mengenali `actor.role === 'hrd'`, mengatur variabel `isReviewer = manager || isHRD`, serta menampilkan `LeaveReviewPanel` jika pengguna yang aktif adalah manager atau HRD. Meneruskan daftar karyawan atau manager yang tersedia ke `LeaveRequestForm` agar pemohon dapat memilih atasan pengganti.

**Alasan:** Sesuai C9 (lane HRD ditambahkan) dan C2 (pemilihan atasan pengganti), ruang kerja harus dapat menampilkan opsi peran HRD di dropdown switch actor dan menampilkan panel peninjauan untuk peran HRD.

```tsx
const actor = employees.find((e) => e.id === actorId);
const manager = actor?.role === 'manager';
const isHRD = actor?.role === 'hrd';
const canReview = manager || isHRD;

// Render LeaveReviewPanel jika canReview true:
{canReview && (
  <LeaveReviewPanel
    actorId={actorId}
    actorRole={actor?.role}
    requests={requests}
    onDecided={reload}
  />
)}
<LeaveRequestForm
  actorId={actorId}
  availableManagers={employees.filter((e) => e.role === 'manager' && e.id !== actorId)}
  onSubmitted={reload}
/>
```

**Kriteria penerimaan:**

- Dropdown 'Masuk sebagai' mengenali pengguna dengan role 'hrd'.
- Pengguna dengan peran HRD melihat bagian LeaveReviewPanel untuk meninjau permohonan cuti.
- Komponen LeaveRequestForm menerima daftar atasan yang tersedia untuk dipilih sebagai atasan pengganti.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)

#### S10. Perbarui LeaveReviewPanel untuk menyaring permintaan peninjau pengganti/HRD dan menampilkan petunjuk konsensus

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 95%

Bergantung pada: S6, S7

Menyesuaikan filter `waiting` agar mendukung peninjauan oleh peran HRD dan peninjau sebagai atasan pengganti (LV-032 dan LV-033). Jika pengguna aktif bertindak sebagai HRD, tampilkan permohonan yang memiliki flag `review_by_hrd === true`. Jika pengguna adalah manager, selain menampilkan permohonan langsung dari anggota timnya, juga sertakan permohonan di mana `substitute_manager_id === actorId`. Menambahkan pesan informasi (feedback) pada item tinjauan bahwa persetujuan memerlukan konfirmasi dari seluruh peninjau yang ditugaskan jika permohonan menggunakan peninjau pengganti.

**Alasan:** Sesuai C6 dan C7, task baru 'Tinjau sebagai atasan pengganti' dan 'Tinjau oleh HRD' harus muncul pada antarmuka peninjau yang sesuai. Sesuai C8, panel menampilkan petunjuk aturan bahwa bila ditinjau peninjau pengganti, semua peninjau yang dipilih harus menyetujui, dan satu penolakan cukup untuk menolak.

```tsx
export function LeaveReviewPanel({ actorId, actorRole, requests, onDecided }: LeaveReviewPanelProps) {
  const waiting = requests.filter((r) => {
    if (r.status !== 'SUBMITTED' || r.employeeId === actorId) return false;
    if (actorRole === 'hrd') return Boolean(r.review_by_hrd);
    if (actorRole === 'manager') {
      return !r.atasan_berhalangan || r.substitute_manager_id === actorId;
    }
    return false;
  });
  // Di dalam ReviewItem:
  {request.atasan_berhalangan && (
    <p className="leave-muted leave-review__hint">
      Permintaan ini memerlukan persetujuan dari semua peninjau pengganti yang dipilih.
    </p>
  )}
```

**Kriteria penerimaan:**

- Pengguna dengan peran HRD hanya melihat daftar permintaan cuti dengan review_by_hrd true yang berstatus SUBMITTED.
- Manager melihat permintaan cuti biasa serta permintaan di mana mereka ditunjuk sebagai atasan pengganti.
- Permintaan yang melibatkan peninjau pengganti menampilkan teks petunjuk konsensus persetujuan bersama.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)
- `frontend/lib/api.ts:68-70` (baseline)
- `frontend/lib/api.ts:73-78` (baseline)

#### S11. Tambahkan gaya CSS untuk opsi peninjau pengganti dan catatan petunjuk peninjauan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Menambahkan aturan style CSS pada frontend/features/leave/leave.css untuk kontainer pemilihan peninjau pengganti pada form pengajuan (misalnya kelas `.leave-substitute-options`, `.leave-checkbox-group`) dan kelas `.leave-review__hint` untuk pesan petunjuk konsensus pada kartu peninjauan cuti dengan memanfaatkan variabel token warna yang ada (--color-line, --color-ink-muted, --radius).

**Alasan:** Sesuai checklist style.screen pada perubahan C6 dan C7, gaya visual diperlukan untuk mengelompokkan input pemilihan peninjau alternatif secara rapi dan menonjolkan petunjuk peninjauan tanpa mengubah konsistensi tema aplikasi.

```css
.leave-substitute-options {
  display: grid;
  gap: 12px;
  padding: 12px;
  background: var(--color-page);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  margin-top: 8px;
}

.leave-checkbox-group {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
}

.leave-review__hint {
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
  margin-top: 4px;
}
```

**Kriteria penerimaan:**

- Bagian pemilihan peninjau pengganti pada form pengajuan ditampilkan dengan padding dan batas garis konsisten sesuai desain aplikasi.
- Teks petunjuk konsensus peninjauan berukuran proporsional dan menggunakan warna teks teredam (--color-ink-muted).

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Uji aturan domain pembuatan pengajuan cuti dan evaluasi konsensus peninjau pengganti

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S8, S9, S10

Menambahkan unit test pada domain/leave_request_test.go untuk menguji: 1) Pembuatan LeaveRequest dengan atasan_berhalangan = true dan opsi peninjau (pilih atasan pengganti saja, HRD saja, atau keduanya); 2) Validasi penolakan ErrMissingReviewerChoice ketika atasan_berhalangan = true namun tidak memilih peninjau satupun; 3) Validasi konstanta trace LV-032 dan LV-033 serta aturan konsensus keputusan peninjau pengganti (C8).

**Alasan:** Sesuai keputusan analis untuk C1, C2, C5, dan C8, unit test domain harus mencakup kombinasi cabang OR pemilihan peninjau alternatif serta aturan konsensus di gateway [R3].

```go
func TestNewRequestAlternativeReviewers(t *testing.T) {
	subManager := "e-budi"
	// Valid: atasan berhalangan dengan atasan pengganti
	_, err := NewRequest(rina, day(17), day(19), "Cuti darurat", now, WithBerhalangan(true, &subManager, false))
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	// Invalid: atasan berhalangan tanpa satupun peninjau
	_, err = NewRequest(rina, day(17), day(19), "Cuti darurat", now, WithBerhalangan(true, nil, false))
	if !errors.Is(err, ErrMissingReviewerChoice) {
		t.Fatalf("want ErrMissingReviewerChoice, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- TestNewRequestAlternativeReviewers lolos saat NewRequest diberikan parameter atasan berhalangan yang valid maupun invalid
- Test memverifikasi trace LV-032 dan LV-033 telah didefinisikan dengan benar
- go test ./backend/internal/leave/domain/... sukses tanpa error

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:54-65` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S13. Perbarui pengujian application service untuk alur peninjau pengganti dan peran HRD

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S11

Memperbarui service_test.go untuk: 1) Menguji Service.Submit dengan AtasanBerhalangan dan peninjau alternatif tersimpan dengan trace LV-001; 2) Menguji Service.Review oleh atasan pengganti (menghasilkan trace LV-032); 3) Menguji Service.Review oleh pengguna dengan peran HRD (TraceReviewHRD LV-033); 4) Menguji aturan C8 di mana satu penolakan langsung menolak permohonan dan persetujuan dari kedua peninjau diperlukan jika keduanya dipilih; 5) Menguji penolakan hak akses jika peninjau tidak berwenang.

**Alasan:** Sesuai keputusan analis untuk C1, C5, C6, C7, dan C10, pengujian application service harus memvalidasi orkestrasi bisnis, konsensus review per cabang, serta otorisasi reviewer.

```go
func TestReviewBySubstituteAndHRD(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	svc := service(store)
	subID := "e-budi"
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara",
		AtasanBerhalangan: true, PilihAtasanPengganti: true, SubstituteManagerID: &subID, PilihHRD: true,
	})
	// Substitute manager reviews
	_, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil { t.Fatalf("substitute review: %v", err) }
	// HRD reviews
	got, err := svc.Review(context.Background(), "e-siti", created.ID, domain.DecisionApprove, "")
	if err != nil || got.Status != domain.StatusApproved {
		t.Fatalf("hrd review: status=%v err=%v", got.Status, err)
	}
}
```

**Kriteria penerimaan:**

- Submit pengajuan cuti dengan atasan berhalangan berhasil membuat event LV-001
- Peninjauan oleh peninjau pengganti berhasil mencatat event LV-032
- Peninjauan oleh HRD berhasil mencatat event LV-033
- Peninjau yang bukan peninjau yang ditunjuk ditolak dengan ErrUnauthorizedReviewer
- Konsensus C8 terpenuhi: semua menyetujui -> StatusApproved, satu menolak -> StatusRejected

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)

#### S14. Uji komponen LeaveRequestForm dengan opsi atasan berhalangan dan peninjau pengganti

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S11

Menambahkan pengujian pada leave-request-form.test.tsx untuk: 1) Memastikan checkbox 'Atasan berhalangan' merender pilihan atasan pengganti dan HRD; 2) Memvalidasi pencegahan submit (menampilkan pesan error lokal) jika atasan berhalangan dipilih tapi tidak ada peninjau yang dicentang; 3) Menguji pemanggilan API submitLeaveRequest dengan payload atasan_berhalangan, pilih_atasan_pengganti, substitute_manager_id, dan pilih_hrd saat diisi dengan lengkap.

**Alasan:** Sesuai keputusan analis untuk C1, C2, dan C5, komponen form pengajuan cuti harus diuji untuk interaksi UI dan integritas data payload.

```tsx
it("submits alternative reviewer options when atasan berhalangan is checked", async () => {
  const user = userEvent.setup();
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue({ id: "r1" } as api.LeaveRequest);
  render(<LeaveRequestForm actorId="e-rina" availableManagers={[{ id: "e-budi", name: "Budi", role: "manager" }]} onSubmitted={vi.fn()} />);
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Darurat");
  await user.click(screen.getByLabelText("Atasan berhalangan"));
  await user.click(screen.getByLabelText("HRD"));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    atasan_berhalangan: true,
    pilih_hrd: true,
  }));
});
```

**Kriteria penerimaan:**

- Tes memverifikasi tampilan form menampilkan checkbox opsi peninjau pengganti ketika atasan berhalangan dicentang
- Tes mencegah submit tanpa memilih peninjau pengganti dan menampilkan pesan kesalahan
- Payload yang dikirimkan ke API mencakup opsi peninjau alternatif yang dipilih
- npm run test leave-request-form.test.tsx berhasil lolos

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S15. Uji endpoint HTTP peninjauan oleh atasan pengganti dan HRD

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Menambahkan tes integrasi HTTP pada handler_test.go untuk menguji endpoint POST /api/v1/leave-requests/{id}/approve dan /reject saat diajukan oleh atasan pengganti dan HRD. Memverifikasi pemetaan status HTTP (200 OK untuk sukses, 400 Bad Request jika input reviewer tidak valid, dan 403 Forbidden untuk pengguna yang tidak berhak meninjau).

**Alasan:** Sesuai keputusan analis untuk C6 dan C7, endpoint HTTP perlu diuji untuk memvalidasi interaksi request/response dan otorisasi peran.

```go
func TestReviewByHRDHandler(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	h := server(store)
	payload := `{"start_date":"2026-11-17","end_date":"2026-11-19","reason":"Acara","atasan_berhalangan":true,"pilih_hrd":true}`
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	id := body["data"].(map[string]any)["id"].(string)

	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-siti", `{}`)
	if code != http.StatusOK {
		t.Fatalf("hrd approve: want 200, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Handler menyetujui pengajuan saat dipanggil oleh HRD (e-siti) pada pengajuan yang memilih peninjauan HRD
- Handler menolak dengan HTTP 403 jika dipanggil oleh karyawan biasa atau manager yang tidak ditugaskan
- go test ./backend/internal/leave/adapter/http/... berhasil lolos

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)

#### S16. Uji hak akses dan filter LeaveReviewPanel untuk peran HRD dan atasan pengganti

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S10

Menambahkan pengujian antarmuka pada leave-review-panel.test.tsx untuk memverifikasi: 1) Pengguna dengan peran 'hrd' hanya melihat permintaan dengan review_by_hrd = true; 2) Manager hanya melihat permohonan anggota timnya atau permohonan di mana dirinya menjadi substitute_manager_id; 3) Hint pemberitahuan konsensus persetujuan tampil pada permohonan dengan peninjau pengganti.

**Alasan:** Sesuai keputusan analis untuk C9, otorisasi peran HRD dan perilaku tampilan panel peninjauan harus diuji secara komprehensif.

```tsx
it("shows requests requiring HRD review to an actor with hrd role", () => {
  const reqs = [
    { ...base, id: "r1", review_by_hrd: true, atasan_berhalangan: true },
    { ...base, id: "r2", review_by_hrd: false, atasan_berhalangan: false },
  ];
  render(<LeaveReviewPanel actorId="e-siti" actorRole="hrd" requests={reqs} onDecided={vi.fn()} />);
  expect(screen.getAllByRole("listitem")).toHaveLength(1);
  expect(screen.getByText(/Semua peninjau pengganti/i)).toBeInTheDocument();
});
```

**Kriteria penerimaan:**

- Aktor dengan peran HRD hanya melihat permintaan yang ditugaskan ke HRD
- Pesan hint konsensus muncul saat atasan_berhalangan bernilai true
- npm run test leave-review-panel.test.tsx berhasil lolos

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `test.branches`: ditangani (S12, S13, S14)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `ui.outcome`: ditangani (S9)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `test.branches`: ditangani (S12, S14)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Perubahan C3 hanya memindahkan titik percabangan keputusan dari langsung keluar dari LV-002 ('Tinjau permintaan cuti') menjadi keluar dari merge XOR [R3] (setelah LV-002 atau [R2]). Pilihan 'Setujui' tetap ada bagi peninjau di antarmuka pengguna (LeaveReviewPanel) dan tidak dihapus.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Nilai keputusan 'setujui' (DecisionApprove) tidak ditolak atau dihilangkan dari sistem; endpoint persetujuan tetap menerima aksi persetujuan yang nantinya dievaluasi pada gateway keputusan gabungan.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: tidak berlaku (Hasil 'Disetujui' tidak dihapus dari alur proses secara keseluruhan, melainkan di-routing melalui [R3] ke keputusan XOR 'Cuti disetujui?'. Transisi status ke Disetujui tetap ada dalam alur bisnis.)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak ada data pada branch terhapus yang perlu dimigrasikan atau dibersihkan karena status APPROVED tetap valid dan skema penyimpanan status tidak berubah akibat pemindahan cabang ini.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan tidak dihapus karena fungsionalitas persetujuan cuti tetap dipertahankan pada proses baru melalui evaluasi keputusan di gateway [R3].)
- `REMOVE_BRANCH:LV-002>LV-004` `ui.decision`: tidak berlaku (Opsi penolakan (Reject) tidak dihapus dari antarmuka pengguna; alur penolakan tetap ada melalui gateway keputusan 'Cuti disetujui?' (R3) yang mengevaluasi hasil tinjauan.)
- `REMOVE_BRANCH:LV-002>LV-004` `api.decision`: tidak berlaku (Nilai keputusan penolakan (DecisionReject) pada API tidak ditolak atau dihapus karena sistem tetap memerlukan aksi penolakan untuk mencatat cuti ditolak.)
- `REMOVE_BRANCH:LV-002>LV-004` `state.guard`: tidak berlaku (Perubahan C4 merupakan restrukturisasi alur BPMN (cabang langsung dari LV-002 dialihkan melalui gateway penggabungan R3 menuju keputusan 'Cuti disetujui?'). Kondisi dan transisi penolakan tetap dipertahankan pada proses secara keseluruhan.)
- `REMOVE_BRANCH:LV-002>LV-004` `db.migration`: tidak berlaku (Status 'REJECTED' dan data penolakan yang sudah ada di basis data tetap valid dan tidak mengalami perubahan skema.)
- `REMOVE_BRANCH:LV-002>LV-004` `test.branches`: tidak berlaku (Pengujian untuk alur penolakan cuti tetap berlaku dan tidak dihapus karena fungsionalitas penolakan tetap ada pada alur baru.)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `state.record_chosen`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `state.sync_chosen`: ditangani (S1, S3)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `api.choice`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `ui.choice`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `test.combinations`: ditangani (S12, S14)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `test.ui`: ditangani (S14)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `test.existing`: ditangani (S13)
- `ACTIVITY_ADDED:LV-032` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-032` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-032` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-032` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-032` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-032` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-032` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-032` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-032` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-032` `test.flow`: ditangani (S13, S15)
- `ACTIVITY_ADDED:LV-032` `test.ui`: ditangani (S14)
- `ACTIVITY_ADDED:LV-033` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-033` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-033` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-033` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-033` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-033` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-033` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-033` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-033` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-033` `test.flow`: ditangani (S13, S15)
- `ACTIVITY_ADDED:LV-033` `test.ui`: ditangani (S14)
- `NOTE_CHANGED:GW-LV-DECISION` `usecase.rule`: ditangani (S4, S5)
- `NOTE_CHANGED:GW-LV-DECISION` `api.validation`: ditangani (S6)
- `NOTE_CHANGED:GW-LV-DECISION` `ui.feedback`: ditangani (S10)
- `NOTE_CHANGED:GW-LV-DECISION` `db.data`: ditangani (S1, S3)
- `NOTE_CHANGED:GW-LV-DECISION` `test.rule`: ditangani (S12)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S7)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S9)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S16)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `state.transition`: ditangani (S4)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `usecase.next`: ditangani (S5)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `test.flow`: ditangani (S13)

## Asumsi

- Jika atasan tidak berhalangan (default), alur berjalan seperti baseline menuju peninjauan oleh atasan langsung (LV-002).
- Pilihan cabang peninjau pengganti (pilih_atasan_pengganti dan pilih_hrd) disimpan sebagai atribut dari permintaan cuti (LeaveRequest) saat pengajuan dibuat.
- Perubahan C3 adalah refaktorisasi alur BPMN di mana keluaran langsung 'Disetujui' dari tugas 'Tinjau permintaan cuti' dialihkan ke gateway penggabungan [R3] bersama dengan cabang peninjau pengganti/HRD sebelum mencapai gateway 'Cuti disetujui?'.
- Penghapusan cabang langsung dari LV-002 ke LV-004 merupakan bagian dari pengalihan alur menuju gateway R3 (GW-LV-DECISION), sehingga logika bisnis penolakan tetap dijalankan melalui keputusan bersama.
- Jika atasan tidak berhalangan, pengajuan cuti langsung masuk ke peninjauan oleh atasan langsung seperti sebelumnya tanpa memerlukan peninjau pengganti.
- Atasan pengganti dipilih oleh karyawan dari daftar karyawan berstatus manager saat mengajukan cuti dengan kondisi atasan berhalangan.
- Aksi persetujuan dan penolakan oleh atasan pengganti menggunakan antarmuka dan endpoint review yang sudah ada dengan validasi bahwa aktor adalah atasan pengganti yang dipilih.
- Pengguna dengan peran HRD diidentifikasi melalui kolom role bernilai 'hrd' pada tabel employees.
- Tampilan peninjauan HRD dapat diintegrasikan langsung pada komponen LeaveReviewPanel saat aktor yang aktif adalah HRD.
- Jika atasan berhalangan dan ada dua peninjau (atasan pengganti dan HRD), persetujuan dari peninjau pertama belum mengubah status final menjadi Disetujui sampai peninjau kedua menyetujui, namun satu penolakan langsung mengubah status menjadi Ditolak.
- Peran HRD disimpan sebagai string nilai role 'hrd' pada tabel employees, konsisten dengan role 'employee' dan 'manager'.
- Perubahan C10 hanya menghubungkan keluaran 'Tinjau permintaan cuti' ke exclusive merge GW-LV-HALANGAN-MERGE sebelum menuju evaluasi keputusan 'Cuti disetujui?', sehingga struktur penyimpanan utama keputusan untuk jalur peninjauan langsung atasan tetap konsisten dengan model yang ada.

## Risiko

- Apakah jika salah satu peninjau pengganti menolak, peninjau pengganti lainnya tetap harus melakukan peninjauan atau proses langsung beralih ke Ditolak (short-circuit)?
- Batas waktu atau eskalasi belum didefinisikan jika salah satu peninjau pengganti tidak memberikan keputusan.
- Bagaimana jika karyawan memilih atasan pengganti yang sama dengan dirinya sendiri saat mengajukan cuti? BPMN hanya menyebutkan peninjau dilarang meninjau permohonannya sendiri, namun validasi saat submit dapat diperjelas.
- Bila kedua peninjau dipilih (atasan pengganti dan HRD), apakah urutan review dibebaskan atau ada batasan SLA/tenggat waktu peninjauan?
- Potensi race condition pada evaluasi konsensus cabang persetujuan (OR-join) bila Atasan Pengganti dan HRD melakukan peninjauan secara bersamaan; pastikan penanganan transaksi atau concurrency locking diterapkan pada layer DB/Service saat memperbarui status permintaan cuti.

## Temuan reviewer lain

- **medium** (S6, S7): Pada langkah S7 ditambahkan fungsi 'reviewLeaveRequestBySubstitute' dan 'reviewLeaveRequestByHRD' di frontend client, namun langkah S6 dan kode backend tetap menggunakan endpoint tunggal yang sudah ada (/approve dan /reject). Sebaiknya fungsi client tetap konsisten memanggil endpoint review umum yang menerima identitas peninjau atau endpoint spesifik benar-benar didukung di adapter HTTP backend.

## Dibuang oleh validator

- evidence: id was never given (`backend/migrations/000001_leave_requests.up.sql:3-7`)
- evidence: id was never given (`backend/migrations/000001_leave_requests.up.sql:9-23`)
- evidence: id was never given (`backend/migrations/000002_demo_employees.up.sql:2-5`)
- evidence: id was never given (`backend/migrations/000001_leave_requests.down.sql:1-3`)
- evidence: id was never given (`backend/migrations/000002_demo_employees.down.sql:1-1`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- evidence: id was never given (`backend/internal/leave/adapter/postgres/store.go:62-79`)
- evidence: id was never given (`backend/internal/leave/adapter/postgres/store.go:81-98`)
- evidence: id was never given (`backend/internal/leave/adapter/postgres/store.go:53-59`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- item: a usecase step cannot address this checklist item (`api.choice`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestAlternativeReviewers`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestReviewByAlternativeReviewersHandler`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)
- item: a test step cannot address this checklist item (`test.ui`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 17 calls · 173487 tokens · 115 s
