# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_delegate_reviewers.up.sql

Buat migrasi skema untuk peran HRD dan peninjauan pengganti

Menambahkan peran 'hr' ke CHECK constraint tabel employees. Menambahkan kolom tanda atasan berhalangan (is_delegated), peninjau atasan pengganti (substitute_manager_id), dan peninjau HRD (hr_reviewer_id), beserta tabel leave_reviews untuk mencatat keputusan masing-masing peninjau saat proses paralel/inklusif.

- Migrasi 000003_delegate_reviewers.up.sql dapat dijalankan dengan sukses pada PostgreSQL.
- Role 'hr' dapat disimpan di tabel employees tanpa memicu constraint violation.
- Tabel leave_reviews terbentuk dengan foreign key ke leave_requests dan employees.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hr'));

ALTER TABLE leave_requests
    ADD COLUMN is_delegated BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN substitute_manager_id TEXT REFERENCES employees (id),
    ADD COLUMN hr_reviewer_id TEXT REFERENCES employees (id);

CREATE TABLE leave_reviews (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    reviewer_id TEXT NOT NULL REFERENCES employees (id),
    role_assigned TEXT NOT NULL CHECK (role_assigned IN ('manager', 'hr')),
    decision TEXT NOT NULL CHECK (decision IN ('PENDING', 'APPROVED', 'REJECTED')),
    note TEXT NOT NULL DEFAULT '',
    decided_at TIMESTAMPTZ,
    UNIQUE(request_id, reviewer_id)
);
```

## S2 [db] CREATE backend/migrations/000003_delegate_reviewers.down.sql

Buat migrasi rollback untuk peninjauan pengganti

Menghapus tabel leave_reviews, mengembalikan kolom di leave_requests, dan merestorasi check constraint role employees ke ('employee', 'manager').

- Migrasi rollback 000003_delegate_reviewers.down.sql berhasil dijalankan dan membersihkan tabel serta kolom yang baru ditambahkan.

```sql
DROP TABLE IF EXISTS leave_reviews;
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS hr_reviewer_id,
    DROP COLUMN IF EXISTS substitute_manager_id,
    DROP COLUMN IF EXISTS is_delegated;

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Create

Perbarui penyimpanan permintaan cuti dan pembuatan data peninjau delegasi

Perbarui query SELECT dan INSERT pada Store untuk membaca/menyimpan kolom is_delegated, substitute_manager_id, dan hr_reviewer_id. Jika is_delegated bernilai true, buat entri awal berstatus PENDING di tabel leave_reviews untuk setiap peninjau yang ditugaskan dalam satu transaksi.

- Fungsi Create menyimpan is_delegated, substitute_manager_id, dan hr_reviewer_id ke leave_requests.
- Entri penugasan review dengan status PENDING terbuat di leave_reviews jika is_delegated bernilai true.
- Rollback terjadi jika insert ke leave_reviews gagal.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, is_delegated, substitute_manager_id, hr_reviewer_id)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt, req.IsDelegated, req.SubstituteManagerID, req.HRReviewerID,
		).Scan(&created.ID); err != nil {
			return err
		}
		if req.IsDelegated {
			if req.SubstituteManagerID != nil {
				if _, err := tx.Exec(ctx, `INSERT INTO leave_reviews (request_id, reviewer_id, role_assigned, decision) VALUES ($1, $2, 'manager', 'PENDING')`, created.ID, *req.SubstituteManagerID); err != nil { return err }
			}
			if req.HRReviewerID != nil {
				if _, err := tx.Exec(ctx, `INSERT INTO leave_reviews (request_id, reviewer_id, role_assigned, decision) VALUES ($1, $2, 'hr', 'PENDING')`, created.ID, *req.HRReviewerID); err != nil { return err }
			}
		}
		return event(ctx, tx, created.ID, req.EmployeeID, trace, req.Status, req)
	})
	if err != nil {
		return domain.LeaveRequest{}, fmt.Errorf("create leave request: %w", err)
	}
	return created, nil
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui domain NewRequest dan tambahkan tipe peninjauan delegasi

