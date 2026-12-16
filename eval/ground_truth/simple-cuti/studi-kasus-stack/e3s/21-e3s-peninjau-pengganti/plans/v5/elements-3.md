# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_alternate_reviewer.up.sql

Tambah peran hrd dan tabel serta kolom review delegasi pada database

Buat migrasi SQL baru untuk mendukung peran 'hrd', menambah kolom penanda atasan berhalangan dan atasan pengganti pada leave_requests, serta membuat tabel reviewer pengganti/tinjauan multi-reviewer (leave_reviews). Perbarui CHECK constraint pada employees.role agar mencakup 'hrd'. Buat tabel leave_reviews dengan kolom request_id, reviewer_id, role ('manager_substitute', 'hrd'), status ('PENDING', 'APPROVED', 'REJECTED'), review_note, dan decided_at.

- Migrasi 000003_alternate_reviewer.up.sql berhasil dijalankan pada PostgreSQL.
- Role 'hrd' valid disimpan di tabel employees.
- Tabel leave_reviews berhasil dibuat dengan foreign key ke leave_requests dan employees.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN is_substitute BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN substitute_manager_id TEXT REFERENCES employees (id);

CREATE TABLE leave_reviews (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    reviewer_id TEXT REFERENCES employees (id),
    review_type TEXT NOT NULL CHECK (review_type IN ('manager_substitute', 'hrd')),
    status TEXT NOT NULL CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED')),
    review_note TEXT NOT NULL DEFAULT '',
    decided_at TIMESTAMPTZ,
    UNIQUE (request_id, review_type)
);
```

## S2 [db] CREATE backend/migrations/000003_alternate_reviewer.down.sql

Tambahkan rollback untuk migrasi skema peninjau pengganti

Buat file rollback migrasi 000003_alternate_reviewer.down.sql untuk menghapus tabel leave_reviews, menghapus kolom tambahan di leave_requests, dan mengembalikan CHECK constraint role employees ke ('employee', 'manager').

- Migrasi 000003_alternate_reviewer.down.sql berhasil dijalankan dan mengembalikan skema ke revisi 000002.

```sql
DROP TABLE IF EXISTS leave_reviews;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS substitute_manager_id;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS is_substitute;
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Create

Perbarui Store.Create dan buat fungsi pengelolaan review pengganti

Perbarui fungsi Create di Store postgres untuk mendukung penyimpanan status is_substitute, substitute_manager_id, dan menginsert baris review PENDING ke leave_reviews jika ada peninjau pengganti yang dipilih (atasan pengganti dan/atau HRD) dalam satu transaksi. Tambahkan fungsi SaveSubstituteDecision untuk mencatat keputusan review pengganti, mengevaluasi gabungan status peninjau (GW-LV-DECISION: disetujui jika semua menyetujui, ditolak jika ada minimal satu penolakan), dan memperbarui leave_requests.

- Pembuatan permintaan cuti dengan atasan berhalangan menyimpan baris terkait ke leave_requests dan entri PENDING ke leave_reviews dalam satu transaksi database.
- Store.Create tetap berfungsi untuk pengajuan reguler tanpa peninjau pengganti.
- Status agregasi diperbarui menjadi REJECTED jika ada salah satu peninjau pengganti yang menolak, atau APPROVED jika seluruh peninjau menyetujui.

