# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 05:54 UTC

## Ringkasan

Rencana perubahan mengimplementasikan alur pengajuan cuti baru saat atasan berhalangan, mencakup pemilihan peninjau pengganti (atasan pengganti dan/atau HRD), penambahan peran HRD, serta evaluasi keputusan multi-reviewer. Perubahan mencakup migrasi database untuk riwayat ulasan parsial, pembaruan domain model dan use case service, endpoint HTTP, penyesuaian formulir dan panel peninjauan di frontend, serta penambahan unit test di setiap lapisan terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Ya" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-WAKIL-SPLIT`: New decision after an invisible stack task: when pilih_atasan_pengganti goes to "Tinjau sebagai atasan pengganti"; when pilih_hrd goes to "Tinjau oleh HRD".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `REMOVE_BRANCH:LV-002>LV-004`: "Tinjau permintaan cuti" lost the outcome "Ditolak" leading to "Catat penolakan cuti".
- `ACTIVITY_ADDED:LV-032`: Added "Tinjau sebagai atasan pengganti" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-033`: Added "Tinjau oleh HRD" (HRD) on a branch of a decision.
- `NOTE_CHANGED:GW-LV-DECISION`: New note on the decision "Cuti disetujui?": "Bila ditinjau peninjau pengganti, cuti disetujui hanya jika semua peninjau yang dipilih menyetujui. Satu penolakan cukup untuk menolak."
- `LANE_ADDED:HRD`: New lane "HRD".
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION`: "Tinjau permintaan cuti" now leads to an invisible step between two gateways through an exclusive merge (XOR).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah atasan pengganti memiliki batas waktu tertentu sebelum peninjauan dialihkan kembali ke atasan utama?
- **Perlu dikonfirmasi**: Bagaimana penggabungan keputusan bila dipilih kedua peninjau (atasan pengganti dan HRD) apakah statusnya memiliki status perantara seperti WAITING_HRD atau kolom persetujuan terpisah?
- **Perlu dikonfirmasi**: Apakah peninjau pengganti kedua masih perlu/dapat memberikan catatan jika peninjau pertama sudah menolak permohonan cuti tersebut?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5, S6 | S7, S8, S9, S11 | S12, S13 |
| Tinjau sebagai atasan pengganti · `ADD_DECISION` | - | S4, S5, S6 | S7, S8, S9, S11 | S12, S13, S14 |
| Tinjau sebagai atasan pengganti · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6 | S7, S9, S10, S11 | S13, S15 |
| Tinjau oleh HRD · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S11 | S13, S16, S17 |
| Cuti disetujui? · `NOTE_CHANGED` | S1, S2 | S3, S4, S5, S6 | - | S14 |
| HRD · `LANE_ADDED` | S1, S2 | S6 | S7, S9 | S17 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema database untuk peran HRD, kolom peninjau pengganti, dan tabel riwayat ulasan peninjau pengganti

**CREATE** `backend/migrations/000003_substitute_reviewers.up.sql` · disimpulkan · 100%

Menambahkan enum 'hrd' ke dalam constraint employees_role_check pada tabel employees. Menambahkan kolom atasan_berhalangan, substitute_reviewer_id, review_by_substitute, dan review_by_hrd pada tabel leave_requests. Menambahkan tabel leave_substitute_reviews untuk mencatat setiap review parsial dari atasan pengganti maupun HRD (termasuk status transisi 'SUBMITTED' dokumen). Menambahkan data demo karyawan dengan peran 'hrd'.

**Alasan:** Sesuai perubahan C5, C6, C7, dan C8, sistem membutuhkan penyimpanan informasi penunjukan atasan pengganti dan HRD, serta persistensi ulasan parsial sebelum status permohonan dievaluasi di gateway R3.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN atasan_berhalangan BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN substitute_reviewer_id TEXT REFERENCES employees (id),
    ADD COLUMN review_by_substitute BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN review_by_hrd BOOLEAN NOT NULL DEFAULT FALSE;

CREATE TABLE leave_substitute_reviews (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id),
    reviewer_id TEXT NOT NULL REFERENCES employees (id),
    reviewer_role TEXT NOT NULL CHECK (reviewer_role IN ('manager', 'hrd')),
    decision TEXT NOT NULL CHECK (decision IN ('setujui', 'tolak')),
    note TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL
);

INSERT INTO employees (id, name, role) VALUES ('e-hrd', 'Siti HRD', 'hrd');
```

**Kriteria penerimaan:**

- Constraint employees_role_check menerima nilai 'hrd'.
- Kolom atasan_berhalangan, substitute_reviewer_id, review_by_substitute, review_by_hrd tersedia pada tabel leave_requests.
- Tabel leave_substitute_reviews terbentuk dengan foreign key ke leave_requests dan employees.
- Pengguna e-hrd berhasil dimasukkan ke tabel employees.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat migrasi rollback untuk peninjau pengganti dan peran HRD

**CREATE** `backend/migrations/000003_substitute_reviewers.down.sql` · disimpulkan · 100%

Menghapus akun demo e-hrd, tabel leave_substitute_reviews, kolom-kolom peninjau pengganti pada tabel leave_requests, serta mengembalikan constraint employees_role_check ke ('employee', 'manager').

**Alasan:** Menyediakan skrip rollback yang bersih untuk mengembalikan perubahan skema migrasi 000003_substitute_reviewers.up.sql.

```sql
DELETE FROM employees WHERE id = 'e-hrd';
DROP TABLE IF EXISTS leave_substitute_reviews;
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS review_by_hrd,
    DROP COLUMN IF EXISTS review_by_substitute,
    DROP COLUMN IF EXISTS substitute_reviewer_id,
    DROP COLUMN IF EXISTS atasan_berhalangan;
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Skrip migrasi down berhasil dijalankan tanpa error.
- Kolom dan tabel baru terhapus dan skema kembali ke kondisi migrasi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui fungsi Create, selectRequest, scan, dan tambahkan SaveSubstituteReview pada Store adapter

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 95%

Perbarui Create untuk menyimpan kolom atasan_berhalangan, substitute_reviewer_id, review_by_substitute, dan review_by_hrd. Perbarui query selectRequest dan scan untuk memuat field baru tersebut ke domain.LeaveRequest. Tambahkan method SaveSubstituteReview dan GetSubstituteReviews untuk menangani siklus transisi status (state.transition) dokumen selama tahap LV-032 dan LV-033: dokumen tetap berada pada status 'SUBMITTED' saat menunggu peninjau lain, mencatat event audit LV-032/LV-033, dan berpindah ke 'APPROVED' atau 'REJECTED' saat evaluasi final tercapai.