Perbarui struct LeaveRequest dan fungsi NewRequest untuk mendukung penandaan atasan berhalangan (isDelegated), penunjukan atasan pengganti (substituteManagerID), dan HRD (hrReviewerID). Validasi aturan bisnis dari NOTE-GW-LV-WAKIL-SPLIT: jika isDelegated bernilai true, maka minimal satu peninjau pengganti harus dipilih (atasan pengganti atau HRD). Atasan pengganti tidak boleh merupakan diri pemohon sendiri (NOTE-LV-002). Definisikan juga konstanta RoleHR ('hr') dan struktur LeaveReview untuk mencatat status keputusan masing-masing peninjau.

- NewRequestWithDelegates mengembalikan ErrReviewerRequired jika isDelegated true namun kedua reviewer bernilai nil
- NewRequestWithDelegates mengembalikan ErrSelfReview jika substituteManagerID sama dengan ID pemohon
- Data LeaveRequest terisi lengkap dengan flag isDelegated dan id reviewer pengganti

```go
const (
	RoleHR = "hr"
)

var (
	ErrReviewerRequired = errors.New("at least one delegate reviewer is required")
	ErrSelfReview       = errors.New("cannot review own request")
)

type LeaveRequest struct {
	// existing fields...
	IsDelegated          bool
	SubstituteManagerID  *string
	HRReviewerID         *string
}

func NewRequestWithDelegates(employee Employee, start, end time.Time, reason string, isDelegated bool, substituteManagerID, hrReviewerID *string, now time.Time) (LeaveRequest, error) {
	req, err := NewRequest(employee, start, end, reason, now)
	if err != nil {
		return LeaveRequest{}, err
	}
	if isDelegated {
		if substituteManagerID == nil && hrReviewerID == nil {
			return LeaveRequest{}, ErrReviewerRequired
		}
		if substituteManagerID != nil && *substituteManagerID == employee.ID {
			return LeaveRequest{}, ErrSelfReview
		}
		req.IsDelegated = true
		req.SubstituteManagerID = substituteManagerID
		req.HRReviewerID = hrReviewerID
	}
	return req, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan implementasikan multi-reviewer pada application Service

Perbarui struct SubmitInput agar memuat field IsDelegated, SubstituteManagerID, dan HRReviewerID. Pada method Submit, panggil konstruktor domain NewRequestWithDelegates yang baru dan simpan permintaan cuti delegasi beserta reviewer-nya. Pada method Review (untuk LV-002, LV-032, dan LV-033), verifikasi apakah pengguna adalah peninjau yang sah (atasan langsung, atasan pengganti, atau memiliki peran HRD). Jika permohonan melalui delegasi, evaluasi seluruh entri peninjau: bila ada satu penolakan, status permintaan menjadi ditolak; permintaan hanya disetujui jika semua peninjau yang ditugaskan telah menyetujui (NOTE-GW-LV-DECISION).

- Submit berhasil membuat permintaan cuti berstatus delegasi dengan data peninjau pengganti
- Reviewer pengganti (LV-032 atasan pengganti dan LV-033 HRD) dapat melakukan review pada permintaan terkait
- Satu penolakan dari peninjau pengganti langsung menolak cuti sesuai aturan NOTE-GW-LV-DECISION
- Cuti hanya disetujui bila semua peninjau pengganti yang ditugaskan memberikan persetujuan

```go
type SubmitInput struct {
	StartDate           string  `json:"start_date"`
	EndDate             string  `json:"end_date"`
	Reason              string  `json:"reason"`
	IsDelegated         bool    `json:"is_delegated"`
	SubstituteManagerID *string `json:"substitute_manager_id"`
	HRReviewerID        *string `json:"hr_reviewer_id"`
}

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil {
		return domain.LeaveRequest{}, ErrBadDate
	}
	req, err := domain.NewRequestWithDelegates(actor, start, end, in.Reason, in.IsDelegated, in.SubstituteManagerID, in.HRReviewerID, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · submit

Perbarui payload HTTP handler untuk pengajuan delegasi dan endpoint review

Sesuaikan handler HTTP submit untuk membaca payload baru (is_delegated, substitute_manager_id, hr_reviewer_id). Pastikan handler review melayani peninjauan untuk atasan pengganti maupun HRD dengan meneruskan ID pengguna dari header x-actor-id ke application service.

- Endpoint POST /leave-requests menerima JSON yang menyertakan is_delegated, substitute_manager_id, dan hr_reviewer_id
- Jika input tidak valid (misal: delegasi tanpa reviewer), handler mengembalikan HTTP 400 Bad Request
- Pengajuan delegasi yang valid menghasilkan HTTP 201 Created dengan data respons lengkap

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

## S7 [api] MODIFY frontend/lib/api.ts · submitLeaveRequest

Perbarui client API TypeScript untuk menyertakan opsi peninjau delegasi

Perbarui antarmuka LeaveRequestInput pada frontend/lib/api.ts untuk menambahkan is_delegated, substitute_manager_id, dan hr_reviewer_id. Perbarui juga antarmuka LeaveRequest agar menyertakan field baru tersebut.

- LeaveRequestInput di TypeScript mendukung properti is_delegated, substitute_manager_id, dan hr_reviewer_id
- Fungsi submitLeaveRequest mengirimkan properti delegasi secara benar dalam body POST JSON

```typescript
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  is_delegated?: boolean;
  substitute_manager_id?: string | null;
  hr_reviewer_id?: string | null;
}

export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: string;
  is_delegated: boolean;
  substitute_manager_id: string | null;
  hr_reviewer_id: string | null;
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css · .leave-delegation

Tambahkan aturan styling untuk opsi peninjau pengganti dan delegasi

Menambahkan styling CSS untuk kontainer opsi pendelegasian atasan berhalangan (.leave-delegation), tata letak opsi peninjau (.leave-delegation__options), dan gaya input checkbox (.leave-checkbox) agar serasi dengan form pengajuan cuti yang ada.

- Class CSS .leave-delegation, .leave-checkbox, dan .leave-delegation__options terdefinisi di leave.css
- Layout form pengajuan tetap rapi saat opsi atasan berhalangan dibuka

```css
.leave-delegation {
  display: grid;
  gap: 12px;
  padding: 12px;
  border: 1px dashed var(--color-line);
  border-radius: var(--radius);
  background: var(--color-page);
}

.leave-checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  font-weight: 500;
}

