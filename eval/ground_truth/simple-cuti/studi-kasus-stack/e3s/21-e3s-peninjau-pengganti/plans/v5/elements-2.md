# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_delegate_reviews.up.sql

Buat migrasi skema untuk peninjau pengganti dan peninjauan multi-pihak

Menambahkan kolom dan tabel yang diperlukan untuk alur peninjauan pengganti. Memperluas check constraint tabel `employees.role` agar menyertakan role 'hrd'. Menambahkan kolom penanda apakah atasan berhalangan (`manager_unavailable`), kolom atasan pengganti yang dipilih (`delegate_manager_id`), dan penanda membutuhkan peninjauan HRD (`requires_hrd`). Membuat tabel `leave_reviews` untuk mencatat peninjauan per pihak (atasan pengganti atau HRD) dengan status ('APPROVED', 'REJECTED'), catatan peninjauan, dan timestamp penyelesaian, guna mendukung join gateway GW-LV-WAKIL-JOIN dan aturan GW-LV-DECISION.

- Migrasi 000003_delegate_reviews.up.sql dapat dijalankan tanpa error di postgres.
- Role 'hrd' valid pada tabel employees.
- leave_requests mendukung flag manager_unavailable, delegate_manager_id, dan requires_hrd.
- Tabel leave_reviews berhasil dibuat dengan foreign key ke leave_requests dan employees.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN manager_unavailable BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN delegate_manager_id TEXT REFERENCES employees (id),
    ADD COLUMN requires_hrd BOOLEAN NOT NULL DEFAULT FALSE;

CREATE TABLE leave_reviews (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id),
    reviewer_role TEXT NOT NULL CHECK (reviewer_role IN ('delegate_manager', 'hrd')),
    reviewer_id TEXT NOT NULL REFERENCES employees (id),
    status TEXT NOT NULL CHECK (status IN ('APPROVED', 'REJECTED')),
    review_note TEXT NOT NULL DEFAULT '',
    decided_at TIMESTAMPTZ NOT NULL,
    UNIQUE (request_id, reviewer_role)
);
```

## S2 [db] CREATE backend/migrations/000003_delegate_reviews.down.sql

Buat migrasi rollback untuk peninjau pengganti dan peninjauan multi-pihak

Menghapus tabel `leave_reviews`, menghapus kolom `manager_unavailable`, `delegate_manager_id`, `requires_hrd` dari `leave_requests`, dan mengembalikan check constraint role pada `employees`.

- Migrasi 000003_delegate_reviews.down.sql dapat dieksekusi dengan bersih dan mengembalikan skema ke status migrasi 000002.

```sql
DROP TABLE IF EXISTS leave_reviews;

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS requires_hrd,
    DROP COLUMN IF EXISTS delegate_manager_id,
    DROP COLUMN IF EXISTS manager_unavailable;

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Create

Perbarui Store.Create dan query untuk menyimpan data atasan berhalangan dan peninjau pengganti

Menyesuaikan query INSERT di method `Create` agar menyimpan nilai `manager_unavailable`, `delegate_manager_id`, dan `requires_hrd` yang dikirim dari domain. Sesuaikan juga konstanta `selectRequest` dan fungsi pemindaian baris (scan) untuk menyertakan field baru tersebut.

- Method Create menyimpan kolom manager_unavailable, delegate_manager_id, dan requires_hrd ke PostgreSQL.
- Jika delegate_manager_id kosong (string kosong), tersimpan sebagai NULL di database.
- Pemanggilan Create mengembalikan domain.LeaveRequest lengkap beserta ID yang di-generate.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, manager_unavailable, delegate_manager_id, requires_hrd)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, NULLIF($9, ''), $10)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
			req.ManagerUnavailable, req.DelegateManagerID, req.RequiresHRD,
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

## S4 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · SaveDecision

Tambahkan method penyimpanan keputusan peninjauan pengganti dan evaluasi agregasi keputusan

