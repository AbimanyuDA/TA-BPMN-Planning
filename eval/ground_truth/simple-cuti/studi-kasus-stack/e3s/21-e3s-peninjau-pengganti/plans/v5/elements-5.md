# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_delegate_reviews.up.sql

Buat migrasi skema untuk peran HRD dan peninjauan pengganti

Menambahkan peran 'hrd' ke batasan check tabel employees, menambahkan kolom penanda atasan berhalangan dan penugasan peninjau pengganti ke tabel leave_requests, serta membuat tabel leave_reviews untuk mencatat keputusan masing-masing peninjau (atasan pengganti dan/atau HRD).

- Migrasi 000003_delegate_reviews.up.sql dapat dieksekusi tanpa error
- Role 'hrd' valid untuk disimpan ke tabel employees
- Kolom manager_unavailable, substitute_manager_id, dan requires_hrd tersimpan di leave_requests
- Tabel leave_reviews terbentuk dengan foreign key dan unique constraint yang sesuai

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN manager_unavailable BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN substitute_manager_id TEXT REFERENCES employees (id),
    ADD COLUMN requires_hrd BOOLEAN NOT NULL DEFAULT FALSE;

CREATE TABLE leave_reviews (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id),
    reviewer_id TEXT NOT NULL REFERENCES employees (id),
    reviewer_role TEXT NOT NULL CHECK (reviewer_role IN ('substitute_manager', 'hrd')),
    status TEXT NOT NULL CHECK (status IN ('APPROVED', 'REJECTED')),
    note TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT uq_leave_review_req_role UNIQUE (request_id, reviewer_role)
);
```

## S2 [db] CREATE backend/migrations/000003_delegate_reviews.down.sql

Buat migrasi rollback untuk peninjauan pengganti dan peran HRD

Menghapus tabel leave_reviews, mengembalikan kolom-kolom baru di leave_requests, dan mengembalikan batasan CHECK peran employees ke 'employee' dan 'manager'.

- Migrasi 000003_delegate_reviews.down.sql dapat dieksekusi tanpa error setelah up migration dijalankan
- Struktur skema kembali ke kondisi migrasi 000002

```sql
DROP TABLE IF EXISTS leave_reviews;

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS manager_unavailable,
    DROP COLUMN IF EXISTS substitute_manager_id,
    DROP COLUMN IF EXISTS requires_hrd;

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store.Create

Perbarui Store.Create dan kueri selectRequest untuk mendukung peninjau pengganti

Modifikasi kueri penyimpanan Create di store.go untuk menyimpan flag manager_unavailable, substitute_manager_id, dan requires_hrd. Perbarui selectRequest agar menyertakan kolom-kolom delegasi baru, serta tambahkan method SaveReview dan kueri untuk membaca riwayat review dari leave_reviews guna mengevaluasi kondisi GW-LV-DECISION.

- Store.Create menyimpan atribut manager_unavailable, substitute_manager_id, dan requires_hrd ke basis data
- Store.SaveReview berhasil menyimpan ulasan dari atasan pengganti dan HRD
- Semua perubahan query tercover dan mengembalikan domain model yang sesuai

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.manager_unavailable, COALESCE(r.substitute_manager_id, ''), r.requires_hrd
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada Store.Create, sesuaikan INSERT query:
// INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, manager_unavailable, substitute_manager_id, requires_hrd)
// VALUES ($1, $2, $3, $4, $5, $6, $7, $8, NULLIF($9, ''), $10)

