# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:49 UTC

## Ringkasan

Rencana perubahan memperbarui alur persetujuan cuti dengan menambahkan pilihan penunjukan karyawan pengganti tugas dan/atau pengisian catatan tim sebelum cuti disetujui. Perubahan mencakup pembuatan migrasi tabel leave_requests, pembaruan lapisan domain, service, HTTP API, antarmuka peninjauan di frontend, serta pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible stack task: when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah identitas karyawan pengganti harus divalidasi agar tidak sama dengan pemohon dan bukan diri atasan yang menyetujui?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti tugas pada basis data jika belum ada kolom yang ditentukan di migrasi?
- **Perlu dikonfirmasi**: Apakah ada validasi tambahan yang diperlukan saat persetujuan dialihkan ke tugas tumpuk baru?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi jika atasan memilih opsi penunjukan pengganti, atau boleh dikosongkan jika hanya mencatat catatan untuk tim?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi jika opsi pengganti dipilih pada gateway OR?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4, S5, S6 | S8, S9 | S11 |
| Tunjuk pengganti tugas · `ADD_DECISION` | S1, S2 | S3, S4, S5, S6 | S8 | S11 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S10 | S11, S12 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S11, S12 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom pengganti tugas dan catatan tim pada tabel leave_requests

**CREATE** `backend/migrations/000003_add_replacement_and_team_note.up.sql` · disimpulkan · 100%

Membuat file migrasi SQL backend/migrations/000003_add_replacement_and_team_note.up.sql untuk menambahkan kolom replacement_id (merujuk ke employees.id) dan team_note (TEXT DEFAULT '') ke tabel leave_requests. Menambahkan constraint bahwa pemohon tidak boleh menjadi pengganti sendiri, serta aturan penjaga bahwa ketika status APPROVED, setidaknya replacement_id atau team_note harus terisi sesuai aturan keputusan.

**Alasan:** Sesuai perubahan C1, C2, C4, dan C5 serta diagram alur proses, saat atasan menyetujui cuti, atasan harus menunjuk pengganti (LV-021), menulis catatan untuk tim (LV-022), atau keduanya. Kolom dan constraint baru diperlukan untuk menyimpan data ini di database.

```sql
ALTER TABLE leave_requests
    ADD COLUMN replacement_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_replacement_not_applicant CHECK (replacement_id IS NULL OR replacement_id <> employee_id),
    ADD CONSTRAINT check_approval_details CHECK (
        status <> 'APPROVED' OR (replacement_id IS NOT NULL OR team_note <> '')
    );
```

**Kriteria penerimaan:**

- Migrasi 000003_add_replacement_and_team_note.up.sql berhasil dijalankan pada PostgreSQL.
- Kolom replacement_id bertipe TEXT dan team_note bertipe TEXT berhasil ditambahkan ke tabel leave_requests.
- Constraint check_replacement_not_applicant menolak jika replacement_id sama dengan employee_id.
- Constraint check_approval_details menolak baris dengan status 'APPROVED' jika replacement_id bernilai NULL dan team_note bernilai string kosong.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S2. Buat migrasi rollback untuk penambahan kolom replacement_id dan team_note

**CREATE** `backend/migrations/000003_add_replacement_and_team_note.down.sql` · disimpulkan · 100%

Membuat file migrasi rollback backend/migrations/000003_add_replacement_and_team_note.down.sql untuk menghapus constraint check_approval_details, check_replacement_not_applicant, dan kolom team_note serta replacement_id dari leave_requests.

**Alasan:** Setiap file migrasi up pada proyek memerlukan padanan down migrasi untuk memfasilitasi rollback skema database.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_approval_details,
    DROP CONSTRAINT IF EXISTS check_replacement_not_applicant,
    DROP COLUMN IF EXISTS team_note,
    DROP COLUMN IF EXISTS replacement_id;
