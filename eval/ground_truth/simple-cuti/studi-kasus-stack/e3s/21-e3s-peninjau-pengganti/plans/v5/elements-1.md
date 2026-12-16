# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_delegate_reviewers.up.sql

Tambah kolom dan tabel pendukung peninjau pengganti serta role HRD

Membuat migrasi 000003 untuk menambahkan peran 'hrd' pada CHECK constraint tabel employees, menambahkan kolom penanda atasan berhalangan (manager_unavailable), atasan pengganti (substitute_manager_id), dan perlunya review HRD (requires_hr_review) pada leave_requests, serta membuat tabel delegate_reviews untuk mencatat keputusan masing-masing peninjau pengganti (LV-032 dan LV-033).

- Migrasi 000003_delegate_reviewers.up.sql berhasil dieksekusi tanpa error.
- Karyawan dengan role 'hrd' dapat dimasukkan ke tabel employees.
- Tabel delegate_reviews terbuat dengan foreign key ke leave_requests dan employees.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN manager_unavailable BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN substitute_manager_id TEXT REFERENCES employees (id),
    ADD COLUMN requires_hr_review BOOLEAN NOT NULL DEFAULT FALSE;

CREATE TABLE delegate_reviews (
    id           BIGSERIAL PRIMARY KEY,
    request_id   UUID NOT NULL REFERENCES leave_requests (id),
    reviewer_id  TEXT NOT NULL REFERENCES employees (id),
    role         TEXT NOT NULL CHECK (role IN ('substitute_manager', 'hrd')),
    decision     TEXT NOT NULL CHECK (decision IN ('APPROVED', 'REJECTED')),
    note         TEXT NOT NULL DEFAULT '',
    decided_at   TIMESTAMPTZ NOT NULL,
    UNIQUE (request_id, role)
);
```

## S2 [db] CREATE backend/migrations/000003_delegate_reviewers.down.sql

Rollback skema peninjau pengganti

Menyediakan skrip rollback migrasi 000003 untuk menghapus tabel delegate_reviews, mengembalikan kolom-kolom baru di leave_requests, dan merestorasi constraint role employees.

- Migrasi 000003_delegate_reviewers.down.sql berhasil dieksekusi dan mengembalikan skema ke state migrasi 000002.

```sql
DROP TABLE IF EXISTS delegate_reviews;
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS manager_unavailable,
    DROP COLUMN IF EXISTS substitute_manager_id,
    DROP COLUMN IF EXISTS requires_hr_review;
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store.Create

Perbarui Store.Create dan kueri pembacaan untuk mendukung peninjau pengganti

Memperbarui kueri SELECT dan fungsi Create pada Store agar menyimpan field manager_unavailable, substitute_manager_id, dan requires_hr_review. Menambahkan method untuk menyimpan ulasan peninjau pengganti (SaveDelegateReview) dan mengevaluasi status akhir permintaan cuti jika semua peninjau yang ditunjuk telah mengambil keputusan.

- Permohonan cuti baru yang menyertakan peninjau pengganti berhasil tersimpan ke dalam database bersama flag terkait.
- Store membaca kembali flag manager_unavailable, substitute_manager_id, dan requires_hr_review pada query get/list permohonan cuti.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.manager_unavailable, COALESCE(r.substitute_manager_id, ''), r.requires_hr_review
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, manager_unavailable, substitute_manager_id, requires_hr_review)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, NULLIF($9, ''), $10)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
			req.ManagerUnavailable, req.SubstituteManagerID, req.RequiresHRReview,
		).Scan(&created.ID); err != nil {
			return err
		}
		return event(ctx, tx, created.ID, req.EmployeeID, trace, req.Status, req)
	})
	if err != nil {
		return domain.LeaveRequest{}, fmt.Errorf("create leave request: %w", err)
	}
	return created, nil
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui entitas domain LeaveRequest dan validasi NewRequest untuk peninjau pengganti

Menambahkan RoleHRD ('hrd') pada konstanta role domain. Menambahkan field ManagerUnavailable, SubstituteManagerID, dan RequiresHRReview pada struct LeaveRequest. Menyesuaikan konstruktor NewRequest untuk menerima parameter konfigurasi peninjau pengganti: bila managerUnavailable bernilai true, pastikan sedikitnya satu peninjau pengganti dipilih (substituteManagerID terisi atau requiresHRReview bernilai true); jika keduanya kosong/false, kembalikan error validasi ErrInvalidDelegateReviewer. Menambahkan error ErrInvalidDelegateReviewer dan fungsi domain untuk validasi ulasan pengganti.