func (s Store) SaveReview(ctx context.Context, review domain.LeaveReview, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
INSERT INTO leave_reviews (request_id, reviewer_id, reviewer_role, status, note, created_at)
VALUES ($1, $2, $3, $4, $5, $6)`, review.RequestID, review.ReviewerID, review.ReviewerRole, review.Status, review.Note, review.CreatedAt)
		if err != nil {
			return fmt.Errorf("insert review: %w", err)
		}
		return event(ctx, tx, review.RequestID, review.ReviewerID, trace, review.Status, review)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui domain model LeaveRequest dan validasi NewRequest untuk peninjau pengganti

Menambahkan konstanta RoleHRD ('hrd'), tipe LeaveReview, error baru ErrReviewerRequired, serta memperluas struct LeaveRequest dengan field ManagerUnavailable, SubstituteManagerID, dan RequiresHRD. Memperbarui fungsi NewRequest agar menerima flag dan id peninjau pengganti, serta memvalidasi jika manager berhalangan (GW-LV-HALANGAN), minimal satu peninjau pengganti (atasan pengganti atau HRD) harus dipilih (GW-LV-WAKIL-SPLIT). Selain itu, tambahkan logika evaluasi DecideReview yang memeriksa akumulasi peninjauan (GW-LV-DECISION): jika ada review yang menolak (REJECTED), status akhir langsung REJECTED; jika semua review yang disyaratkan telah menyetujui (APPROVED), status akhir menjadi APPROVED.

- Pengajuan cuti saat manager_unavailable bernilai true tetapi substitute_manager_id kosong dan requires_hrd false akan ditolak dengan error ErrReviewerRequired.
- RoleHRD ('hrd') terdefinisi sebagai nilai role yang sah.
- Struct LeaveRequest memuat field penanda manager_unavailable, substitute_manager_id, dan requires_hrd.

```go
const (
	RoleHRD = "hrd"
)

var ErrReviewerRequired = errors.New("peninjau pengganti wajib dipilih jika atasan berhalangan")

type LeaveReview struct {
	RequestID    string
	ReviewerID   string
	ReviewerRole string
	Status       string
	Note         string
	CreatedAt    time.Time
}

type LeaveRequest struct {
	// ... existing fields ...
	ManagerUnavailable   bool
	SubstituteManagerID  string
	RequiresHRD          bool
	Reviews              []LeaveReview
}

func NewRequestWithDelegate(employee Employee, start, end time.Time, reason string, unavailable bool, substituteID string, requiresHRD bool, now time.Time) (LeaveRequest, error) {
	req, err := NewRequest(employee, start, end, reason, now)
	if err != nil {
		return LeaveRequest{}, err
	}
	if unavailable && substituteID == "" && !requiresHRD {
		return LeaveRequest{}, ErrReviewerRequired
	}
	req.ManagerUnavailable = unavailable
	req.SubstituteManagerID = substituteID
	req.RequiresHRD = requiresHRD
	return req, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui SubmitInput, Service.Submit, dan tambahkan ReviewDelegate pada Service

Menambahkan field ManagerUnavailable, SubstituteManagerID, dan RequiresHRD pada SubmitInput dan memanggil NewRequestWithDelegate di Service.Submit. Menambahkan method ReviewDelegate(ctx context.Context, actorID, requestID string, decision domain.Decision, note string) yang menangani LV-032 (Tinjau sebagai atasan pengganti) dan LV-033 (Tinjau oleh HRD). Memeriksa apakah aktor berhak meninjau sebagai atasan pengganti (actor.ID == req.SubstituteManagerID) atau HRD (actor.Role == RoleHRD), mencatat LeaveReview via Store.SaveReview, dan mengevaluasi status akhir cuti berdasarkan GW-LV-DECISION.

- Pengajuan cuti dengan peninjau pengganti menyimpan informasi delegasi dengan benar melalui Service.Submit.
- Service.ReviewDelegate menolak aktor yang bukan atasan pengganti yang ditugaskan maupun bukan HRD dengan domain.ErrForbidden.
- Keputusan review berhasil disimpan melalui Store.SaveReview dan status cuti diperbarui jika kriteria GW-LV-DECISION terpenuhi.

```go
type SubmitInput struct {
	StartDate           string `json:"start_date"`
	EndDate             string `json:"end_date"`
	Reason              string `json:"reason"`
	ManagerUnavailable  bool   `json:"manager_unavailable"`
	SubstituteManagerID string `json:"substitute_manager_id"`
	RequiresHRD         bool   `json:"requires_hrd"`
}

func (s Service) ReviewDelegate(ctx context.Context, actorID, requestID string, decision domain.Decision, note string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	var role string
	if req.SubstituteManagerID == actor.ID {
		role = "substitute_manager"
	} else if req.RequiresHRD && actor.Role == domain.RoleHRD {
		role = "hrd"
	} else {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	review := domain.LeaveReview{RequestID: requestID, ReviewerID: actor.ID, ReviewerRole: role, Status: string(decision), Note: note, CreatedAt: s.Now()}
	if err := s.Store.SaveReview(ctx, review, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.evaluateDecision(ctx, req, review)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Tambahkan route dan handler HTTP untuk peninjauan pengganti dan HRD

Menambahkan route POST /leave-requests/{id}/delegate-approve dan POST /leave-requests/{id}/delegate-reject pada method Register. Handler mengekstrak actorID melalui actor(r), memanggil Service.ReviewDelegate dengan keputusan yang sesuai (DecisionApprove atau DecisionReject), dan merespons dengan JSON hasil permintaan cuti terbaru atau error respons fail(w, r, err).

- POST /leave-requests/{id}/delegate-approve memanggil Service.ReviewDelegate dengan domain.DecisionApprove.
- POST /leave-requests/{id}/delegate-reject membaca payload JSON note dan memanggil Service.ReviewDelegate dengan domain.DecisionReject.
- Merespons status 200 OK dengan payload JSON { "data": <LeaveRequest> } jika berhasil, atau kode error yang relevan jika gagal.

```go
func (h Handler) Register(mux *http.ServeMux) {
	// ... existing routes ...
	mux.HandleFunc("POST /leave-requests/{id}/delegate-approve", h.delegateApprove)
	mux.HandleFunc("POST /leave-requests/{id}/delegate-reject", h.delegateReject)
}

func (h Handler) delegateApprove(w http.ResponseWriter, r *http.Request) {
	h.delegateReview(w, r, domain.DecisionApprove)
}

func (h Handler) delegateReject(w http.ResponseWriter, r *http.Request) {
	h.delegateReview(w, r, domain.DecisionReject)
}

func (h Handler) delegateReview(w http.ResponseWriter, r *http.Request, d domain.Decision) {
	id := r.PathValue("id")
	var in struct{ Note string `json:"note"` }
	if r.ContentLength > 0 && !decode(w, r, &in) {
		return
	}
	revised, err := h.Service.ReviewDelegate(r.Context(), actor(r), id, d, in.Note)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": revised})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · delegateReviewLeaveRequest

Perbarui interface LeaveRequest dan buat fungsi klien API untuk delegate review

Menambahkan tipe data manager_unavailable, substitute_manager_id, dan requires_hrd ke interface LeaveRequest. Menambahkan fungsi delegateApproveLeaveRequest dan delegateRejectLeaveRequest untuk melakukan pemanggilan POST ke endpoint /leave-requests/${id}/delegate-approve dan /leave-requests/${id}/delegate-reject.

- Fungsi delegateApproveLeaveRequest mengirimkan HTTP POST ke `/leave-requests/${id}/delegate-approve` dengan actorId pada header.
- Fungsi delegateRejectLeaveRequest mengirimkan HTTP POST ke `/leave-requests/${id}/delegate-reject` beserta body JSON yang memuat note.
- Tipe LeaveRequest di TypeScript memiliki properti opsional manager_unavailable, substitute_manager_id, dan requires_hrd.

```ts
export interface LeaveRequest {
  // ... existing fields ...
  manager_unavailable?: boolean;
  substitute_manager_id?: string;
  requires_hrd?: boolean;
}

/** LV-032 / LV-033 Tinjau sebagai atasan pengganti / HRD (approve branch) */
export function delegateApproveLeaveRequest(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/delegate-approve`, actorId, { method: "POST", body: "{}" });
}

/** LV-032 / LV-033 Tinjau sebagai atasan pengganti / HRD (reject branch) */
export function delegateRejectLeaveRequest(actorId: string, id: string, note: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/delegate-reject`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya CSS untuk kontrol peninjau pengganti dan checkbox berhalangan

Menambahkan styling CSS untuk elemen form peninjau pengganti (GW-LV-HALANGAN dan GW-LV-WAKIL-SPLIT), termasuk layout checkbox inline, fieldset opsi pengganti, dan label pendukung di dalam form pengajuan cuti serta badge/keterangan peran pengganti pada panel tinjauan.

- Checkbox atasan berhalangan tersusun rapi dengan label inline.
- Kontainer opsi peninjau pengganti memiliki latar dan border yang terintegrasi rapi dengan komponen .leave-card.

```css
.leave-form__checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
}

.leave-form__checkbox input[type="checkbox"] {
  width: auto;
}

.leave-form__delegates {
  display: grid;
  gap: 12px;
  padding: 12px;
  background: var(--color-page);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui LeaveRequestForm dengan opsi peninjau pengganti saat atasan berhalangan

Menambahkan state dan input kontrol untuk atasan berhalangan (managerUnavailable), pilihan atasan pengganti (substituteManagerId), dan pilihan review HRD (requiresHrd). Menampilkan daftar atasan yang tersedia (selain aktor sendiri) sebagai atasan pengganti yang diteruskan melalui props employees. Memvalidasi di client bahwa jika atasan berhalangan, minimal salah satu dari atasan pengganti atau HRD harus dipilih sebelum mengirimkan ke submitLeaveRequest.

- Terdapat checkbox 'Atasan sedang berhalangan' pada form pengajuan cuti.
- Saat dicentang, form menampilkan pilihan dropdown atasan pengganti dan checkbox HRD.
- Form menolak pengiriman dan menampilkan error bila atasan berhalangan dicentang namun tidak ada peninjau yang dipilih.

```tsx
interface LeaveRequestFormProps {
  actorId: string;
  employees: Employee[];
  onSubmitted: (request: LeaveRequest) => void;
}

// Di dalam LeaveRequestForm:
const [managerUnavailable, setManagerUnavailable] = useState(false);
const [substituteManagerId, setSubstituteManagerId] = useState("");
const [requiresHrd, setRequiresHrd] = useState(false);

// Di dalam submit:
if (managerUnavailable && !substituteManagerId && !requiresHrd) {
  setError("Pilih minimal satu peninjau pengganti (atasan pengganti atau HRD).");
  return;
}
const created = await submitLeaveRequest(actorId, {
  startDate,
  endDate,
  reason,
  managerUnavailable,
  substituteManagerId: managerUnavailable ? substituteManagerId : undefined,
  requiresHrd: managerUnavailable ? requiresHrd : false,
});
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Dukung persetujuan/penolakan oleh atasan pengganti dan HRD pada LeaveReviewPanel

Menyesuaikan LeaveReviewPanel dan ReviewItem agar mendukung tugas LV-032 (Tinjau sebagai atasan pengganti) dan LV-033 (Tinjau oleh HRD). Memeriksa peran aktor (jika aktor adalah substitute_manager_id atau memiliki role 'hrd' dengan requires_hrd true) dan memanggil fungsi klien delegateApproveLeaveRequest / delegateRejectLeaveRequest ketika meninjau permintaan pengganti.

- Atasan pengganti dapat menyetujui atau menolak permintaan cuti melalui delegateApproveLeaveRequest / delegateRejectLeaveRequest.
- Pengguna dengan peran HRD dapat menyetujui atau menolak cuti yang memerlukan tinjauan HRD.
- Panel menampilkan keterangan peninjau pengganti/HRD bila permintaan tersebut dialihkan.

```tsx
interface ReviewItemProps {
  actorId: string;
  actorRole?: string;
  request: LeaveRequest;
  onDecided: (request: LeaveRequest) => void;
}

async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "reject" && note.trim() === "") {
    setError("Tuliskan alasan penolakan.");
    return;
  }
  setBusy(true);
  try {
    const isDelegate = request.substitute_manager_id === actorId || (request.requires_hrd && actorRole === "hrd");
    const decided = isDelegate
      ? decision === "approve"
        ? await delegateApproveLeaveRequest(actorId, request.id)
        : await delegateRejectLeaveRequest(actorId, request.id, note)
      : decision === "approve"
        ? await approveLeaveRequest(actorId, request.id)
        : await rejectLeaveRequest(actorId, request.id, note);
    onDecided(decided);
  } catch (e) {
    setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan. Coba lagi.");
  } finally {
    setBusy(false);
  }
}
```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Perbarui LeaveWorkspace untuk meneruskan data karyawan dan peran HRD

Meneruskan daftar employees ke LeaveRequestForm dan meneruskan informasi peran aktor (termasuk role 'hrd' dan 'manager') ke LeaveReviewPanel. Memastikan panel tinjauan tampil tidak hanya untuk manager tetapi juga untuk akun berstatus HRD atau aktor yang ditunjuk sebagai pengganti.

- Aktor dengan role 'hrd' dapat melihat LeaveReviewPanel di /cuti.
- LeaveRequestForm menerima daftar karyawan sehingga karyawan dapat memilih atasan pengganti dari daftar.
- Daftar permintaan cuti dimuat ulang setelah pengajuan atau keputusan berhasil disimpan.

```tsx
const actor = employees.find((e) => e.id === actorId);
const isReviewer = actor?.role === "manager" || actor?.role === "hrd" || requests.some((r) => r.substitute_manager_id === actorId);

