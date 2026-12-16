# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_alternate_reviewer.up.sql

Tambah dukungan peninjau pengganti dan peran HRD pada skema basis data

Menambahkan peran 'hrd' ke dalam tabel employees. Menambahkan kolom pelacak peninjau pengganti pada tabel leave_requests (seperti flag atasan berhalangan, id atasan pengganti, dan flag peninjauan HRD), serta tabel leave_reviews untuk mencatat keputusan paralel/inklusif dari masing-masing peninjau (atasan pengganti dan HRD) dengan status persetujuan, catatan, dan timestamp.

- Migrasi 000003_alternate_reviewer.up.sql berjalan tanpa galat.
- Role 'hrd' valid untuk disimpan pada tabel employees.
- Tabel leave_reviews berhasil dibuat dengan foreign key ke leave_requests dan employees.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN is_supervisor_unavailable BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN substitute_reviewer_id TEXT REFERENCES employees (id),
    ADD COLUMN requires_hrd_review BOOLEAN NOT NULL DEFAULT FALSE;

CREATE TABLE leave_reviews (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    reviewer_id TEXT NOT NULL REFERENCES employees (id),
    role_type TEXT NOT NULL CHECK (role_type IN ('manager', 'substitute', 'hrd')),
    status TEXT NOT NULL CHECK (status IN ('APPROVED', 'REJECTED')),
    review_note TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT unique_request_reviewer UNIQUE (request_id, reviewer_id),
    CHECK (status <> 'REJECTED' OR review_note <> '')
);
```

## S2 [db] CREATE backend/migrations/000003_alternate_reviewer.down.sql

Sediakan rollback untuk skema peninjau pengganti

Menghapus tabel leave_reviews, mengembalikan kolom-kolom baru pada leave_requests, dan mengembalikan konstrain periksa role tabel employees seperti semula.

- Migrasi down 000003_alternate_reviewer.down.sql dapat dieksekusi dengan sukses mengembalikan skema seperti sebelum migrasi 000003.

```sql
DROP TABLE IF EXISTS leave_reviews;

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS is_supervisor_unavailable,
    DROP COLUMN IF EXISTS substitute_reviewer_id,
    DROP COLUMN IF EXISTS requires_hrd_review;

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Create

Perbarui penyimpanan permintaan cuti dan implementasikan pencatatan review peninjau pengganti

Perbarui query Create untuk menyertakan field atasan berhalangan, substitute_reviewer_id, dan requires_hrd_review. Tambahkan metode SaveReviewerDecision untuk mencatat persetujuan/penolakan dari atasan pengganti atau HRD ke dalam tabel leave_reviews dan memperbarui status akhir leave_requests secara atomik di dalam transaksi jika seluruh peninjau yang ditugaskan telah selesai meninjau atau jika ada penolakan.

- Metode Create menyimpan data substitusi peninjau ke database.
- Metode SaveReviewerDecision berhasil mencatat review individu ke leave_reviews dan memperbarui leave_requests saat keputusan final tercapai.
- Transaksi di-rollback jika terjadi kegagalan atau conflict saat pembaruan status.