Menambahkan method `SaveDelegateDecision(ctx, reqID, review domain.LeaveReview, trace)` atau memperbarui `SaveDecision` untuk menyimpan data ke `leave_reviews`. Method memeriksa apakah semua peninjau yang diwajibkan telah menyelesaikan review. Sesuai aturan GW-LV-DECISION: jika satu menolak maka status permintaan menjadi REJECTED; jika semua peninjau yang diwajibkan telah menyetujui, update status permintaan di `leave_requests` menjadi APPROVED. Setiap keputusan peninjau juga mencatat entri audit event.

- Data review disimpan ke tabel leave_reviews dengan reviewer_role ('delegate_manager' atau 'hrd').
- Pencatatan event pada leave_events tetap dipanggil untuk setiap review yang masuk.
- Satu penolakan dari peninjau pengganti langsung menetapkan status akhir leave_requests menjadi REJECTED.
- Status leave_requests diperbarui ke APPROVED jika seluruh peninjau yang dibutuhkan telah menyetujui.

```go
func (s Store) SaveDelegateReview(ctx context.Context, review domain.LeaveReview, trace string) (domain.LeaveRequest, error) {
	var updated domain.LeaveRequest
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
INSERT INTO leave_reviews (request_id, reviewer_role, reviewer_id, status, review_note, decided_at)
VALUES ($1, $2, $3, $4, $5, $6)`,
			review.RequestID, review.ReviewerRole, review.ReviewerID, review.Status, review.ReviewNote, review.DecidedAt)
		if err != nil {
			return fmt.Errorf("insert leave review: %w", err)
		}
		// Log event review
		if err := event(ctx, tx, review.RequestID, review.ReviewerID, trace, review.Status, review); err != nil {
			return err
		}
		// Evaluasi status leave_requests berdasarkan semua review yang masuk...
		return nil
	})
	return updated, err
}
```

## S5 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · NewRequest

Perbarui entitas LeaveRequest dan validasi NewRequest untuk mendukung peninjau pengganti

Perbarui struct LeaveRequest dan buat struct LeaveReview beserta konstanta role baru (RoleHRD = "hrd", ReviewerRoleDelegate = "delegate_manager", ReviewerRoleHRD = "hrd"). Tambahkan field ManagerUnavailable (bool), DelegateManagerID (*string atau string), dan RequiresHRD (bool) ke struct LeaveRequest. Perbarui NewRequest (atau buat NewRequestWithDelegates) untuk memvalidasi aturan GW-LV-HALANGAN dan GW-LV-WAKIL-SPLIT: jika ManagerUnavailable bernilai true, maka minimal salah satu dari DelegateManagerID atau RequiresHRD harus dipilih. Jika tidak ada yang dipilih, kembalikan error validasi. Simpan nilai-nilai tersebut pada entitas yang di-return.

- LeaveRequest memiliki field ManagerUnavailable, DelegateManagerID, dan RequiresHRD.
- RoleHRD terdefinisi.
- Jika ManagerUnavailable bernilai true, validasi menolak pengajuan jika DelegateManagerID kosong dan RequiresHRD bernilai false.

```go
const (
	RoleHRD = "hrd"
	ReviewerRoleDelegate = "delegate_manager"
	ReviewerRoleHRD      = "hrd"
)

type LeaveReview struct {
	RequestID    string
	ReviewerRole string
	ReviewerID   string
	Status       Decision
	ReviewNote   string
	DecidedAt    time.Time
}

// Pada LeaveRequest tambahkan:
// ManagerUnavailable bool
// DelegateManagerID  string
// RequiresHRD        bool
```

## S6 [usecase] MODIFY backend/internal/leave/application/service.go · Submit

Perbarui SubmitInput dan method Submit di Service untuk menerima opsi atasan berhalangan

Tambahkan field ManagerUnavailable (bool), DelegateManagerID (string), dan RequiresHRD (bool) ke dalam SubmitInput. Pada method Submit, validasi input dan teruskan nilai-nilai tersebut saat membentuk domain.LeaveRequest sebelum memanggil Store.Create.

- SubmitInput memuat field manager_unavailable, delegate_manager_id, dan requires_hrd.
- Submit menyimpan request beserta opsi peninjau pengganti melalui Store.Create.

```go
type SubmitInput struct {
	StartDate          string `json:"start_date"`
	EndDate            string `json:"end_date"`
	Reason             string `json:"reason"`
	ManagerUnavailable bool   `json:"manager_unavailable"`
	DelegateManagerID  string `json:"delegate_manager_id"`
	RequiresHRD        bool   `json:"requires_hrd"`
}