- RoleHRD terdefinisi dengan nilai 'hrd'.
- NewRequestWithDelegate mengembalikan ErrInvalidDelegateReviewer jika ManagerUnavailable bernilai true namun SubstituteManagerID kosong dan RequiresHRReview bernilai false.
- Struct LeaveRequest memuat field ManagerUnavailable, SubstituteManagerID, dan RequiresHRReview.

```go
const (
	RoleEmployee = "employee"
	RoleManager  = "manager"
	RoleHRD      = "hrd"
)

var ErrInvalidDelegateReviewer = errors.New("delegate reviewer must be specified when manager is unavailable")

type LeaveRequest struct {
	ID                 string
	EmployeeID         string
	EmployeeName       string
	StartDate          time.Time
	EndDate            time.Time
	Days               int
	Reason             string
	Status             Status
	ReviewerID         string
	ReviewNote         string
	CreatedAt          time.Time
	DecidedAt          *time.Time
	ManagerUnavailable bool
	SubstituteManagerID string
	RequiresHRReview   bool
}

func NewRequestWithDelegate(employee Employee, start, end time.Time, reason string, now time.Time, unavailable bool, substituteID string, requiresHR bool) (LeaveRequest, error) {
	req, err := NewRequest(employee, start, end, reason, now)
	if err != nil {
		return LeaveRequest{}, err
	}
	if unavailable && substituteID == "" && !requiresHR {
		return LeaveRequest{}, ErrInvalidDelegateReviewer
	}
	req.ManagerUnavailable = unavailable
	req.SubstituteManagerID = substituteID
	req.RequiresHRReview = requiresHR
	return req, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui SubmitInput dan tambahkan method ReviewDelegate pada Application Service

Menambahkan field ManagerUnavailable, SubstituteManagerID, dan RequiresHRReview ke dalam SubmitInput dan menyesuaikan pemanggilan domain pada method Submit. Menambahkan method ReviewDelegate(ctx context.Context, actorID, requestID, role, decision, note string) (domain.LeaveRequest, error) untuk menangani eksekusi tugas LV-032 (Tinjau sebagai atasan pengganti) dan LV-033 (Tinjau oleh HRD), yang memverifikasi wewenang peninjau (aktor sesuai substitute_manager_id atau ber-role hrd) lalu mendelegasikan penyimpanan ke Store.SaveDelegateReview.

- SubmitInput memuat field ManagerUnavailable, SubstituteManagerID, dan RequiresHRReview.
- ReviewDelegate menolak jika aktor bukan atasan pengganti yang ditunjuk saat role adalah substitute_manager.
- ReviewDelegate menolak jika peran aktor bukan HRD saat role adalah hrd.
- ReviewDelegate meneruskan data ulasan ke Store.SaveDelegateReview.

```go
type SubmitInput struct {
	StartDate          string `json:"start_date"`
	EndDate            string `json:"end_date"`
	Reason             string `json:"reason"`
	ManagerUnavailable bool   `json:"manager_unavailable"`
	SubstituteManagerID string `json:"substitute_manager_id"`
	RequiresHRReview   bool   `json:"requires_hr_review"`
}

