# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_delegate_reviews.up.sql

Buat migrasi skema untuk peran HRD dan peninjauan pengganti (delegasi)

Menambahkan nilai peran 'hr' ke CHECK constraint tabel employees. Menambahkan kolom pendukung di tabel leave_requests untuk menandai manajer berhalangan (is_delegate_request), id atasan pengganti (substitute_manager_id), dan flag apakah HRD dipilih (requires_hr_review). Membuat tabel baru 'leave_reviews' untuk mencatat keputusan independen dari masing-masing peninjau pengganti (LV-032 dan LV-033), serta foreign key dan constraint yang sesuai.

- Migrasi 000003_delegate_reviews.up.sql berhasil dieksekusi tanpa error.
- Role 'hr' valid untuk tabel employees.
- Tabel leave_reviews terbentuk dengan constraint yang valid.
- Kolom is_delegate_request, substitute_manager_id, dan requires_hr_review tersedia di leave_requests.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hr'));

ALTER TABLE leave_requests
    ADD COLUMN is_delegate_request BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN substitute_manager_id TEXT REFERENCES employees(id),
    ADD COLUMN requires_hr_review BOOLEAN NOT NULL DEFAULT FALSE;

CREATE TABLE leave_reviews (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests(id) ON DELETE CASCADE,
    reviewer_id TEXT NOT NULL REFERENCES employees(id),
    review_type TEXT NOT NULL CHECK (review_type IN ('MANAGER', 'SUBSTITUTE_MANAGER', 'HR')),
    decision TEXT NOT NULL CHECK (decision IN ('setujui', 'tolak')),
    review_note TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL
);
```

## S2 [db] CREATE backend/migrations/000003_delegate_reviews.down.sql

Buat migrasi rollback untuk delegasi peninjauan dan peran HRD

Menghapus tabel leave_reviews, mengembalikan kolom-kolom baru pada leave_requests, dan mengembalikan constraint role pada tabel employees.

- Migrasi rollback 000003_delegate_reviews.down.sql berhasil dijalankan dan skema kembali ke kondisi baseline.

```sql
DROP TABLE IF EXISTS leave_reviews;

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS is_delegate_request,
    DROP COLUMN IF EXISTS substitute_manager_id,
    DROP COLUMN IF EXISTS requires_hr_review;

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui Store untuk query dan insert data permohonan delegasi dan review

Memperbarui query selectRequest dan method Create untuk mendukung kolom is_delegate_request, substitute_manager_id, dan requires_hr_review. Menambahkan query dan method AddReview serta ListReviewsByRequest untuk mengambil data tinjauan peninjau pengganti/HRD.