// Pada Submit():
req, err := domain.NewRequest(actor, start, end, in.Reason, s.Now())
if err != nil {
	return domain.LeaveRequest{}, err
}
req.ManagerUnavailable = in.ManagerUnavailable
req.DelegateManagerID = in.DelegateManagerID
req.RequiresHRD = in.RequiresHRD
return s.Store.Create(ctx, req, domain.TraceSubmit)
```

## S7 [usecase] MODIFY backend/internal/leave/application/service.go · ReviewDelegate

Tambahkan method ReviewDelegate pada Service untuk menangani LV-032 dan LV-033

Tambahkan method ReviewDelegate(ctx context.Context, actorID, requestID string, decision domain.Decision, note string) (domain.LeaveRequest, error). Verifikasi identitas dan role peninjau: jika actor adalah atasan pengganti yang tercantum pada LeaveRequest (LV-032), reviewer_role bernilai 'delegate_manager'. Jika actor memiliki role 'hrd' dan request memerlukan HRD (LV-033), reviewer_role bernilai 'hrd'. Jika tidak berhak, kembalikan domain.ErrForbidden. Panggil Store.SaveDelegateReview untuk menyimpan review dan memperbarui status request sesuai agregasi keputusan GW-LV-DECISION.

- Hanya atasan pengganti yang ditunjuk atau user ber-role HRD (jika disyaratkan) yang dapat melakukan review delegate.
- Store.SaveDelegateReview dipanggil dengan domain.LeaveReview yang sesuai.
- Akses ditolak dengan ErrForbidden jika aktor bukan peninjau yang berwenang.

```go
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
	if req.ManagerUnavailable && req.DelegateManagerID == actor.ID {
		role = domain.ReviewerRoleDelegate
	} else if req.ManagerUnavailable && req.RequiresHRD && actor.Role == domain.RoleHRD {
		role = domain.ReviewerRoleHRD
	} else {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	review := domain.LeaveReview{
		RequestID:    requestID,
		ReviewerRole: role,
		ReviewerID:   actor.ID,
		Status:       decision,
		ReviewNote:   note,
		DecidedAt:    s.Now(),
	}
	return s.Store.SaveDelegateReview(ctx, review, decision.Trace())
}
```

## S8 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Register

Daftarkan endpoint review peninjau pengganti dan tangani request-nya

Perbarui Handler.Register untuk mendaftarkan route POST /leave-requests/{id}/delegate-approve dan POST /leave-requests/{id}/delegate-reject (atau tangani di method review/delegateReview). Tambahkan handler delegateApprove dan delegateReject yang mengekstrak ID, melakukan decoding body catatan jika ada, dan memanggil Service.ReviewDelegate.

- POST /leave-requests/{id}/delegate-approve memanggil Service.ReviewDelegate dengan domain.DecisionApprove.
- POST /leave-requests/{id}/delegate-reject memanggil Service.ReviewDelegate dengan domain.DecisionReject beserta catatan penolakan.
- Response mengembalikan HTTP 200 beserta data permintaan yang telah diperbarui.

```go
mux.HandleFunc("POST /leave-requests/{id}/delegate-approve", h.delegateApprove)
mux.HandleFunc("POST /leave-requests/{id}/delegate-reject", h.delegateReject)