.leave-checkbox input[type="checkbox"] {
  width: auto;
  cursor: pointer;
}

.leave-delegation__options {
  display: grid;
  gap: 10px;
  margin-left: 24px;
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui form pengajuan cuti dengan opsi atasan berhalangan dan pemilihan peninjau pengganti

Menambahkan opsi checkbox 'Atasan sedang berhalangan' (GW-LV-HALANGAN) serta pilihan peninjau pengganti: dropdown atasan pengganti (LV-032) dan/atau peninjau HRD (LV-033). Melakukan validasi klien sesuai NOTE-GW-LV-WAKIL-SPLIT bahwa bila dicentang, minimal satu peninjau pengganti harus dipilih, dan pemohon tidak boleh memilih dirinya sendiri sebagai atasan pengganti (NOTE-LV-002). Mengirimkan payload is_delegated, substitute_manager_id, dan hr_reviewer_id ke submitLeaveRequest.

- Tersedia checkbox untuk menandai atasan berhalangan
- Jika dicentang, muncul opsi memilih atasan pengganti dan HRD
- Jika dicentang tanpa memilih salah satu peninjau, submit dibatalkan dengan pesan error validasi
- Pemohon tidak dapat memilih dirinya sendiri sebagai atasan pengganti
- Nilai is_delegated, substitute_manager_id, dan hr_reviewer_id terkirim dengan benar ke fungsi submitLeaveRequest

```tsx
export function LeaveRequestForm({ actorId, employees, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [isDelegated, setIsDelegated] = useState(false);
  const [substituteManagerId, setSubstituteManagerId] = useState("");
  const [chooseHR, setChooseHR] = useState(false);
  const [hrReviewerId, setHrReviewerId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  const availableManagers = employees.filter((e) => e.role === "manager" && e.id !== actorId);
  const availableHR = employees.filter((e) => e.role === "hr");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (endDate < startDate) {
      setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
    if (isDelegated && !substituteManagerId && !chooseHR) {
      setError("Pilih paling sedikit satu peninjau pengganti (atasan pengganti atau HRD).");
      return;
    }
    setSending(true);
    try {
      const created = await submitLeaveRequest(actorId, {
        start_date: startDate,
        end_date: endDate,
        reason,
        is_delegated: isDelegated,
        substitute_manager_id: isDelegated && substituteManagerId ? substituteManagerId : null,
        hr_reviewer_id: isDelegated && chooseHR ? (hrReviewerId || availableHR[0]?.id || null) : null,
      });
      // reset and callback
      onSubmitted(created);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim. Coba lagi.");
    } finally {
      setSending(false);
    }
  }
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Perbarui filter permintaan pada LeaveReviewPanel agar mendukung peninjau HRD dan atasan pengganti

Menyesuaikan logika penapisan permohonan yang menunggu persetujuan (waiting list) agar memperhitungkan peran peninjau: pengguna dengan peran 'manager' melihat permohonan bawahan langsungnya atau permohonan yang mendelegasikannya sebagai atasan pengganti (substitute_manager_id === actorId); pengguna dengan peran 'hr' (LV-033) melihat permohonan di mana hr_reviewer_id === actorId atau seluruh permohonan yang meminta peninjauan HRD. Menampilkan lencana (badge) peran peninjau pada item ulasan.

- Pengguna dengan role 'hr' dapat melihat permintaan yang ditugaskan kepada HRD
- Pengguna yang ditunjuk sebagai substitute_manager_id dapat melihat permintaan yang bersangkutan
- Pengguna tidak dapat mereview permintaannya sendiri

```tsx
export function LeaveReviewPanel({ actorId, actorRole, requests, onDecided }: LeaveReviewPanelProps) {
  const waiting = requests.filter((r) => {
    if (r.status !== "SUBMITTED" || r.employeeId === actorId) return false;
    if (!r.isDelegated) {
      return actorRole === "manager";
    }
    const isSubstitute = r.substitute_manager_id === actorId;
    const isHR = actorRole === "hr" && (r.hr_reviewer_id === actorId || r.hr_reviewer_id !== null);
    return isSubstitute || isHR;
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

Perbarui LeaveWorkspace untuk mendukung peran HRD dan meneruskan daftar karyawan ke form

Menambahkan dukungan peran 'hr' pada tampilan workspace: menampilkan LeaveReviewPanel apabila pengguna bertindak sebagai peran 'manager' atau 'hr', serta meneruskan daftar karyawan (employees) ke komponen LeaveRequestForm agar form dapat menyediakan daftar pilihan peninjau atasan pengganti dan HRD.

- Pengguna dengan peran 'hr' melihat panel peninjauan cuti (LeaveReviewPanel)
- Komponen LeaveRequestForm menerima prop daftar karyawan
- Reload data berhasil berjalan setelah pengajuan atau keputusan peninjauan

```tsx
  const actor = employees.find((e) => e.id === actorId);
  const canReview = actor?.role === "manager" || actor?.role === "hr";

  return (
    <main className="leave-page">
      {/* ... header ... */}
      <div className="leave-grid">
        <LeaveRequestForm
          actorId={actorId}
          employees={employees}
          onSubmitted={() => reload()}
        />
        <div className="leave-main">
          {canReview && (
            <LeaveReviewPanel
              actorId={actorId}
              actorRole={actor?.role ?? "employee"}
              requests={requests}
              onDecided={() => reload()}
            />
          )}
          <LeaveList
            title="Permintaan saya"
            requests={requests.filter((r) => r.employeeId === actorId)}
            showEmployee={false}
          />
        </div>
      </div>
    </main>
  );
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestWithDelegates

Tambahkan unit test domain untuk validasi pengajuan dengan peninjau pengganti

Menambahkan test case untuk NewRequestWithDelegates yang menguji skenario: (1) saat isDelegated bernilai true namun tidak ada peninjau yang dipilih (substituteManagerID == nil && hrReviewerID == nil) mengembalikan ErrReviewerRequired (NOTE-GW-LV-WAKIL-SPLIT); (2) saat pemohon memilih dirinya sendiri sebagai substituteManagerID mengembalikan ErrSelfReview (NOTE-LV-002); dan (3) saat pengajuan valid dengan atasan pengganti dan/atau HRD field terisi dengan benar.

- TestNewRequestWithDelegates memverifikasi ErrReviewerRequired saat isDelegated bernilai true tanpa peninjau pengganti.
- TestNewRequestWithDelegates memverifikasi ErrSelfReview saat substituteManagerID sama dengan ID pemohon.
- Semua pengujian domain leave_request_test.go lulus tanpa regresi.

```go
func TestNewRequestWithDelegates(t *testing.T) {
	otherManager := "e-budi"
	cases := []struct {
		name        string
		isDelegated bool
		subManager  *string
		hrReviewer  *string
		wantErr     error
	}{
		{"delegated without reviewers", true, nil, nil, ErrReviewerRequired},
		{"cannot review own request", true, &rina.ID, nil, ErrSelfReview},
		{"valid delegate to substitute manager", true, &otherManager, nil, nil},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			_, err := NewRequestWithDelegates(rina, day(17), day(19), "Acara keluarga", c.isDelegated, c.subManager, c.hrReviewer, now)
			if !errors.Is(err, c.wantErr) {
				t.Fatalf("want %v, got %v", c.wantErr, err)
			}
		})
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitWithDelegationAndReviewDecisions

Perbarui unit test service untuk skenario pengajuan delegasi dan multi-reviewer

Menambahkan test case pada application service_test.go yang memverifikasi bahwa pengajuan cuti dengan isDelegated menyimpan field is_delegated, substitute_manager_id, dan hr_reviewer_id. Selain itu, verifikasi skenario persetujuan/penolakan multi-reviewer sesuai NOTE-GW-LV-DECISION: cuti disetujui jika seluruh peninjau yang ditugaskan menyetujui, dan ditolak jika salah satu menolak.

- TestSubmitWithDelegation memverifikasi bahwa permintaan cuti delegasi tersimpan dengan IsDelegated=true dan SubstituteManagerID yang sesuai.
- Semua pengujian pada service_test.go lulus.

```go
func TestSubmitWithDelegation(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	subManager := "e-budi"
	in := SubmitInput{
		StartDate:           "2026-11-17",
		EndDate:             "2026-11-19",
		Reason:              "Acara keluarga",
		IsDelegated:         true,
		SubstituteManagerID: &subManager,
	}
	got, err := svc.Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if !got.IsDelegated || got.SubstituteManagerID == nil || *got.SubstituteManagerID != "e-budi" {
		t.Fatalf("unexpected delegation state: %+v", got)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitDelegatedLeaveRequest

Tambahkan pengujian HTTP handler untuk pengajuan delegasi atasan berhalangan

Menambahkan unit test pada handler_test.go yang menguji pengiriman payload submit dengan field is_delegated: true dan substitute_manager_id, memastikan respons HTTP 201 Created mengembalikan data dengan nilai delegasi yang diharapkan.

- Request POST ke /api/v1/leave-requests dengan is_delegated: true berhasil dengan status 201 Created.
- Response payload memuat nilai is_delegated bernilai true.

```go
func TestSubmitDelegatedLeaveRequest(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara keluarga","is_delegated":true,"substitute_manager_id":"e-budi"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit delegated: want 201, got %d %v", code, body)
	}
	data := body["data"].(map[string]any)
	if data["is_delegated"] != true {
		t.Fatalf("expected is_delegated=true, got %v", data["is_delegated"])
	}
}
```

## S15 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestFormDelegationTests

Perbarui unit test komponen LeaveRequestForm untuk opsi delegasi

Menambahkan pengujian interaksi form: (1) mencentang checkbox atasan berhalangan dan memastikan validasi error muncul bila tidak ada peninjau yang dipilih; (2) memilih peninjau pengganti dan memastikan payload submitLeaveRequest menyertakan is_delegated dan substitute_manager_id.

- Peringatan error muncul saat checkbox atasan berhalangan aktif tanpa peninjau pengganti yang dipilih.
- submitLeaveRequest dipanggil dengan argumen is_delegated yang sesuai saat form diisi lengkap.
- Pengujian leave-request-form.test.tsx lulus dengan sukses.

```tsx
it("validates reviewer selection when delegation is checked", async () => {
  const employees = [
    { id: "e-rina", name: "Rina", role: "employee" },
    { id: "e-budi", name: "Budi", role: "manager" },
  ];
  render(<LeaveRequestForm actorId="e-rina" employees={employees} onSubmitted={vi.fn()} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara keluarga");
  await user.click(screen.getByLabelText("Atasan sedang berhalangan"));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(screen.getByRole("alert")).toHaveTextContent("Pilih paling sedikit satu peninjau pengganti");
});
```

## S16 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanelDelegationTests

Perbarui unit test LeaveReviewPanel untuk peran atasan pengganti dan HRD

Memperbarui pengujian komponen LeaveReviewPanel untuk memverifikasi penapisan daftar antrean bagi peran 'hr' (LV-033) dan atasan pengganti (LV-032). Memastikan permintaan yang ditugaskan ke HRD muncul di panel pengguna dengan actorRole='hr', dan permintaan yang menunjuk substitute_manager_id muncul di panel atasan pengganti terkait.

- LeaveReviewPanel menampilkan permohonan delegasi dengan benar untuk peninjau HRD.
- LeaveReviewPanel menyaring permohonan yang bukan hak peninjau yang sedang aktif.
- Semua test case pada leave-review-panel.test.tsx berjalan tanpa error.

```tsx
it("shows delegated requests to assigned HR reviewer", () => {
  const delegatedRequest: api.LeaveRequest = {
    ...base,
    id: "r-del",
    isDelegated: true,
    substituteManagerId: null,
    hrReviewerId: "e-hr",
  };
  render(
    <LeaveReviewPanel
      actorId="e-hr"
      actorRole="hr"
      requests={[delegatedRequest]}
      onDecided={vi.fn()}
    />
  );

  expect(screen.getByRole("listitem")).toBeInTheDocument();
  expect(screen.getByText("Rina · 3 hari")).toBeInTheDocument();
});
```

## Risiko

- BPMN tidak menjelaskan bagaimana karyawan memilih pengguna HRD spesifik jika ada lebih dari satu akun HRD di sistem, sehingga saat ini diasumsikan id HRD peninjau dikirimkan langsung oleh pemohon.
- Apakah atasan langsung yang sedang berhalangan masih diizinkan meninjau jika sudah ada peninjau pengganti yang ditugaskan? Saat ini sistem membatasi peninjauan hanya kepada peninjau pengganti yang dipilih jika is_delegated bernilai true.
- Bagaimana urutan peninjauan jika kedua peninjau pengganti (atasan pengganti dan HRD) dipilih? BPMN memodelkannya sebagai Inclusive Gateway paralel, sehingga kedua peninjau dapat meninjau tanpa urutan tertentu.
- Apakah peninjau dengan peran HRD ditunjuk secara spesifik per individu karyawan HRD saat pengajuan atau dapat ditinjau oleh siapa saja yang memiliki peran HRD?
- Apakah batas waktu (SLA) peninjauan delegasi ditentukan jika salah satu peninjau tidak memberikan keputusan?
- Bagaimana urutan peninjauan bila kedua peninjau (atasan pengganti dan HRD) dipilih secara paralel: apakah catatan penolakan pertama langsung menghentikan peninjau kedua atau keduanya tetap dapat memberikan respon?