- Store.Create menyimpan is_delegate_request, substitute_manager_id, dan requires_hr_review dengan benar.
- Store.AddReview berhasil menyimpan review ke tabel leave_reviews.
- Store.Get/List membaca field-field delegasi dan review baru tanpa kesalahan scan.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.is_delegate_request, COALESCE(r.substitute_manager_id, ''), r.requires_hr_review
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) AddReview(ctx context.Context, rev domain.Review) error {
	_, err := s.Pool.Exec(ctx, `
INSERT INTO leave_reviews (request_id, reviewer_id, review_type, decision, review_note, created_at)
VALUES ($1, $2, $3, $4, $5, $6)`,
		rev.RequestID, rev.ReviewerID, rev.ReviewType, rev.Decision, rev.ReviewNote, rev.CreatedAt)
	return err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui domain LeaveRequest, konstanta peran HRD, dan validasi permohonan delegasi

Tambahkan konstanta RoleHR ('hr'), serta field IsDelegateRequest, SubstituteManagerID, dan RequiresHRReview pada struct LeaveRequest. Buat struct Review untuk merepresentasikan entri review (LV-032 dan LV-033) dengan ReviewType ('MANAGER', 'SUBSTITUTE_MANAGER', 'HR'). Modifikasi NewRequest atau buat NewDelegateRequest untuk memvalidasi ketentuan GW-LV-HALANGAN dan GW-LV-WAKIL-SPLIT: jika atasan berhalangan, peninjau pengganti wajib dipilih (atasan pengganti, HRD, atau keduanya). Atasan pengganti tidak boleh sama dengan pemohon.

- RoleHR bernilai 'hr' terdefinisi.
- LeaveRequest memuat kolom IsDelegateRequest, SubstituteManagerID, dan RequiresHRReview.
- Jika IsDelegateRequest aktif, setidaknya salah satu dari SubstituteManagerID atau RequiresHRReview harus diisi/bernilai true, dan SubstituteManagerID tidak boleh sama dengan EmployeeID.

```go
const (
	RoleEmployee = "employee"
	RoleManager  = "manager"
	RoleHR       = "hr"
)

type Review struct {
	ID         int64     `json:"id"`
	RequestID  string    `json:"request_id"`
	ReviewerID string    `json:"reviewer_id"`
	ReviewType string    `json:"review_type"`
	Decision   Decision  `json:"decision"`
	ReviewNote string    `json:"review_note"`
	CreatedAt  time.Time `json:"created_at"`
}

type LeaveRequest struct {
	// existing fields...
	IsDelegateRequest    bool   `json:"is_delegate_request"`
	SubstituteManagerID  string `json:"substitute_manager_id,omitempty"`
	RequiresHRReview     bool   `json:"requires_hr_review"`
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui logic pengajuan dan tinjauan delegasi cuti pada application service

Perbarui SubmitInput pada application layer untuk menyertakan field IsDelegateRequest, SubstituteManagerID, dan RequiresHRReview. Perbarui method Submit agar memasukkan field ini ke entitas domain dan menyimpannya. Tambahkan implementasi atau perbarui Review (LV-002, LV-032, LV-033) dan GW-LV-DECISION: jika permintaan merupakan pengajuan delegasi, periksa apakah reviewer adalah atasan pengganti (LV-032) atau pengguna dengan RoleHR (LV-033). Simpan review ke Store.AddReview. Evaluasi keputusan akhir sesuai catatan NOTE-GW-LV-DECISION: jika ada satu penolakan, status permohonan langsung ditolak (StatusRejected). Jika semua peninjau yang disyaratkan (atasan pengganti dan/atau HRD) telah menyetujui, ubah status menjadi disetujui (StatusApproved).

- Pengguna HRD dapat melakukan review (LV-033) jika permohonan membutuhkan HR review.
- Atasan pengganti dapat melakukan review (LV-032) jika permohonan menunjuk atasan tersebut.
- Status berubah menjadi rejected jika salah satu peninjau menolak.
- Status berubah menjadi approved hanya jika semua peninjau yang diwajibkan telah menyetujui.

```go
type SubmitInput struct {
	StartDate           string `json:"start_date"`
	EndDate             string `json:"end_date"`
	Reason              string `json:"reason"`
	IsDelegateRequest   bool   `json:"is_delegate_request"`
	SubstituteManagerID string `json:"substitute_manager_id"`
	RequiresHRReview    bool   `json:"requires_hr_review"`
}

// Pada Review():
if req.IsDelegateRequest {
	revType := domain.RoleHR
	if reviewer.Role == domain.RoleManager {
		revType = "SUBSTITUTE_MANAGER"
	}
	rev := domain.Review{
		RequestID: req.ID, ReviewerID: reviewer.ID,
		ReviewType: revType, Decision: decision, ReviewNote: note, CreatedAt: s.Now(),
	}
	if err := s.Store.AddReview(ctx, rev); err != nil { return domain.LeaveRequest{}, err }
	// Hitung keputusan agregat berdasarkan ListReviewsByRequest...
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Perbarui HTTP handler submit dan review cuti

Sesuaikan handler submit untuk mengikat input baru dari SubmitInput (is_delegate_request, substitute_manager_id, requires_hr_review). Pastikan handler review melayani otorisasi baik bagi manajer, atasan pengganti, maupun role 'hr' sesuai aktor peninjau.

- POST /leave-requests menerima payload dengan is_delegate_request, substitute_manager_id, dan requires_hr_review.
- POST /leave-requests/:id/approve dan reject dapat dipanggil oleh role hr atau atasan pengganti.

```go
func (h Handler) submit(w http.ResponseWriter, r *http.Request) {
	var in application.SubmitInput
	if !decode(w, r, &in) {
		return
	}
	created, err := h.Service.Submit(r.Context(), actor(r), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusCreated, map[string]any{"data": created})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · LeaveRequestInput

Perbarui antarmuka LeaveRequestInput dan fungsi client API frontend

Tambahkan properti is_delegate_request, substitute_manager_id, dan requires_hr_review ke antarmuka LeaveRequestInput dan LeaveRequest pada file frontend/lib/api.ts agar selaras dengan skema database dan respon backend API.

- LeaveRequestInput mencakup field is_delegate_request, substitute_manager_id, dan requires_hr_review.
- Fungsi submitLeaveRequest dapat mengirim payload delegasi dengan benar.

```ts
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  is_delegate_request?: boolean;
  substitute_manager_id?: string;
  requires_hr_review?: boolean;
}

export interface LeaveRequest extends LeaveRequestInput {
  id: string;
  employee_id: string;
  employee_name: string;
  days: number;
  status: string;
  reviewer_id?: string;
  review_note?: string;
  created_at: string;
  decided_at?: string;
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css · .leave-form__delegates

Tambahkan class CSS untuk kontrol peninjau pengganti pada form permohonan cuti

Menambahkan styling CSS pada leave.css untuk fieldset dan checkbox/select peninjau pengganti (GW-LV-HALANGAN dan GW-LV-WAKIL-SPLIT). Meliputi container opsi delegasi (.leave-form__delegates), layout opsi peninjau pengganti, dan styling label checkbox agar selaras dengan desain form eksisting.

- Tersedia class CSS .leave-form__checkbox dan .leave-form__delegates di frontend/features/leave/leave.css
- Tampilan form input delegasi berbaris rapi di dalam form pengajuan cuti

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
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  background: var(--color-page);
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui LeaveRequestForm untuk mendukung pemilihan atasan berhalangan dan peninjau pengganti

Menambahkan props employees untuk memilih atasan pengganti dari daftar manajer selain pemohon. Menambahkan state isDelegateRequest (boolean), substituteManagerId (string), dan requiresHrReview (boolean). Memvalidasi aturan BPMN (GW-LV-WAKIL-SPLIT / NOTE-GW-LV-WAKIL-SPLIT): jika isDelegateRequest dicentang, paling sedikit satu peninjau pengganti harus dipilih (atasan pengganti atau HRD). Bila atasan pengganti dipilih, substituteManagerId wajib diisi dan tidak boleh sama dengan actorId. Mengirim payload baru (is_delegate_request, substitute_manager_id, requires_hr_review) ke fungsi submitLeaveRequest.

- Form menampilkan checkbox 'Atasan berhalangan'
- Ketika checkbox dicentang, muncul opsi atasan pengganti dan opsi verifikasi HRD
- Jika dicentang namun tidak ada peninjau pengganti yang dipilih, form menampilkan pesan validasi error
- Pemohon tidak dapat memilih dirinya sendiri sebagai atasan pengganti
- Payload submit berhasil menyertakan is_delegate_request, substitute_manager_id, dan requires_hr_review

```tsx
interface LeaveRequestFormProps {
  actorId: string;
  employees: Employee[];
  onSubmitted: (created: LeaveRequest) => void;
}

// Di dalam LeaveRequestForm:
const [isDelegate, setIsDelegate] = useState(false);
const [substituteManagerId, setSubstituteManagerId] = useState("");
const [requiresHr, setRequiresHr] = useState(false);

// Validasi pada submit:
if (isDelegate && !substituteManagerId && !requiresHr) {
  setError("Pilih paling sedikit satu peninjau pengganti: atasan pengganti atau HRD.");
  return;
}

await submitLeaveRequest(actorId, {
  start_date: startDate,
  end_date: endDate,
  reason,
  is_delegate_request: isDelegate,
  substitute_manager_id: isDelegate && substituteManagerId ? substituteManagerId : undefined,
  requires_hr_review: isDelegate && requiresHr,
});
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Perbarui LeaveReviewPanel untuk menyaring permintaan bagi atasan pengganti dan HRD

Menyesuaikan logika penyaringan permintaan yang menunggu keputusan aktor (actorId). Tambahkan prop currentRole (misalnya 'manager', 'hr', 'employee'). Sebuah permintaan berstatus 'SUBMITTED' ditampilkan pada panel tinjauan jika: (1) aktor adalah atasan reguler (bukan pengajuan delegasi dan bukan miliknya sendiri), ATAU (2) pengajuan delegasi di mana aktor ditunjuk sebagai atasan pengganti (substitute_manager_id === actorId), ATAU (3) pengajuan delegasi di mana peninjau HRD disyaratkan (requires_hr_review === true) dan peran aktor adalah 'hr'.

- Pengguna dengan peran 'hr' melihat permintaan cuti yang memerlukan tinjauan HRD (requires_hr_review = true)
- Atasan pengganti melihat permintaan delegasi yang mengarah pada dirinya (substitute_manager_id = actorId)
- Permintaan dari pemohon sendiri tidak pernah muncul di panel tinjauan pemohon
- Atasan biasa tidak melihat pengajuan delegasi kecuali mereka ditunjuk sebagai atasan pengganti

```tsx
interface LeaveReviewPanelProps {
  actorId: string;
  actorRole: string;
  requests: LeaveRequest[];
  onDecided: (decided: LeaveRequest) => void;
}

export function LeaveReviewPanel({ actorId, actorRole, requests, onDecided }: LeaveReviewPanelProps) {
  const waiting = requests.filter((r) => {
    if (r.status !== "SUBMITTED" || r.employee_id === actorId) return false;
    if (!r.is_delegate_request) {
      return actorRole === "manager";
    }
    const isSubstitute = r.substitute_manager_id === actorId;
    const isHrReviewer = r.requires_hr_review && actorRole === "hr";
    return isSubstitute || isHrReviewer;
  });

  return (
    <section className="leave-card" aria-labelledby="leave-review-title">
      <h2 id="leave-review-title">Menunggu keputusan Anda</h2>
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((request) => (
            <ReviewItem key={request.id} actorId={actorId} request={request} onDecided={onDecided} />
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Perbarui LeaveWorkspace untuk mendukung peran HRD dan passing props employees ke form serta panel review

Perbarui LeaveWorkspace untuk mendeteksi apakah aktor memiliki peran manajer atau HRD (isReviewer = actor?.role === 'manager' || actor?.role === 'hr'). Teruskan daftar karyawan (employees) ke LeaveRequestForm dan teruskan peran aktor ke LeaveReviewPanel sehingga komponen turunan dapat menentukan akses review dan opsi atasan pengganti dengan tepat.

- Aktor dengan peran 'hr' dapat melihat LeaveReviewPanel di antarmuka workspace
- Daftar karyawan berhasil dioper ke LeaveRequestForm untuk pemilihan atasan pengganti
- Status dan daftar permintaan ter-refresh setelah form diajukan atau keputusan diambil

```tsx
export function LeaveWorkspace() {
  // ... existing states ...
  const actor = employees.find((e) => e.id === actorId);
  const isReviewer = actor?.role === "manager" || actor?.role === "hr";

  return (
    <main className="leave-page">
      {/* ... header ... */}
      <div className="leave-grid">
        <LeaveRequestForm actorId={actorId} employees={employees} onSubmitted={reload} />
        <div className="leave-stack">
          {isReviewer && (
            <LeaveReviewPanel actorId={actorId} actorRole={actor?.role ?? ""} requests={requests} onDecided={reload} />
          )}
          <LeaveList title="Permintaan saya" requests={requests.filter((r) => r.employee_id === actorId)} showEmployee={false} />
        </div>
      </div>
    </main>
  );
}
```

## S12 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui test double Store untuk mendukung peran HRD dan peninjauan delegasi

Perbarui NewStore agar mengikutsertakan user HRD (misal 'e-sari' dengan RoleHR). Tambahkan slice Reviews pada struct Store, serta implementasikan method AddReview(ctx context.Context, rev domain.Review) error dan ListReviewsByRequest(ctx context.Context, requestID string) ([]domain.Review, error) agar test service dan handler dapat berjalan tanpa Postgres asli.

- Store NewStore() menyediakan setidaknya satu aktor berstatus RoleHR dan manajer alternatif.
- Store mengimplementasikan AddReview dan ListReviewsByRequest dengan benar tanpa error.

```go
func NewStore() *Store {
	return &Store{
		People: map[string]domain.Employee{
			"e-rina":  {ID: "e-rina", Name: "Rina", Role: domain.RoleEmployee},
			"e-dimas": {ID: "e-dimas", Name: "Dimas", Role: domain.RoleEmployee},
			"e-budi":  {ID: "e-budi", Name: "Budi", Role: domain.RoleManager},
			"e-agus":  {ID: "e-agus", Name: "Agus", Role: domain.RoleManager},
			"e-sari":  {ID: "e-sari", Name: "Sari", Role: domain.RoleHR},
		},
		Saved: map[string]domain.LeaveRequest{},
	}
}

func (s *Store) AddReview(_ context.Context, rev domain.Review) error {
	s.Reviews = append(s.Reviews, rev)
	return nil
}

func (s *Store) ListReviewsByRequest(_ context.Context, requestID string) ([]domain.Review, error) {
	out := []domain.Review{}
	for _, r := range s.Reviews {
		if r.RequestID == requestID {
			out = append(out, r)
		}
	}
	return out, nil
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Uji validasi pengajuan permohonan delegasi pada unit test domain

Tambahkan test case untuk validasi aturan delegasi: jika IsDelegateRequest bernilai true, pemohon tidak boleh memilih dirinya sendiri sebagai substitute_manager_id, dan wajib memilih sedikitnya satu peninjau pengganti (atasan pengganti atau HRD). Uji pula bahwa user dengan role HR tidak diizinkan submit permohonan cuti reguler bila role dibatasi.

- TestNewDelegateRequestValidation memverifikasi error ketika peninjau pengganti kosong.
- Test memverifikasi larangan pemohon menjadi atasan pengganti untuk dirinya sendiri.
- Pengajuan delegasi yang valid menginisialisasi flag IsDelegateRequest, SubstituteManagerID, dan RequiresHRReview.

```go
func TestNewDelegateRequestValidation(t *testing.T) {
	// Pengajuan delegasi tanpa memilih atasan pengganti maupun HRD harus gagal
	_, err := NewDelegateRequest(rina, day(17), day(19), "Acara", now, true, "", false)
	if !errors.Is(err, ErrInvalidDelegates) {
		t.Fatalf("want ErrInvalidDelegates, got %v", err)
	}

	// Atasan pengganti tidak boleh diri sendiri
	_, err = NewDelegateRequest(rina, day(17), day(19), "Acara", now, true, rina.ID, false)
	if !errors.Is(err, ErrSelfReviewForbidden) {
		t.Fatalf("want ErrSelfReviewForbidden, got %v", err)
	}

	// Valid pengajuan dengan atasan pengganti dan HRD
	req, err := NewDelegateRequest(rina, day(17), day(19), "Acara", now, true, "e-agus", true)
	if err != nil || !req.IsDelegateRequest || !req.RequiresHRReview || req.SubstituteManagerID != "e-agus" {
		t.Fatalf("unexpected delegate request: %+v, %v", req, err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Tambahkan pengujian service untuk skenario tinjauan pengganti dan keputusan agregat

Tambahkan unit test di application/service_test.go untuk menguji: (1) submit permohonan cuti dengan delegasi atasan berhalangan dan pilihan peninjau pengganti; (2) alur persetujuan bersama (join): jika membutuhkan atasan pengganti dan HRD, status tetap SUBMITTED sampai kedua peninjau menyetujui, dan baru berubah menjadi APPROVED saat keduanya menyetujui (GW-LV-DECISION / NOTE-GW-LV-DECISION); (3) alur penolakan tunggal: satu penolakan dari salah satu peninjau pengganti langsung mengubah status menjadi REJECTED.

- Permohonan delegasi yang membutuhkan atasan pengganti dan HRD tetap SUBMITTED setelah satu persetujuan.
- Status berubah menjadi APPROVED setelah kedua peninjau menyetujui.
- Satu penolakan dari peninjau mana pun menghasilkan status REJECTED.

```go
func TestDelegateReviewRequiresAllApprovals(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	ctx := context.Background()

	req, err := svc.Submit(ctx, "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara",
		IsDelegateRequest: true, SubstituteManagerID: "e-agus", RequiresHRReview: true,
	})
	if err != nil {
		t.Fatalf("submit delegate: %v", err)
	}

	// Review pertama oleh atasan pengganti (LV-032)
	first, err := svc.Review(ctx, "e-agus", req.ID, domain.DecisionApprove, "")
	if err != nil || first.Status != domain.StatusSubmitted {
		t.Fatalf("expected still SUBMITTED, got status %v, err %v", first.Status, err)
	}

	// Review kedua oleh HRD (LV-033) melengkapi persetujuan
	second, err := svc.Review(ctx, "e-sari", req.ID, domain.DecisionApprove, "")
	if err != nil || second.Status != domain.StatusApproved {
		t.Fatalf("expected APPROVED after both approve, got %v, err %v", second.Status, err)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui handler_test.go untuk pengujian endpoint submit delegasi dan review oleh HRD

Tambahkan test case pada handler_test.go untuk memverifikasi endpoint submit menerima payload JSON is_delegate_request, substitute_manager_id, dan requires_hr_review. Uji juga pemanggilan endpoint approve/reject oleh aktor peran HR ('e-sari') dan atasan pengganti ('e-agus').

- HTTP POST /api/v1/leave-requests berhasil membuat pengajuan dengan atribut delegasi.
- HTTP POST /api/v1/leave-requests/:id/approve berhasil dipanggil oleh aktor HRD ('e-sari').

```go
func TestSubmitDelegateThenReviewHR(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara","is_delegate_request":true,"requires_hr_review":true}`

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-sari", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("hr approve: %d %v", code, body)
	}
}
```

## S16 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Perbarui unit test LeaveRequestForm untuk pemilihan atasan berhalangan dan peninjau pengganti

Perbarui pengujian LeaveRequestForm agar menyuplai prop employees. Tambahkan skenario: (1) ketika checkbox 'Atasan sedang berhalangan' dicentang namun tidak ada peninjau yang dipilih, form menampilkan error validasi lokal; (2) ketika atasan pengganti dan/atau HRD dipilih, submitLeaveRequest dipanggil dengan payload is_delegate_request, substitute_manager_id, dan requires_hr_review yang sesuai.

- Form menampilkan pesan error jika opsi delegasi aktif namun belum ada peninjau pengganti yang dipilih.
- submitLeaveRequest menerima is_delegate_request dan requires_hr_review sesuai pilihan pengguna.

```tsx
it("validates delegate reviewer selection and submits delegate payload", async () => {
  const employees = [
    { id: "e-rina", name: "Rina", role: "employee" },
    { id: "e-budi", name: "Budi", role: "manager" },
    { id: "e-agus", name: "Agus", role: "manager" },
  ];
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue({ id: "r1" } as api.LeaveRequest);
  const user = userEvent.setup();

  render(<LeaveRequestForm actorId="e-rina" employees={employees} onSubmitted={vi.fn()} />);
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Cuti urgen");

  await user.click(screen.getByLabelText(/Atasan sedang berhalangan/i));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Pilih paling sedikit satu peninjau pengganti");

  await user.click(screen.getByLabelText(/Tinjau oleh HRD/i));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    is_delegate_request: true,
    requires_hr_review: true,
  }));
});
```

## S17 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui unit test LeaveReviewPanel untuk atasan pengganti dan HRD

Perbarui test suite LeaveReviewPanel untuk menyertakan prop actorRole. Tambahkan pengujian bahwa permohonan delegasi muncul pada panel aktor HRD (actorRole='hr') jika requires_hr_review bernilai true, dan muncul pada panel atasan pengganti jika substitute_manager_id cocok dengan actorId.

- Permohonan delegasi dengan requires_hr_review ditampilkan kepada aktor dengan peran 'hr'.
- Permohonan delegasi dengan substitute_manager_id hanya ditampilkan kepada atasan pengganti yang bersangkutan.
- Permohonan tidak ditampilkan kepada manajer yang tidak ditugaskan sebagai pengganti.

```tsx
it("shows delegate requests for designated substitute manager and HR", () => {
  const delegateReq: api.LeaveRequest = {
    ...base,
    id: "r-del",
    is_delegate_request: true,
    substitute_manager_id: "e-agus",
    requires_hr_review: true,
  };

  // Untuk HRD: harus muncul karena requires_hr_review = true
  const { rerender } = render(
    <LeaveReviewPanel actorId="e-sari" actorRole="hr" requests={[delegateReq]} onDecided={vi.fn()} />
  );
  expect(screen.getByText("Rina · 3 hari")).toBeInTheDocument();

  // Untuk atasan lain yang bukan pengganti dan bukan HR: tidak boleh muncul
  rerender(
    <LeaveReviewPanel actorId="e-other" actorRole="manager" requests={[delegateReq]} onDecided={vi.fn()} />
  );
  expect(screen.getByText("Tidak ada permintaan yang menunggu.")).toBeInTheDocument();
});
```

## Risiko

- Bagaimana jika peninjau pengganti menolak sebelum peninjau lain memberikan review: apakah proses langsung dihentikan atau tetap menunggu semua peninjau merespons?
- Apakah atasan pengganti yang dipilih harus memiliki role 'manager', atau karyawan non-manager dapat dipilih sebagai atasan pengganti?
- Bagaimana urutan peninjauan antara atasan pengganti (LV-032) dan HRD (LV-033) jika keduanya dipilih? Diasumsikan peninjauan bersifat asinkron/independen dan keputusan final dievaluasi saat kedua review masuk, atau saat review penolakan pertama terjadi.
- Bagaimana antarmuka menangani kasus saat kedua peninjau pengganti (atasan pengganti dan HRD) dipilih: apakah pada tampilan daftar permintaan perlu ditampilkan status persetujuan parsial dari peninjau yang sudah memutuskan sebelum keputusan agregat final diambil?
- Apakah pengguna dengan peran HRD diperbolehkan mengajukan cuti dan memilih HRD lain sebagai peninjau pengganti?
- BPMN tidak mendefinisikan batas waktu (timeout/escalation) jika salah satu peninjau pengganti tidak memberikan keputusan sama sekali pada skenario inclusive gateway gabungan (join).
- BPMN tidak merinci apakah catatan penolakan dari peninjau pertama ditampilkan ke pemohon saat keputusan akhir ditolak sebelum peninjau kedua sempat meninjau.
