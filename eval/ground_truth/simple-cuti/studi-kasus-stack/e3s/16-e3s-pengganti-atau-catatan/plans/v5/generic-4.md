# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 11:41 UTC

## Ringkasan

Rencana ini memperbarui proses persetujuan cuti dengan menambahkan pilihan inklusif setelah persetujuan: atasan wajib menunjuk pengganti tugas, menulis catatan untuk tim, atau keduanya sekaligus. Perubahan mencakup penambahan kolom basis data baru (replacement_id dan team_note), validasi domain dan usecase, penyesuaian payload HTTP handler, serta pembaruan antarmuka review cuti beserta pengujian otomatisnya.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible stack task: when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

Tidak ada catatan.

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tunjuk pengganti tugas · `ADD_DECISION` | - | S5, S6, S7 | S9 | S13 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S9, S10, S11, S12 | S14, S15, S16 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S9, S10, S11, S12 | S14, S15, S16 |

## Langkah per lapisan

### Database

#### S1. Tambahkan kolom replacement_id dan team_note serta constraint pada leave_requests

**CREATE** `backend/migrations/000003_add_replacement_and_team_note.up.sql` · disimpulkan · 100%

Buat file migrasi 000003_add_replacement_and_team_note.up.sql untuk memperluas skema tabel leave_requests. Tambahkan kolom replacement_id bertipe TEXT dengan referensi foreign key ke employees(id), kolom team_note bertipe TEXT NOT NULL DEFAULT '', serta CHECK constraint yang memastikan replacement_id bukan pengaju (replacement_id IS NULL OR replacement_id <> employee_id).

**Alasan:** Sesuai alur baru C4 (Tunjuk pengganti tugas) dan C5 (Tulis catatan untuk tim), atasan dapat menunjuk karyawan pengganti dan menuliskan catatan tim saat menyetujui permohonan. Aturan proses menyatakan pengganti tidak boleh pemohon sendiri (E12, E13).