```

**Kriteria penerimaan:**

- Migrasi 000003_add_replacement_and_team_note.down.sql berhasil dieksekusi tanpa error.
- Constraint dan kolom yang ditambahkan pada migrasi up terhapus bersih.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui SaveDecision untuk menyimpan replacement_id, team_note, dan transisi status

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Memperbarui kueri SQL UPDATE dan scan pada backend/internal/leave/adapter/postgres/store.go untuk memperbarui nilai replacement_id dan team_note sekaligus memvalidasi status transisi dari SUBMITTED ke status baru (APPROVED). Pencatatan event di leave_events juga tetap mencatat transisi status dokumen dan data perubahan.

**Alasan:** Aktivitas LV-021 ('Tunjuk pengganti tugas') dan LV-022 ('Tulis catatan untuk tim') dieksekusi saat persetujuan oleh atasan, mentransisikan dokumen dari status SUBMITTED menjadi APPROVED dengan data pengganti dan catatan tim.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5, replacement_id = $6, team_note = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt, req.ReplacementID, req.TeamNote)
		if err != nil {
			return fmt.Errorf("save decision: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Kueri UPDATE dalam SaveDecision memperbarui status, reviewer_id, review_note, decided_at, replacement_id, dan team_note.
- Guard WHERE status = 'SUBMITTED' mencegah transisi status ganda pada permintaan yang sama.
- Tabel leave_events mencatat rekaman event dengan status transisi yang sesuai.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui fungsi Decide dan entitas LeaveRequest untuk pengganti tugas dan catatan tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Tambahkan field BackupEmployeeID dan TeamNote pada entitas LeaveRequest, serta perbarui DecideParams atau signature Decide untuk menerima backupEmployeeID dan teamNote. Tambahkan validasi guard bahwa saat DecisionApprove, atasan harus menunjuk pengganti atau mengisi catatan tim (atau keduanya: minimal salah satu), dan pengganti tidak boleh pemohon cuti itu sendiri.

**Alasan:** Sesuai kontrak diagram C1, C2, C4, dan C5, saat menyetujui, atasan menunjuk pengganti (bukan pemohon), menulis catatan tim, atau keduanya (minimal satu).

```go
var (
	ErrApprovalOptionsRequired = errors.New("at least backup employee or team note must be provided")
	ErrInvalidBackup           = errors.New("backup employee cannot be the requester")
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, backupEmployeeID string, teamNote string, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if req.EmployeeID == reviewer.ID {
		return LeaveRequest{}, ErrSelfReview
	}
	if req.Status != StatusSubmitted {
		return LeaveRequest{}, ErrNotPending
	}
	note = strings.TrimSpace(note)
	backupEmployeeID = strings.TrimSpace(backupEmployeeID)
	teamNote = strings.TrimSpace(teamNote)
	next := req
	switch decision {
	case DecisionApprove:
		if backupEmployeeID == "" && teamNote == "" {
			return LeaveRequest{}, ErrApprovalOptionsRequired
		}
		if backupEmployeeID != "" && backupEmployeeID == req.EmployeeID {
			return LeaveRequest{}, ErrInvalidBackup
		}
		next.Status = StatusApproved
		next.BackupEmployeeID = backupEmployeeID
		next.TeamNote = teamNote
	case DecisionReject:
		if note == "" {
			return LeaveRequest{}, ErrNoteRequired
		}
		next.Status = StatusRejected
	default:
		return LeaveRequest{}, ErrUnknownDecision
	}
	decided := now
	next.ReviewerID = reviewer.ID
	next.ReviewNote = note
	next.DecidedAt = &decided
	return next, nil
}
```

**Kriteria penerimaan:**

- Memanggil Decide dengan DecisionApprove tanpa backupEmployeeID dan tanpa teamNote mengembalikan ErrApprovalOptionsRequired.
- Memanggil Decide dengan DecisionApprove dan backupEmployeeID sama dengan req.EmployeeID mengembalikan ErrInvalidBackup.
- Memanggil Decide dengan DecisionApprove dan salah satu atau kedua field terisi mengembalikan LeaveRequest dengan status StatusApproved dan field tersimpan.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui Service.Review untuk menerima dan meneruskan parameter pengganti dan catatan tim

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui method Review pada struct Service agar menerima backupEmployeeID dan teamNote, memverifikasi eksistensi backupEmployee jika diisi melalui Store.Employee, lalu meneruskannya ke domain.Decide.

**Alasan:** Service application mengorkestrasi use case persetujuan cuti dan memastikan aturan bisnis pada domain dijalankan dengan parameter lengkap.

```go
func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note, backupEmployeeID, teamNote string) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if backupEmployeeID != "" {
		if _, err := s.Store.Employee(ctx, backupEmployeeID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	decided, err := domain.Decide(req, reviewer, decision, note, backupEmployeeID, teamNote, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Service.Review berhasil menyimpan keputusan persetujuan saat data valid.
- Service.Review mengembalikan error jika backupEmployeeID tidak ditemukan dalam Store.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui HTTP handler reviewInput dan handler review/approve

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Tambahkan field BackupEmployeeID dan TeamNote pada struct reviewInput di handler HTTP, serta daftarkan mapping domain error baru di tabel failure handler. Teruskan field baru tersebut ke Service.Review.

**Alasan:** Endpoint HTTP harus mampu menerima input penunjukan pengganti tugas dan catatan tim dari request body JSON saat menyetujui cuti.

```go
type reviewInput struct {
	Note             string `json:"note"`
	BackupEmployeeID string `json:"backupEmployeeId"`
	TeamNote         string `json:"teamNote"`
}

func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	var in reviewInput
	if !decode(w, r, &in) {
		return
	}
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), decision, in.Note, in.BackupEmployeeID, in.TeamNote)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- Request POST ke endpoint approve menerima JSON dengan backupEmployeeId dan teamNote.
- Error validasi domain dipetakan ke status HTTP dan problem code yang sesuai oleh fungsi fail.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Perbarui fungsi API client approveLeaveRequest pada frontend

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Bergantung pada: S4, S5

Perbarui approveLeaveRequest agar menerima parameter atau payload ApproveInput yang mencakup note, backupEmployeeId, dan teamNote, lalu mengirimkannya sebagai body JSON pada request POST.

**Alasan:** Klien frontend perlu mengirimkan data penunjukan pengganti dan catatan tim saat memanggil API persetujuan cuti.

```ts
export interface ApproveLeaveInput {
  note?: string;
  backupEmployeeId?: string;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch */
export function approveLeaveRequest(actorId: string, id: string, input: ApproveLeaveInput = {}): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Fungsi approveLeaveRequest mengirim payload JSON berisi backupEmployeeId dan teamNote ke endpoint /api/v1/leave-requests/:id/approve.
- Fungsi approveLeaveRequest mengembalikan Promise<LeaveRequest> yang sesuai.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:72-78` (exemplar)

#### S8. Tambahkan form penunjukan pengganti tugas dan catatan tim pada panel tinjauan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Modifikasi komponen ReviewItem di dalam file leave-review-panel.tsx untuk menyediakan pilihan pengganti tugas (dropdown/input karyawan pengganti) dan textarea catatan untuk tim saat menyetujui permohonan. Sertakan validasi minimal salah satu (pengganti tugas atau catatan tim) harus diisi sebelum menyetujui, serta pastikan pengganti bukan pemohon.

**Alasan:** Sesuai keputusan analis dan diagram proses BPMN (C1, C2, C4, C5), atasan wajib menunjuk pengganti (bukan pemohon), menulis catatan tim, atau keduanya ketika menyetujui cuti.

```tsx
const [substituteId, setSubstituteId] = useState("");
const [teamNote, setTeamNote] = useState("");
const [validationError, setValidationError] = useState<string | null>(null);

async function handleApprove() {
  if (!substituteId && !teamNote.trim()) {
    setValidationError("Harap tunjuk pengganti, tulis catatan tim, atau keduanya.");
    return;
  }
  if (substituteId === request.employeeId) {
    setValidationError("Pengganti harus karyawan lain, bukan pemohon.");
    return;
  }
  setSubmitting(true);
  try {
    await approveLeaveRequest(actorId, request.id, { substituteId, teamNote });
    onDecided();
  } catch (err) {
    setValidationError("Gagal menyetujui permohonan.");
  } finally {
    setSubmitting(false);
  }
}
```

**Kriteria penerimaan:**

- Form review menyediakan input/select untuk pengganti tugas dan textarea untuk catatan tim.
- Tombol setujui menampilkan error validasi jika atasan tidak mengisi pengganti tugas maupun catatan tim.
- Error validasi muncul jika pengganti tugas yang dipilih sama dengan pemohon cuti.
- Fungsi approveLeaveRequest dipanggil dengan data substituteId dan teamNote yang diisi saat persetujuan berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S9. Teruskan daftar karyawan ke LeaveReviewPanel untuk opsi pengganti tugas

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Bergantung pada: S6

Perbarui pemanggilan LeaveReviewPanel di frontend/features/leave/leave-workspace.tsx dengan mengoper prop daftar karyawan (employees) agar atasan dapat memilih karyawan pengganti tugas dari daftar rekan kerja yang tersedia.

**Alasan:** Komponen LeaveReviewPanel membutuhkan referensi daftar karyawan selain pemohon untuk mengisi pilihan penunjukan pengganti tugas (LV-021).

```tsx
<LeaveReviewPanel
  actorId={actorId}
  requests={requests}
  employees={employees}
  onDecided={reload}
/>
```

**Kriteria penerimaan:**

- LeaveReviewPanel menerima prop employees dari LeaveWorkspace.
- Daftar karyawan yang dimuat di workspace diteruskan dan dapat diakses oleh komponen peninjauan cuti.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Tambahkan gaya tampilan form penunjukan pengganti tugas dan catatan tim

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Tambahkan selector class CSS baru di frontend/features/leave/leave.css untuk menata area input tambahan pada panel peninjauan cuti, seperti penataan form penunjukan pengganti (.leave-review__assign) dan catatan tim (.leave-review__note).

**Alasan:** Sesuai checklist style.screen C4, komponen input penunjukan pengganti dan catatan tim membutuhkan penataan tata letak visual yang selaras dengan komponen leave lainnya.

```css
.leave-review__extra {
  display: grid;
  gap: 12px;
  margin: 12px 0;
  padding: 12px;
  background: var(--color-page);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}

.leave-review__field {
  display: grid;
  gap: 4px;
  font-size: 0.875rem;
}
```

**Kriteria penerimaan:**

- Form input tambahan memiliki styling konsisten dengan design token sistem (menggunakan var(--color-line), var(--radius), dan var(--color-page)).
- Elemen input dan label tersusun rapi pada tampilan mobile dan desktop.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S11. Perbarui pengujian alur persetujuan untuk mencakup penunjukan pengganti tugas dan catatan tim

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Modifikasi TestReviewRecordsTheBranchTask dan tambahkan pengujian kasus persetujuan dengan kombinasi opsi pengganti tugas (ada_pengganti -> LV-021), catatan tim (ada_catatan_tim -> LV-022), atau keduanya, serta validasi bahwa salah satu harus diisi dan pengganti tidak boleh pemohon.

**Alasan:** Sesuai keputusan analis dan aturan bisnis diagram (C1, C2, C4, C5), persetujuan kini memerlukan penunjukan pengganti, catatan tim, atau keduanya, serta menolak jika pemohon ditunjuk sebagai pengganti.

```go
func TestReviewApprovalBranches(t *testing.T) {
	cases := []struct {
		name        string
		replacement string
		teamNote    string
		wantErr     bool
	}{
		{"only replacement", "e-dimas", "", false},
		{"only team note", "", "Tolong bantu backup", false},
		{"both", "e-dimas", "Tolong bantu backup", false},
		{"neither", "", "", true},
		{"self replacement", "e-rina", "", true},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			svc := service(store)
			created, _ := svc.Submit(context.Background(), "e-rina", input)
			_, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "", c.replacement, c.teamNote)
			if (err != nil) != c.wantErr {
				t.Fatalf("err = %v, wantErr = %v", err, c.wantErr)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil jika hanya menyertakan pengganti yang valid
- Pengujian berhasil jika hanya menyertakan catatan tim
- Pengujian berhasil jika menyertakan keduanya
- Pengujian gagal jika pengganti dan catatan tim sama-sama kosong
- Pengujian gagal jika pengganti adalah pemohon cuti itu sendiri

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S12. Uji interaksi komponen LeaveReviewPanel untuk input pengganti tugas dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Perbarui dan tambahkan pengujian komponen LeaveReviewPanel untuk memverifikasi bahwa field pengganti tugas dan catatan untuk tim ditampilkan, validasi minimal salah satu field terisi sebelum tombol persetujuan dieksekusi, dan parameter pengganti serta catatan tim dikirimkan ke API.

**Alasan:** Perubahan UI pada panel review mengharuskan atasan mengisi pengganti tugas atau catatan untuk tim saat menyetujui permohonan cuti sesuai persyaratan C4 dan C5.

```tsx
it("approves with replacement and team note", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.type(screen.getByLabelText(/pengganti/i), "Dimas");
  await userEvent.type(screen.getByLabelText(/catatan tim/i), "Handle tiket support");
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1", expect.objectContaining({
    replacement: "Dimas",
    teamNote: "Handle tiket support",
  }));
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Elemen input pengganti tugas dan catatan tim dirender pada panel review
- Fungsi approveLeaveRequest dipanggil dengan data pengganti dan catatan tim saat formulir persetujuan disubmit
- Formulir menolak submit atau menonaktifkan tombol jika kedua input kosong

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S3, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: ditangani (S8, S9)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S11)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S3, S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S11)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Penghapusan cabang keputusan 'Disetujui' ditangani secara bersamaan dengan penambahan cabang dan tugas baru melalui alur kerja UI yang ada.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Keputusan disetujui tidak dihapus dari sistem, melainkan dialihkan alurnya ke tugas tumpuk baru yang ditangani oleh perubahan terkait (C1, C2).)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: tidak berlaku (Transisi status utama untuk permintaan cuti yang disetujui tetap menggunakan status APPROVED yang ada.)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak ada perubahan skema database yang diperlukan untuk penghapusan cabang ini karena struktur tabel permintaan cuti dan event tetap sama.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan akan dicakup oleh skenario pengujian tugas baru yang ditambahkan pada edit terkait.)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-021` `style.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-021` `api.errors`: tidak berlaku (Validasi aturan bisnis baru ditangani langsung oleh logika use case dan pemetaan error yang sudah ada.)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-021` `ui.status_label`: tidak berlaku (Label status tidak bertambah karena tidak ada status baru yang diperkenalkan pada proses ini.)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-021` `test.ui`: ditangani (S12)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-022` `style.screen`: tidak berlaku (Gaya CSS yang ada sudah mencukupi komponen form dan panel peninjauan cuti tanpa memerlukan token atau file gaya baru.)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-022` `api.errors`: tidak berlaku (Tidak ada aturan validasi baru yang memunculkan error HTTP baru selain dari aturan konflik atau otorisasi yang sudah ada.)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-022` `ui.status_label`: tidak berlaku (Label status tidak berubah karena penambahan tugas baru berupa catatan tim dan penunjukan pengganti tidak memperkenalkan status baru pada dokumen cuti.)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-022` `test.ui`: ditangani (S12)

## Asumsi

- Pengganti tugas dan catatan tim bersifat opsional tetapi minimal salah satu harus diisi saat persetujuan jika dipilih, sesuai dengan catatan diagram.
- Struktur basis data migrasi baru mengikuti penomoran urut berikutnya.
- Pengganti tugas disimpan sebagai data tambahan pada permintaan cuti yang disetujui.
- Catatan untuk tim disimpan sebagai bagian dari proses persetujuan.
- Perubahan C3 (REMOVE_BRANCH) adalah bagian dari perombakan alur persetujuan di mana jalur langsung dari peninjauan ke pencatatan cuti disetujui digantikan oleh alur baru melalui tugas tumpuk.
- Pengganti tugas dipilih dari daftar karyawan aktif selain pemohon.
- Catatan untuk tim dan penunjukan pengganti bersifat opsional namun memenuhi aturan setidaknya salah satu terisi saat disetujui.
- Pengganti tugas dipilih dari daftar karyawan yang bukan pemohon cuti.
- Catatan untuk tim bersifat opsional atau wajib berdasarkan kondisi OR yang ditentukan dalam catatan diagram.

## Risiko

- Apakah permohonan cuti yang sudah ada dalam database berstatus APPROVED sebelum migrasi 000003 akan melanggar CHECK constraint check_approval_details jika replacement_id NULL dan team_note kosong? Migrasi mungkin memerlukan nilai default atau pengecekan bersyarat.
- Apakah ada batasan durasi atau kapasitas cuti untuk karyawan pengganti yang ditunjuk saat atasan memilih pengganti tugas?
- Apakah ada batasan jabatan atau departemen tertentu bagi karyawan yang dapat ditunjuk sebagai pengganti tugas selain aturan bahwa ia bukan pemohon?
- Apakah ada kebutuhan status perantara (seperti PENDING_REPLACEMENT) saat transisi LV-021 atau LV-022 berlangsung, atau apakah penunjukan pengganti dan penulisan catatan disatukan secara atomik dalam satu langkah persetujuan atasan sebelum menjadi APPROVED?
- Jika kedua kondisi percabangan (ada_pengganti dan ada_catatan_tim) diizinkan dieksekusi bersamaan, pastikan semantik gateway pada diagram bisnis sesuai (apakah Inclusive OR atau Exclusive OR).
- Pemberian constraint database CHECK yang terlalu ketat pada tabel leave_requests dapat membatasi fleksibilitas jika di masa mendatang terdapat skenario persetujuan cuti tanpa delegasi tugas atau catatan.

## Temuan reviewer lain

- **medium** (S1, S4, S8): Pada langkah S1, S4, dan S8 ditambahkan aturan validasi bahwa ketika status disetujui, setidaknya salah satu dari pengganti tugas atau catatan tim harus diisi ('minimal salah satu'). Aturan pemaksaan ini tidak dinyatakan secara eksplisit pada diagram BPMN maupun kontrak bisnis.
- **low** (S10): Langkah S10 memodifikasi leave.css untuk menambahkan kelas gaya baru, namun pada daftar checklist item C5 style.screen dikesampingkan dengan alasan gaya CSS yang ada sudah mencukupi.

## Dibuang oleh validator

- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 12 calls · 74852 tokens · 57 s