```go
func (s Store) CreateWithSubstitutes(ctx context.Context, req domain.LeaveRequest, substitutes []domain.ReviewTarget, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, is_substitute, substitute_manager_id, created_at)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9) RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.IsSubstitute, req.SubstituteManagerID, req.CreatedAt,
		).Scan(&created.ID); err != nil {
			return err
		}
		for _, sub := range substitutes {
			_, err := tx.Exec(ctx, `INSERT INTO leave_reviews (request_id, reviewer_id, review_type, status) VALUES ($1, $2, $3, 'PENDING')`,
				created.ID, sub.ReviewerID, sub.ReviewType)
			if err != nil { return err }
		}
		return event(ctx, tx, created.ID, req.EmployeeID, trace, req.Status, req)
	})
	if err != nil { return domain.LeaveRequest{}, fmt.Errorf("create leave request with substitutes: %w", err) }
	return created, nil
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · RoleHrd

Tambah peran HRD, jenis review delegasi, dan validasi pengajuan peninjau pengganti

Perbarui domain leave_request dengan menambahkan konstanta RoleHrd = "hrd", tipe ReviewTarget (ReviewerID, ReviewType), error ErrSubstituteRequired, ErrInvalidSubstitute, serta perbarui struct LeaveRequest dengan field IsSubstitute dan SubstituteManagerID. Tambahkan validasi pada fungsi pembuatan permohonan baru atau fungsi pembantu untuk menangani GW-LV-HALANGAN dan GW-LV-WAKIL-SPLIT: jika IsSubstitute true, pemohon wajib memilih atasan pengganti, HRD, atau keduanya (minimal satu). Jika atasan pengganti dipilih, ID atasan pengganti harus diisi.

- Konstanta RoleHrd terdefinisi dengan nilai 'hrd'
- Struct LeaveRequest memuat IsSubstitute (bool) dan SubstituteManagerID (*string)
- Tipe ReviewTarget terdefinisi untuk penugasan peninjau pengganti

```go
const (
	RoleEmployee = "employee"
	RoleManager  = "manager"
	RoleHrd      = "hrd"
)

var (
	ErrSubstituteRequired = errors.New("substitute reviewer required")
	ErrInvalidSubstitute  = errors.New("invalid substitute reviewer")
)

type ReviewTarget struct {
	ReviewerID string
	ReviewType string // 'manager_substitute' or 'hrd'
}