```sql
ALTER TABLE leave_requests
    ADD COLUMN replacement_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_replacement_not_author CHECK (replacement_id IS NULL OR replacement_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_add_replacement_and_team_note.up.sql berjalan tanpa error pada PostgreSQL.
- Kolom replacement_id dan team_note terdaftar pada tabel leave_requests.
- Foreign key ke employees(id) aktif untuk replacement_id.
- Constraint check_replacement_not_author menolak baris jika replacement_id sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Hapus kolom replacement_id dan team_note jika migrasi dibatalkan

**CREATE** `backend/migrations/000003_add_replacement_and_team_note.down.sql` · disimpulkan · 100%

Buat file migrasi rollback 000003_add_replacement_and_team_note.down.sql untuk mencabut constraint check_replacement_not_author serta kolom replacement_id dan team_note dari tabel leave_requests.

**Alasan:** Menyediakan rollback yang simetris dan aman terhadap migrasi skema 000003 sesuai konvensi migrasi proyek (E48, E49).

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_replacement_not_author,
    DROP COLUMN IF EXISTS replacement_id,
    DROP COLUMN IF EXISTS team_note;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi tanpa error.
- Constraint check_replacement_not_author dan kolom replacement_id serta team_note terhapus bersih.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui fungsi SaveDecision untuk menyimpan replacement_id dan team_note

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 100%

Perbarui fungsi SaveDecision pada backend/internal/leave/adapter/postgres/store.go. Modifikasi kueri UPDATE leave_requests agar menyertakan replacement_id = $6 dan team_note = $7 bersama status, reviewer_id, review_note, dan decided_at, dengan tetap mempertahankan klausa penjaga status = 'SUBMITTED'. Lewatkan nilai req.ReplacementID dan req.TeamNote ke parameter kueri dan catat event audit.

**Alasan:** Saat persetujuan cuti diproses (C4 dan C5), data pengganti tugas dan catatan tim dari domain.LeaveRequest harus disimpan ke basis data secara atomik dalam transaksi bersama penulisan event audit (E23, E30).

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    replacement_id = $6, team_note = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
			req.ReplacementID, req.TeamNote)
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

- Fungsi SaveDecision menyimpan replacement_id dan team_note ke database saat status diubah menjadi APPROVED.
- Jika status bukan 'SUBMITTED', kueri mengembalikan domain.ErrConflict.
- Event audit tercatat dengan benar di tabel leave_events dalam transaksi yang sama.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui pemindaian kueri pembacaan leave_requests untuk replacement_id dan team_note

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `scan` · baseline terkonfirmasi · 95%

Perbarui konstanta selectRequest dan fungsi pembantu scan pada backend/internal/leave/adapter/postgres/store.go untuk menyertakan kolom r.replacement_id dan r.team_note ke dalam pemindaian data struct domain.LeaveRequest.

**Alasan:** Memastikan data pengganti tugas dan catatan tim yang disimpan pada SaveDecision terbaca kembali secara konsisten oleh fungsi Request (E8) dan fungsi pemanggilan daftar lainnya.

```go
// Pada selectRequest tambahkan r.replacement_id, r.team_note
// Pada fungsi scan sesuaikan urutan kolom:
func scan(row pgx.Row) (domain.LeaveRequest, error) {
	var req domain.LeaveRequest
	err := row.Scan(
		&req.ID, &req.EmployeeID, &req.StartDate, &req.EndDate, &req.Days,
		&req.Reason, &req.Status, &req.ReviewerID, &req.ReviewNote,
		&req.CreatedAt, &req.DecidedAt, &req.ReplacementID, &req.TeamNote,
	)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return req, nil
}
```

**Kriteria penerimaan:**

- Fungsi Request membaca nilai replacement_id dan team_note dengan benar.
- Nilai NULL pada replacement_id berhasil dipindai ke tipe pointer (*string).

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S5. Perbarui LeaveRequest domain model dan validasi Decide untuk alur persetujuan baru

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3, S4

Perbarui struct LeaveRequest dengan menambahkan field ReplacementID (*string) dan TeamNote (string). Tambahkan konstanta error baru ErrReplacementOrTeamNoteRequired, ErrReplacementIsSelf, dan ErrReplacementNotFound jika diperlukan. Perbarui fungsi Decide untuk menerima parameter tambahan replacementID (*string) dan teamNote (string). Pada percabangan DecisionApprove, validasi aturan inclusive gateway GW-LV-PILIH-SPLIT bahwa minimal salah satu dari replacementID (non-nil & tidak kosong) atau teamNote (tidak kosong setelah di-trim) harus diisi (jika keduanya kosong, kembalikan ErrReplacementOrTeamNoteRequired). Jika replacementID diisi, validasi bahwa nilainya tidak sama dengan req.EmployeeID (jika sama, kembalikan ErrReplacementIsSelf). Simpan replacementID dan teamNote pada instance LeaveRequest yang dikembalikan.

**Alasan:** Sesuai BPMN pada C2, C4, dan C5, saat atasan menyetujui permohonan cuti, harus ada tunjuk pengganti tugas (replacementID), catatan untuk tim (teamNote), atau keduanya. Pengganti tidak boleh karyawan pemohon sendiri.

```go
var (
	ErrReplacementOrTeamNoteRequired = errors.New("replacement or team note is required")
	ErrReplacementIsSelf             = errors.New("replacement cannot be the requester")
)