// Di dalam return JSX:
<LeaveRequestForm actorId={actorId} employees={employees} onSubmitted={reload} />
{isReviewer && (
  <LeaveReviewPanel actorId={actorId} actorRole={actor?.role} requests={requests} onDecided={reload} />
)}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestWithDelegate

Uji pembuatan permohonan dengan delegasi peninjau pengganti dan aturan validasi

Tambahkan unit test untuk NewRequestWithDelegate guna memastikan:
1. Ketika manager_unavailable bernilai true, namun substituteID kosong dan requiresHRD bernilai false, permohonan ditolak dengan ErrReviewerRequired (GW-LV-WAKIL-SPLIT).
2. Ketika manager_unavailable bernilai true dan memilih atasan pengganti atau HRD (atau keduanya), permohonan berhasil dibuat dengan nilai field peninjau yang sesuai.
3. Uji aturan GW-LV-DECISION pada evaluasi review: satu penolakan (REJECTED) langsung mengubah status menjadi REJECTED; persetujuan parsial menjaga status tetap menunggu; dan bila seluruh peninjau yang diwajibkan menyetujui (APPROVED), status akhir permohonan menjadi APPROVED.

- TestNewRequestWithDelegate gagal bila manager_unavailable true tanpa atasan pengganti maupun HRD.
- TestNewRequestWithDelegate lolos bila salah satu atau kedua opsi peninjau delegasi disertakan.
- Pengujian unit domain berhasil dijalankan dengan 'go test ./backend/internal/leave/domain/...'.

