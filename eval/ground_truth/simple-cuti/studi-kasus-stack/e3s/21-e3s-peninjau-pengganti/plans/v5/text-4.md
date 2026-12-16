# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_substitute_reviewers.up.sql

Buat migrasi skema untuk peran HRD dan peninjauan pengganti

Menambahkan peran 'hrd' pada kolom role tabel employees dengan memperbarui CHECK constraint employees_role_check. Menambahkan tabel leave_reviews untuk mencatat peninjau (atasan pengganti dan/atau HRD) dan keputusannya, serta memperbarui tabel leave_requests dengan flag manager_unavailable dan kolom substitute_manager_id.

- Migrasi 000003_substitute_reviewers.up.sql berhasil dieksekusi tanpa error.
- Constraint pada tabel employees mengizinkan penambahan role 'hrd'.
- Tabel leave_reviews terbuat dengan foreign key ke leave_requests dan employees, serta status PENDING, APPROVED, dan REJECTED.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN manager_unavailable BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN substitute_manager_id TEXT REFERENCES employees(id);

CREATE TABLE leave_reviews (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests(id) ON DELETE CASCADE,
    reviewer_role TEXT NOT NULL CHECK (reviewer_role IN ('substitute_manager', 'hrd')),
    reviewer_id TEXT REFERENCES employees(id),
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED')),
    review_note TEXT NOT NULL DEFAULT '',
    decided_at TIMESTAMPTZ,
    UNIQUE(request_id, reviewer_role)
);
```

## S2 [db] CREATE backend/migrations/000003_substitute_reviewers.down.sql

Buat script rollback migrasi skema peninjau pengganti

Menghapus tabel leave_reviews, mengembalikan tabel leave_requests ke kondisi semula, dan mengembalikan constraint role pada employees ke hanya employee dan manager.

- Script rollback 000003_substitute_reviewers.down.sql dapat dieksekusi dengan bersih dan mengembalikan struktur skema ke migrasi 000002.

```sql
DROP TABLE IF EXISTS leave_reviews;
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS substitute_manager_id,
    DROP COLUMN IF EXISTS manager_unavailable;
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui Store Create dan query leave requests untuk mendukung peninjau pengganti

Perbarui fungsi Create di Store untuk menyimpan kolom manager_unavailable dan substitute_manager_id pada leave_requests, serta membuat entri di tabel leave_reviews untuk peninjau pengganti (atasan pengganti dan/atau HRD) dalam satu transaksi. Perbarui selectRequest dan mapping untuk menyertakan data peninjau pengganti.

- Fungsi Create menyimpan nilai manager_unavailable dan substitute_manager_id ke tabel leave_requests.
- Jika terdapat peninjau pengganti pada req.Reviews, data disimpan ke tabel leave_reviews dengan status 'PENDING' dalam transaksi yang sama.
- Jika salah satu query gagal, seluruh transaksi di-rollback.