type LeaveRequest struct {
	// existing fields...
	ReplacementID *string
	TeamNote      string
}

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, replacementID *string, teamNote string, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager { return LeaveRequest{}, ErrForbidden }
	if req.EmployeeID == reviewer.ID { return LeaveRequest{}, ErrSelfReview }
	if req.Status != StatusSubmitted { return LeaveRequest{}, ErrNotPending }
	teamNote = strings.TrimSpace(teamNote)
	next := req
	switch decision {
	case DecisionApprove:
		hasReplacement := replacementID != nil && strings.TrimSpace(*replacementID) != ""
		hasTeamNote := teamNote != ""
		if !hasReplacement && !hasTeamNote {
			return LeaveRequest{}, ErrReplacementOrTeamNoteRequired
		}
		if hasReplacement && *replacementID == req.EmployeeID {
			return LeaveRequest{}, ErrReplacementIsSelf
		}
		next.Status = StatusApproved
		next.ReplacementID = replacementID
		next.TeamNote = teamNote
	case DecisionReject:
		note = strings.TrimSpace(note)
		if note == "" { return LeaveRequest{}, ErrNoteRequired }
		next.Status = StatusRejected
	default:
		return LeaveRequest{}, ErrUnknownDecision
	}
	decided := now
	next.ReviewerID = reviewer.ID
	next.ReviewNote = strings.TrimSpace(note)
	next.DecidedAt = &decided
	return next, nil
}
```

**Kriteria penerimaan:**

- Persetujuan tanpa replacementID dan tanpa teamNote menghasilkan ErrReplacementOrTeamNoteRequired
- Persetujuan dengan replacementID sama dengan pemohon cuti menghasilkan ErrReplacementIsSelf
- Persetujuan dengan replacementID valid atau teamNote valid berhasil mengubah status ke StatusApproved dan mengisi field ReplacementID dan TeamNote

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S6. Perbarui usecase Review untuk menerima input pengganti tugas dan catatan tim

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3, S4

Perbarui struct ReviewInput atau parameter method Review pada Service agar dapat menerima replacementID (*string) dan teamNote (string) selain note dan decision. Jika replacementID diisi, validasi keberadaan data karyawan pengganti melalui s.Store.Employee(ctx, *replacementID). Teruskan data ke domain.Decide. Simpan hasil keputusan melalui s.Store.SaveDecision(ctx, decided, decision.Trace()).

**Alasan:** Usecase layer memfasilitasi koordinasi pengecekan karyawan pengganti ke Store dan meneruskan parameter keputusan yang telah diperbarui ke domain Decide dan store SaveDecision.

```go
type ReviewInput struct {
	Decision      domain.Decision `json:"decision"`
	Note          string          `json:"note"`
	ReplacementID *string         `json:"replacementId"`
	TeamNote      string          `json:"teamNote"`
}