type LeaveRequest struct {
	ID                  string
	EmployeeID          string
	EmployeeName        string
	StartDate           time.Time
	EndDate             time.Time
	Days                int
	Reason              string
	Status              string
	IsSubstitute        bool
	SubstituteManagerID *string
	CreatedAt           time.Time
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service.Submit

Perbarui SubmitInput dan Service.Submit untuk mendukung peninjau pengganti

Perbarui SubmitInput di application agar menerima IsSubstitute (bool), SubstituteManagerID (string), dan IncludeHrd (bool). Pada Service.Submit, jika in.IsSubstitute bernilai true, validasi bahwa minimal salah satu dari SubstituteManagerID atau IncludeHrd dipilih (GW-LV-WAKIL-SPLIT). Jika SubstituteManagerID terisi, pastikan aktor atasan pengganti valid dan memiliki role manager. Bentuk slice domain.ReviewTarget dan panggil Store.CreateWithSubstitutes jika IsSubstitute bernilai true; jika false, panggil Store.Create seperti sebelumnya.

- Pengajuan cuti dengan IsSubstitute=true tanpa memilih atasan pengganti dan tanpa include HRD mengembalikan ErrSubstituteRequired
- Pengajuan cuti dengan peninjau pengganti memanggil Store.CreateWithSubstitutes dan mencatat target review
- Pengajuan cuti biasa (IsSubstitute=false) tetap memanggil Store.Create seperti alur sebelumnya

```go
type SubmitInput struct {
	StartDate           string `json:"start_date"`
	EndDate             string `json:"end_date"`
	Reason              string `json:"reason"`
	IsSubstitute        bool   `json:"is_substitute"`
	SubstituteManagerID string `json:"substitute_manager_id"`
	IncludeHrd          bool   `json:"include_hrd"`
}

// Pada Service.Submit:
if in.IsSubstitute {
	if in.SubstituteManagerID == "" && !in.IncludeHrd {
		return domain.LeaveRequest{}, domain.ErrSubstituteRequired
	}
	var targets []domain.ReviewTarget
	if in.SubstituteManagerID != "" {
		targets = append(targets,
			domain.ReviewTarget{ReviewerID: in.SubstituteManagerID, ReviewType: "manager_substitute"})
		req.SubstituteManagerID = &in.SubstituteManagerID
	}
	if in.IncludeHrd {
		targets = append(targets, domain.ReviewTarget{ReviewType: "hrd"})
	}
	req.IsSubstitute = true
	return s.Store.CreateWithSubstitutes(ctx, req, targets, domain.TraceSubmit)
}
```

## S6 [usecase] MODIFY backend/internal/leave/application/service.go · Service.ReviewSubstitute

Tambahkan method ReviewSubstitute untuk peninjauan oleh atasan pengganti dan HRD

Tambahkan method ReviewSubstitute(ctx, actorID, requestID, decision, note) pada Service untuk mengeksekusi LV-032 ("Tinjau sebagai atasan pengganti") dan LV-033 ("Tinjau oleh HRD"). Validasi peran aktor (RoleManager untuk atasan pengganti atau RoleHrd untuk peninjau HRD). Simpan keputusan review melalui Store.SaveSubstituteDecision. Evaluasi aturan gabungan GW-LV-DECISION: cuti disetujui jika seluruh peninjau menyetujui, dan ditolak jika salah satu menolak.

- Pengguna selain manager dan hrd ditolak dengan ErrForbidden saat meninjau sebagai pengganti
- Keputusan review peninjau pengganti berhasil dicatat melalui SaveSubstituteDecision
- Status akhir leave_request mengikuti evaluasi konsensus GW-LV-DECISION

```go
func (s Service) ReviewSubstitute(ctx context.Context, actorID, requestID string, decision domain.Decision, note string) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if reviewer.Role != domain.RoleManager && reviewer.Role != domain.RoleHrd {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	return s.Store.SaveSubstituteDecision(ctx, requestID, reviewer, decision, note, s.Now())
}
```

## S7 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler.Register

Daftarkan rute endpoint HTTP untuk peninjauan pengganti (LV-032 & LV-033)

Perbarui Handler.Register dan tambahkan handler helper untuk menangani review peninjau pengganti/HRD pada path POST /leave-requests/{id}/substitute-approve dan POST /leave-requests/{id}/substitute-reject. Baca aktor dari header/konteks request, decode body JSON (jika ada catatan), dan teruskan pemanggilan ke Service.ReviewSubstitute.

- Endpoint POST /leave-requests/{id}/substitute-approve dan substitute-reject terdaftar pada mux
- Request ke endpoint tersebut memanggil Service.ReviewSubstitute dengan aktor dan keputusan yang sesuai
- Respon HTTP 200 OK dengan payload data permintaan cuti dikembalikan saat sukses

```go
func (h Handler) Register(mux *http.ServeMux) {
	// existing routes...
	mux.HandleFunc("POST /leave-requests/{id}/substitute-approve", h.substituteApprove)
	mux.HandleFunc("POST /leave-requests/{id}/substitute-reject", h.substituteReject)
}

func (h Handler) substituteApprove(w http.ResponseWriter, r *http.Request) {
	h.reviewSubstitute(w, r, domain.DecisionApprove)
}

func (h Handler) substituteReject(w http.ResponseWriter, r *http.Request) {
	h.reviewSubstitute(w, r, domain.DecisionReject)
}

func (h Handler) reviewSubstitute(w http.ResponseWriter, r *http.Request, d domain.Decision) {
	id := r.PathValue("id")
	var in struct{ Note string `json:"note"` }
	if r.Body != nil && r.ContentLength > 0 && !decode(w, r, &in) {
		return
	}
	req, err := h.Service.ReviewSubstitute(r.Context(), actor(r), id, d, in.Note)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": req})
}
```

## S8 [api] MODIFY frontend/lib/api.ts · approveSubstituteLeaveRequest

Tambah fungsi client API untuk pengajuan alternatif dan peninjauan pengganti / HRD

Perbarui tipe SubmitLeaveRequestInput di frontend/lib/api.ts agar memuat is_substitute, substitute_manager_id, dan include_hrd. Tambahkan fungsi approveSubstituteLeaveRequest dan rejectSubstituteLeaveRequest untuk memanggil endpoint /leave-requests/${id}/substitute-approve dan /leave-requests/${id}/substitute-reject.

- approveSubstituteLeaveRequest memanggil POST /leave-requests/${id}/substitute-approve dengan actorId
- rejectSubstituteLeaveRequest memanggil POST /leave-requests/${id}/substitute-reject beserta catatan penolakan
- Fungsi mengembalikan promise data LeaveRequest yang telah diperbarui

```ts
/** LV-032 & LV-033: Tinjau pengganti/HRD branch approve */
export function approveSubstituteLeaveRequest(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/substitute-approve`, actorId, {
    method: "POST",
    body: "{}",
  });
}