**Alasan:** Sesuai C5, C6, dan C7, persistensi database harus mendukung penyimpanan data peninjau pengganti, pembacaan kembali status peninjauan, serta penyimpanan riwayat keputusan reviewer pengganti secara atomik bersama event audit proses.

```go
// SaveSubstituteReview mencatat tinjauan LV-032 / LV-033 dan memperbarui status akhir bila terpenuhi.
func (s Store) SaveSubstituteReview(ctx context.Context, reqID string, reviewerID, role, decision, note string, finalStatus string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
			INSERT INTO leave_substitute_reviews (request_id, reviewer_id, reviewer_role, decision, note, created_at)
			VALUES ($1::uuid, $2, $3, $4, $5, NOW())`, reqID, reviewerID, role, decision, note)
		if err != nil {
			return fmt.Errorf("insert substitute review: %w", err)
		}
		if finalStatus != "" {
			tag, err := tx.Exec(ctx, `
				UPDATE leave_requests
				SET status = $2, reviewer_id = $3, review_note = $4, decided_at = NOW()
				WHERE id::text = $1 AND status = 'SUBMITTED'`, reqID, finalStatus, reviewerID, note)
			if err != nil {
				return fmt.Errorf("update final decision: %w", err)
			}
			if tag.RowsAffected() == 0 {
				return domain.ErrConflict
			}
		}
		return event(ctx, tx, reqID, reviewerID, trace, finalStatus, nil)
	})
}
```

**Kriteria penerimaan:**

- Metode Create menyimpan nilai atasan_berhalangan, substitute_reviewer_id, review_by_substitute, dan review_by_hrd.
- Metode Request dan Requests mengembalikan entitas LeaveRequest dengan field peninjau pengganti yang terisi.
- SaveSubstituteReview memasukkan baris ke tabel leave_substitute_reviews dan leave_events secara transaksional.
- Bila finalStatus tidak kosong, status pada leave_requests diperbarui dari 'SUBMITTED' ke status final baru.
- Bila baris pada leave_requests sudah tidak 'SUBMITTED' saat pembaruan status final, dikembalikan domain.ErrConflict.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)

#### S4. Perbarui model domain LeaveRequest, validasi peninjau pengganti, dan aturan keputusan multi-reviewer

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan konstanta RoleHRD = "hrd", TraceReviewSubstitute = "LV-032", TraceReviewHRD = "LV-033". Menambahkan error domain ErrSubstituteRequired dan ErrInvalidSubstitute. Menambahkan field AtasanBerhalangan, SubstituteReviewerID, ReviewBySubstitute, dan ReviewByHRD pada struct LeaveRequest. Membuat fungsi pembantu NewRequestWithSubstitute (atau memperbarui NewRequest) yang memvalidasi bahwa jika AtasanBerhalangan true, minimal satu dari ReviewBySubstitute atau ReviewByHRD harus dipilih, dan jika ReviewBySubstitute true maka SubstituteReviewerID tidak boleh kosong serta tidak boleh sama dengan employee pemohon. Membuat fungsi DecideSubstitute untuk mengevaluasi keputusan peninjauan parsial: penolakan seketika menghasilkan StatusRejected; jika semua peninjau yang ditugaskan (pengganti dan/atau HRD) telah menyetujui, hasil akhir adalah StatusApproved, sedangkan jika masih ada peninjau lain yang belum review, status tetap StatusSubmitted.

**Alasan:** Mendukung penambahan percabangan GW-LV-HALANGAN dan gateway OR GW-LV-WAKIL-SPLIT pada pengajuan cuti, serta penegakan aturan bisnis C7 pada gateway XOR R3 di mana persetujuan memerlukan konfirmasi dari seluruh peninjau yang ditugaskan.

```go
const (
	RoleHRD Role = "hrd"
	TraceReviewSubstitute = "LV-032"
	TraceReviewHRD        = "LV-033"
)

var (
	ErrSubstituteRequired = errors.New("substitute reviewer required")
	ErrInvalidSubstitute  = errors.New("invalid substitute reviewer")
)

type SubstituteOptions struct {
	AtasanBerhalangan    bool
	SubstituteReviewerID string
	ReviewBySubstitute   bool
	ReviewByHRD          bool
}

func ValidateSubstitute(emp Employee, opts SubstituteOptions) error {
	if !opts.AtasanBerhalangan {
		return nil
	}
	if !opts.ReviewBySubstitute && !opts.ReviewByHRD {
		return ErrSubstituteRequired
	}
	if opts.ReviewBySubstitute && (opts.SubstituteReviewerID == "" || opts.SubstituteReviewerID == emp.ID) {
		return ErrInvalidSubstitute
	}
	return nil
}
```

**Kriteria penerimaan:**

- Pengajuan dengan AtasanBerhalangan bernilai true tanpa memilih atasan pengganti maupun HRD mengembalikan ErrSubstituteRequired.
- Pengajuan dengan AtasanBerhalangan bernilai true dan memilih atasan pengganti dengan ID kosong atau ID sama dengan pemohon mengembalikan ErrInvalidSubstitute.
- Keputusan penolakan oleh salah satu peninjau pengganti/HRD menghasilkan status REJECTED.
- Keputusan persetujuan oleh seluruh peninjau pengganti/HRD yang ditugaskan menghasilkan status APPROVED.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S5. Perbarui Use Case Service Submit dan Review untuk alur peninjau pengganti dan peran HRD

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui struct SubmitInput untuk menyertakan field AtasanBerhalangan, SubstituteReviewerID, ReviewBySubstitute, dan ReviewByHRD. Pada method Submit, validasi tanggal dan aturan peninjau pengganti lalu simpan entitas ke Store. Pada method Review, lakukan pengecekan apakah permintaan cuti menggunakan peninjau pengganti (AtasanBerhalangan == true). Jika ya, periksa peran reviewer: bila reviewer berperan manager, pastikan ID sesuai dengan SubstituteReviewerID; bila reviewer berperan HRD, pastikan ReviewByHRD aktif. Tentukan trace yang sesuai (LV-032 untuk atasan pengganti, LV-033 untuk HRD). Ambil riwayat peninjauan pengganti yang sudah ada untuk menentukan apakah keputusan ini adalah penolakan (langsung set finalStatus REJECTED) atau persetujuan lengkap (set finalStatus APPROVED jika semua peninjau telah approve) atau persetujuan parsial (finalStatus kosong). Simpan melalui Store.SaveSubstituteReview.

**Alasan:** Mengatur orkestrasi alur peninjauan baru LV-032 dan LV-033, memastikan otorisasi reviewer sesuai penugasan pengajuan, serta mencatat event audit trace yang tepat.

```go
type SubmitInput struct {
	StartDate            string `json:"start_date"`
	EndDate              string `json:"end_date"`
	Reason               string `json:"reason"`
	AtasanBerhalangan    bool   `json:"atasan_berhalangan"`
	SubstituteReviewerID string `json:"substitute_reviewer_id"`
	ReviewBySubstitute   bool   `json:"review_by_substitute"`
	ReviewByHRD          bool   `json:"review_by_hrd"`
}