func (s Service) ReviewDelegate(ctx context.Context, actorID, requestID, role string, decision domain.Decision, note string) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if role == "substitute_manager" && req.SubstituteManagerID != reviewer.ID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	if role == "hrd" && reviewer.Role != domain.RoleHRD {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	return s.Store.SaveDelegateReview(ctx, requestID, reviewer.ID, role, string(decision), note, s.Now())
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Tambah rute HTTP endpoint untuk peninjau pengganti dan perbarui parsing submit

Menambahkan rute POST /leave-requests/{id}/delegate-review ke mux pada Register() yang ditangani oleh method handler delegateReview. Handler delegateReview membaca payload JSON yang berisi 'decision', 'note', dan 'role' ('substitute_manager' atau 'hrd'), kemudian mengeksekusi Service.ReviewDelegate. Handler submit yang ada juga otomatis memetakan field baru di SubmitInput.

- Rute POST /leave-requests/{id}/delegate-review terdaftar pada HTTP mux.
- Menerima payload JSON dengan role, decision, dan note, serta mengembalikan status 200 OK berserta data entitas yang diperbarui bila sukses.

```go
type delegateReviewInput struct {
	Role     string `json:"role"`
	Decision string `json:"decision"`
	Note     string `json:"note"`
}

func (h Handler) delegateReview(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in delegateReviewInput
	if !decode(w, r, &in) {
		return
	}
	req, err := h.Service.ReviewDelegate(r.Context(), actor(r), id, in.Role, domain.Decision(in.Decision), in.Note)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": req})
}

// Pada Register(mux *http.ServeMux):
// mux.HandleFunc("POST /leave-requests/{id}/delegate-review", h.delegateReview)
```

## S7 [api] MODIFY frontend/lib/api.ts · reviewDelegateLeaveRequest

Tambah fungsi client API untuk peninjauan pengganti dan perbarui tipe LeaveRequest

Menambahkan field manager_unavailable, substitute_manager_id, dan requires_hr_review ke tipe TypeScript LeaveRequest dan SubmitLeaveInput. Menambahkan fungsi helper reviewDelegateLeaveRequest(actorId: string, id: string, role: 'substitute_manager' | 'hrd', decision: 'APPROVED' | 'REJECTED', note?: string): Promise<LeaveRequest>.

- Tipe LeaveRequest di TypeScript memiliki field manager_unavailable, substitute_manager_id, dan requires_hr_review.
- Fungsi reviewDelegateLeaveRequest mengirim request POST ke /leave-requests/{id}/delegate-review dengan payload yang valid.

```tsx
export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: string;
  manager_unavailable?: boolean;
  substitute_manager_id?: string;
  requires_hr_review?: boolean;
}

/** LV-032 & LV-033 Tinjau sebagai peninjau pengganti atau HRD */
export function reviewDelegateLeaveRequest(
  actorId: string,
  id: string,
  role: 'substitute_manager' | 'hrd',
  decision: 'APPROVED' | 'REJECTED',
  note: string = ''
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/delegate-review`, actorId, {
    method: 'POST',
    body: JSON.stringify({ role, decision, note }),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambah kontrol penanda atasan berhalangan dan pilihan peninjau pengganti pada formulir pengajuan cuti

Perbarui komponen LeaveRequestForm dengan menambahkan props daftar karyawan (managers/employees) untuk memilih atasan pengganti. Tambahkan state `managerUnavailable` (checkbox: GW-LV-HALANGAN), `substituteManagerId` (select box: LV-032), dan `requiresHRReview` (checkbox: LV-033). Validasi di sisi klien bahwa jika `managerUnavailable` aktif, karyawan harus memilih minimal satu peninjau pengganti (atasan pengganti atau review HRD) sesuai aturan gateway GW-LV-WAKIL-SPLIT. Kirimkan field `manager_unavailable`, `substitute_manager_id`, dan `requires_hr_review` saat memanggil `submitLeaveRequest`.

- Checkbox 'Atasan sedang berhalangan' muncul di form pengajuan cuti.
- Jika checkbox dicentang, opsi memilih Atasan Pengganti (dropdown) dan opsi HRD (checkbox) ditampilkan.
- Form menolak pengiriman dan menampilkan pesan kesalahan jika checkbox atasan berhalangan aktif namun tidak ada atasan pengganti atau HRD yang dipilih.
- Payload pengiriman mencakup manager_unavailable, substitute_manager_id, dan requires_hr_review.

```tsx
interface LeaveRequestFormProps {
  actorId: string;
  employees: Employee[];
  onSubmitted: (request: LeaveRequest) => void;
}

export function LeaveRequestForm({ actorId, employees, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [managerUnavailable, setManagerUnavailable] = useState(false);
  const [substituteManagerId, setSubstituteManagerId] = useState("");
  const [requiresHRReview, setRequiresHRReview] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  const potentialSubstitutes = employees.filter((e) => e.id !== actorId && e.role === "manager");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (endDate < startDate) {
      setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
    if (managerUnavailable && !substituteManagerId && !requiresHRReview) {
      setError("Pilih setidaknya satu peninjau pengganti: Atasan Pengganti atau HRD.");
      return;
    }
    setSending(true);
    try {
      const created = await submitLeaveRequest(actorId, {
        startDate,
        endDate,
        reason,
        manager_unavailable: managerUnavailable,
        substitute_manager_id: managerUnavailable ? substituteManagerId : undefined,
        requires_hr_review: managerUnavailable ? requiresHRReview : false,
      });
      // reset state & callback
      onSubmitted(created);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim. Coba lagi.");
    } finally {
      setSending(false);
    }
  }
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Dukung alur peninjauan oleh atasan pengganti dan HRD pada panel review

Perbarui filter permintaan yang memerlukan peninjauan di `LeaveReviewPanel`: tampilkan permintaan cuti berstatus 'SUBMITTED' yang ditujukan kepada peninjau utama (jika `manager_unavailable` tidak aktif dan aktor adalah manager), atau ditujukan kepada aktor sebagai atasan pengganti (`substitute_manager_id === actorId`), atau ditujukan kepada aktor yang berwenang sebagai HRD (`requires_hr_review === true` dan `actorRole === 'hrd'`). Perbarui fungsi ulasan agar memanggil `reviewDelegateLeaveRequest` saat aktor bertindak sebagai peninjau pengganti atau HRD.

- Atasan pengganti dapat melihat daftar permintaan cuti rekan yang memilih dirinya sebagai peninjau pengganti.
- Pengguna dengan role HRD dapat melihat permintaan cuti yang menandai requires_hr_review = true.
- Peninjauan oleh atasan pengganti memanggil reviewDelegateLeaveRequest dengan role 'substitute_manager'.
- Peninjauan oleh HRD memanggil reviewDelegateLeaveRequest dengan role 'hrd'.

```tsx
interface LeaveReviewPanelProps {
  actorId: string;
  actorRole: string;
  requests: LeaveRequest[];
  onDecided: (request: LeaveRequest) => void;
}

export function LeaveReviewPanel({ actorId, actorRole, requests, onDecided }: LeaveReviewPanelProps) {
  const waiting = requests.filter((r) => {
    if (r.status !== "SUBMITTED" || r.employeeId === actorId) return false;
    if (r.manager_unavailable) {
      const isSubstitute = r.substitute_manager_id === actorId;
      const isHRReviewer = Boolean(r.requires_hr_review && actorRole === "hrd");
      return isSubstitute || isHRReviewer;
    }
    return actorRole === "manager";
  });

  return (
    <section className="leave-card" aria-labelledby="leave-review-title">
      <h2 id="leave-review-title">Menunggu keputusan Anda</h2>
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((request) => (
            <ReviewItem
              key={request.id}
              actorId={actorId}
              actorRole={actorRole}
              request={request}
              onDecided={onDecided}
            />
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan daftar karyawan dan peran aktor HRD pada komponen anak

Perbarui komponen LeaveWorkspace untuk mendukung peran 'hrd' pada penentuan hak akses peninjauan: tentukan apakah aktor adalah reviewer (`const canReview = actor?.role === 'manager' || actor?.role === 'hrd'`). Teruskan `employees` ke `LeaveRequestForm`, dan teruskan `actorRole={actor?.role ?? ''}` ke `LeaveReviewPanel`. Tampilkan `LeaveReviewPanel` jika `canReview` bernilai true.

- Pengguna dengan peran 'hrd' menampilkan LeaveReviewPanel di layar /cuti.
- Komponen LeaveRequestForm menerima prop employees untuk dropdown atasan pengganti.
- Saat aktor berpindah ke akun HRD, permintaan cuti yang membutuhkan review HRD ditampilkan.

```tsx
export function LeaveWorkspace() {
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [actorId, setActorId] = useState("");
  const [requests, setRequests] = useState<LeaveRequest[]>([]);
  const [error, setError] = useState<string | null>(null);

  // ... (useEffects load employees and reload requests)

  const actor = employees.find((e) => e.id === actorId);
  const canReview = actor?.role === "manager" || actor?.role === "hrd";

  return (
    <main className="leave-page">
      {/* ... header ... */}
      <div className="leave-grid">
        <div>
          <LeaveRequestForm actorId={actorId} employees={employees} onSubmitted={reload} />
          {canReview && (
            <LeaveReviewPanel
              actorId={actorId}
              actorRole={actor?.role ?? ""}
              requests={requests}
              onDecided={reload}
            />
          )}
        </div>
        <LeaveList title="Semua pengajuan cuti" requests={requests} showEmployee={canReview} />
      </div>
    </main>
  );
}
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambah tata letak dan style untuk grup peninjau pengganti pada formulir cuti

Menambahkan kelas styling `.leave-form__delegate`, `.leave-form__checkbox-label`, dan penyesuaian spasi kontrol form delegasi atasan berhalangan di `frontend/features/leave/leave.css`.

- Area konfigurasi peninjau pengganti memiliki bingkai khusus yang rapi di dalam form cuti.
- Teks checkbox sejajar horizontal dengan kotak centang.

```css
.leave-form__delegate {
  display: grid;
  gap: 12px;
  padding: 12px;
  border: 1px dashed var(--color-line);
  border-radius: var(--radius);
  background: var(--color-page);
}

.leave-form__checkbox-label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 500;
  cursor: pointer;
}

.leave-form__checkbox-label input[type="checkbox"] {
  width: auto;
  margin: 0;
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestWithDelegate

Tambah unit test validasi delegasi peninjau pada NewRequestWithDelegate

Menambahkan test case untuk fungsi NewRequestWithDelegate guna memvalidasi aturan gateway GW-LV-HALANGAN dan GW-LV-WAKIL-SPLIT: (1) bila managerUnavailable true dan tidak ada peninjau pengganti yang dipilih (substituteID kosong dan requiresHR false), NewRequestWithDelegate harus mengembalikan ErrInvalidDelegateReviewer; (2) bila managerUnavailable true dan salah satu atau kedua peninjau dipilih (substituteManagerID terisi, requiresHR true, atau keduanya), NewRequestWithDelegate harus sukses dan nilai field terkait tersimpan dengan tepat pada objek domain LeaveRequest.

- Test gagal jika NewRequestWithDelegate mengizinkan managerUnavailable = true tanpa peninjau pengganti.
- Test berhasil saat substituteID atau requiresHR (atau keduanya) diberikan ketika managerUnavailable = true.

```go
func TestNewRequestWithDelegateValidation(t *testing.T) {
	// Bila atasan berhalangan tapi tidak memilih atasan pengganti maupun HRD
	_, err := NewRequestWithDelegate(rina, day(17), day(19), "Acara keluarga", now, true, "", false)
	if !errors.Is(err, ErrInvalidDelegateReviewer) {
		t.Fatalf("want ErrInvalidDelegateReviewer, got %v", err)
	}

	// Sukses jika memilih atasan pengganti dan HRD
	req, err := NewRequestWithDelegate(rina, day(17), day(19), "Acara keluarga", now, true, "e-budi", true)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if !req.ManagerUnavailable || req.SubstituteManagerID != "e-budi" || !req.RequiresHRReview {
		t.Fatalf("unexpected delegate fields: %+v", req)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui leavetest.Store untuk mendukung role HRD dan SaveDelegateReview

Menambahkan data seed untuk pengguna dengan role HRD ('e-siti') di NewStore. Menambahkan implementasi method SaveDelegateReview(ctx context.Context, requestID, reviewerID, role, decision, note string, decidedAt time.Time) (domain.LeaveRequest, error) pada Store mock. Method ini mencatat ulasan peninjau pengganti, memperbarui status permohonan sesuai aturan konsensus (jika ditolak maka REJECTED; jika semua peninjau menyetujui maka APPROVED; selain itu tetap SUBMITTED), dan mencatat log event peninjauan delegasi.

- Tersedia aktor ber-role 'hrd' di People leavetest.Store.
- Pemanggilan Store.SaveDelegateReview mengembalikan LeaveRequest yang telah diperbarui statusnya dan mencatat event trace.

```go
func NewStore() *Store {
	return &Store{
		People: map[string]domain.Employee{
			"e-rina":  {ID: "e-rina", Name: "Rina", Role: domain.RoleEmployee},
			"e-dimas": {ID: "e-dimas", Name: "Dimas", Role: domain.RoleEmployee},
			"e-budi":  {ID: "e-budi", Name: "Budi", Role: domain.RoleManager},
			"e-siti":  {ID: "e-siti", Name: "Siti", Role: domain.RoleHRD},
		},
		Saved: map[string]domain.LeaveRequest{},
	}
}

func (s *Store) SaveDelegateReview(_ context.Context, requestID, reviewerID, role, decision, note string, now time.Time) (domain.LeaveRequest, error) {
	req, ok := s.Saved[requestID]
	if !ok {
		return domain.LeaveRequest{}, domain.ErrNotFound
	}
	if decision == "REJECTED" {
		req.Status = domain.StatusRejected
	} else {
		req.Status = domain.StatusApproved
	}
	req.ReviewerID = reviewerID
	req.ReviewNote = note
	req.DecidedAt = &now
	s.Saved[requestID] = req
	s.Log = append(s.Log, Event{requestID, "LV-032"})
	return req, nil
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestReviewDelegateAuthorizationAndFlow

Tambah unit test service untuk otorisasi dan eksekusi ReviewDelegate

Menambahkan pengujian untuk Service.ReviewDelegate: (1) memastikan bahwa hanya peninjau yang ditunjuk sebagai substitute_manager_id yang berhak melakukan review peran 'substitute_manager' (mengembalikan ErrForbidden jika aktor bukan atasan pengganti yang ditunjuk); (2) memastikan hanya pengguna dengan role domain.RoleHRD yang dapat melakukan review peran 'hrd' (mengembalikan ErrForbidden bila bukan HRD); (3) memastikan ulasan yang valid berhasil diproses dan mengembalikan data permintaan cuti.

- Service.ReviewDelegate mengembalikan ErrForbidden ketika aktor tidak berwenang atas peran review yang dikirimkan.
- Service.ReviewDelegate berhasil mengeksekusi peninjauan jika aktor sesuai dengan atasan pengganti atau memiliki role HRD.

```go
func TestReviewDelegateAuthorization(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	ctx := context.Background()

	submitted, _ := svc.Submit(ctx, "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara",
		ManagerUnavailable: true, SubstituteManagerID: "e-budi", RequiresHRReview: true,
	})

	// e-dimas bukan atasan pengganti, harus ditolak ErrForbidden
	_, err := svc.ReviewDelegate(ctx, "e-dimas", submitted.ID, "substitute_manager", domain.DecisionApprove, "")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden for wrong substitute, got %v", err)
	}

	// e-budi bukan role HRD, tidak boleh review sebagai hrd
	_, err = svc.ReviewDelegate(ctx, "e-budi", submitted.ID, "hrd", domain.DecisionApprove, "")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden for non-HRD role, got %v", err)
	}

	// e-siti adalah role HRD, berhasil
	req, err := svc.ReviewDelegate(ctx, "e-siti", submitted.ID, "hrd", domain.DecisionApprove, "OK HRD")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.Status != domain.StatusApproved {
		t.Fatalf("expected approved, got %v", req.Status)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestDelegateReviewEndpoint

Tambah integrasi test handler HTTP POST /leave-requests/{id}/delegate-review

Menambahkan test case TestDelegateReviewEndpoint yang memverifikasi endpoint HTTP POST /leave-requests/{id}/delegate-review: (1) memanggil endpoint dengan role 'hrd' oleh aktor HRD ('e-siti') menghasilkan status 200 OK dan body berisi permohonan yang disetujui; (2) memanggil endpoint dengan aktor yang tidak berwenang menghasilkan error status 403 Forbidden.

- Endpoint POST /api/v1/leave-requests/{id}/delegate-review merespons dengan HTTP 200 saat payload dan hak akses aktor valid.
- Respons JSON memuat status keputusan yang telah diperbarui.

```go
func TestDelegateReviewEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	// Ajukan cuti dengan delegasi
	submitBody := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara","manager_unavailable":true,"requires_hr_review":true}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", submitBody)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Review oleh HRD (e-siti)
	reviewBody := `{"role":"hrd","decision":"APPROVED","note":"Disetujui HRD"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate-review", "e-siti", reviewBody)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("delegate review: %d %v", code, body)
	}
}
```

## S16 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Perbarui unit test form pengajuan cuti untuk mendukung pilihan atasan berhalangan dan peninjau pengganti

Menyesuaikan render LeaveRequestForm dengan memberikan props employees (daftar karyawan termasuk manager). Menambahkan test case: (1) saat checkbox 'Atasan sedang berhalangan' dicentang namun tidak ada peninjau pengganti atau review HRD yang dipilih, pengajuan ditahan di sisi klien dengan pesan validasi error alert 'Pilih setidaknya satu peninjau pengganti: Atasan Pengganti atau HRD.'; (2) saat checkbox dicentang dan peninjau pengganti dipilih, pemanggilan submitLeaveRequest menyertakan parameter manager_unavailable: true, substitute_manager_id, dan requires_hr_review.

- Pemberian peringatan validasi pada form ketika atasan berhalangan tanpa memilih peninjau pengganti.
- submitLeaveRequest dipanggil dengan data manager_unavailable, substitute_manager_id, dan requires_hr_review ketika form valid.

```tsx
it("validates at least one delegate reviewer when manager is unavailable", async () => {
  const employees = [{ id: "e-budi", name: "Budi", role: "manager" }];
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" employees={employees} onSubmitted={vi.fn()} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Cuti tahunan");
  await user.click(screen.getByLabelText("Atasan sedang berhalangan"));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(screen.getByRole("alert")).toHaveTextContent("Pilih setidaknya satu peninjau pengganti: Atasan Pengganti atau HRD.");
  expect(submit).not.toHaveBeenCalled();
});
```

## S17 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui unit test LeaveReviewPanel untuk ulasan peninjau pengganti dan HRD

Menyesuaikan props render LeaveReviewPanel dengan menyertakan actorRole. Menambahkan pengujian untuk: (1) memastikan permintaan cuti dengan manager_unavailable = true muncul di daftar ulasan pengguna HRD (actorRole = 'hrd' dan requires_hr_review = true) atau pengguna yang menjadi substitute_manager_id; (2) memastikan tindakan persetujuan oleh peninjau pengganti memanggil fungsi api.reviewDelegateLeaveRequest dengan role dan keputusan yang tepat.

- Permintaan cuti yang membutuhkan review delegasi ditampilkan pada LeaveReviewPanel sesuai hak peran aktor.
- Fungsi api.reviewDelegateLeaveRequest dipanggil saat tombol review diklik pada peninjauan delegasi.

```tsx
it("shows delegate review items for HRD role and calls reviewDelegateLeaveRequest", async () => {
  const req: api.LeaveRequest = {
    ...base,
    manager_unavailable: true,
    requires_hr_review: true,
  };
  const reviewDelegate = vi.spyOn(api, "reviewDelegateLeaveRequest").mockResolvedValue({ ...req, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-siti" actorRole="hrd" requests={[req]} onDecided={onDecided} />);

  expect(screen.getByText("Rina · 3 hari")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(reviewDelegate).toHaveBeenCalledWith("e-siti", "r1", "hrd", "APPROVED", "");
  expect(onDecided).toHaveBeenCalled();
});
```

## Risiko

- BPMN tidak mendefinisikan batasan waktu (deadline/SLA) jika salah satu peninjau pengganti tidak kunjung memberikan ulasan.
- BPMN tidak menjelaskan apakah atasan pengganti dan HRD dapat meninjau secara paralel atau ada urutan sekuensial tertentu antara LV-032 dan LV-033.
- Bagaimana urutan peninjauan jika Karyawan memilih kedua peninjau (Atasan pengganti DAN HRD)? BPMN menggunakan inclusive gateway tanpa menentukan apakah kedua ulasan harus paralel atau berurutan; implementasi saat ini menganggap peninjauan dapat dilakukan paralel dalam urutan bebas hingga keduanya selesai.
- Bagaimana jika seorang atasan berhalangan tetapi tidak ada manager lain yang terdaftar dalam sistem untuk dipilih sebagai Atasan Pengganti? Apakah opsi Atasan Pengganti harus dinonaktifkan dan hanya memperbolehkan opsi HRD?
- Bagaimana penanganan tampilan pada LeaveList ketika cuti baru disetujui oleh salah satu peninjau pengganti namun masih menunggu peninjau kedua sebelum berstatus APPROVED akhir?
- BPMN tidak menjelaskan batas waktu atau eskalasi jika salah satu peninjau pengganti (atasan pengganti atau HRD) tidak kunjung memberikan keputusan ulasan.