/** LV-032 & LV-033: Tinjau pengganti/HRD branch reject */
export function rejectSubstituteLeaveRequest(actorId: string, id: string, note: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/substitute-reject`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambah kontrol penanda atasan berhalangan dan pemilihan peninjau pengganti pada formulir pengajuan cuti

Perbarui komponen LeaveRequestForm agar menerima prop managers (daftar karyawan dengan peran atasan/manager). Tambahkan state isSubstitute (boolean), substituteManagerId (string), dan includeHrd (boolean). Tampilkan checkbox 'Atasan sedang berhalangan' sesuai exclusiveGateway GW-LV-HALANGAN. Jika dicentang, tampilkan opsi peninjau pengganti sesuai inclusiveGateway GW-LV-WAKIL-SPLIT: dropdown memilih atasan pengganti dan checkbox untuk HRD. Lakukan validasi pada submit: jika isSubstitute true, minimal salah satu dari substituteManagerId atau includeHrd harus dipilih. Teruskan field is_substitute, substitute_manager_id, dan include_hrd ke fungsi submitLeaveRequest.

- Checkbox penanda 'Atasan sedang berhalangan' muncul di form pengajuan cuti.
- Saat checkbox dicentang, opsi pemilihan atasan pengganti dan HRD muncul.
- Submit dicegah dan pesan error ditampilkan jika penanda aktif tetapi tidak ada satupun peninjau pengganti (atasan pengganti atau HRD) yang dipilih.
- Payload yang dikirim ke API memuat is_substitute, substitute_manager_id, dan include_hrd.

```tsx
interface LeaveRequestFormProps {
  actorId: string;
  managers: Employee[];
  onSubmitted: (created: LeaveRequest) => void;
}

export function LeaveRequestForm({ actorId, managers, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [isSubstitute, setIsSubstitute] = useState(false);
  const [substituteManagerId, setSubstituteManagerId] = useState("");
  const [includeHrd, setIncludeHrd] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (endDate < startDate) {
      setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
    if (isSubstitute && !substituteManagerId && !includeHrd) {
      setError("Pilih minimal satu peninjau pengganti (atasan pengganti atau HRD).");
      return;
    }
    setSending(true);
    try {
      const created = await submitLeaveRequest(actorId, {
        startDate,
        endDate,
        reason,
        is_substitute: isSubstitute,
        substitute_manager_id: isSubstitute && substituteManagerId ? substituteManagerId : undefined,
        include_hrd: isSubstitute && includeHrd,
      });
      // reset and callback
      onSubmitted(created);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim. Coba lagi.");
    } finally { setSending(false); }
  }
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Perbarui panel review agar mendukung peninjauan oleh Atasan Pengganti dan HRD

Perbarui LeaveReviewPanel dan ReviewItem untuk mendukung userTask LV-032 ('Tinjau sebagai atasan pengganti') dan LV-033 ('Tinjau oleh HRD'). Terima prop currentRole/actor. Jika permohonan memiliki isSubstitute = true, gunakan endpoint approveSubstituteLeaveRequest dan rejectSubstituteLeaveRequest saat atasan pengganti atau HRD memberikan keputusan. Tampilkan badge atau keterangan peninjau pengganti (misalnya 'Review Delegasi/Pengganti' atau 'Peninjau HRD').

- Permintaan yang ditandai peninjau pengganti memanggil endpoint /substitute-approve atau /substitute-reject saat disetujui atau ditolak.
- Catatan penolakan tetap wajib diisi saat menolak permohonan pengganti.
- Pengguna dengan peran HRD atau atasan pengganti dapat melihat item yang menunggu review mereka.

```tsx
async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "reject" && note.trim() === "") {
    setError("Tuliskan alasan penolakan.");
    return;
  }
  setBusy(true);
  try {
    let decided: LeaveRequest;
    if (request.isSubstitute) {
      decided = decision === "approve"
        ? await approveSubstituteLeaveRequest(actorId, request.id)
        : await rejectSubstituteLeaveRequest(actorId, request.id, note);
    } else {
      decided = decision === "approve"
        ? await approveLeaveRequest(actorId, request.id)
        : await rejectLeaveRequest(actorId, request.id, note);
    }
    onDecided(decided);
  } catch (e) {
    setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan. Coba lagi.");
  } finally {
    setBusy(false);
  }
}
```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan peran HRD dan daftar atasan pengganti pada ruang kerja cuti

Perbarui LeaveWorkspace untuk mengenali peran 'hrd' di samping 'manager' dan 'employee'. Teruskan daftar manajer (employees.filter(e => e.role === 'manager')) ke LeaveRequestForm. Perbarui penentuan visibilitas LeaveReviewPanel sehingga aktor dengan peran 'hrd' atau 'manager' dapat melihat panel review permohonan yang relevan.

- Pengguna dapat berganti peran ke pengguna dengan peran HRD pada dropdown aktor.
- LeaveReviewPanel ditampilkan untuk aktor dengan peran 'manager' maupun 'hrd'.
- Formulir pengajuan cuti menerima daftar atasan untuk dipilih sebagai atasan pengganti.

```tsx
  const actor = employees.find((e) => e.id === actorId);
  const isManager = actor?.role === "manager";
  const isHrd = actor?.role === "hrd";
  const managers = employees.filter((e) => e.role === "manager");

  return (
    <main className="leave-page">
      {/* header & actor selector */}
      <div className="leave-grid">
        <div>
          <LeaveRequestForm actorId={actorId} managers={managers} onSubmitted={reload} />
          {(isManager || isHrd) && (
            <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
          )}
        </div>
        <LeaveList title="Semua permintaan cuti" requests={requests} showEmployee={isManager || isHrd} />
      </div>
    </main>
  );
```

## S12 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya tampilan kontrol peninjau pengganti dan opsi delegasi cuti

Tambahkan style kelas CSS untuk form pengajuan peninjau pengganti, grup checkbox pilihan pengganti (atasan pengganti dan HRD), serta badge peninjau delegasi pada kartu review.

- Bagian form pemilihan peninjau pengganti tertata dengan rapi dalam container dengan latar visual pembeda.
- Checkbox atasan berhalangan dan peninjau HRD sejajar dengan label teks tanpa distorsi lebar input.

```css
.leave-substitute-toggle {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 4px;
  font-weight: 500;
}

.leave-substitute-toggle input[type="checkbox"] {
  width: auto;
}

.leave-substitute-options {
  display: grid;
  gap: 12px;
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
  border: 1px solid var(--color-line);
}

.leave-checkbox-inline {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
}

.leave-checkbox-inline input[type="checkbox"] {
  width: auto;
}
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui mock Store leavetest untuk mendukung CreateWithSubstitutes dan SaveSubstituteDecision

Perbarui leavetest.Store dengan menambahkan data user HRD (misal 'e-sari' dengan role RoleHrd), field penampung review pengganti (Reviews), serta implementasikan method CreateWithSubstitutes dan SaveSubstituteDecision sesuai aturan GW-LV-DECISION (cuti disetujui jika semua peninjau setuju, ditolak jika ada minimal satu penolakan).

- Store di leavetest mengimplementasikan CreateWithSubstitutes tanpa error.
- Store di leavetest mengimplementasikan SaveSubstituteDecision dan memperbarui status request di memori.

```go
func (s *Store) CreateWithSubstitutes(_ context.Context, r domain.LeaveRequest, targets []domain.ReviewTarget, trace string) (domain.LeaveRequest, error) {
	r.ID = fmt.Sprintf("r%d", len(s.Saved)+1)
	s.Saved[r.ID] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return r, nil
}

func (s *Store) SaveSubstituteDecision(_ context.Context, reqID string, rev domain.Employee, dec domain.Decision, note string, now time.Time) (domain.LeaveRequest, error) {
	r, ok := s.Saved[reqID]
	if !ok { return domain.LeaveRequest{}, domain.ErrNotFound }
	if dec == domain.DecisionReject {
		r.Status = domain.StatusRejected
	} else {
		r.Status = domain.StatusApproved
	}
	s.Saved[reqID] = r
	return r, nil
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitWithSubstitutes

Tambah unit test untuk pengajuan dengan peninjau pengganti dan peninjauan oleh pengganti/HRD

Tambahkan pengujian pada service_test.go untuk menguji: (1) Validasi pengajuan GW-LV-HALANGAN dan GW-LV-WAKIL-SPLIT: error ErrSubstituteRequired jika IsSubstitute true tetapi SubstituteManagerID kosong dan IncludeHrd false; (2) Pengajuan berhasil jika memilih salah satu atau keduanya (atasan pengganti dan/atau HRD); (3) Method ReviewSubstitute berhasil dijalankan oleh atasan pengganti (role manager) dan HRD (role hrd), serta ditolak jika aktor adalah karyawan biasa.

- Pengujian Service.Submit gagal dengan ErrSubstituteRequired jika is_substitute true namun tanpa peninjau pengganti.
- Pengujian Service.ReviewSubstitute menolak aktor dengan role employee dengan ErrForbidden.

```go
func TestSubmitWithSubstituteRequiresAtLeastOne(t *testing.T) {
	svc := service(leavetest.NewStore())
	_, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara",
		IsSubstitute: true,
	})
	if !errors.Is(err, domain.ErrSubstituteRequired) {
		t.Fatalf("want ErrSubstituteRequired, got %v", err)
	}
}

func TestReviewSubstituteRejectsUnauthorizedRole(t *testing.T) {
	s := leavetest.NewStore()
	s.Saved["r1"] = domain.LeaveRequest{ID: "r1", Status: domain.StatusSubmitted, IsSubstitute: true}
	svc := service(s)
	_, err := svc.ReviewSubstitute(context.Background(), "e-rina", "r1", domain.DecisionApprove, "")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubstituteReviewEndpoints

Tambah integration test endpoint HTTP substitute-approve dan substitute-reject

Tambahkan fungsi uji di handler_test.go yang memanggil POST /leave-requests/{id}/substitute-approve dan POST /leave-requests/{id}/substitute-reject. Pastikan respons berstatus 200 OK dengan status baru dari cuti, dan penolakan tanpa catatan mengembalikan status yang sesuai (atau 422 bila catatan kosong pada penolakan).

- Endpoint POST /api/v1/leave-requests/{id}/substitute-approve mengembalikan status 200 OK saat dipanggil oleh reviewer yang sah.
- Endpoint POST /api/v1/leave-requests/{id}/substitute-reject mengembalikan 200 OK saat catatan penolakan disediakan.

```go
func TestSubstituteReviewEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	store.Saved["r1"] = domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: domain.StatusSubmitted, IsSubstitute: true}
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests/r1/substitute-approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("substitute-approve: %d %v", code, body)
	}
}
```

## S16 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Tambah unit test pemilihan atasan pengganti dan HRD pada LeaveRequestForm

Perbarui leave-request-form.test.tsx untuk memvalidasi: (1) Opsi peninjau pengganti hanya muncul saat checkbox 'Atasan sedang berhalangan' dicentang; (2) Muncul pesan error 'Pilih minimal satu peninjau pengganti (atasan pengganti atau HRD).' jika 'Atasan sedang berhalangan' dicentang tetapi tidak ada atasan pengganti maupun HRD yang dipilih; (3) Fungsi submitLeaveRequest dipanggil dengan payload is_substitute, substitute_manager_id, dan include_hrd saat form valid disubmit.

- Pesan kesalahan ditampilkan bila atasan berhalangan dicentang tanpa memilih atasan pengganti atau HRD.
- submitLeaveRequest menerima argumen is_substitute, substitute_manager_id, dan include_hrd yang sesuai.

```tsx
it("validates that at least one substitute reviewer is selected when manager is unavailable", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest");
  const managers = [{ id: "e-budi", name: "Budi", role: "manager" as const }];
  render(<LeaveRequestForm actorId="e-rina" managers={managers} onSubmitted={vi.fn()} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara keluarga");
  await user.click(screen.getByLabelText(/Atasan sedang berhalangan/i));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(screen.getByRole("alert")).toHaveTextContent("Pilih minimal satu peninjau pengganti (atasan pengganti atau HRD).");
  expect(submit).not.toHaveBeenCalled();
});
```

## S17 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Tambah unit test peninjauan cuti delegasi/substitusi pada LeaveReviewPanel

Perbarui leave-review-panel.test.tsx untuk memverifikasi bahwa ketika permintaan cuti memiliki isSubstitute: true, klik tombol 'Setujui' akan memanggil approveSubstituteLeaveRequest (bukan approveLeaveRequest), dan tombol 'Tolak' akan memanggil rejectSubstituteLeaveRequest beserta catatannya.

- approveSubstituteLeaveRequest dipanggil saat permintaan cuti pengganti disetujui.
- rejectSubstituteLeaveRequest dipanggil saat permintaan cuti pengganti ditolak dengan catatan.

```tsx
it("calls approveSubstituteLeaveRequest when request has isSubstitute", async () => {
  const approveSub = vi.spyOn(api, "approveSubstituteLeaveRequest").mockResolvedValue({ ...base, isSubstitute: true, status: "APPROVED" });
  const onDecided = vi.fn();
  const subRequest = { ...base, isSubstitute: true };
  render(<LeaveReviewPanel actorId="e-budi" requests={[subRequest]} onDecided={onDecided} />);

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approveSub).toHaveBeenCalledWith("e-budi", "r1");
  expect(onDecided).toHaveBeenCalled();
});
```

## Risiko

- BPMN tidak merinci apakah HRD yang meninjau pada LV-033 harus ditunjuk spesifik oleh karyawan saat pengajuan atau dapat diambil oleh pengguna HRD mana saja yang sedang bertugas.
- Bagaimana mekanisme penentuan peninjau HRD spesifik jika ada lebih dari satu akun dengan peran HRD di perusahaan? Apakah salah satu HRD yang pertama meninjau mewakili seluruh HRD, atau ada penugasan akun HRD tertentu saat pengajuan?
- Apakah atasan langsung yang berhalangan tetap diizinkan meninjau jika peninjau pengganti belum mengambil tindakan?
- Apakah atasan pengganti boleh orang yang sama dengan atasan langsung karyawan jika tidak ada manajer lain?
- Apakah karyawan dapat memilih dirinya sendiri sebagai atasan pengganti jika ia juga memiliki role manager?
- Bagaimana urutan peninjauan jika pemohon memilih Atasan Pengganti DAN HRD (apakah ada dependensi sekuensial atau murni paralel)? Saat ini diimplementasikan sebagai tinjauan independen paralel di mana satu penolakan langsung menentukan hasil akhir.