func (h Handler) delegateApprove(w http.ResponseWriter, r *http.Request) {
	h.delegateReview(w, r, domain.DecisionApprove)
}
func (h Handler) delegateReject(w http.ResponseWriter, r *http.Request) {
	h.delegateReview(w, r, domain.DecisionReject)
}
func (h Handler) delegateReview(w http.ResponseWriter, r *http.Request, d domain.Decision) {
	id := r.PathValue("id")
	var body struct{ Note string `json:"note"` }
	if r.Body != nil && r.ContentLength > 0 && !decode(w, r, &body) { return }
	res, err := h.Service.ReviewDelegate(r.Context(), actor(r), id, d, body.Note)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S9 [api] MODIFY frontend/lib/api.ts · delegateReviewLeaveRequest

Tambahkan fungsi API client untuk peninjauan cuti oleh peninjau pengganti dan perbarui submitLeaveRequest

Perbarui tipe SubmitLeaveRequestInput pada frontend/lib/api.ts untuk menambahkan manager_unavailable, delegate_manager_id, dan requires_hrd. Tambahkan fungsi client `approveDelegateLeaveRequest(actorId: string, id: string): Promise<LeaveRequest>` dan `rejectDelegateLeaveRequest(actorId: string, id: string, note: string): Promise<LeaveRequest>` yang memanggil endpoint delegate-approve dan delegate-reject.

- Fungsi approveDelegateLeaveRequest memanggil POST /leave-requests/{id}/delegate-approve.
- Fungsi rejectDelegateLeaveRequest memanggil POST /leave-requests/{id}/delegate-reject dengan payload note.
- Interface request submission di frontend mencakup opsi peninjau pengganti.

```typescript
export function approveDelegateLeaveRequest(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/delegate-approve`, actorId, {
    method: "POST",
    body: "{}",
  });
}

export function rejectDelegateLeaveRequest(actorId: string, id: string, note: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/delegate-reject`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

## S10 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya styling untuk opsi atasan berhalangan dan peninjau pengganti pada formulir dan daftar

Menambahkan kelas CSS `.leave-form__checkbox`, `.leave-form__delegates`, `.leave-form__checkbox-label`, dan styling label role atau peninjau untuk mendukung kontrol opsi atasan berhalangan (GW-LV-HALANGAN) dan penunjukan peninjau pengganti (GW-LV-WAKIL-SPLIT). Menambahkan tata letak vertikal/horizontal yang rapi untuk checkbox dan dropdown atasan pengganti.

- Checkbox penanda atasan berhalangan dan pilihan peninjau pengganti memiliki spasi dan tata letak yang konsisten dengan elemen formulir lain.
- Komponen pendukung di dalam `.leave-form__delegates` terisolasi rapi dengan latar belakang dan batas yang serasi dengan desain tema.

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

.leave-form__delegates {
  display: grid;
  gap: 12px;
  padding: 12px;
  border: 1px dashed var(--color-line);
  border-radius: 6px;
  background: var(--color-page);
}
```

## S11 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui LeaveRequestForm untuk mendukung pemilihan atasan berhalangan dan peninjau pengganti

Menambahkan prop `employees: Employee[]` pada `LeaveRequestFormProps` agar karyawan dapat memilih atasan pengganti. Menambahkan state untuk `managerUnavailable` (boolean), `delegateManagerId` (string), dan `requiresHrd` (boolean). Pada penanganan submit, tambahkan validasi klien sesuai aturan GW-LV-WAKIL-SPLIT: jika `managerUnavailable` dicentang, pengguna wajib memilih atasan pengganti (delegateManagerId), HRD (requiresHrd), atau keduanya (minimal satu). Kirim field tersebut ke fungsi `submitLeaveRequest`.

- Formulir menampilkan checkbox 'Atasan sedang berhalangan'.
- Jika checkbox atasan berhalangan dicentang, opsi pemilihan atasan pengganti (dropdown manajer) dan opsi peninjauan HRD (checkbox) ditampilkan.
- Jika checkbox atasan berhalangan dicentang tetapi tidak ada peninjau yang dipilih, formulir menolak submit dengan pesan validasi.
- Pemanggilan `submitLeaveRequest` menyertakan `manager_unavailable`, `delegate_manager_id`, dan `requires_hrd` yang sesuai.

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
  const [delegateManagerId, setDelegateManagerId] = useState("");
  const [requiresHrd, setRequiresHrd] = useState(false);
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
    if (managerUnavailable && !delegateManagerId && !requiresHrd) {
      setError("Pilih peninjau pengganti: atasan pengganti, HRD, atau keduanya.");
      return;
    }
    setSending(true);
    try {
      const created = await submitLeaveRequest(actorId, {
        startDate,
        endDate,
        reason,
        manager_unavailable: managerUnavailable,
        delegate_manager_id: managerUnavailable ? delegateManagerId || undefined : undefined,
        requires_hrd: managerUnavailable ? requiresHrd : false,
      });
      // reset state & notify
      setStartDate("");
      setEndDate("");
      setReason("");
      setManagerUnavailable(false);
      setDelegateManagerId("");
      setRequiresHrd(false);
      onSubmitted(created);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim. Coba lagi.");
    } finally {
      setSending(false);
    }
  }
  // JSX menyertakan checkbox managerUnavailable dan sub-opsi delegateManagerId & requiresHrd...