func (s Service) Review(ctx context.Context, actorID, requestID string, in ReviewInput) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if in.ReplacementID != nil && *in.ReplacementID != "" {
		if _, err := s.Store.Employee(ctx, *in.ReplacementID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	decided, err := domain.Decide(req, reviewer, in.Decision, in.Note, in.ReplacementID, in.TeamNote, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, decided, in.Decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Review memvalidasi keberadaan replacementID di database sebelum memanggil domain.Decide
- Review menyimpan perubahan hasil persetujuan termasuk replacementID dan teamNote ke SaveDecision

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S7. Perbarui HTTP handler review, approve, dan failure mapping

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 95%

Bergantung pada: S5, S6

Perbarui struct reviewInput pada adapter HTTP agar memiliki field ReplacementID (*string `json:"replacementId"`) dan TeamNote (string `json:"teamNote"`). Tambahkan mapping error domain baru pada slice failures: ErrReplacementOrTeamNoteRequired memetakan ke 400 Bad Request (REPLACEMENT_OR_TEAM_NOTE_REQUIRED), dan ErrReplacementIsSelf memetakan ke 400 Bad Request (REPLACEMENT_IS_SELF). Sesuaikan pemanggilan Service.Review pada method handler review.

**Alasan:** Handler perlu membaca payload JSON baru dari frontend untuk penunjukan pengganti tugas dan catatan tim, serta memetakan aturan validasi domain ke kode respon HTTP yang sesuai.

```go
type reviewInput struct {
	Note          string  `json:"note"`
	ReplacementID *string `json:"replacementId"`
	TeamNote      string  `json:"teamNote"`
}

// Pada failures slice tambahkan:
// {domain.ErrReplacementOrTeamNoteRequired, http.StatusBadRequest, problem{"REPLACEMENT_OR_TEAM_NOTE_REQUIRED", "Pilih pengganti, tulis catatan tim, atau keduanya."}},
// {domain.ErrReplacementIsSelf, http.StatusBadRequest, problem{"REPLACEMENT_IS_SELF", "Pengganti tidak boleh pemohon cuti."}},

func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	var in reviewInput
	if !decode(w, r, &in) {
		return
	}
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), application.ReviewInput{
		Decision:      decision,
		Note:          in.Note,
		ReplacementID: in.ReplacementID,
		TeamNote:      in.TeamNote,
	})
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- Request POST ke endpoint approve dengan replacementId dan teamNote kosong mengembalikan status 400 dan code REPLACEMENT_OR_TEAM_NOTE_REQUIRED
- Request POST ke endpoint approve dengan replacementId sama dengan ID pemohon mengembalikan status 400 dan code REPLACEMENT_IS_SELF
- Request POST approve yang valid mengembalikan data permohonan cuti yang telah disetujui beserta replacementId dan teamNote dengan status 200

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S8. Perbarui interface LeaveRequest dan fungsi approveLeaveRequest

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Bergantung pada: S5, S6

Perbarui type/interface LeaveRequest di frontend dengan menambahkan replacementId?: string | null dan teamNote?: string. Tambahkan tipe ApproveInput ({ replacementId?: string; teamNote?: string }) atau perbarui parameter fungsi approveLeaveRequest agar dapat mengirimkan replacementId dan teamNote ke endpoint POST `/leave-requests/${id}/approve`.

**Alasan:** Klien API frontend perlu mendukung pengiriman payload penunjukan pengganti tugas dan catatan tim ke backend sesuai penambahan aktivitas C4 dan C5.

```typescript
export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: "SUBMITTED" | "APPROVED" | "REJECTED";
  createdAt: string;
  replacementId?: string | null;
  teamNote?: string;
}

export interface ApproveLeaveInput {
  replacementId?: string;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti (approve branch) */
export function approveLeaveRequest(
  actorId: string,
  id: string,
  input?: ApproveLeaveInput
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify(input ?? {}),
  });
}
```

**Kriteria penerimaan:**

- approveLeaveRequest dapat dipanggil dengan parameter id dan input { replacementId, teamNote }
- Body request yang dikirimkan ke endpoint /leave-requests/:id/approve berisi JSON dengan replacementId dan/atau teamNote

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S9. Perbarui form review untuk input pengganti tugas dan catatan tim saat menyetujui cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Perbarui ReviewItem dan LeaveReviewPanel untuk menerima prop tambahan daftar karyawan (`employees: Employee[]`). Pada ReviewItem, tambahkan state `replacementId` dan `teamNote`. Ketika atasan mengklik 'Setujui', validasi bahwa minimal salah satu dari pengganti tugas atau catatan tim terisi (sesuai inclusive gateway GW-LV-PILIH-SPLIT). Sediakan elemen select untuk menunjuk pengganti tugas yang mengecualikan pemohon cuti (`r.employeeId !== request.employeeId`), serta textarea input untuk catatan tim. Panggil `approveLeaveRequest(actorId, request.id, { replacementId: replacementId || undefined, teamNote })`.

**Alasan:** Sesuai perubahan C2, C4, dan C5 serta diagram BPMN, saat atasan menyetujui cuti, atasan harus menunjuk pengganti tugas, menulis catatan tim, atau keduanya (minimal salah satu). Pengganti tugas tidak boleh pemohon cuti itu sendiri.

```tsx
export interface LeaveReviewPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  employees?: Employee[];
  onDecided: (request: LeaveRequest) => void;
}

// Di dalam ReviewItem:
const [replacementId, setReplacementId] = useState("");
const [teamNote, setTeamNote] = useState("");
const eligibleReplacements = (employees ?? []).filter((e) => e.id !== request.employeeId);