```go
func TestNewRequestWithDelegate(t *testing.T) {
	// GW-LV-WAKIL-SPLIT: Atasan berhalangan tapi tidak memilih pengganti
	_, err := NewRequestWithDelegate(rina, day(17), day(19), "Acara keluarga", true, "", false, now)
	if !errors.Is(err, ErrReviewerRequired) {
		t.Fatalf("want ErrReviewerRequired, got %v", err)
	}

	// Sukses jika memilih atasan pengganti dan HRD
	req, err := NewRequestWithDelegate(rina, day(17), day(19), "Acara keluarga", true, "e-budi", true, now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if !req.ManagerUnavailable || req.SubstituteManagerID != "e-budi" || !req.RequiresHRD {
		t.Fatalf("unexpected delegate fields: %+v", req)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestReviewDelegate

Uji usecase Service.Submit dan Service.ReviewDelegate untuk atasan pengganti dan HRD

Perbarui dan tambahkan pengujian pada service_test.go:
1. Tambahkan test case pada Service.Submit yang menyertakan field ManagerUnavailable, SubstituteManagerID, dan RequiresHRD.
2. Tambahkan TestReviewDelegate untuk menguji flow LV-032 (peninjauan oleh atasan pengganti) dan LV-033 (peninjauan oleh HRD).
3. Verifikasi otorisasi reviewer: jika aktor bukan atasan pengganti yang ditugaskan atau bukan peran HRD, pengujian harus memastikan kembalian ErrForbidden.
4. Verifikasi perubahan status permohonan berdasarkan aturan GW-LV-DECISION setelah peninjau pengganti/HRD menyimpan keputusannya.

- Aktor tanpa hak akses menerima domain.ErrForbidden saat memanggil ReviewDelegate.
- Keputusan approve bertahap dari peninjau pengganti dan HRD dievaluasi dengan benar hingga status akhir APPROVED.
- Satu penolakan dari peninjau pengganti atau HRD langsung mengubah status menjadi REJECTED.
- Pengujian berhasil lolos dengan 'go test ./backend/internal/leave/application/...'.

```go
func TestReviewDelegateBySubstituteAndHRD(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-hrd"] = domain.Employee{ID: "e-hrd", Name: "Dewi", Role: domain.RoleHRD}
	svc := service(store)

	req, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara",
		ManagerUnavailable: true, SubstituteManagerID: "e-budi", RequiresHRD: true,
	})
	if err != nil {
		t.Fatalf("submit: %v", err)
	}

	// LV-032: Review oleh atasan pengganti
	rev1, err := svc.ReviewDelegate(context.Background(), "e-budi", req.ID, domain.DecisionApprove, "")
	if err != nil || rev1.Status == domain.StatusApproved {
		t.Fatalf("expected pending second review, got status %v, err: %v", rev1.Status, err)
	}

	// LV-033: Review oleh HRD menyelesaikan persetujuan (GW-LV-DECISION)
	rev2, err := svc.ReviewDelegate(context.Background(), "e-hrd", req.ID, domain.DecisionApprove, "")
	if err != nil || rev2.Status != domain.StatusApproved {
		t.Fatalf("expected APPROVED, got %v, err: %v", rev2.Status, err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestDelegateApproveAndReject

Uji endpoint HTTP delegate-approve dan delegate-reject

Tambahkan pengujian HTTP handler untuk rute baru POST /leave-requests/{id}/delegate-approve dan POST /leave-requests/{id}/delegate-reject:
1. Memastikan delegasi approve mengembalikan status HTTP 200 dengan payload JSON data permohonan yang diperbarui.
2. Memastikan delegasi reject dengan alasan (note) mengembalikan HTTP 200 dan status REJECTED.
3. Memastikan permintaan dari aktor yang tidak berwenang menerima respon error yang sesuai (HTTP 403 Forbidden).

- Panggilan POST ke /leave-requests/{id}/delegate-approve berhasil dengan status HTTP 200.
- Panggilan POST ke /leave-requests/{id}/delegate-reject tanpa note (jika diwajibkan) atau oleh pihak tidak berwenang menghasilkan status HTTP yang tepat.
- Pengujian lolos dengan 'go test ./backend/internal/leave/adapter/http/...'.

```go
func TestDelegateApproveEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara","manager_unavailable":true,"substitute_manager_id":"e-budi"}`
	code, res := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, res)
	}
	id := res["data"].(map[string]any)["id"].(string)

	code, approveRes := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate-approve", "e-budi", `{}`)
	if code != http.StatusOK || approveRes["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("delegate-approve: %d %v", code, approveRes)
	}
}
```

## S15 [test] MODIFY frontend/lib/api.test.ts · delegateApproveLeaveRequest

Uji pemanggilan API delegateApproveLeaveRequest dan delegateRejectLeaveRequest

Tambahkan unit test di frontend/lib/api.test.ts untuk menguji:
1. Pemanggilan delegateApproveLeaveRequest mengirimkan request POST ke path /leave-requests/${id}/delegate-approve dengan header X-Actor-Id yang benar.
2. Pemanggilan delegateRejectLeaveRequest mengirimkan payload JSON berisi field note ke path /leave-requests/${id}/delegate-reject.
3. Penanganan error APIError saat endpoint delegasi mengembalikan status respons non-2xx.

- Test delegateApproveLeaveRequest memeriksa URL dan header X-Actor-Id.
- Test delegateRejectLeaveRequest memeriksa body JSON yang dikirimkan.
- Semua pengujian pada api.test.ts lolos dengan 'pnpm test api.test.ts'.

```typescript
describe("delegate leave reviews", () => {
  it("calls delegate-approve with actor header", async () => {
    const fetchMock = reply(200, { data: { id: "r1", status: "APPROVED" } });
    const res = await delegateApproveLeaveRequest("e-budi", "r1");

    expect(res).toEqual({ id: "r1", status: "APPROVED" });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/leave-requests/r1/delegate-approve");
    expect(init.method).toBe("POST");
    expect(init.headers["X-Actor-Id"]).toBe("e-budi");
  });

  it("calls delegate-reject with note", async () => {
    const fetchMock = reply(200, { data: { id: "r1", status: "REJECTED" } });
    await delegateRejectLeaveRequest("e-hrd", "r1", "Jadwal padat");

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/leave-requests/r1/delegate-reject");
    expect(JSON.parse(init.body as string)).toEqual({ note: "Jadwal padat" });
  });
});
```

## S16 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Uji form pengajuan cuti dengan opsi atasan berhalangan dan peninjau pengganti

Perbarui dan tambahkan pengujian pada leave-request-form.test.tsx:
1. Berikan mock list employees yang berisi rekan kerja, atasan, dan staf HRD ke LeaveRequestForm.
2. Uji kondisi ketika checkbox atasan berhalangan dicentang (GW-LV-HALANGAN), tetapi pengguna tidak memilih peninjau pengganti maupun HRD: tombol submit harus menampilkan pesan error validasi client (GW-LV-WAKIL-SPLIT) dan submitLeaveRequest tidak dipanggil.
3. Uji ketika atasan berhalangan dan memilih atasan pengganti atau checkbox HRD, permohonan dikirimkan ke API dengan field managerUnavailable, substituteManagerId, dan requiresHrd yang sesuai.

- Pesan error tampil ketika checkbox berhalangan aktif tanpa peninjau terpilih.
- API submitLeaveRequest dipanggil dengan payload delegasi ketika pilihan valid.
- Seluruh test pada leave-request-form.test.tsx lolos.

```typescript
it("requires a delegate reviewer if manager is unavailable", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" employees={[{ id: "e-budi", name: "Budi", role: "manager" }]} onSubmitted={vi.fn()} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara keluarga");
  await user.click(screen.getByLabelText("Atasan berhalangan"));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(screen.getByRole("alert")).toHaveTextContent("Pilih minimal satu peninjau pengganti (atasan pengganti atau HRD).");
  expect(submit).not.toHaveBeenCalled();
});
```

## S17 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Uji LeaveReviewPanel untuk tugas tinjauan atasan pengganti dan HRD

Perbarui dan tambahkan test case pada leave-review-panel.test.tsx:
1. Uji LV-032: Jika aktor ditugaskan sebagai substitute_manager_id pada permohonan yang menunggu, klik tombol 'Setujui' akan memanggil delegateApproveLeaveRequest dan tombol 'Tolak' memanggil delegateRejectLeaveRequest.
2. Uji LV-033: Jika aktor memiliki peran 'hrd' (actorRole="hrd") dan permohonan memiliki requires_hrd: true, panel peninjauan memanggil delegateApproveLeaveRequest atau delegateRejectLeaveRequest.
3. Uji bahwa penolakan pada review delegasi tetap mewajibkan pengisian catatan alasan penolakan.

- delegateApproveLeaveRequest terpanggil untuk aktor pengganti atau HRD.
- Validasi input catatan penolakan tetap berjalan sebelum delegateRejectLeaveRequest dipanggil.
- Pengujian pada leave-review-panel.test.tsx lolos seluruhnya.

```typescript
it("delegates approval when actor is the substitute manager", async () => {
  const delegateApprove = vi.spyOn(api, "delegateApproveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const req: api.LeaveRequest = { ...base, manager_unavailable: true, substitute_manager_id: "e-budi" };
  const onDecided = vi.fn();

  render(<LeaveReviewPanel actorId="e-budi" requests={[req]} onDecided={onDecided} />);
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(delegateApprove).toHaveBeenCalledWith("e-budi", "r1");
  expect(onDecided).toHaveBeenCalled();
});
```

## Risiko

- BPMN tidak mendefinisikan batasan apakah karyawan diizinkan memilih atasan pengganti yang sama dengan atasan langsungnya sendiri atau apakah ada hierarki manajer tertentu yang berhak dipilih sebagai atasan pengganti.
- BPMN tidak menspesifikasikan apakah atasan utama tetap dapat melakukan review jika manager_unavailable ditandai true saat pengajuan.
- BPMN tidak mengatur batas waktu bagi peninjau pengganti/HRD untuk memberikan keputusan sebelum permintaan kedaluwarsa atau ditarik.
- Apakah karyawan dengan peran HRD diperbolehkan mengajukan cuti dengan peninjau HRD lain jika atasannya berhalangan?
- BPMN tidak mendefinisikan batas waktu toleransi peninjauan bagi atasan pengganti maupun HRD apabila salah satu peninjau tidak merespons, sehingga permohonan cuti berpotensi menggantung dalam status menunggu.