```

## S12 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Perbarui LeaveReviewPanel dan ReviewItem untuk mendukung peninjauan pengganti oleh Atasan Pengganti dan HRD

Perbarui logika filter pada `LeaveReviewPanel` agar mencakup permintaan bagi peninjau delegasi/HRD: (1) manajer reguler jika `!r.managerUnavailable`, (2) atasan pengganti jika `r.managerUnavailable && r.delegateManagerId === actor.id` (LV-032), dan (3) peninjau HRD jika `r.managerUnavailable && r.requiresHrd && actor.role === 'hrd'` (LV-033). Pada `ReviewItem`, gunakan pemanggilan fungsi API `approveDelegateLeaveRequest` dan `rejectDelegateLeaveRequest` apabila peninjau bertindak sebagai peninjau pengganti (atasan pengganti atau HRD).

- Atasan pengganti yang ditunjuk melihat permintaan cuti bawahan pada daftar 'Menunggu keputusan Anda'.
- Pengguna dengan role HRD melihat permintaan cuti yang memerlukan peninjauan HRD pada daftar 'Menunggu keputusan Anda'.
- Peninjau reguler tidak melihat permintaan yang ditandai atasan berhalangan jika ia bukan delegate yang ditunjuk.
- Tombol setuju/tolak untuk peninjau pengganti memanggil API delegasi (`approveDelegateLeaveRequest` / `rejectDelegateLeaveRequest`).

```tsx
interface LeaveReviewPanelProps {
  actor: Employee;
  requests: LeaveRequest[];
  onDecided: (request: LeaveRequest) => void;
}