```go
func (s Store) SaveReviewerDecision(ctx context.Context, reqID string, reviewerID string, roleType string, status string, note string, finalStatus string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
INSERT INTO leave_reviews (request_id, reviewer_id, role_type, status, review_note, created_at)
VALUES ($1::uuid, $2, $3, $4, $5, NOW())`, reqID, reviewerID, roleType, status, note)
		if err != nil {
			return fmt.Errorf("insert review: %w", err)
		}
		if finalStatus != "" {
			tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, review_note = $3, decided_at = NOW()
WHERE id::text = $1 AND status = 'SUBMITTED'`, reqID, finalStatus, note)
			if err != nil || tag.RowsAffected() == 0 {
				return domain.ErrConflict
			}
		}
		return nil
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui domain model LeaveRequest dan validasi NewRequest untuk peninjau pengganti

Tambahkan konstanta RoleHRD = "hrd", RoleTypeSubstitute = "substitute", dan RoleTypeHRD = "hrd". Tambahkan field IsSupervisorUnavailable bool, SubstituteReviewerID *string, dan RequiresHRDReview bool pada struct LeaveRequest. Perbarui fungsi NewRequest (atau buat helper validasi) untuk memastikan jika isSupervisorUnavailable bernilai true, maka minimal salah satu dari substituteReviewerId atau requiresHrdReview harus diset (aturan GW-LV-WAKIL-SPLIT: paling sedikit satu).

- LeaveRequest memiliki field IsSupervisorUnavailable, SubstituteReviewerID, dan RequiresHRDReview.
- Pengajuan cuti dengan atasan berhalangan tanpa memilih atasan pengganti maupun HRD mengembalikan error ErrReviewerRequired.
- RoleHRD terdefinisi dengan nilai 'hrd'.

```go
const (
	RoleHRD = "hrd"
)

var (
	ErrReviewerRequired = errors.New("peninjau pengganti harus dipilih")
)

type LeaveRequest struct {
	// existing fields...
	IsSupervisorUnavailable bool
	SubstituteReviewerID     *string
	RequiresHRDReview        bool
}

// Pada NewRequest atau konstruktor pengajuan:
if isSupervisorUnavailable {
	if (substituteReviewerID == nil || *substituteReviewerID == "") && !requiresHRD {
		return LeaveRequest{}, ErrReviewerRequired
	}
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Dukung pengajuan berhalangan dan review multi-peninjau pada service application

Perbarui struct SubmitInput untuk menerima IsSupervisorUnavailable bool, SubstituteReviewerID *string, dan RequiresHRDReview bool. Pada Review(), periksa apakah request menggunakan mekanisme peninjau pengganti (LV-032 dan LV-033). Jika ya, verifikasi otorisasi aktor (apakah merupakan substitute_reviewer_id yang ditunjuk atau memiliki peran HRD). Kemudian panggil Store.SaveReviewerDecision untuk mencatat review. Hitung apakah review ini menghasilkan penolakan langsung (finalStatus = REJECTED) atau jika semua peninjau yang diwajibkan telah menyetujui (finalStatus = APPROVED).

- SubmitInput menerima flag isSupervisorUnavailable, substituteReviewerId, dan requiresHrdReview.
- Reviewer yang ditunjuk sebagai atasan pengganti dapat melakukan review untuk request terkait.
- User dengan role hrd dapat melakukan review untuk request yang requiresHrdReview bernilai true.
- Satu penolakan dari peninjau pengganti/HRD mengubah finalStatus menjadi REJECTED.
- Semua peninjau yang ditugaskan harus menyetujui sebelum status menjadi APPROVED.

```go
type SubmitInput struct {
	StartDate                string  `json:"startDate"`
	EndDate                  string  `json:"endDate"`
	Reason                   string  `json:"reason"`
	IsSupervisorUnavailable bool    `json:"isSupervisorUnavailable"`
	SubstituteReviewerID     *string `json:"substituteReviewerId"`
	RequiresHRDReview        bool    `json:"requiresHrdReview"`
}

// Pada Review():
// Evaluasi apakah reviewer berhak meninjau (manager langsung, substitute_reviewer_id, atau role 'hrd').
// Jika atasan berhalangan: panggil Store.SaveReviewerDecision(ctx, reqID, actorID, roleType, decision.String(), note, finalStatus)
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Perbarui decoding endpoint submit dan handler review untuk peninjau pengganti

Pastikan handler HTTP untuk submit meneruskan field IsSupervisorUnavailable, SubstituteReviewerID, dan RequiresHRDReview ke application.Service.Submit. Pastikan endpoint approve dan reject meneruskan actor (termasuk jika actor adalah HRD atau atasan pengganti) ke application.Service.Review.

- POST /leave-requests berhasil memproses JSON yang berisi isSupervisorUnavailable, substituteReviewerId, dan requiresHrdReview.
- Peninjau pengganti atau HRD dapat mengirimkan approval/rejection via POST /leave-requests/{id}/approve dan /reject.

```go
// Handler submit menerima payload yang otomatis didecode oleh json.Decoder ke application.SubmitInput.
// Pada endpoint review:
func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	reqID := r.PathValue("id")
	var in reviewInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.Review(r.Context(), actor(r), reqID, decision, in.Note)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · submitLeaveRequest

Perbarui tipe data LeaveRequest dan fungsi submitLeaveRequest pada API client frontend

Perbarui tipe LeaveRequest untuk mencakup isSupervisorUnavailable, substituteReviewerId, dan requiresHrdReview. Perbarui payload interface pengajuan cuti pada submitLeaveRequest agar menyertakan opsi peninjau pengganti.

- submitLeaveRequest mengirimkan isSupervisorUnavailable, substituteReviewerId, dan requiresHrdReview ke endpoint backend.
- Tipe LeaveRequest di TypeScript mencakup properti reviewer pengganti.

```ts
export interface SubmitLeaveInput {
  startDate: string;
  endDate: string;
  reason: string;
  isSupervisorUnavailable?: boolean;
  substituteReviewerId?: string | null;
  requiresHrdReview?: boolean;
}

export function submitLeaveRequest(actorId: string, input: SubmitLeaveInput): Promise<LeaveRequest> {
  return api<LeaveRequest>("/leave-requests", actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css

Tambahkan tata letak checkbox dan pilihan peninjau pengganti

Menambahkan styling CSS untuk container opsi atasan berhalangan (.leave-form__checkbox), field grup pemilihan peninjau pengganti (.leave-form__substitute-group), serta badge peran pada item tinjauan cuti (.leave-review__badge).

- Elemen dengan class .leave-form__checkbox menampilkan checkbox dan label secara horizontal.
- Elemen .leave-form__substitute-group menampilkan latar belakang kontras halus dan border sesuai design token.
- Komponen review dengan .leave-review__badge memiliki format tag bulat.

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

.leave-form__substitute-group {
  display: grid;
  gap: 12px;
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
  border: 1px solid var(--color-line);
}

.leave-review__badge {
  display: inline-block;
  margin-left: 8px;
  padding: 2px 8px;
  font-size: 0.75rem;
  border-radius: 999px;
  background: var(--color-line);
  color: var(--color-ink-muted);
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui form pengajuan untuk mendukung atasan berhalangan dan peninjau pengganti

Menambahkan state isSupervisorUnavailable, substituteReviewerId, dan requiresHrdReview ke LeaveRequestForm. Menerima props employees (atau daftar manager pengganti) untuk memilih peninjau pengganti. Menampilkan checkbox 'Atasan berhalangan' (GW-LV-HALANGAN); jika dicentang, tampilkan opsi pemilihan atasan pengganti dan checkbox peninjauan HRD (GW-LV-WAKIL-SPLIT). Berikan validasi pada sisi klien: jika atasan berhalangan aktif, minimal salah satu opsi harus dipilih.

- Form menampilkan checkbox 'Atasan berhalangan'.
- Saat checkbox dicentang, pilihan dropdown atasan pengganti dan checkbox 'Tinjau oleh HRD' muncul.
- Jika checkbox atasan berhalangan dicentang namun tidak ada peninjau yang dipilih, form menampilkan pesan galat 'Pilih minimal satu peninjau pengganti: atasan pengganti atau HRD.' dan membatalkan submit.
- submitLeaveRequest mengirimkan isSupervisorUnavailable, substituteReviewerId, dan requiresHrdReview dengan benar.

```tsx
interface LeaveRequestFormProps {
  actorId: string;
  managers: Employee[];
  onSubmitted: (request: LeaveRequest) => void;
}

export function LeaveRequestForm({ actorId, managers, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [isSupervisorUnavailable, setIsSupervisorUnavailable] = useState(false);
  const [substituteReviewerId, setSubstituteReviewerId] = useState("");
  const [requiresHrdReview, setRequiresHrdReview] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (endDate < startDate) {
      setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
    if (isSupervisorUnavailable && !substituteReviewerId && !requiresHrdReview) {
      setError("Pilih minimal satu peninjau pengganti: atasan pengganti atau HRD.");
      return;
    }
    setSending(true);
    try {
      const created = await submitLeaveRequest(actorId, {
        startDate,
        endDate,
        reason,
        isSupervisorUnavailable,
        substituteReviewerId: substituteReviewerId || null,
        requiresHrdReview,
      });
      setStartDate("");
      setEndDate("");
      setReason("");
      setIsSupervisorUnavailable(false);
      setSubstituteReviewerId("");
      setRequiresHrdReview(false);
      onSubmitted(created);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim. Coba lagi.");
    } finally {
      setSending(false);
    }
  }
  // JSX menyertakan checkbox isSupervisorUnavailable dan conditional container .leave-form__substitute-group
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Perbarui filter antrean peninjauan untuk mendukung peninjau pengganti dan HRD

Perbarui logika penentuan permintaan yang menunggu review dari actor saat ini. Jika peran aktor adalah HRD (LV-033), sertakan permintaan dengan requiresHrdReview = true yang belum diputuskan aktor. Jika aktor dipilih sebagai substituteReviewerId (LV-032), sertakan permintaan tersebut. Berikan badge keterangan peninjau (misal: 'Peninjau Pengganti' atau 'HRD') pada ReviewItem.

- Pengguna dengan peran HRD dapat melihat permintaan yang memerlukan peninjauan HRD (requiresHrdReview = true).
- Atasan pengganti yang ditugaskan dapat melihat permintaan yang menunjuk dirinya (substituteReviewerId = actorId).
- Permintaan normal (atasan tidak berhalangan) hanya tampil untuk manager terkait dan tidak tampil untuk HRD kecuali diminta.

```tsx
interface LeaveReviewPanelProps {
  actorId: string;
  actorRole?: string;
  requests: LeaveRequest[];
  onDecided: (request: LeaveRequest) => void;
}

export function LeaveReviewPanel({ actorId, actorRole, requests, onDecided }: LeaveReviewPanelProps) {
  const waiting = requests.filter((r) => {
    if (r.status !== "SUBMITTED" || r.employeeId === actorId) return false;
    if (r.isSupervisorUnavailable) {
      const isAssignedSubstitute = r.substituteReviewerId === actorId;
      const isAssignedHrd = actorRole === "hrd" && r.requiresHrdReview;
      return isAssignedSubstitute || isAssignedHrd;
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
            <ReviewItem key={request.id} actorId={actorId} request={request} onDecided={onDecided} />
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Perbarui LeaveWorkspace untuk meneruskan data karyawan dan peran peninjau baru

Perbarui komponen LeaveWorkspace untuk mengekstrak daftar manajer (actor.role === 'manager') dan meneruskannya ke LeaveRequestForm. Perbarui juga pemanggilan LeaveReviewPanel dengan menyertakan actorRole dari aktor yang sedang aktif (termasuk peran 'hrd').

- Dropdown 'Masuk sebagai' mendukung aktor berstatus peran HRD.
- LeaveReviewPanel dirender untuk pengguna berstatus manager atau hrd.
- Daftar managers diteruskan ke LeaveRequestForm tanpa menyertakan pemohon sendiri.

```tsx
  const actor = employees.find((e) => e.id === actorId);
  const manager = actor?.role === "manager";
  const isReviewer = manager || actor?.role === "hrd";
  const managers = employees.filter((e) => e.role === "manager" && e.id !== actorId);

  return (
    <main className="leave-page">
      {/* ... header ... */}
      <div className="leave-grid">
        <LeaveRequestForm actorId={actorId} managers={managers} onSubmitted={reload} />
        <div className="leave-stack">
          {isReviewer && (
            <LeaveReviewPanel
              actorId={actorId}
              actorRole={actor?.role}
              requests={requests}
              onDecided={reload}
            />
          )}
          <LeaveList title="Riwayat pengajuan" requests={requests} showEmployee={isReviewer} />
        </div>
      </div>
    </main>
  );
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestValidatesSubstituteReviewers

Uji validasi peninjau pengganti saat atasan berhalangan pada NewRequest

Tambahkan unit test baru pada backend/internal/leave/domain/leave_request_test.go untuk memverifikasi aturan inclusive gateway GW-LV-WAKIL-SPLIT. Uji bahwa saat isSupervisorUnavailable bernilai true, pengajuan tanpa atasan pengganti dan tanpa flag HRD akan menghasilkan ErrReviewerRequired. Uji pula bahwa pengajuan berhasil dibuat jika memilih salah satu (atasan pengganti saja, HRD saja) atau keduanya.

- TestNewRequestValidatesSubstituteReviewers memverifikasi pengembalian ErrReviewerRequired saat isSupervisorUnavailable bernilai true tetapi tidak ada peninjau pengganti atau HRD yang dipilih
- Pengujian berhasil (pass) jika salah satu atau kedua opsi peninjau pengganti diset
- Semua test pada package domain lulus via `go test ./internal/leave/domain/...`

```go
func TestNewRequestValidatesSubstituteReviewers(t *testing.T) {
	sub := "e-sub"
	// Tanpa peninjau pengganti saat berhalangan -> gagal
	_, err := NewRequestWithReviewers(rina, day(17), day(19), "Acara", now, true, nil, false)
	if !errors.Is(err, ErrReviewerRequired) {
		t.Fatalf("want ErrReviewerRequired, got %v", err)
	}

	// Memilih salah satu: HRD saja -> sukses
	req, err := NewRequestWithReviewers(rina, day(17), day(19), "Acara", now, true, nil, true)
	if err != nil || !req.RequiresHRDReview || req.SubstituteReviewerID != nil {
		t.Fatalf("unexpected req HRD: %+v, %v", req, err)
	}

	// Memilih keduanya: atasan pengganti dan HRD -> sukses
	req2, err := NewRequestWithReviewers(rina, day(17), day(19), "Acara", now, true, &sub, true)
	if err != nil || *req2.SubstituteReviewerID != sub || !req2.RequiresHRDReview {
		t.Fatalf("unexpected req both: %+v, %v", req2, err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui test double Store in-memory untuk mendukung data dan review peninjau pengganti

Perbarui mock Store di package backend/internal/leave/leavetest agar memiliki pegawai beraneka peran termasuk RoleHRD ('e-hrd'), mendukung penyimpanan review peninjau pengganti melalui metode SaveReviewerDecision, dan mengevaluasi status akhir (finalStatus) pada Saved request.

- leavetest.NewStore menyertakan peran HRD ('e-siti') dan manajer alternatif ('e-agus')
- leavetest.Store mengimplementasikan SaveReviewerDecision sesuai kontrak interface adapter postgres
- Pencatatan review memperbarui status Saved saat finalStatus terisi

```go
func NewStore() *Store {
	return &Store{
		People: map[string]domain.Employee{
			"e-rina":  {ID: "e-rina", Name: "Rina", Role: domain.RoleEmployee},
			"e-dimas": {ID: "e-dimas", Name: "Dimas", Role: domain.RoleEmployee},
			"e-budi":  {ID: "e-budi", Name: "Budi", Role: domain.RoleManager},
			"e-agus":  {ID: "e-agus", Name: "Agus", Role: domain.RoleManager},
			"e-siti":  {ID: "e-siti", Name: "Siti", Role: domain.RoleHRD},
		},
		Saved: map[string]domain.LeaveRequest{},
	}
}

func (s *Store) SaveReviewerDecision(_ context.Context, reqID, reviewerID, roleType, status, note, finalStatus string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	r, ok := s.Saved[reqID]
	if !ok {
		return domain.ErrNotFound
	}
	if finalStatus != "" {
		r.Status = domain.Status(finalStatus)
		r.ReviewNote = note
		s.Saved[reqID] = r
	}
	s.Log = append(s.Log, Event{reqID, status})
	return nil
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestReviewAlternateReviewersInclusiveRules

Uji alur review peninjau pengganti dan aturan inklusif penggabungan keputusan pada Service

Tambahkan unit test di backend/internal/leave/application/service_test.go untuk menguji: (1) pengajuan dengan atasan berhalangan dan peninjau ganda (atasan pengganti dan HRD), (2) otorisasi peninjau pengganti (LV-032) dan HRD (LV-033), (3) aturan GW-LV-DECISION: cuti disetujui hanya jika kedua peninjau menyetujui, dan (4) satu penolakan langsung mengubah status menjadi REJECTED.

- Test memverifikasi bahwa persetujuan dari salah satu peninjau tidak langsung menjadikan status APPROVED jika HRD juga diwajibkan
- Test memverifikasi status menjadi APPROVED setelah seluruh peninjau yang ditugaskan memberikan persetujuan
- Test memverifikasi jika salah satu peninjau menolak, status langsung menjadi REJECTED

```go
func TestReviewAlternateReviewersInclusiveRules(t *testing.T) {
	ctx := context.Background()
	store := leavetest.NewStore()
	svc := service(store)
	sub := "e-agus"

	// Ajukan cuti dengan peninjau pengganti dan HRD
	req, err := svc.Submit(ctx, "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Liburan",
		IsSupervisorUnavailable: true,
		SubstituteReviewerID: &sub,
		RequiresHRDReview: true,
	})
	if err != nil {
		t.Fatalf("submit failed: %v", err)
	}

	// Peninjau pertama (atasan pengganti) menyetujui, status belum final APPROVED
	dec1, err := svc.Review(ctx, "e-agus", req.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("substitute approve failed: %v", err)
	}
	if dec1.Status == domain.StatusApproved {
		t.Fatalf("should not be final approved yet, got %v", dec1.Status)
	}

	// Peninjau kedua (HRD) menyetujui -> status final APPROVED
	dec2, err := svc.Review(ctx, "e-siti", req.ID, domain.DecisionApprove, "")
	if err != nil || dec2.Status != domain.StatusApproved {
		t.Fatalf("hrd approve failed: %v, status: %v", err, dec2.Status)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitWithAlternateReviewersAndHRDReview

Uji endpoint API HTTP untuk pengajuan peninjau pengganti dan persetujuan HRD

Tambahkan test pada backend/internal/leave/adapter/http/handler_test.go untuk memastikan endpoint POST /api/v1/leave-requests menerima payload isSupervisorUnavailable, substituteReviewerId, dan requiresHrdReview, serta endpoint approve dapat dipanggil oleh aktor HRD.

- call POST /api/v1/leave-requests dengan data peninjau pengganti mengembalikan status 201 Created
- call POST /api/v1/leave-requests/{id}/approve dengan header aktor HRD ('e-siti') mengembalikan status 200 OK
- `go test ./internal/leave/adapter/http/...` lulus tanpa error

```go
func TestSubmitWithAlternateReviewersAndHRDReview(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	payload := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Cuti","isSupervisorUnavailable":true,"substituteReviewerId":"e-agus","requiresHrdReview":true}`

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// HRD menyetujui
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-siti", `{}`)
	if code != http.StatusOK {
		t.Fatalf("hrd approve: %d %v", code, body)
	}
}
```

## S16 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm

Uji interaksi form pengajuan untuk atasan berhalangan dan pilihan peninjau pengganti

Perbarui LeaveRequestForm test di frontend/features/leave/leave-request-form.test.tsx untuk menguji: (1) opsi checkbox 'Atasan berhalangan' memunculkan dropdown manajer pengganti dan checkbox HRD, (2) validasi gagal jika atasan berhalangan dicentang namun tidak ada peninjau pengganti atau HRD yang dipilih, dan (3) submitLeaveRequest dipanggil dengan nilai field isSupervisorUnavailable, substituteReviewerId, dan requiresHrdReview.

- Pesan error alert muncul jika checkbox atasan berhalangan aktif tanpa peninjau terpilih
- Fungsi submitLeaveRequest dipanggil dengan payload peninjau pengganti yang sesuai saat form disubmit valid
- Semua test vitest pada frontend/features/leave/leave-request-form.test.tsx lulus

```tsx
it("validates substitute reviewer when supervisor is unavailable", async () => {
  const managers = [{ id: "e-agus", name: "Agus", role: "manager" }];
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" managers={managers} onSubmitted={vi.fn()} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara");
  await user.click(screen.getByLabelText(/Atasan berhalangan/i));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(screen.getByRole("alert")).toHaveTextContent("Pilih minimal satu peninjau pengganti: atasan pengganti atau HRD.");
  expect(submit).not.toHaveBeenCalled();

  await user.click(screen.getByLabelText(/Tinjau oleh HRD/i));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    isSupervisorUnavailable: true,
    requiresHrdReview: true,
  }));
});
```

## S17 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Uji penapisan antrean review panel untuk peninjau pengganti dan HRD

Perbarui frontend/features/leave/leave-review-panel.test.tsx untuk memverifikasi bahwa: (1) aktor dengan peran 'hrd' melihat permintaan yang memiliki requiresHrdReview = true, (2) aktor peninjau pengganti melihat permintaan yang mencantumkan dirinya sebagai substituteReviewerId, dan (3) manajer biasa yang bukan peninjau pengganti tidak melihat permintaan yang dialihkan ke peninjau pengganti.

- LeaveReviewPanel dengan actorRole 'hrd' hanya menampilkan permintaan dengan requiresHrdReview = true yang masih SUBMITTED
- LeaveReviewPanel untuk substituteReviewerId menampilkan permintaan yang relevan
- Test suite pada frontend/features/leave/leave-review-panel.test.tsx lulus

```tsx
it("shows requests requiring HRD review to an HRD actor", () => {
  const hrdRequest: api.LeaveRequest = {
    ...base,
    id: "r-hrd",
    isSupervisorUnavailable: true,
    requiresHrdReview: true,
  };
  render(
    <LeaveReviewPanel
      actorId="e-siti"
      actorRole="hrd"
      requests={[hrdRequest, base]}
      onDecided={vi.fn()}
    />
  );

  expect(screen.getAllByRole("listitem")).toHaveLength(1);
  expect(screen.getByText(/Rina/)).toBeInTheDocument();
});

it("shows requests assigned to a substitute reviewer", () => {
  const subRequest: api.LeaveRequest = {
    ...base,
    id: "r-sub",
    isSupervisorUnavailable: true,
    substituteReviewerId: "e-agus",
  };
  render(
    <LeaveReviewPanel
      actorId="e-agus"
      actorRole="manager"
      requests={[subRequest]}
      onDecided={vi.fn()}
    />
  );

  expect(screen.getAllByRole("listitem")).toHaveLength(1);
});
```

## Risiko

- Bagaimana aturan penentuan apakah seorang karyawan berperan sebagai HRD atau atasan pengganti yang berhak meninjau diverifikasi jika seorang karyawan memiliki lebih dari satu atasan di organisasi?
- Apakah catatan penolakan dari peninjau pertama langsung membatalkan tugas peninjau kedua yang belum sempat meninjau sebelum permintaan berstatus REJECTED?
- Apakah atasan pengganti yang dipilih harus dibatasi pada atasan tertentu (misal: satu departemen/level yang sama) atau bisa siapa saja yang berposisi manajer? BPMN tidak menspesifikasikan batasan validasi hubungan organisasi atasan pengganti.
- Bagaimana urutan tinjauan jika memilih keduanya (atasan pengganti dan HRD)? Apakah sepenuhnya paralel dan independen, atau ada urutan hierarki tertentu?
- Apakah karyawan dapat memilih atasan langsungnya sendiri sebagai atasan pengganti jika ia mengajukan permohonan dengan opsi berhalangan?
- Apakah peninjau pengganti (atasan pengganti atau HRD) dapat melihat review/catatan yang diberikan peninjau lain sebelum dirinya memberikan keputusan?
- Apakah peninjau pengganti harus merupakan atasan di departemen yang sama atau bebas memilih manajer mana pun yang tersedia di perusahaan?
- Jika salah satu peninjau telah menolak, apakah peninjau lainnya tetap perlu atau masih bisa memberikan tinjauan mereka sebelum notifikasi penolakan akhir dikirimkan?