```go
if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, manager_unavailable, substitute_manager_id, created_at)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
RETURNING id::text`,
	req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.ManagerUnavailable, req.SubstituteManagerID, req.CreatedAt,
).Scan(&created.ID); err != nil {
	return err
}
for _, rev := range req.Reviews {
	if _, err := tx.Exec(ctx, `
INSERT INTO leave_reviews (request_id, reviewer_role, reviewer_id, status)
VALUES ($1::uuid, $2, $3, 'PENDING')`,
		created.ID, rev.Role, rev.ReviewerID,
	); err != nil {
		return err
	}
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui domain model LeaveRequest dan validasi NewRequest untuk peninjau pengganti

Tambahkan konstanta RoleHRD ('hrd'), peran peninjau ('substitute_manager', 'hrd'), status peninjau ('PENDING', 'APPROVED', 'REJECTED'), serta struct LeaveReview. Perbarui NewRequest untuk menerima parameter atasan berhalangan (managerUnavailable), ID atasan pengganti (substituteManagerID), dan pilihan HRD (selectHRD). Validasi bahwa jika managerUnavailable bernilai true, minimal salah satu dari atasan pengganti atau HRD harus dipilih (NOTE-GW-LV-WAKIL-SPLIT). Jika substitute_manager dipilih, pastikan substituteManagerID tidak kosong dan bukan pemohon itu sendiri (NOTE-LV-002, NOTE-LV-032). Perbarui fungsi Decide untuk mengevaluasi keputusan bila pengajuan menggunakan peninjau pengganti: status permohonan disetujui hanya jika seluruh peninjau menyetujui, dan ditolak jika salah satu menolak (NOTE-GW-LV-DECISION).

- Jika manager_unavailable bernilai true tetapi tidak ada peninjau pengganti (atasan pengganti maupun HRD) yang dipilih, NewRequest mengembalikan error.
- Jika substitute_manager dipilih dengan ID pemohon sendiri, NewRequest menolak dengan ErrForbidden.
- LeaveReview terisi sesuai opsi pengganti yang dipilih pemohon (substitute_manager, hrd, atau keduanya).

```go
const (
	RoleHRD = "hrd"
	ReviewerRoleSubstituteManager = "substitute_manager"
	ReviewerRoleHRD               = "hrd"
)

type LeaveReview struct {
	ID           int64     `json:"id,omitempty"`
	RequestID    string    `json:"requestId"`
	ReviewerRole string    `json:"reviewerRole"`
	ReviewerID   *string   `json:"reviewerId,omitempty"`
	Status       string    `json:"status"`
	ReviewNote   string    `json:"reviewNote"`
	DecidedAt    *time.Time `json:"decidedAt,omitempty"`
}

// NewRequest with substitute options
func NewRequest(employee Employee, start, end time.Time, reason string, managerUnavailable bool, substituteManagerID *string, selectHRD bool, now time.Time) (LeaveRequest, []LeaveReview, error) {
	if employee.Role != RoleEmployee {
		return LeaveRequest{}, nil, ErrForbidden
	}
	if end.Before(start) { return LeaveRequest{}, nil, ErrInvalidDates }
	if int(end.Sub(start).Hours()/24)+1 > MaxDays { return LeaveRequest{}, nil, ErrTooLong }
	if strings.TrimSpace(reason) == "" { return LeaveRequest{}, nil, ErrReasonRequired }
	var reviews []LeaveReview
	if managerUnavailable {
		if substituteManagerID == nil && !selectHRD {
			return LeaveRequest{}, nil, errors.New("at least one reviewer required")
		}
		if substituteManagerID != nil {
			if *substituteManagerID == employee.ID { return LeaveRequest{}, nil, ErrForbidden }
			reviews = append(reviews, LeaveReview{ReviewerRole: ReviewerRoleSubstituteManager, ReviewerID: substituteManagerID, Status: "PENDING"})
		}
		if selectHRD {
			reviews = append(reviews, LeaveReview{ReviewerRole: ReviewerRoleHRD, Status: "PENDING"})
		}
	}
	req := LeaveRequest{EmployeeID: employee.ID, EmployeeName: employee.Name, StartDate: start, EndDate: end, Days: int(end.Sub(start).Hours()/24)+1, Reason: reason, Status: StatusSubmitted, ManagerUnavailable: managerUnavailable, SubstituteManagerID: substituteManagerID, CreatedAt: now}
	return req, reviews, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput, Submit, dan Review di application Service

Perbarui SubmitInput untuk menyertakan field `ManagerUnavailable bool`, `SubstituteManagerID *string`, dan `SelectHRD bool`. Pada method Submit, oper field-field ini ke domain.NewRequest dan Store.Create. Pada method Review (LV-002, LV-032, LV-033), validasi otorisasi peninjau: jika permintaan diajukan dengan manager_unavailable, pastikan aktor adalah atasan pengganti yang ditugaskan (LV-032) atau ber-role 'hrd' (LV-033). Rekam hasil review ke leave_reviews dan hitung status akhir cuti pada leave_requests (semua peninjau harus approve agar status menjadi APPROVED, satu reject menjadikan status REJECTED).

- Submit menerima input managerUnavailable, substituteManagerId, dan selectHrd serta menyimpannya melalui Store.Create.
- Reviewer pengganti yang bukan atasan pengganti yang ditugaskan atau bukan ber-role 'hrd' ditolak saat meninjau.
- Keputusan akhir pengajuan cuti dengan peninjau pengganti berstatus APPROVED jika semua approve, dan REJECTED jika ada yang reject.

```go
type SubmitInput struct {
	StartDate           string  `json:"startDate"`
	EndDate             string  `json:"endDate"`
	Reason              string  `json:"reason"`
	ManagerUnavailable  bool    `json:"managerUnavailable"`
	SubstituteManagerID *string `json:"substituteManagerId,omitempty"`
	SelectHRD           bool    `json:"selectHrd"`
}

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil { return domain.LeaveRequest{}, ErrBadDate }
	req, reviews, err := domain.NewRequest(actor, start, end, in.Reason, in.ManagerUnavailable, in.SubstituteManagerID, in.SelectHRD, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	req.Reviews = reviews
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · submit

Perbarui HTTP handler submit dan review untuk mengakomodasi peninjauan pengganti

Perbarui decoding body pada handler `submit` untuk memproses input baru `managerUnavailable`, `substituteManagerId`, dan `selectHrd`. Pastikan respons serialisasi menyertakan detail peninjau pengganti dan status review. Pada penanganan review (approve/reject), teruskan konteks aktor yang mungkin memiliki role HRD atau atasan pengganti.

- Permintaan POST /leave-requests dengan JSON yang memuat managerUnavailable, substituteManagerId, dan selectHrd berhasil diproses.
- Payload respons memuat data request beserta status dan peninjau terkait.

```go
// Handler submit memetakan input JSON baru ke application.SubmitInput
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

Perbarui tipe LeaveRequestInput dan fungsi API frontend untuk pengajuan cuti

Perbarui tipe data `LeaveRequestInput` di `frontend/lib/api.ts` agar menyertakan `managerUnavailable?: boolean`, `substituteManagerId?: string`, dan `selectHrd?: boolean`. Perbarui interface `LeaveRequest` untuk menyertakan `managerUnavailable`, `substituteManagerId`, serta daftar `reviews?: LeaveReview[]`.

- Tipe LeaveRequestInput mendukung managerUnavailable, substituteManagerId, dan selectHrd.
- Tipe LeaveRequest mendukung kolom dan relasi peninjau pengganti.
- submitLeaveRequest mengirimkan seluruh atribut baru ke backend.

```tsx
export interface LeaveReview {
  id?: number;
  requestId: string;
  reviewerRole: 'substitute_manager' | 'hrd';
  reviewerId?: string;
  status: 'PENDING' | 'APPROVED' | 'REJECTED';
  reviewNote: string;
  decidedAt?: string;
}

export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  managerUnavailable?: boolean;
  substituteManagerId?: string;
  selectHrd?: boolean;
}

/** LV-001 Ajukan permintaan cuti dengan dukungan atasan berhalangan */
export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<LeaveRequest> {
  return api<LeaveRequest>("/leave-requests", actorId, { method: "POST", body: JSON.stringify(input) });
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css · .leave-form__checkbox

Tambahkan gaya visual untuk opsi peninjau pengganti pada form pengajuan cuti

Menambahkan kelas utilitas CSS (.leave-form__checkbox, .leave-form__substitute-group, dan .leave-review__tag) ke file frontend/features/leave/leave.css untuk menata elemen checkbox atasan berhalangan, pilihan opsi peninjau pengganti, serta label peninjau pada antarmuka peninjauan.

- Checkbox atasan berhalangan dan pilihan peninjau tertata rapi tanpa meluap dari batas form
- Elemen checkbox sejajar dengan teks labelnya

```css
.leave-form__checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
}

.leave-form__checkbox input[type="checkbox"] {
  width: auto;
  margin: 0;
  cursor: pointer;
}

.leave-form__substitute-group {
  display: grid;
  gap: 12px;
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
  border: 1px solid var(--color-line);
}

.leave-review__tag {
  display: inline-block;
  font-size: 0.75rem;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 4px;
  background: var(--color-line);
  color: var(--color-ink);
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui form pengajuan cuti untuk mendukung opsi atasan berhalangan dan pemilihan peninjau pengganti

Menambahkan properti `employees: Employee[]` pada `LeaveRequestFormProps` agar pemohon dapat memilih atasan pengganti. Menambahkan state `managerUnavailable`, `substituteManagerId`, dan `selectHrd`. Menambahkan validasi di klien sebelum submit: jika `managerUnavailable` dicentang, minimal salah satu opsi (atasan pengganti atau HRD) harus dipilih (NOTE-GW-LV-WAKIL-SPLIT), dan jika memilih atasan pengganti maka harus memilih manajer yang bukan dirinya sendiri. Meneruskan data tersebut ke fungsi `submitLeaveRequest`.

- Karyawan dapat mencentang 'Atasan sedang berhalangan'
- Ketika dicentang, opsi pemilihan atasan pengganti dan checkbox HRD ditampilkan
- Validasi error muncul jika atasan berhalangan dicentang namun tidak ada peninjau yang dipilih
- Pengajuan berhasil mengirimkan payload managerUnavailable, substituteManagerId, dan selectHrd

```tsx
export interface LeaveRequestFormProps {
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
  const [selectHrd, setSelectHrd] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  const managers = employees.filter((e) => e.role === "manager" && e.id !== actorId);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (endDate < startDate) {
      setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
    if (managerUnavailable && !selectHrd && !substituteManagerId) {
      setError("Pilih minimal satu peninjau pengganti: atasan pengganti atau HRD.");
      return;
    }
    setSending(true);
    try {
      const created = await submitLeaveRequest(actorId, {
        startDate,
        endDate,
        reason,
        managerUnavailable,
        substituteManagerId: managerUnavailable && substituteManagerId ? substituteManagerId : undefined,
        selectHrd: managerUnavailable ? selectHrd : undefined,
      });
      setStartDate("");
      setEndDate("");
      setReason("");
      setManagerUnavailable(false);
      setSubstituteManagerId("");
      setSelectHrd(false);
      onSubmitted(created);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim. Coba lagi.");
    } finally {
      setSending(false);
    }
  }
  // JSX menyertakan checkbox managerUnavailable dan dropdown managers serta checkbox HRD...
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Perbarui panel review permohonan cuti untuk mendukung atasan pengganti dan peran HRD

Perbarui filter permohonan yang menunggu keputusan di `LeaveReviewPanel`: jika aktor memiliki peran 'hrd', tampilkan permohonan berstatus SUBMITTED yang memiliki peninjauan peran HRD yang belum diputuskan (pending). Jika aktor adalah manager, tampilkan permohonan di mana aktor bertindak sebagai atasan reguler atau atasan pengganti yang ditugaskan (`substituteManagerId === actorId` atau reviewer review list). Tampilkan badge/penanda peran peninjau pada `ReviewItem`.

- Pengguna dengan peran HRD melihat pengajuan cuti yang meminta peninjauan HRD yang masih pending
- Atasan pengganti melihat pengajuan yang menugaskan dirinya saat atasan asli berhalangan
- Atasan reguler tidak melihat pengajuan jika karyawan memilih atasan berhalangan dan tidak menugaskan aktor tersebut
- Keputusan approve atau reject berhasil dikirim dan memperbarui daftar

```tsx
export interface LeaveReviewPanelProps {
  actorId: string;
  actorRole?: string;
  requests: LeaveRequest[];
  onDecided: (request: LeaveRequest) => void;
}

export function LeaveReviewPanel({ actorId, actorRole, requests, onDecided }: LeaveReviewPanelProps) {
  const waiting = requests.filter((r) => {
    if (r.status !== "SUBMITTED" || r.employeeId === actorId) return false;
    if (actorRole === "hrd") {
      return r.reviews?.some((rev) => rev.reviewerRole === "hrd" && rev.status === "PENDING");
    }
    if (r.managerUnavailable) {
      return r.substituteManagerId === actorId &&
        r.reviews?.some((rev) => rev.reviewerRole === "substitute_manager" && rev.status === "PENDING");
    }
    return true;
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

Perbarui LeaveWorkspace untuk mendukung peran HRD dan passing daftar karyawan ke form

Perbarui penentuan peran peninjau di `LeaveWorkspace` sehingga tidak hanya manager (`actor?.role === 'manager'`) tetapi juga peran HRD (`actor?.role === 'hrd'`) yang dapat melihat `LeaveReviewPanel`. Teruskan prop `employees` ke `LeaveRequestForm` dan `actorRole={actor?.role}` ke `LeaveReviewPanel`.

- Ketika memilih akun dengan peran HRD di dropdown aktor, LeaveReviewPanel muncul di workspace
- LeaveRequestForm menerima daftar karyawan sehingga dropdown atasan pengganti terisi data manajer
- Reload data terpanggil setelah form pengajuan disubmit atau keputusan dibuat

```tsx
  const actor = employees.find((e) => e.id === actorId);
  const canReview = actor?.role === "manager" || actor?.role === "hrd";

  return (
    <main className="leave-page">
      {/* ... header ... */}
      <div className="leave-grid">
        <div>
          {actor?.role === "employee" && (
            <LeaveRequestForm actorId={actorId} employees={employees} onSubmitted={reload} />
          )}
          {canReview && (
            <LeaveReviewPanel
              actorId={actorId}
              actorRole={actor?.role}
              requests={requests}
              onDecided={reload}
            />
          )}
        </div>
        <LeaveList
          title={canReview ? "Semua permintaan cuti" : "Permintaan saya"}
          requests={requests}
          showEmployee={canReview}
        />
      </div>
    </main>
  );
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestRejectsBadInput

Perbarui unit test NewRequest untuk mencakup validasi peninjau pengganti

Perbarui panggilan fungsi NewRequest di seluruh `leave_request_test.go` agar sesuai dengan signature baru: `NewRequest(employee, start, end, reason, managerUnavailable, substituteManagerID, selectHRD, now)`. Tambahkan skenario pengujian baru: 1) jika `managerUnavailable` true tetapi pemohon tidak memilih atasan pengganti dan tidak memilih HRD, maka fungsi harus mengembalikan error ('at least one reviewer required'); 2) jika `substituteManagerID` diisi dengan ID pemohon sendiri (`rina.ID`), harus mengembalikan `ErrForbidden`; 3) verifikasi pembuatan review list ketika atasan pengganti, HRD, atau keduanya dipilih.