export function LeaveReviewPanel({ actor, requests, onDecided }: LeaveReviewPanelProps) {
  const waiting = requests.filter((r) => {
    if (r.status !== "SUBMITTED" || r.employeeId === actor.id) return false;
    if (!r.managerUnavailable && actor.role === "manager") return true;
    if (r.managerUnavailable) {
      const isDelegate = r.delegateManagerId === actor.id;
      const isHrdReviewer = r.requiresHrd && actor.role === "hrd";
      return isDelegate || isHrdReviewer;
    }
    return false;
  });

  return (
    <section className="leave-card" aria-labelledby="leave-review-title">
      <h2 id="leave-review-title">Menunggu keputusan Anda</h2>
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((request) => (
            <ReviewItem key={request.id} actor={actor} request={request} onDecided={onDecided} />
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S13 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Perbarui LeaveWorkspace untuk meneruskan data karyawan ke form dan mendukung role HRD

Memperbarui `LeaveWorkspace` agar prop `employees` diteruskan ke `LeaveRequestForm`. Memperbarui penentuan penampil review panel sehingga muncul untuk pengguna yang memiliki role `manager` atau `hrd`, serta meneruskan objek `actor` lengkap ke `LeaveReviewPanel`.

- Pengguna dengan role 'hrd' dapat melihat panel review cuti.
- Dropdown atasan pengganti pada formulir terisi daftar manajer aktif dari daftar karyawan.
- Daftar cuti otomatis diperbarui setelah pengajuan atau keputusan delegasi selesai.

```tsx
  const actor = employees.find((e) => e.id === actorId);
  const canReview = actor?.role === "manager" || actor?.role === "hrd";

  return (
    <main className="leave-page">
      {/* ... header ... */}
      <div className="leave-grid">
        <LeaveRequestForm actorId={actorId} employees={employees} onSubmitted={reload} />
        <div className="leave-stack">
          {canReview && actor && (
            <LeaveReviewPanel actor={actor} requests={requests} onDecided={reload} />
          )}
          <LeaveList
            title={canReview ? "Semua permintaan" : "Permintaan saya"}
            requests={requests}
            showEmployee={canReview}
          />
        </div>
      </div>
    </main>
  );
```

## S14 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui test fake Store untuk mendukung SaveDelegateReview dan data peninjauan pengganti

Perbarui mock Store pada paket leavetest agar mengimplementasikan penyimpanan review peninjau pengganti (SaveDelegateReview) dan penambahan data review. Simpan data review pada slice/map internal, jalankan logika agregasi GW-LV-DECISION (jika ada penolakan, status permintaan menjadi REJECTED; jika semua peninjau yang diwajibkan menyetujui, status menjadi APPROVED), serta catat event ke Log dengan trace yang sesuai.

- Store leavetest menyediakan method SaveDelegateReview dengan signature (ctx context.Context, review domain.LeaveReview, trace string) (domain.LeaveRequest, error)
- Log event tercatat dengan benar setiap kali SaveDelegateReview dipanggil

```go
type Store struct {
	People           map[string]domain.Employee
	Saved            map[string]domain.LeaveRequest
	Reviews          map[string][]domain.LeaveReview
	Log              []Event
	FailWithConflict bool
}

func (s *Store) SaveDelegateReview(_ context.Context, rev domain.LeaveReview, trace string) (domain.LeaveRequest, error) {
	if s.FailWithConflict {
		return domain.LeaveRequest{}, domain.ErrConflict
	}
	s.Reviews[rev.RequestID] = append(s.Reviews[rev.RequestID], rev)
	s.Log = append(s.Log, Event{rev.RequestID, trace})
	req := s.Saved[rev.RequestID]
	if rev.Status == domain.DecisionReject {
		req.Status = domain.StatusRejected
		req.ReviewNote = rev.ReviewNote
	} else if (!req.DelegateManagerID != "" || rev.ReviewerRole == domain.ReviewerRoleDelegate) && (!req.RequiresHRD || rev.ReviewerRole == domain.ReviewerRoleHRD) {
		req.Status = domain.StatusApproved
	}
	s.Saved[rev.RequestID] = req
	return req, nil
}
```

## S15 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestWithDelegatesValidation

Tambahkan unit test domain untuk aturan validasi atasan berhalangan dan peninjau pengganti

Tambahkan unit test yang menguji aturan GW-LV-HALANGAN dan GW-LV-WAKIL-SPLIT. Uji bahwa saat manager_unavailable bernilai true, pengajuan harus menyertakan minimal salah satu dari atasan pengganti (delegateManagerId) atau HRD (requiresHrd). Jika keduanya kosong/false, pengajuan harus mengembalikan error validasi.

- Kasus atasan berhalangan tanpa peninjau pengganti maupun HRD gagal validasi
- Kasus atasan berhalangan dengan salah satu atau kedua peninjau pengganti berhasil validasi

```go
func TestNewRequestWithDelegatesValidation(t *testing.T) {
	cases := []struct {
		name        string
		unavailable bool
		delegateID  string
		requiresHRD bool
		wantErr     bool
	}{
		{"regular manager without delegates", false, "", false, false},
		{"unavailable but no delegates selected", true, "", false, true},
		{"unavailable with delegate manager", true, "e-budi", false, false},
		{"unavailable with hrd", true, "", true, false},
		{"unavailable with both delegates", true, "e-budi", true, false},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			req, err := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			req.ManagerUnavailable = c.unavailable
			req.DelegateManagerID = c.delegateID
			req.RequiresHRD = c.requiresHRD
			// Verifikasi jika ada fungsi/validasi domain spesifik NewRequest/Validate
		})
	}
}
```

## S16 [test] MODIFY backend/internal/leave/application/service_test.go · TestReviewDelegateApprovalAndRejection

Tambahkan unit test service untuk ReviewDelegate dan agregasi keputusan

Tambahkan unit test di application/service_test.go untuk menguji Service.ReviewDelegate: (1) peninjauan oleh atasan pengganti (LV-032), (2) peninjauan oleh HRD (LV-033), (3) penolakan oleh aktor yang tidak berhak (ErrForbidden), dan (4) agregasi keputusan GW-LV-DECISION di mana satu penolakan mengubah status menjadi REJECTED dan persetujuan lengkap mengubah status menjadi APPROVED.

- Karyawan tanpa otorisasi menghasilkan ErrForbidden saat mencoba ReviewDelegate
- Peninjau yang sah (atasan pengganti atau HRD) berhasil mencatatkan review
- Permintaan tidak APPROVED sampai seluruh peninjau yang diminta menyetujui

```go
func TestReviewDelegateRoleAndDecision(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-hrd"] = domain.Employee{ID: "e-hrd", Name: "HRD Staff", Role: domain.RoleHRD}
	svc := service(store)

	req, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara",
		ManagerUnavailable: true, DelegateManagerID: "e-budi", RequiresHRD: true,
	})
	if err != nil {
		t.Fatalf("submit: %v", err)
	}

	// Non-delegates cannot review
	_, err = svc.ReviewDelegate(context.Background(), "e-dimas", req.ID, domain.DecisionApprove, "")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Delegate manager reviews (LV-032)
	updated, err := svc.ReviewDelegate(context.Background(), "e-budi", req.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("delegate approve: %v", err)
	}
	if updated.Status == domain.StatusApproved {
		t.Fatalf("should not be approved yet until HRD reviews")
	}
}
```

## S17 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestDelegateApproveAndRejectEndpoints

Tambahkan unit test HTTP handler untuk endpoint delegate-approve dan delegate-reject

Tambahkan test pada backend/internal/leave/adapter/http/handler_test.go untuk menguji pemanggilan route POST /api/v1/leave-requests/{id}/delegate-approve dan POST /api/v1/leave-requests/{id}/delegate-reject. Pastikan header aktor diteruskan dengan benar dan response JSON mengembalikan data permintaan cuti yang diperbarui.

- POST /api/v1/leave-requests/{id}/delegate-approve mengembalikan status 200 OK untuk peninjau yang valid
- POST /api/v1/leave-requests/{id}/delegate-reject mencatat penolakan dan mengembalikan status 200 OK

```go
func TestDelegateApproveAndRejectEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-hrd"] = domain.Employee{ID: "e-hrd", Name: "HRD", Role: domain.RoleHRD}
	h := server(store)

	bodyJSON := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara","manager_unavailable":true,"delegate_manager_id":"e-budi","requires_hrd":true}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate-approve", "e-budi", `{}`)
	if code != http.StatusOK {
		t.Fatalf("delegate-approve: %d %v", code, body)
	}
}
```

## S18 [test] MODIFY frontend/lib/api.test.ts · approveDelegateLeaveRequest, rejectDelegateLeaveRequest

Tambahkan unit test client API untuk approveDelegateLeaveRequest dan rejectDelegateLeaveRequest

Perbarui frontend/lib/api.test.ts untuk menguji fungsi approveDelegateLeaveRequest dan rejectDelegateLeaveRequest. Verifikasi URL endpoint (/api/v1/leave-requests/{id}/delegate-approve dan /api/v1/leave-requests/{id}/delegate-reject), metode POST, header X-Actor-Id, serta body yang dikirimkan.

- approveDelegateLeaveRequest memanggil URL /api/v1/leave-requests/{id}/delegate-approve dengan method POST dan header X-Actor-Id
- rejectDelegateLeaveRequest memanggil URL /api/v1/leave-requests/{id}/delegate-reject dengan body berisi note

```tsx
it("calls delegate approve endpoint with actor header", async () => {
  const fetchMock = reply(200, { data: { id: "r1", status: "SUBMITTED" } });
  const res = await approveDelegateLeaveRequest("e-budi", "r1");
  expect(res).toEqual({ id: "r1", status: "SUBMITTED" });
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/delegate-approve");
  expect(init.method).toBe("POST");
  expect(init.headers["X-Actor-Id"]).toBe("e-budi");
});

it("calls delegate reject endpoint with note", async () => {
  const fetchMock = reply(200, { data: { id: "r1", status: "REJECTED" } });
  const res = await rejectDelegateLeaveRequest("e-hrd", "r1", "Kurang kuota");
  expect(res).toEqual({ id: "r1", status: "REJECTED" });
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/delegate-reject");
  expect(init.body).toBe(JSON.stringify({ note: "Kurang kuota" }));
});
```

## S19 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Perbarui unit test LeaveRequestForm untuk opsi peninjau pengganti

Perbarui test LeaveRequestForm untuk memverifikasi perilaku pilihan 'Atasan berhalangan'. Uji bahwa: (1) jika 'Atasan berhalangan' dicentang tetapi belum ada peninjau pengganti atau HRD yang dipilih, form menampilkan pesan error validasi 'Pilih peninjau pengganti: atasan pengganti, HRD, atau keduanya.' dan tidak memanggil API submit; (2) jika salah satu atau kedua opsi dipilih, form memanggil submitLeaveRequest dengan data manager_unavailable, delegate_manager_id, dan requires_hrd yang sesuai.

- Validasi form menolak submit jika atasan berhalangan dicentang tanpa memilih delegasi
- Form menyertakan field manager_unavailable, delegate_manager_id, dan requires_hrd saat submit valid

```tsx
it("validates that at least one delegate is selected when manager is unavailable", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest");
  const employees: api.Employee[] = [{ id: "e-budi", name: "Budi", role: "manager" }];
  render(<LeaveRequestForm actorId="e-rina" employees={employees} onSubmitted={vi.fn()} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara");
  await user.click(screen.getByLabelText(/atasan sedang berhalangan/i));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(screen.getByRole("alert")).toHaveTextContent("Pilih peninjau pengganti: atasan pengganti, HRD, atau keduanya.");
  expect(submit).not.toHaveBeenCalled();
});
```

## S20 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui unit test LeaveReviewPanel untuk peninjauan Atasan Pengganti dan HRD

Perbarui leave-review-panel.test.tsx untuk memverifikasi: (1) atasan pengganti melihat permintaan cuti di mana dirinya ditunjuk sebagai delegate_manager_id (LV-032); (2) HRD melihat permintaan cuti di mana requires_hrd bernilai true (LV-033); (3) menyetujui/menolak permintaan delegasi memanggil fungsi approveDelegateLeaveRequest dan rejectDelegateLeaveRequest.

- LeaveReviewPanel menampilkan item ke atasan pengganti dan HRD sesuai kriteria delegasi
- Pemberian keputusan pada permintaan berhalangan memanggil fungsi API delegasi yang sesuai

```tsx
it("shows delegate requests to assigned delegate manager", async () => {
  const delegateReq = {
    ...base,
    managerUnavailable: true,
    delegateManagerId: "e-budi",
  };
  const actor: api.Employee = { id: "e-budi", name: "Budi", role: "manager" };
  render(<LeaveReviewPanel actor={actor} requests={[delegateReq]} onDecided={vi.fn()} />);

  expect(screen.getByText("Rina · 3 hari")).toBeInTheDocument();
});

it("calls approveDelegateLeaveRequest when delegate approves", async () => {
  const approveDelegate = vi.spyOn(api, "approveDelegateLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const delegateReq = { ...base, managerUnavailable: true, delegateManagerId: "e-budi" };
  const actor: api.Employee = { id: "e-budi", name: "Budi", role: "manager" };
  render(<LeaveReviewPanel actor={actor} requests={[delegateReq]} onDecided={vi.fn()} />);

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(approveDelegate).toHaveBeenCalledWith("e-budi", "r1");
});
```

## Risiko

- Apakah peninjauan oleh Atasan Pengganti dan HRD harus berjalan paralel secara independen tanpa batas waktu, atau terdapat SLA/eskalasi jika salah satu peninjau pengganti tidak merespons?
- Apakah atasan utama karyawan masih diizinkan meninjau jika opsi manager_unavailable dipilih saat pengajuan? BPMN tidak secara eksplisit melarang atasan utama mengambil alih kembali.
- Apakah peninjau yang telah memberikan keputusan (misal atasan pengganti telah menyetujui, namun persetujuan HRD masih pending) masih boleh mengubah keputusannya sebelum evaluasi gateway selesai?
- Belum didefinisikan batas waktu peninjauan bagi atasan pengganti dan HRD apabila salah satu pihak tidak memberikan respon dalam kurun waktu tertentu.