async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "reject" && note.trim() === "") {
    setError("Tuliskan alasan penolakan.");
    return;
  }
  if (decision === "approve" && !replacementId && teamNote.trim() === "") {
    setError("Pilih pengganti, tulis catatan tim, atau keduanya.");
    return;
  }
  setBusy(true);
  try {
    const decided = decision === "approve"
      ? await approveLeaveRequest(actorId, request.id, {
          replacementId: replacementId || undefined,
          teamNote: teamNote.trim(),
        })
      : await rejectLeaveRequest(actorId, request.id, note);
    onDecided(decided);
  } catch (e) {
    setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan. Coba lagi.");
  } finally {
    setBusy(false);
  }
}
```

**Kriteria penerimaan:**

- Pilihan pengganti tugas menampilkan daftar karyawan yang tidak mencakup pemohon cuti.
- Mencegah pengiriman persetujuan dan menampilkan pesan validasi jika kedua pilihan pengganti dan catatan tim kosong.
- Memanggil approveLeaveRequest dengan payload replacementId dan teamNote yang sesuai saat salah satu atau keduanya diisi.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S10. Teruskan daftar karyawan ke LeaveReviewPanel

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S7, S8

Perbarui pemanggilan komponen LeaveReviewPanel di dalam LeaveWorkspace agar memberikan props `employees={employees}` sehingga daftar karyawan pengganti dapat dipilih oleh atasan.

**Alasan:** LeaveReviewPanel memerlukan daftar seluruh karyawan untuk menyediakan pilihan pengganti tugas pada alur persetujuan.

```tsx
          {manager && (
            <LeaveReviewPanel
              actorId={actorId}
              requests={requests}
              employees={employees}
              onDecided={reload}
            />
          )}
```

**Kriteria penerimaan:**

- LeaveReviewPanel menerima properti employees dari state LeaveWorkspace.
- Daftar karyawan yang tersedia langsung terisi saat data karyawan selesai dimuat.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)

#### S11. Tampilkan kolom pengganti tugas dan catatan tim pada tabel daftar cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S7, S8

Perbarui tabel LeaveList untuk menambahkan header kolom 'Pengganti' dan 'Catatan Tim' (atau menampilkan informasi tersebut pada rincian baris). Tampilkan nilai `r.replacementId` (atau nama pengganti jika tersedia) dan `r.teamNote`.

**Alasan:** Sesuai alur 'Lihat keputusan cuti' dan checklist ui.status_label pada C4 dan C5, tim dan karyawan perlu melihat informasi pengganti tugas serta catatan untuk tim yang diberikan atasan pada keputusan cuti.

```tsx
                <thead>
                  <tr>
                    {showEmployee && <th scope="col">Karyawan</th>}
                    <th scope="col">Tanggal</th>
                    <th scope="col">Hari</th>
                    <th scope="col">Status</th>
                    <th scope="col">Pengganti</th>
                    <th scope="col">Catatan Tim</th>
                    <th scope="col">Catatan</th>
                  </tr>
                </thead>
                <tbody>
                  {requests.map((r) => (
                    <tr key={r.id}>
                      {showEmployee && <td>{r.employeeName}</td>}
                      <td>{formatRange(r.startDate, r.endDate)}</td>
                      <td>{r.days}</td>
                      <td>
                        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
                      </td>
                      <td>{r.replacementId || "—"}</td>
                      <td>{r.teamNote || "—"}</td>
                      <td className="leave-muted">{r.reviewNote || "—"}</td>
                    </tr>
                  ))}
                </tbody>
```

**Kriteria penerimaan:**

- Kolom pengganti menampilkan ID/nama pengganti atau '—' jika kosong.
- Kolom catatan tim menampilkan teks teamNote atau '—' jika kosong.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S12. Tambahkan tata letak CSS untuk input pengganti tugas dan catatan tim

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 90%

Bergantung pada: S9, S10, S11

Tambahkan aturan styling untuk class pendukung form review persetujuan seperti `.leave-review__approval-fields`, field select, serta penyesuaian jarak responsif agar input pengganti tugas dan catatan tim tampil rapi.

**Alasan:** Memenuhi checklist style.screen untuk memastikan elemen input baru mengikuti sistem desain dan komponen yang sudah ada.

```css
.leave-review__approval-fields {
  display: grid;
  gap: 12px;
  margin-top: 8px;
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
  border: 1px solid var(--color-line);
}