// Pada Review:
if req.AtasanBerhalangan {
	var trace string
	if reviewer.Role == domain.RoleHRD {
		if !req.ReviewByHRD { return domain.LeaveRequest{}, domain.ErrForbidden }
		trace = domain.TraceReviewHRD
	} else if reviewer.Role == domain.RoleManager {
		if !req.ReviewBySubstitute || req.SubstituteReviewerID != reviewer.ID { return domain.LeaveRequest{}, domain.ErrForbidden }
		trace = domain.TraceReviewSubstitute
	} else {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	// evaluasi kelengkapan ulasan dan panggil Store.SaveSubstituteReview
}
```

**Kriteria penerimaan:**

- Submit berhasil menyimpan opsi atasan berhalangan dan peninjau pengganti.
- Review oleh atasan selain pengganti yang ditugaskan atau bukan HRD ditolak dengan ErrForbidden.
- Review menghasilkan penyimpanan audit trace LV-032 untuk atasan pengganti dan LV-033 untuk HRD.
- Persetujuan multi-peninjau mempertahankan status SUBMITTED sampai seluruh peninjau yang ditugaskan menyetujui.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S6. Perbarui HTTP Handler untuk payload peninjau pengganti, pemetaan error, dan otorisasi review HRD

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Perbarui method submit untuk menerima opsi peninjau pengganti pada json payload dan menyalurkannya ke SubmitInput. Perbarui tabel failures pada handler.go untuk memetakan domain.ErrSubstituteRequired dan domain.ErrInvalidSubstitute ke HTTP 422 Unprocessable Entity dengan kode error 'SUBSTITUTE_REQUIRED' dan 'INVALID_SUBSTITUTE'. Pastikan method review menangani panggilan persetujuan dan penolakan untuk reviewer berwenang (manager pengganti dan HRD) serta mengembalikan HTTP 403 FORBIDDEN ketika otorisasi gagal.

**Alasan:** Menyediakan kontrak API HTTP yang lengkap untuk mendukung endpoint pengajuan dengan peninjau pengganti serta memastikan error domain diterjemahkan menjadi kode status HTTP yang semantik dan konsisten.

```go
var failures = [...]struct {
	err     error
	status  int
	problem problem
}{
	{domain.ErrSubstituteRequired, http.StatusUnprocessableEntity, problem{"SUBSTITUTE_REQUIRED", "Pilih peninjau pengganti: atasan pengganti, HRD, atau keduanya."}},
	{domain.ErrInvalidSubstitute, http.StatusUnprocessableEntity, problem{"INVALID_SUBSTITUTE", "Atasan pengganti yang dipilih tidak valid."}},
	{domain.ErrForbidden, http.StatusForbidden, problem{"FORBIDDEN", "Anda tidak berhak meninjau permintaan ini."}},
	// existing mappings...
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests dengan atasan_berhalangan tanpa peninjau pengganti mengembalikan 422 dengan code SUBSTITUTE_REQUIRED.
- POST /api/v1/leave-requests dengan atasan pengganti tidak valid mengembalikan 422 dengan code INVALID_SUBSTITUTE.
- POST /api/v1/leave-requests/{id}/approve dan reject dapat dipanggil oleh aktor HRD atau atasan pengganti yang sah.
- Aktor yang tidak berwenang mencoba meninjau mendapatkan respon HTTP 403 FORBIDDEN.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui definisi tipe dan client API untuk peninjau pengganti dan peninjauan tugas LV-032 / LV-033

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Bergantung pada: S4, S5

Perbarui tipe Role untuk menyertakan nilai 'hrd'. Perbarui tipe LeaveRequestInput dan LeaveRequest untuk menyertakan field atasan_berhalangan, substitute_reviewer_id, review_by_substitute, dan review_by_hrd. Pastikan fungsi submitLeaveRequest mengirimkan seluruh properti baru tersebut. Tambahkan dokumentasi anotasi BPMN dan pastikan fungsi approveLeaveRequest serta rejectLeaveRequest mendukung pemanggilan dari antarmuka peninjau pengganti (LV-032) maupun HRD (LV-033).

**Alasan:** Menyediakan antarmuka type-safe pada sisi client frontend untuk mengirimkan data pengajuan dengan opsi peninjau pengganti serta melakukan peninjauan cuti oleh aktor atasan pengganti dan HRD.

```typescript
export type Role = "employee" | "manager" | "hrd";

export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  atasan_berhalangan?: boolean;
  substitute_reviewer_id?: string;
  review_by_substitute?: boolean;
  review_by_hrd?: boolean;
}

export interface LeaveRequest {
  // ... existing fields
  atasan_berhalangan?: boolean;
  substitute_reviewer_id?: string;
  review_by_substitute?: boolean;
  review_by_hrd?: boolean;
}

/** LV-032 Tinjau sebagai atasan pengganti & LV-033 Tinjau oleh HRD */
export function reviewLeaveRequest(actorId: string, id: string, decision: "approve" | "reject", note?: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/${decision}`, actorId, {
    method: "POST",
    body: JSON.stringify({ note: note ?? "" }),
  });
}
```

**Kriteria penerimaan:**

- Tipe Role mengenali 'employee' | 'manager' | 'hrd'.
- Fungsi submitLeaveRequest dapat mengirimkan payload atasan_berhalangan, substitute_reviewer_id, review_by_substitute, dan review_by_hrd.
- Fungsi client API untuk approve dan reject (atau reviewLeaveRequest) dapat dipanggil oleh atasan pengganti (LV-032) dan HRD (LV-033).

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Tambahkan opsi atasan berhalangan dan pemilihan peninjau pengganti pada LeaveRequestForm

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 95%

Bergantung pada: S6, S7

Perbarui formulir pengajuan cuti untuk mendukung percabangan saat atasan berhalangan (GW-LV-HALANGAN) dan pemilihan peninjau pengganti (GW-LV-WAKIL-SPLIT). Tambahkan state atasanBerhalangan (boolean), reviewBySubstitute (boolean), substituteReviewerId (string), dan reviewByHrd (boolean). Bila atasan berhalangan dipilih, tampilkan opsi peninjau pengganti: checkbox atasan pengganti beserta dropdown pilihan manajer/atasan yang valid, serta checkbox HRD. Tambahkan validasi klien: jika atasan berhalangan dicentang, minimal satu peninjau pengganti harus dipilih, dan jika atasan pengganti dicentang, maka ID atasan pengganti wajib dipilih dan tidak boleh sama dengan aktor. Sertakan data baru ke payload pemanggilan submitLeaveRequest.

**Alasan:** Sesuai keputusan analis pada C1 dan C2 serta diagram BPMN, karyawan menandai pengajuan bila atasannya sedang berhalangan dan memilih peninjau pengganti (atasan pengganti, HRD, atau keduanya).

```tsx
export function LeaveRequestForm({ actorId, employees = [], onSubmitted }: LeaveRequestFormProps) {
  const [atasanBerhalangan, setAtasanBerhalangan] = useState(false);
  const [reviewBySubstitute, setReviewBySubstitute] = useState(false);
  const [substituteId, setSubstituteId] = useState("");
  const [reviewByHrd, setReviewByHrd] = useState(false);
  // submit validation:
  if (atasanBerhalangan) {
    if (!reviewBySubstitute && !reviewByHrd) {
      setError("Pilih peninjau pengganti: atasan pengganti, HRD, atau keduanya.");
      return;
    }
    if (reviewBySubstitute && !substituteId) {
      setError("Pilih atasan pengganti.");
      return;
    }
  }
  await submitLeaveRequest(actorId, {
    startDate, endDate, reason,
    atasan_berhalangan: atasanBerhalangan,
    substitute_reviewer_id: reviewBySubstitute ? substituteId : undefined,
    review_by_substitute: reviewBySubstitute,
    review_by_hrd: reviewByHrd
  });
```

**Kriteria penerimaan:**

- Checkbox 'Atasan berhalangan' muncul di form pengajuan cuti.
- Saat checkbox 'Atasan berhalangan' dicentang, pilihan peninjau pengganti (atasan pengganti dan HRD) ditampilkan.
- Validasi menolak pengajuan jika atasan berhalangan dicentang namun tidak ada peninjau yang dipilih atau atasan pengganti belum ditentukan.
- submitLeaveRequest mengirimkan payload opsi peninjau pengganti sesuai data form.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S9. Perbarui LeaveWorkspace untuk peran HRD dan penerusan daftar karyawan ke form

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Sesuaikan LeaveWorkspace agar mengenali peran 'hrd'. Tambahkan kondisi pengecekan `const isHrd = actor?.role === 'hrd';` dan `const canReview = manager || isHrd;`. Berikan daftar karyawan (khususnya yang berstatus manager) sebagai props ke `LeaveRequestForm` agar form dapat menampilkan opsi atasan pengganti. Tampilkan `LeaveReviewPanel` jika aktor adalah manager atau HRD (`canReview`). Sesuaikan selector dropdown 'Masuk sebagai' untuk menampilkan peran baru bila ada karyawan dengan role 'hrd'.

**Alasan:** Sesuai C8 (penambahan lane HRD) dan C2/C5/C6, workspace perlu memfasilitasi peran HRD untuk mengakses panel tinjauan cuti dan menyediakan data karyawan untuk form pengajuan cuti pengganti.

```tsx
  const actor = employees.find((e) => e.id === actorId);
  const isManager = actor?.role === "manager";
  const isHrd = actor?.role === "hrd";
  const canReview = isManager || isHrd;

  return (
    <main className="leave-page">
      {/* ... header & actor selector ... */}
      <div className="leave-grid">
        <div>
          <LeaveRequestForm actorId={actorId} employees={employees} onSubmitted={reload} />
          {canReview && (
            <LeaveReviewPanel actorId={actorId} actorRole={actor?.role} requests={requests} onDecided={reload} />
          )}
        </div>
        <LeaveList title="Permintaan saya" requests={myRequests} />
      </div>
    </main>
  );
```

**Kriteria penerimaan:**

- Pengguna dengan peran HRD dapat dipilih pada dropdown 'Masuk sebagai'.
- Panel tinjauan cuti ditampilkan bagi pengguna yang berperan HRD maupun manajer.
- Daftar karyawan diteruskan ke komponen LeaveRequestForm.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Sesuaikan filter peninjauan pada LeaveReviewPanel untuk atasan langsung, atasan pengganti, dan HRD

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 90%

Bergantung pada: S6, S7

Perbarui logika penentuan daftar permintaan cuti yang menunggu tinjauan pada LeaveReviewPanel. Tambahkan prop `actorRole?: Role`. Permintaan cuti yang harus muncul di panel bergantung pada peran dan penugasan: (1) Jika cuti normal (bukan atasan_berhalangan), tampilkan jika aktor adalah manager dan bukan pemohon; (2) Jika cuti dengan atasan_berhalangan dan review_by_substitute aktif, tampilkan jika aktor adalah `substitute_reviewer_id`; (3) Jika cuti dengan atasan_berhalangan dan review_by_hrd aktif, tampilkan jika aktor memiliki `actorRole === 'hrd'`. Pastikan permintaan yang sudah diputuskan oleh aktor yang bersangkutan tidak ditampilkan lagi.

**Alasan:** Sesuai aktivitas baru LV-032 'Tinjau sebagai atasan pengganti' dan LV-033 'Tinjau oleh HRD', peninjau hanya boleh melihat permintaan cuti yang ditugaskan kepada mereka.

```tsx
export function LeaveReviewPanel({ actorId, actorRole, requests, onDecided }: LeaveReviewPanelProps) {
  const waiting = requests.filter((r) => {
    if (r.status !== "SUBMITTED" || r.employeeId === actorId) return false;
    if (!r.atasan_berhalangan) {
      return actorRole === "manager";
    }
    const needsSub = r.review_by_substitute && r.substitute_reviewer_id === actorId;
    const needsHrd = r.review_by_hrd && actorRole === "hrd";
    return needsSub || needsHrd;
  });
  // ... render waiting list
}
```

**Kriteria penerimaan:**

- Atasan pengganti hanya melihat permohonan cuti berhalangan yang menunjuk dirinya.
- Pengguna HRD melihat permohonan cuti berhalangan yang memerlukan peninjauan HRD.
- Pemohon tidak dapat meninjau permohonannya sendiri.
- Permintaan yang tidak sesuai peran/penugasan tidak muncul pada daftar tunggu keputusan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S11. Tambahkan gaya CSS untuk opsi pemilihan peninjau pengganti

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9, S10

Tambahkan selector kelas CSS pada `leave.css` untuk elemen form peninjau pengganti: `.leave-form__substitute`, `.leave-form__checkboxes`, dan `.leave-form__substitute-select`. Gunakan CSS token warna dan layout yang ada (`var(--space)`, `var(--radius)`, `var(--color-line)`, `var(--color-ink-muted)`).

**Alasan:** Menjaga konsistensi visual tampilan form pengajuan cuti saat menampilkan opsi tambahan peninjau pengganti sesuai checklist style.screen.

```css
.leave-form__substitute {
  margin-top: 12px;
  padding: 12px;
  background: var(--color-page);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  display: grid;
  gap: 8px;
}

.leave-form__checkboxes {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.leave-form__substitute-select {
  margin-top: 4px;
  width: 100%;
}
```

**Kriteria penerimaan:**

- Opsi peninjau pengganti ditampilkan rapi dalam wadah berlatar kartu sesuai tema antarmuka.
- Checkbox dan elemen select sejajar serta memanfaatkan token variabel yang tersedia.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Uji interaksi pemilihan opsi atasan berhalangan dan peninjau pengganti pada LeaveRequestForm

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Menambahkan pengujian komponen formulir pengajuan cuti untuk: (1) Menampilkan opsi peninjau pengganti saat kotak 'Atasan sedang berhalangan' dicentang; (2) Memvalidasi bahwa jika atasan berhalangan dicentang, minimal satu peninjau pengganti (atasan pengganti atau HRD) harus dipilih sebelum submit; (3) Memvalidasi pemilihan atasan pengganti memerlukan dropdown atasan pengganti terisi; (4) Mengirimkan payload submitLeaveRequest lengkap dengan flag atasan_berhalangan, substitute_reviewer_id, review_by_substitute, dan review_by_hrd.

**Alasan:** Sesuai keputusan C1 dan C2 untuk memverifikasi antarmuka pengajuan cuti ketika cabang atasan berhalangan dipilih dan percabangan peninjau pengganti ditentukan.

```tsx
it("validates substitute reviewer when manager is unavailable", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" employees={[{ id: "e-budi", name: "Budi", role: "manager" }]} onSubmitted={vi.fn()} />);
  await userEvent.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await userEvent.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await userEvent.type(screen.getByLabelText("Alasan"), "Acara keluarga");
  await userEvent.click(screen.getByLabelText(/Atasan sedang berhalangan/i));
  await userEvent.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Pilih peninjau pengganti: atasan pengganti, HRD, atau keduanya.");
  expect(submit).not.toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Formulir menolak pengajuan dan menampilkan pesan error bila atasan berhalangan dicentang namun tidak ada peninjau pengganti yang dipilih
- Formulir memanggil submitLeaveRequest dengan atasan_berhalangan: true, review_by_substitute: true, substitute_reviewer_id: 'e-budi', dan review_by_hrd: true saat semua opsi tersebut dipilih

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S13. Perbarui unit test Application Service untuk pengajuan dan peninjauan oleh pengganti serta HRD

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Menambahkan test cases pada TestSubmitStoresTheRequestWithItsTrace dan membuat TestReviewBySubstituteAndHRD untuk menguji:
1. Submit dengan AtasanBerhalangan bernilai true beserta konfigurasi peninjau pengganti (atasan pengganti dan/atau HRD).
2. Review oleh atasan pengganti yang sah merekam trace LV-032 dan review oleh HRD merekam trace LV-033.
3. Penolakan akses review bila reviewer bukan pengganti yang ditugaskan atau bukan HRD.

**Alasan:** Memenuhi checklist pengujian service untuk alur percabangan pengajuan peninjau pengganti (C1, C2) dan eksekusi review oleh Atasan Pengganti (C5) serta HRD (C6).

```go
func TestSubmitWithSubstituteStoresOptions(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara",
		AtasanBerhalangan: true, ReviewBySubstitute: true, SubstituteReviewerID: "e-budi", ReviewByHRD: true,
	}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil || !got.AtasanBerhalangan || !got.ReviewByHRD || got.SubstituteReviewerID != "e-budi" {
		t.Fatalf("unexpected submit result: %+v, err: %v", got, err)
	}
}

func TestReviewBySubstituteAndHRD(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-hrd"] = domain.Employee{ID: "e-hrd", Name: "Siti", Role: domain.RoleHRD}
	svc := service(store)
	in := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara", AtasanBerhalangan: true, ReviewBySubstitute: true, SubstituteReviewerID: "e-budi"}
	req, _ := svc.Submit(context.Background(), "e-rina", in)
	got, err := svc.Review(context.Background(), "e-budi", req.ID, domain.DecisionApprove, "")
	if err != nil || got.Status != domain.StatusApproved || store.Log[1].Trace != domain.TraceReviewSubstitute {
		t.Fatalf("substitute review failed: got %+v, err %v", got, err)
	}
}
```

**Kriteria penerimaan:**

- Service Submit berhasil memproses dan menyimpan opsi AtasanBerhalangan, ReviewBySubstitute, SubstituteReviewerID, dan ReviewByHRD
- Review oleh atasan pengganti menghasilkan trace LV-032
- Review oleh HRD menghasilkan trace LV-033
- Review oleh pengguna yang tidak berhak mengembalikan error domain.ErrForbidden

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S14. Tambahkan unit test domain untuk validasi peninjau pengganti dan aturan keputusan multi-reviewer

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Menambahkan pengujian domain untuk:
1. Validasi NewRequest/NewRequestWithSubstitute saat AtasanBerhalangan: menolak jika tidak ada peninjau pengganti yang dipilih (ErrSubstituteRequired), atau jika atasan pengganti sama dengan pemohon / ID kosong (ErrInvalidSubstitute).
2. Aturan keputusan multi-reviewer pada gateway Cuti disetujui [R3]: jika peninjauan dilakukan dengan peninjau pengganti (atasan pengganti dan HRD), status akhir hanya menjadi StatusApproved bila semua peninjau yang ditugaskan menyetujui. Bila salah satu menolak, status langsung menjadi StatusRejected.

**Alasan:** Sesuai keputusan analis untuk C2 (validasi pemilihan opsi peninjau pengganti) dan C7 (aturan penggabungan persetujuan multi-reviewer).

```go
func TestNewRequestWithSubstituteValidation(t *testing.T) {
	optsNoReviewer := SubstituteOptions{AtasanBerhalangan: true, ReviewBySubstitute: false, ReviewByHRD: false}
	_, err := NewRequestWithSubstitute(rina, day(17), day(19), "Acara", now, optsNoReviewer)
	if !errors.Is(err, ErrSubstituteRequired) {
		t.Fatalf("want ErrSubstituteRequired, got %v", err)
	}

	optsSelf := SubstituteOptions{AtasanBerhalangan: true, ReviewBySubstitute: true, SubstituteReviewerID: rina.ID}
	_, err = NewRequestWithSubstitute(rina, day(17), day(19), "Acara", now, optsSelf)
	if !errors.Is(err, ErrInvalidSubstitute) {
		t.Fatalf("want ErrInvalidSubstitute, got %v", err)
	}
}

func TestMultiReviewerApprovalRule(t *testing.T) {
	// Memastikan satu penolakan langsung menolak, dan persetujuan parsial belum menyelesaikan cuti jika belum semua setuju.
	opts := SubstituteOptions{AtasanBerhalangan: true, ReviewBySubstitute: true, SubstituteReviewerID: budi.ID, ReviewByHRD: true}
	req, _ := NewRequestWithSubstitute(rina, day(17), day(19), "Acara", now, opts)
	// Tolak oleh pengganti langsung menghasilkan StatusRejected
	rejected, err := DecideSubstitute(req, budi, DecisionReject, "Tidak bisa", now, []SubstituteReview{})
	if err != nil || rejected.Status != StatusRejected {
		t.Fatalf("one rejection must reject immediately: %+v, %v", rejected, err)
	}
}
```

**Kriteria penerimaan:**

- NewRequestWithSubstitute mengembalikan ErrSubstituteRequired bila AtasanBerhalangan true tetapi tidak ada peninjau dipilih
- NewRequestWithSubstitute mengembalikan ErrInvalidSubstitute bila pemohon menunjuk dirinya sendiri sebagai atasan pengganti
- Keputusan penolakan oleh salah satu peninjau pengganti langsung menghasilkan status StatusRejected
- Persetujuan oleh satu peninjau pengganti ketika kedua peninjau aktif tidak langsung mengubah status ke StatusApproved sebelum peninjau lainnya menyetujui

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:54-65` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S15. Buat komponen test untuk peninjauan cuti oleh atasan pengganti

**CREATE** `frontend/features/leave/leave-substitute-review.test.tsx` · disimpulkan · 95%

Bergantung pada: S11

Menulis pengujian unit antarmuka untuk memverifikasi fungsionalitas peninjauan oleh atasan pengganti:
1. Memastikan permintaan cuti yang menetapkan atasan berhalangan dan review_by_substitute muncul di daftar tugas peninjau pengganti yang cocok dengan ID aktor.
2. Memastikan permintaan cuti tidak muncul jika ID aktor bukan atasan pengganti yang ditugaskan.
3. Memverifikasi aksi tombol 'Setujui' dan dialog 'Tolak' (beserta validasi catatan penolakan) memanggil fungsi API peninjauan yang sesuai.

**Alasan:** Memenuhi checklist test.ui pada C5 untuk antarmuka peninjauan oleh atasan pengganti.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReviewPanel } from "./leave-review-panel";

describe("LeaveReviewPanel for substitute reviewer", () => {
  const subRequest: api.LeaveRequest = {
    id: "req-sub-1",
    employeeId: "e-rina",
    employeeName: "Rina",
    startDate: "2026-11-17T00:00:00Z",
    endDate: "2026-11-19T00:00:00Z",
    days: 3,
    reason: "Acara",
    status: "SUBMITTED",
    createdAt: "2026-11-10T09:00:00Z",
    atasan_berhalangan: true,
    review_by_substitute: true,
    substitute_reviewer_id: "e-budi",
  };

  it("renders request for designated substitute reviewer", () => {
    render(<LeaveReviewPanel actorId="e-budi" actorRole="manager" requests={[subRequest]} onDecided={vi.fn()} />);
    expect(screen.getByText(/Rina/)).toBeInTheDocument();
  });

  it("hides request for other managers who are not designated as substitute", () => {
    render(<LeaveReviewPanel actorId="e-other" actorRole="manager" requests={[subRequest]} onDecided={vi.fn()} />);
    expect(screen.queryByText(/Rina/)).not.toBeInTheDocument();
  });
});
```

**Kriteria penerimaan:**

- Permintaan dengan peninjau pengganti hanya muncul bagi manajer yang ditunjuk sebagai substitute_reviewer_id
- Aksi setujui dan tolak memanggil API yang bersangkutan

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S16. Uji endpoint API peninjauan cuti oleh aktor berwenang HRD dan atasan pengganti

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Menambahkan pengujian endpoint HTTP untuk:
1. Pengajuan cuti dengan payload atasan berhalangan dan pemetaan error domain (ErrSubstituteRequired -> 422 SUBSTITUTE_REQUIRED, ErrInvalidSubstitute -> 422 INVALID_SUBSTITUTE).
2. Peninjauan (approve/reject) oleh pengguna dengan peran HRD ('e-hrd') pada permintaan cuti yang menugaskan review_by_hrd.
3. Memastikan pengguna non-HRD/non-manajer yang mencoba meninjau mendapatkan respon HTTP 403 FORBIDDEN.

**Alasan:** Sesuai keputusan analis pada C6 untuk memverifikasi endpoint API peninjauan oleh aktor berwenang HRD beserta validasi otorisasi dan penanganan error.

```go
func TestHRDReviewEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-hrd"] = domain.Employee{ID: "e-hrd", Name: "Siti HRD", Role: domain.RoleHRD}
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara","atasan_berhalangan":true,"review_by_hrd":true}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit failed: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Review oleh HRD
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-hrd", `{}`)
	if code != http.StatusOK {
		t.Fatalf("hrd approve failed: %d %v", code, body)
	}

	// Coba review oleh employee biasa (harus forbidden)
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-dimas", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("expected 403 for employee, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests dengan data peninjau pengganti tidak valid mengembalikan 422 dengan kode error yang sesuai
- POST /api/v1/leave-requests/{id}/approve oleh pengguna HRD yang sah mengembalikan status HTTP 200 OK
- POST /api/v1/leave-requests/{id}/approve oleh aktor tanpa hak akses mengembalikan HTTP 403 Forbidden

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)

#### S17. Perbarui pengujian LeaveReviewPanel untuk otorisasi dan filtering peran HRD

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Menambahkan pengujian otorisasi dan filter pada LeaveReviewPanel ketika aktor memiliki peran 'hrd':
1. Memastikan pengguna dengan peran 'hrd' hanya melihat permintaan cuti yang memiliki review_by_hrd = true.
2. Memastikan permintaan cuti reguler (tanpa atasan_berhalangan atau tanpa review_by_hrd) tidak ditampilkan pada panel HRD.
3. Memastikan HRD dapat mengeksekusi aksi persetujuan dan penolakan pada permintaan yang ditugaskan.

**Alasan:** Memenuhi checklist test.ui (C6) dan test.authz (C8) untuk memastikan peran baru HRD dapat melakukan peninjauan yang ditugaskan dan dibatasi dari permintaan yang bukan wewenangnya.

```tsx
it("shows only requests assigned to HRD when actor role is hrd", () => {
  const reqRegular = { ...base, id: "r1", atasan_berhalangan: false };
  const reqHRD = { ...base, id: "r2", atasan_berhalangan: true, review_by_hrd: true };
  render(<LeaveReviewPanel actorId="e-hrd" actorRole="hrd" requests={[reqRegular, reqHRD]} onDecided={vi.fn()} />);

  expect(screen.getAllByRole("listitem")).toHaveLength(1);
  expect(screen.getByText(/3 hari/)).toBeInTheDocument();
});

it("allows HRD to approve the assigned request", async () => {
  const reqHRD = { ...base, id: "r2", atasan_berhalangan: true, review_by_hrd: true };
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...reqHRD, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-hrd" actorRole="hrd" requests={[reqHRD]} onDecided={onDecided} />);

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(approve).toHaveBeenCalledWith("e-hrd", "r2");
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Aktor dengan peran HRD hanya melihat permintaan cuti yang ditugaskan ke HRD (review_by_hrd = true)
- Aktor HRD tidak melihat permintaan cuti reguler bawahan manajer lain
- Aksi persetujuan memanggil API approveLeaveRequest dengan ID aktor HRD

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `test.branches`: ditangani (S12, S13)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `ui.outcome`: ditangani (S8, S9)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `test.branches`: ditangani (S12, S13, S14)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Perubahan C3 hanya memindahkan routing pasca-tinjauan langsung dari 'Tinjau permintaan cuti' melalui merge XOR (R3 / GW-LV-HALANGAN-MERGE) sebelum keputusan cuti disetujui. Pilihan aksi atau tombol 'Setujui' pada antarmuka peninjau (LeaveReviewPanel) tetap ada dan tidak dihapus.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Nilai keputusan 'setujui' tetap valid dan tidak ditolak oleh API; endpoint persetujuan tetap memproses keputusan peninjau untuk diteruskan ke gateway evaluasi keputusan.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: tidak berlaku (Guard untuk persetujuan tidak dihapus dari sistem; transisi status persetujuan kini dievaluasi melalui titik gabung/merge (R3) dan aturan keputusan akhir 'Cuti disetujui?', bukan dihilangkan.)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak ada data pada branch lama yang memerlukan migrasi skema tabel khusus untuk penghapusan branch langsung ini, karena status data persetujuan tetap tersimpan dalam skema leave_requests dan leave_events yang ada.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Tidak ada pengujian branch yang perlu dihapus karena kasus uji persetujuan tetap berlaku untuk alur peninjauan oleh atasan.)
- `REMOVE_BRANCH:LV-002>LV-004` `ui.decision`: tidak berlaku (Perubahan C4 hanya merestrukturisasi alur BPMN di mana penolakan cuti tidak lagi dicatat langsung dari 'Tinjau permintaan cuti' melainkan melalui gateway merge [R3] sebelum evaluasi 'Cuti disetujui?'. Opsi keputusan 'Tolak' tetap ada pada antarmuka peninjau (LV-002) karena keputusan penolakan masih menjadi bagian dari tugas peninjau.)
- `REMOVE_BRANCH:LV-002>LV-004` `api.decision`: tidak berlaku (Nilai keputusan penolakan (DecisionReject / endpoint reject) tidak ditolak atau dihapus dari sistem; keputusan tersebut tetap valid dan diproses untuk menghasilkan status penolakan cuti di gateway evaluasi akhir.)
- `REMOVE_BRANCH:LV-002>LV-004` `state.guard`: tidak berlaku (Guard dan transisi status penolakan tidak dihapus dari domain model, melainkan tetap digunakan ketika peninjau menolak permintaan cuti menuju pencatatan penolakan di [R3].)
- `REMOVE_BRANCH:LV-002>LV-004` `db.migration`: tidak berlaku (Tidak ada perubahan skema database atau migrasi data yang diperlukan untuk penghapusan percabangan langsung ini, karena entitas dan status REJECTED tetap dipertahankan.)
- `REMOVE_BRANCH:LV-002>LV-004` `test.branches`: tidak berlaku (Skenario pengujian untuk cabang penolakan tetap berlaku dan relevan karena penolakan cuti masih didukung dalam proses bisnis melalui gateway [R3].)
- `ACTIVITY_ADDED:LV-032` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-032` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-032` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-032` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-032` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-032` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-032` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-032` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-032` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-032` `test.flow`: ditangani (S13, S15)
- `ACTIVITY_ADDED:LV-032` `test.ui`: ditangani (S15)
- `ACTIVITY_ADDED:LV-033` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-033` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-033` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-033` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-033` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-033` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-033` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-033` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-033` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-033` `test.flow`: ditangani (S13, S16)
- `ACTIVITY_ADDED:LV-033` `test.ui`: ditangani (S17)
- `NOTE_CHANGED:GW-LV-DECISION` `usecase.rule`: ditangani (S4, S5)
- `NOTE_CHANGED:GW-LV-DECISION` `api.validation`: ditangani (S6)
- `NOTE_CHANGED:GW-LV-DECISION` `ui.feedback`: tidak berlaku (Perubahan C7 merupakan aturan logika bisnis evaluasi keputusan pada gateway GW-LV-DECISION dan tidak memerlukan perubahan komponen UI baru di luar apa yang ditampilkan oleh panel review dan status permohonan yang sudah ada.)
- `NOTE_CHANGED:GW-LV-DECISION` `db.data`: ditangani (S1, S3)
- `NOTE_CHANGED:GW-LV-DECISION` `test.rule`: ditangani (S14)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S6, S7)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S9)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S17)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `state.transition`: tidak berlaku (Perubahan C9 hanya memetakan routing aliran proses dari 'Tinjau permintaan cuti' ke exclusive merge gateway (XOR) sebelum keputusan akhir. Transisi status domain permintaan cuti dari peninjauan oleh atasan langsung tidak berubah dalam state machine dasar (tetap berpindah ke disetujui atau ditolak sesuai evaluasi keputusan tunggal jika tanpa atasan berhalangan).)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `usecase.next`: tidak berlaku (Alur usecase Service.Review dan domain.Decide untuk tugas LV-002 'Tinjau permintaan cuti' sudah memproses peninjauan atasan dan meneruskannya ke pencatatan keputusan (LV-003/LV-004). Routing gateway XOR merge ini tidak memerlukan modifikasi use case tambahan untuk LV-002 itu sendiri.)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `test.flow`: tidak berlaku (Pengujian alur review atasan langsung (LV-002) menuju keputusan sudah dicakup oleh TestReviewRecordsTheBranchTask pada service_test.go dan pengujian handler terkait, sehingga perubahan routing XOR murni ini tidak memerlukan tes flow baru untuk C9 secara terpisah.)

## Asumsi

- Opsi penanda 'atasan berhalangan' dikirim sebagai boolean dalam payload pengajuan cuti pada tugas 'Ajukan permintaan cuti'.
- Skema basis data dan migrasi untuk menyimpan informasi pemilihan peninjau pengganti (pilih_atasan_pengganti, pilih_hrd, atasan pengganti) ditangani secara terpisah atau diperluas dalam migrasi berikutnya.
- Pelaksanaan tugas userTask peninjau pengganti (LV-032 dan LV-033) ditangani dalam perubahan C5 dan C6.
- Penghapusan cabang langsung C3 merefleksikan restrukturisasi diagram BPMN di mana keluaran 'Tinjau permintaan cuti' dialihkan ke gateway penggabungan (R3/GW-LV-HALANGAN-MERGE) sebelum menuju 'Catat cuti disetujui', bukan menghilangkan kemampuan atasan untuk menyetujui cuti.
- Penghapusan cabang langsung dari 'Tinjau permintaan cuti' ke 'Catat penolakan cuti' merupakan konsekuensi dari pengalihan alur menuju gateway merge [R3] (C9), sehingga aksi dan endpoint penolakan tetap ada dan tidak dihilangkan dari kode aplikasi.
- Atasan pengganti dipilih dari daftar karyawan yang memiliki peran manajer/atasan pada saat pengajuan.
- Pengguna dengan peran 'hrd' diidentifikasi melalui tabel employees dengan role='hrd'.
- Jika permohonan tidak ditinjau oleh peninjau pengganti (hanya atasan langsung), alur persetujuan berjalan tunggal seperti implementasi sebelumnya.
- Keputusan penolakan oleh salah satu peninjau pengganti langsung memfinalisasi status cuti menjadi Ditolak tanpa harus menunggu keputusan peninjau lainnya.
- Role HRD diidentifikasi menggunakan string 'hrd' di kolom role pada entitas employee.
- Pengguna demo untuk HRD ditambahkan melalui migrasi database lanjutan 000003.
- Jika atasan tidak berhalangan, permintaan cuti hanya membutuhkan satu peninjauan dari atasan langsung sebelum langsung dievaluasi pada gateway keputusan (GW-LV-DECISION).

## Risiko

- Jika kedua peninjau (atasan pengganti dan HRD) bertindak secara bersamaan, perlu dipastikan konkurensi (race condition) ditangani dengan locking transaksi agar evaluasi akhir konsisten.
- Apakah jika kedua peninjau pengganti (atasan pengganti dan HRD) dipilih, ada batas waktu atau urutan prioritas antara keduanya, atau murni paralel tanpa urutan tertentu?
- Bagaimana UI menangani permohonan cuti parsial jika peninjau pertama telah menyetujui tetapi peninjau kedua belum memutuskan? Apakah riwayat peninjauan sebelumnya perlu ditampilkan pada LeaveReviewPanel atau cukup menampilkan status permohonan 'Menunggu'?
- Apakah atasan langsung yang berhalangan tetap diizinkan meninjau permohonan jika ia kembali aktif sebelum peninjau pengganti memutuskan?
- Sinkronisasi urutan peninjauan antara Atasan Pengganti dan HRD pada pengujian integrasi Store/DB perlu memastikan race condition tidak terjadi saat keduanya menyetujui secara bersamaan.
- Pastikan mock data karyawan pada test fixture (seperti leavetest.Store) menyertakan akun berstatus role HRD agar pengujian HTTP dan Application Service tidak mengalami ErrNotFound atau ErrForbidden tak terduga.
- Jika batas waktu peninjauan oleh peninjau pengganti atau HRD tidak ditentukan dalam BPMN, permintaan cuti dapat tertahan lama dalam status SUBMITTED jika salah satu peninjau tidak merespon.
- Konkurensi saat dua peninjau pengganti (atasan pengganti dan HRD) memberikan ulasan secara bersamaan dapat menimbulkan race condition pada status permohonan jika tidak dilindungi transaction locking pada level database/store.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::NewRequestWithSubstitute`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestSubstituteValidationAndDecideRule`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestHRDReview`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 17 calls · 178608 tokens · 136 s