- Semua pemanggilan NewRequest pada unit test domain mengoper 8 parameter baru.
- Kasus atasan berhalangan tanpa memilih peninjau pengganti menghasilkan error.
- Kasus memilih diri sendiri sebagai atasan pengganti mengembalikan ErrForbidden.
- Pengujian valid menghasilkan daftar peninjau (reviews) dengan peran substitute_manager dan/atau hrd.

```go
func TestNewRequestSubstituteOptions(t *testing.T) {
	subManager := "e-budi"
	// Manager unavailable but no reviewer selected
	_, _, err := NewRequest(rina, day(17), day(19), "Acara", true, nil, false, now)
	if err == nil {
		t.Fatal("want error for no reviewer selected, got nil")
	}
	// Substitute manager cannot be requester
	self := rina.ID
	_, _, err = NewRequest(rina, day(17), day(19), "Acara", true, &self, false, now)
	if !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	// Valid with both substitute manager and HRD
	req, revs, err := NewRequest(rina, day(17), day(19), "Acara", true, &subManager, true, now)
	if err != nil || len(revs) != 2 {
		t.Fatalf("unexpected result: err=%v, revs=%+v", err, revs)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · NewStore

Perbarui mock leavetest.Store untuk mendukung akun HRD dan mutasi review

Perbarui `NewStore()` pada `leavetest/store.go` agar menyertakan data pengujian pengguna dengan peran HRD (misal `e-siti` dengan nama 'Siti' dan `Role: domain.RoleHRD`). Tambahkan penanganan atau penyimpanan review pada struct `Store` bila diperlukan oleh service test.

- `leavetest.NewStore()` memuat pengguna 'e-siti' dengan peran 'hrd'.
- Mock Store kompatibel dengan interface Store yang digunakan di application layer.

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
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitStoresTheRequestWithItsTrace

Perbarui service unit test untuk menguji Submit dan Review dengan peninjau pengganti

Tambahkan unit test baru di `service_test.go` untuk menguji alur `Submit` dengan `ManagerUnavailable: true` beserta pemilihan atasan pengganti dan HRD. Tambahkan test untuk verifikasi peninjauan ganda (inclusive gateway merge): cuti hanya berstatus `APPROVED` jika semua peninjau yang ditugaskan menyetujui, dan langsung berstatus `REJECTED` jika salah satu peninjau menolak (NOTE-GW-LV-DECISION).

- `Submit` dengan flag `ManagerUnavailable` menyimpan daftar `Reviews` dengan benar.
- Evaluasi keputusan di application service menghasilkan status akhir `APPROVED` hanya jika semua peninjau menyetujui.

```go
func TestSubmitWithSubstituteManagerAndHRD(t *testing.T) {
	store := leavetest.NewStore()
	s := service(store)
	subManager := "e-budi"
	in := SubmitInput{
		StartDate: "2026-11-17",
		EndDate:   "2026-11-19",
		Reason:    "Acara keluarga",
		ManagerUnavailable:  true,
		SubstituteManagerID: &subManager,
		SelectHRD:           true,
	}
	got, err := s.Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if !got.ManagerUnavailable || len(got.Reviews) != 2 {
		t.Fatalf("expected 2 reviews, got: %+v", got.Reviews)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui HTTP handler test untuk menguji payload peninjau pengganti

Tambahkan test pada `handler_test.go` yang mengirimkan request `POST /api/v1/leave-requests` dengan payload berisi `managerUnavailable`, `substituteManagerId`, dan `selectHrd`. Pastikan respons mengembalikan status HTTP 201 Created dan JSON respons memuat data peninjau pengganti.

- Request POST pengajuan cuti dengan opsi peninjau pengganti sukses dengan status 201 Created.
- JSON output memuat `managerUnavailable: true` dan data review terkait.

```go
func TestSubmitWithSubstituteReviewersHTTP(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{
		"startDate":"2026-11-17",
		"endDate":"2026-11-19",
		"reason":"Acara keluarga",
		"managerUnavailable": true,
		"substituteManagerId": "e-budi",
		"selectHrd": true
	}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	data := body["data"].(map[string]any)
	if data["managerUnavailable"] != true {
		t.Fatalf("expected managerUnavailable true, got %v", data["managerUnavailable"])
	}
}
```

## S16 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · fill

Perbarui pengujian LeaveRequestForm untuk mendukung interaksi peninjau pengganti

Perbarui unit test komponen `LeaveRequestForm` agar meneruskan prop `employees`. Tambahkan pengujian yang memverifikasi: 1) jika checkbox atasan berhalangan dicentang namun tidak memilih atasan pengganti maupun HRD, form menolak submit dan memunculkan pesan validasi; 2) form berhasil men-submit data dengan `managerUnavailable: true`, `substituteManagerId`, dan `selectHrd: true` ketika diisi dengan benar.