.leave-review__approval-fields label {
  display: grid;
  gap: 4px;
  font-size: 0.875rem;
  color: var(--color-ink-muted);
}
```

**Kriteria penerimaan:**

- Form input pengganti dan catatan tim ditampilkan dengan styling rapi menggunakan token warna dan radius yang ada.
- Elemen input tidak bertabrakan pada layar berukuran kecil mau pun desktop.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S13. Tambah unit test percabangan gateway persetujuan cuti

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestTraceFollowsTheBranch` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Perbarui TestTraceFollowsTheBranch atau tambahkan fungsi pengujian unit terkait aturan inclusive decision GW-LV-PILIH-SPLIT pada Decide. Uji 4 skenario: (1) hanya ada pengganti tugas (replacementID valid), (2) hanya ada catatan tim (teamNote valid), (3) ada pengganti dan catatan tim sekaligus, serta (4) kasus batas penolakan saat keduanya kosong yang harus mengembalikan ErrReplacementOrTeamNoteRequired.

**Alasan:** Memenuhi checklist test.branches untuk keputusan gateway GW-LV-PILIH-SPLIT yang mensyaratkan salah satu atau kedua cabang dipilih, serta memastikan penolakan jika tidak ada satupun yang dipilih.

```go
func TestDecideInclusiveBranchConditions(t *testing.T) {
	rep := "e-dimas"
	blank := "   "
	cases := []struct {
		name        string
		replacement *string
		teamNote    string
		wantErr     error
	}{
		{"only replacement", &rep, "", nil},
		{"only team note", nil, "Catatan tim", nil},
		{"both replacement and note", &rep, "Koordinasi proyek", nil},
		{"neither provided nil", nil, "", ErrReplacementOrTeamNoteRequired},
		{"neither provided whitespace", &blank, "   ", ErrReplacementOrTeamNoteRequired},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			_, err := Decide(pendingReq, budi, DecisionApprove, "", c.replacement, c.teamNote, now)
			if !errors.Is(err, c.wantErr) {
				t.Fatalf("want %v, got %v", c.wantErr, err)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil (PASS) saat replacementID terisi dan teamNote kosong
- Pengujian berhasil (PASS) saat replacementID nil dan teamNote berisi teks non-kosong
- Pengujian berhasil (PASS) saat kedua field terisi
- Pengujian mengembalikan domain.ErrReplacementOrTeamNoteRequired saat kedua field kosong

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S14. Perbarui service test untuk mencakup penunjukan pengganti tugas dan catatan tim

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Perbarui TestReviewRecordsTheBranchTask pada backend/internal/leave/application/service_test.go untuk menggunakan signature ReviewInput yang baru. Tambahkan skenario penunjukan pengganti tugas, penambahan catatan tim, dan verifikasi error jika penunjukan pengganti mengarah ke pemohon sendiri (ErrReplacementIsSelf) atau karyawan pengganti tidak ditemukan (ErrNotFound).

**Alasan:** Memenuhi checklist test.flow untuk memvalidasi alur eksekusi service, validasi permission/aturan bisnis (pengganti bukan pemohon), dan verifikasi bahwa data tersimpan di store.

```go
func TestReviewWithReplacementAndTeamNote(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	repID := "e-dimas"
	selfID := "e-rina"

	// Valid approve with replacement & team note
	got, err := svc.Review(context.Background(), "e-budi", created.ID, ReviewInput{
		Decision:      domain.DecisionApprove,
		ReplacementID: &repID,
		TeamNote:      "Tolong backup sprint review",
	})
	if err != nil || got.Status != domain.StatusApproved || *got.ReplacementID != repID || got.TeamNote != "Tolong backup sprint review" {
		t.Fatalf("unexpected review result: %v, %+v", err, got)
	}

	// Reject when replacement is self
	created2, _ := svc.Submit(context.Background(), "e-rina", input)
	_, err = svc.Review(context.Background(), "e-budi", created2.ID, ReviewInput{
		Decision:      domain.DecisionApprove,
		ReplacementID: &selfID,
	})
	if !errors.Is(err, domain.ErrReplacementIsSelf) {
		t.Fatalf("want ErrReplacementIsSelf, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Persetujuan dengan data pengganti dan catatan tim valid berhasil dan tersimpan dengan benar
- Persetujuan ditolak dengan error domain.ErrReplacementIsSelf ketika replacementID sama dengan pemohon cuti
- Persetujuan ditolak ketika replacementID tidak terdaftar di store

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S15. Perbarui HTTP handler test untuk persetujuan dengan replacementId dan teamNote

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Perbarui pemanggilan endpoint approve pada TestSubmitThenApprove agar mengirim payload JSON berisi replacementId dan/atau teamNote. Tambahkan kasus uji pada TestErrorsMapToStatusAndCode untuk validasi 400 Bad Request jika replacementId adalah pemohon sendiri (REPLACEMENT_IS_SELF) dan jika kedua input tidak disediakan (REPLACEMENT_OR_TEAM_NOTE_REQUIRED).

**Alasan:** Memenuhi checklist test.flow pada tingkat HTTP API untuk memvalidasi handling status code dan format response error.

```go
func TestApproveValidationErrors(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Empty replacement and team note -> 400
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusBadRequest || res["code"] != "REPLACEMENT_OR_TEAM_NOTE_REQUIRED" {
		t.Fatalf("want REPLACEMENT_OR_TEAM_NOTE_REQUIRED, got %d %v", code, res)
	}

	// Self replacement -> 400
	code, res = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"replacementId":"e-rina"}`)
	if code != http.StatusBadRequest || res["code"] != "REPLACEMENT_IS_SELF" {
		t.Fatalf("want REPLACEMENT_IS_SELF, got %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- POST ke /approve dengan payload kosong menghasilkan status 400 dan code REPLACEMENT_OR_TEAM_NOTE_REQUIRED
- POST ke /approve dengan replacementId pemohon menghasilkan status 400 dan code REPLACEMENT_IS_SELF
- POST ke /approve dengan data valid mengembalikan status 200 OK dan data status APPROVED

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S16. Perbarui unit test komponen LeaveReviewPanel untuk input pengganti dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Perbarui pengujian LeaveReviewPanel agar mengoper prop daftar employees. Tambahkan test case untuk memastikan elemen pilihan pengganti tugas mengecualikan pemohon cuti, verifikasi validasi sebelum submit bahwa minimal pengganti atau catatan tim diisi, serta verifikasi bahwa approveLeaveRequest dipanggil dengan payload yang sesuai.

**Alasan:** Memenuhi checklist test.ui untuk memverifikasi apa yang ditampilkan oleh komponen dan data apa yang dikirim ke API.

```tsx
const employees = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" as const },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" as const },
  { id: "e-budi", name: "Budi", role: "MANAGER" as const },
];

it("validates replacement or team note before approving and submits data", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={employees} onDecided={onDecided} />);

  // Clicking without either input shows validation error
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(screen.getByText("Pilih pengganti, tulis catatan tim, atau keduanya.")).toBeInTheDocument();
  expect(approve).not.toHaveBeenCalled();

  // Select replacement and enter team note
  await userEvent.selectOptions(screen.getByLabelText("Pengganti Tugas"), "e-dimas");
  await userEvent.type(screen.getByLabelText("Catatan untuk Tim"), "Handover project");
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1", {
    replacementId: "e-dimas",
    teamNote: "Handover project",
  });
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Pilihan pemohon cuti tidak tersedia pada dropdown pengganti tugas
- Menampilkan pesan error validasi ketika tombol 'Setujui' diklik tanpa memilih pengganti dan tanpa mengisi catatan tim
- Fungsi api.approveLeaveRequest terpanggil dengan replacementId dan teamNote yang dimasukkan pengguna

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: tidak berlaku (Perubahan C1 hanya menambahkan cabang luaran 'Disetujui' dari gerbang eksklusif ke gateway inklusif percabangan baru; aturan penjaga (hanya manajer, bukan pengaju sendiri, dan status SUBMITTED) sudah terpenuhi di domain.Decide dan tidak berubah.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: tidak berlaku (Opsi keputusan 'Setujui' sudah ada di antarmuka ReviewItem / LeaveReviewPanel; penanganan langkah turunan (tunjuk pengganti atau tulis catatan) ditangani pada perubahan C2/C4/C5.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan 'approve' dan endpoint terkait sudah didefinisikan dan diterima oleh API, tidak ada penambahan nilai keputusan baru pada tahap peninjauan ini.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: tidak berlaku (Logika alur saat keputusan disetujui dialihkan menuju gateway berikutnya (C2) yang mencakup tugas tunjuk pengganti dan catatan tim, sehingga logika spesifik cabang tersebut diatur dalam perubahan terkait (C2, C4, C5).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang persetujuan dasar sudah tercakup pada pengujian yang ada; pengujian terhadap alur cabang lanjutan direncanakan pada perubahan C2, C4, dan C5.)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S5)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S9)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S7)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S13)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Opsi 'Setujui' tidak dihapus dari antarmuka peninjauan (Tinjau permintaan cuti); cabang 'Disetujui' tetap ada namun dialihkan ke langkah berikutnya (pemilihan cabang pengganti/catatan tim pada C1/C2).)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Nilai keputusan 'setujui' (domain.DecisionApprove) tidak ditolak oleh API karena keputusan persetujuan tetap valid dalam alur baru; perubahannya ditangani oleh penambahan cabang baru.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: tidak berlaku (Transisi langsung dari peninjauan menuju 'Catat cuti disetujui' digantikan oleh alur baru (C1 dan C2), sehingga tidak ada guard khusus yang perlu dihapus tersendiri dalam perubahan penghapusan cabang ini.)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak ada data pada tabel basis data yang perlu dimigrasi akibat penghapusan percabangan langsung ini, karena rekaman masa lalu yang berstatus APPROVED tetap sah.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Pengujian yang menguji langsung cabang alur baru (melalui langkah penunjukan pengganti atau catatan tim) direncanakan dalam perubahan pendamping (C1, C2, C4, C5), bukan dihapus di sini.)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-021` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-021` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-021` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1, S2, S3, S4)
- `ACTIVITY_ADDED:LV-021` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S14, S15)
- `ACTIVITY_ADDED:LV-021` `test.ui`: ditangani (S16)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-022` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-022` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-022` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1, S2, S3, S4)
- `ACTIVITY_ADDED:LV-022` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S14, S15)
- `ACTIVITY_ADDED:LV-022` `test.ui`: ditangani (S16)

## Asumsi

- Perubahan C1 semata-mata mengalihkan target cabang 'Disetujui' ke gateway baru GW-LV-PILIH-SPLIT tanpa mengubah kontrak keputusan peninjauan awal.
- Pilihan inclusive choice (ada_pengganti dan/atau ada_catatan_tim) ditentukan langsung oleh atasan pada saat meninjau dan menyetujui permintaan cuti di antarmuka persetujuan.
- Penghapusan cabang langsung dari 'Tinjau permintaan cuti' ke 'Catat cuti disetujui' merupakan bagian dari restrukturisasi alur persetujuan yang dialihkan melalui cabang perantara C1/C2.
- Seluruh penyesuaian perilaku dan uji terkait cabang baru ditangani pada lingkup perubahan C1, C2, C4, dan C5.
- Penunjukan pengganti tugas dilakukan oleh Atasan pada saat menyetujui permintaan cuti di panel peninjauan yang sama.
- Input 'Tulis catatan untuk tim' dapat diisi bersamaan dalam dialog/formulir persetujuan pada panel peninjauan atasan.
- Catatan untuk tim bersifat opsional apabila atasan sudah memilih penunjukan pengganti tugas, sesuai aturan 'paling tidak salah satu'.

## Risiko

- Apakah penunjukan pengganti (replacement_id) dan pengisian catatan tim (team_note) dilakukan dalam satu form keputusan persetujuan terpadu atau melalui endpoint dan transaksi terpisah jika proses diselesaikan bertahap?
- Apakah penunjukan pengganti tugas atau penulisan catatan tim memerlukan status antara khusus (seperti ASSIGNING_REPLACEMENT) jika di masa depan atasan mengerjakannya secara asinkron dalam langkah terpisah, atau tetap atomik diselesaikan saat aksi persetujuan (status langsung beralih dari SUBMITTED ke APPROVED)?
- Jika data karyawan pengganti yang dipilih tidak aktif atau telah dinonaktifkan, validasi keberadaan ID karyawan perlu memastikan status keaktifan karyawan tersebut jika ada aturan terkait di masa mendatang.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 12 calls · 114442 tokens · 122 s