- Test `LeaveRequestForm` lulus dengan passing prop `employees`.
- Peringatan validasi muncul jika checkbox atasan berhalangan aktif tanpa peninjau yang dipilih.
- Payload pengiriman memuat `managerUnavailable`, `substituteManagerId`, dan `selectHrd` saat opsi dipilih.

```tsx
const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "employee" },
  { id: "e-budi", name: "Budi", role: "manager" },
];

it("validates at least one substitute reviewer when manager is unavailable", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" employees={employees} onSubmitted={vi.fn()} />);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Cuti");
  await user.click(screen.getByLabelText(/atasan sedang berhalangan/i));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Pilih minimal satu peninjau pengganti");
  expect(submit).not.toHaveBeenCalled();
});
```

## S17 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui pengujian LeaveReviewPanel untuk peran HRD dan atasan pengganti

Perbarui unit test pada `leave-review-panel.test.tsx` untuk menguji: 1) Peninjau dengan peran `hrd` hanya melihat permintaan cuti berstatus SUBMITTED yang memiliki review berstatus PENDING untuk role 'hrd'; 2) Manajer pengganti melihat pengajuan di mana `substituteManagerId === actorId` dan review untuk atasan pengganti masih pending.

- Pengujian menampilkan daftar permohonan yang relevan untuk role 'hrd'.
- Pengujian memverifikasi atasan pengganti hanya melihat permohonan yang ditugaskan kepadanya.

```tsx
it("shows requests waiting for HRD review when actor is HRD", () => {
  const req: api.LeaveRequest = {
    ...base,
    managerUnavailable: true,
    reviews: [{ requestId: "r1", reviewerRole: "hrd", status: "PENDING", reviewNote: "" }],
  };
  render(<LeaveReviewPanel actorId="e-siti" actorRole="hrd" requests={[req]} onDecided={vi.fn()} />);
  expect(screen.getAllByRole("listitem")).toHaveLength(1);
});

it("hides HRD requests from substitute manager not assigned to them", () => {
  const req: api.LeaveRequest = {
    ...base,
    managerUnavailable: true,
    substituteManagerId: "e-other",
    reviews: [{ requestId: "r1", reviewerRole: "substitute_manager", reviewerId: "e-other", status: "PENDING", reviewNote: "" }],
  };
  render(<LeaveReviewPanel actorId="e-budi" actorRole="manager" requests={[req]} onDecided={vi.fn()} />);
  expect(screen.getByText("Tidak ada permintaan yang menunggu.")).toBeInTheDocument();
});
```

## Risiko

- BPMN tidak menjelaskan apakah HRD yang meninjau ditentukan secara spesifik (user ID tertentu) saat pengajuan atau semua user dengan peran HRD dapat mengklaim/menyetujui tugas peninjauan HRD (LV-033).
- BPMN tidak merinci apakah HRD yang meninjau (LV-033) spesifik pada seorang staf HRD tertentu yang dipilih saat submit atau siapa pun dari pengguna ber-role 'hrd' yang pertama merespons.
- Apakah peninjau (atasan pengganti dan HRD) dapat melihat catatan satu sama lain sebelum memberikan keputusan peninjauan?
- Apakah batas waktu (SLA) peninjauan bagi atasan pengganti dan HRD ditentukan jika salah satu pihak tidak memberikan respon?
