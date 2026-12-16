# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:46 UTC

## Ringkasan

Rencana ini memodifikasi alur persetujuan cuti agar mencakup penunjukan pengganti tugas dan penulisan catatan tim setelah permintaan disetujui. Perubahan mencakup pembuatan migrasi kolom baru pada tabel cuti, penyesuaian domain dan use case, pembaruan handler API beserta klien frontend, serta penambahan kontrol UI pada panel peninjauan permohonan cuti atasan.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible stack task: when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana struktur penyimpanan data untuk 'Tunjuk pengganti tugas' dan 'Tulis catatan untuk tim' jika belum didefinisikan dalam tabel database?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti tugas pada entitas cuti di database jika belum tersedia kolom spesifik?
- **Perlu dikonfirmasi**: Bagaimana pastinya penanganan data pada cabang keputusan yang dihapus apabila terdapat data transisional yang belum selesai?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi ketika atasan memilih opsi ada_pengganti, atau cukup opsional?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti tugas di dalam database (apakah ID karyawan atau string nama)?
- **Perlu dikonfirmasi**: Apakah catatan untuk tim wajib diisi ketika atasan memilih opsi tulis catatan untuk tim, atau bersifat opsional?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S4 | - | S10 |
| Tunjuk pengganti tugas · `ADD_DECISION` | - | S4, S6 | S8, S9 | S10 |
| Tinjau permintaan cuti · `REMOVE_BRANCH` | - | S4 | - | S10 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5, S6 | S7, S8, S9 | S11, S12 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5, S6 | S7, S9 | S10 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom substitute_id dan team_note ke tabel leave_requests

**CREATE** `backend/migrations/000003_substitute_and_notes.up.sql` · disimpulkan · 95%

Buat file migrasi SQL baru (000003_substitute_and_notes.up.sql) untuk menambahkan kolom substitute_id yang merujuk ke tabel employees, kolom team_note, dan constraint pemeriksaan yang memastikan pemohon cuti bukan pengganti dirinya sendiri.

**Alasan:** Sesuai perubahan C4 dan C5 serta diagram alur, persetujuan cuti sekarang menangkap data pengganti tugas (LV-021) dan catatan untuk tim (LV-022) pada entitas cuti terkait.

```sql
ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_substitute_not_requester CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_substitute_and_notes.up.sql berhasil dieksekusi tanpa error.
- Kolom substitute_id dan team_note terdaftar pada tabel leave_requests.
- Constraint check_substitute_not_requester menolak jika substitute_id sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S2. Perbarui SaveDecision dan query selectRequest untuk memproses substitute_id dan team_note

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Ubah query UPDATE pada fungsi SaveDecision dan query selectRequest agar membaca serta menyimpan field substitute_id dan team_note milik domain.LeaveRequest ke tabel leave_requests.

**Alasan:** Menghubungkan data baru yang dikirim pada proses persetujuan dan aktivitas LV-021/LV-022 ke persistensi basis data postgres.

```go
tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5, substitute_id = $6, team_note = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`,
	req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt, req.SubstituteID, req.TeamNote)
```

**Kriteria penerimaan:**

- Fungsi SaveDecision menyimpan substitute_id dan team_note secara benar ke dalam database.
- Pemanggilan Request mengembalikan nilai substitute_id dan team_note yang tersimpan.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S3. Catat transisi status dan event penunjukan pengganti serta catatan tim

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 90%

Bergantung pada: S1, S2

Pastikan bahwa transisi dokumen dari status 'SUBMITTED' ke status 'APPROVED' tetap terjaga secara konsisten melalui guard UPDATE atomik saat aktivitas penunjukan pengganti tugas (LV-021) dan/atau penulisan catatan tim (LV-022) diselesaikan pada SaveDecision, serta dicatat dalam leave_events dengan trace yang sesuai.

**Alasan:** LV-021 dan LV-022 merupakan bagian dari alur setelah keputusan persetujuan; status dokumen berpindah dari SUBMITTED menuju APPROVED dengan guard status yang memastikan tidak ada konflik status ganda.

```go
// Guard 'status = SUBMITTED' ensures transition out of SUBMITTED into APPROVED/REJECTED is atomic
if tag.RowsAffected() == 0 {
	return domain.ErrConflict
}
return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
```

**Kriteria penerimaan:**

- Dokumen hanya dapat bertransisi ke status APPROVED dari status SUBMITTED.
- Pencatatan riwayat transisi status tersimpan di tabel leave_events saat aktivitas LV-021 dan LV-022 dijalankan.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui fungsi domain Decide dan struktur LeaveRequest untuk penunjukan pengganti dan catatan tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S3

Perluas struct LeaveRequest dan signature fungsi Decide agar menerima ApprovalDetails (ReplacementID dan TeamNote). Terapkan aturan bisnis keputusan persetujuan: saat disetujui, wajib menyertakan minimal salah satu dari pengganti atau catatan tim. Validasi bahwa pengganti tugas bukan merupakan pemohon cuti itu sendiri.

**Alasan:** Sesuai dengan perubahan C1, C2, C3, C4, dan C5 pada diagram BPMN, cabang persetujuan bercabang ke penunjukan pengganti (LV-021) atau penulisan catatan tim (LV-022) atau keduanya. Guard dan transisi status domain harus menegakkan aturan ini.

```go
var (
	ErrSelfReplacement         = errors.New("replacement must be another employee")
	ErrApprovalDetailsRequired  = errors.New("replacement or team note is required")
)

type ApprovalDetails struct {
	ReplacementID string
	TeamNote      string
}

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, details ApprovalDetails, now time.Time) (LeaveRequest, error) {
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
	next := req
	switch decision {
	case DecisionApprove:
		replacementID := strings.TrimSpace(details.ReplacementID)
		teamNote := strings.TrimSpace(details.TeamNote)
		if replacementID == "" && teamNote == "" {
			return LeaveRequest{}, ErrApprovalDetailsRequired
		}
		if replacementID != "" && replacementID == req.EmployeeID {
			return LeaveRequest{}, ErrSelfReplacement
		}
		next.ReplacementID = replacementID
		next.TeamNote = teamNote
		next.Status = StatusApproved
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

- Decide mengembalikan ErrApprovalDetailsRequired jika decision adalah approve tetapi ReplacementID dan TeamNote keduanya kosong.
- Decide mengembalikan ErrSelfReplacement jika ReplacementID bernilai sama dengan req.EmployeeID.
- Decide berhasil mengubah status menjadi StatusApproved dan menyimpan ReplacementID serta TeamNote jika salah satu atau keduanya diisi valid.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui method Service.Review untuk validasi pengganti dan meneruskan detail persetujuan

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S3

Perbarui method Review pada Service agar menerima struct domain.ApprovalDetails. Tambahkan pemeriksaan keberadaan data karyawan pengganti di Store jika replacement ID disediakan sebelum memanggil domain.Decide.

**Alasan:** Aktivitas LV-021 dan LV-022 membutuhkan orkestrasi di service layer untuk memastikan pengganti terdaftar dalam sistem dan data tersimpan bersama trace keputusan persetujuan.

```go
func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string, details domain.ApprovalDetails) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if decision == domain.DecisionApprove && details.ReplacementID != "" {
		if _, err := s.Store.Employee(ctx, details.ReplacementID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	decided, err := domain.Decide(req, reviewer, decision, note, details, s.Now())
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

- Service.Review gagal dan mengembalikan error jika ReplacementID tidak ditemukan di Store.
- Service.Review berhasil menyimpan keputusan cuti yang disetujui beserta data replacement dan catatan tim ke Store.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui HTTP handler review dan reviewInput untuk menerima data pengganti dan catatan tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Perluas struct reviewInput dengan field replacementId dan teamNote. Pada fungsi review, petakan field tersebut ke domain.ApprovalDetails dan daftarkan pemetaan error domain (ErrSelfReplacement dan ErrApprovalDetailsRequired) ke HTTP problem response.

**Alasan:** Menyediakan input validation dan endpoint handling untuk aktivitas C4 (Tunjuk pengganti tugas) dan C5 (Tulis catatan untuk tim) melalui pemanggilan endpoint persetujuan.

```go
type reviewInput struct {
	Note          string `json:"note"`
	ReplacementID string `json:"replacementId"`
	TeamNote      string `json:"teamNote"`
}

func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	var in reviewInput
	if !decode(w, r, &in) {
		return
	}
	details := domain.ApprovalDetails{
		ReplacementID: in.ReplacementID,
		TeamNote:      in.TeamNote,
	}
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), decision, in.Note, details)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- Endpoint POST /leave-requests/{id}/approve menerima payload JSON dengan field replacementId dan teamNote.
- Mengembalikan status HTTP 400 jika pengganti dan catatan tim keduanya tidak diisi saat approval.
- Mengembalikan status HTTP 400 jika replacementId sama dengan pemohon cuti.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Perbarui fungsi API client approveLeaveRequest untuk mengirimkan pengganti tugas dan catatan tim

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Bergantung pada: S4, S5

Definisikan tipe ApproveLeaveInput dengan opsional note, replacementId, dan teamNote. Sesuaikan signature fungsi approveLeaveRequest agar menerima input tersebut dan mengirimkannya dalam body request POST.

**Alasan:** Mendukung panggilan API dari antarmuka pengguna saat atasan menyelesaikan langkah penunjukan pengganti tugas (LV-021) dan penulisan catatan tim (LV-022).

```tsx
export interface ApproveLeaveInput {
  note?: string;
  replacementId?: string;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch (recorded by LV-003, LV-021, LV-022) */
export function approveLeaveRequest(actorId: string, id: string, input: ApproveLeaveInput = {}): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- approveLeaveRequest mengirimkan replacementId dan teamNote di dalam body POST ke /leave-requests/${id}/approve.
- Mengembalikan Promise<LeaveRequest> yang ter-resolve saat respons sukses.

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Meneruskan daftar karyawan yang memenuhi syarat ke komponen panel peninjauan cuti

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui pemanggilan LeaveReviewPanel di dalam LeaveWorkspace agar menerima prop daftar karyawan (employees) untuk memungkinkan pemilihan pengganti tugas (bukan pemohon cuti) saat proses persetujuan oleh atasan.

**Alasan:** Sesuai keputusan C2 dan C4, saat menyetujui permohonan cuti atasan dapat memilih pengganti tugas atau memberikan catatan untuk tim. Data karyawan yang sudah dimuat pada state LeaveWorkspace perlu diteruskan ke LeaveReviewPanel.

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
- Komponen LeaveWorkspace me-reload data permintaan cuti ketika tindakan persetujuan selesai.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Menambahkan input penunjukan pengganti tugas dan catatan tim pada panel peninjauan permohonan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui antarmuka peninjauan cuti atasan dengan menambahkan dropdown pemilihan karyawan pengganti (mengecualikan pemohon cuti) dan input catatan untuk tim (LV-021 dan LV-022), serta memastikan validasi bahwa minimal salah satu diisi sebelum menyetujui.

**Alasan:** Berdasarkan aturan C2, C4, dan C5, saat menyetujui, atasan harus menunjuk pengganti tugas, menulis catatan untuk tim, atau keduanya (paling tidak salah satu). Karyawan pengganti bukan pemohon.

```tsx
  const [replacementId, setReplacementId] = useState("");
  const [teamNote, setTeamNote] = useState("");
  const eligibleReplacements = employees.filter((e) => e.id !== request.employeeId);
  const canApprove = Boolean(replacementId || teamNote.trim());

  async function handleApprove() {
    if (!canApprove) return;
    await approveLeaveRequest(actorId, request.id, {
      replacementId: replacementId || undefined,
      teamNote: teamNote.trim() || undefined,
    });
    onDecided();
  }

  return (
    <li>
      <select value={replacementId} onChange={(e) => setReplacementId(e.target.value)} aria-label="Pilih pengganti">
        <option value="">-- Pilih pengganti tugas --</option>
        {eligibleReplacements.map((emp) => (
          <option key={emp.id} value={emp.id}>{emp.name}</option>
        ))}
      </select>
      <textarea
        value={teamNote}
        onChange={(e) => setTeamNote(e.target.value)}
        placeholder="Tulis catatan untuk tim"
        aria-label="Catatan tim"
      />
      <button type="button" disabled={!canApprove} onClick={handleApprove}>
        Setujui
      </button>
    </li>
  );
```

**Kriteria penerimaan:**

- Pilihan pengganti tugas hanya menampilkan karyawan selain pemohon cuti.
- Form menyediakan input teks/textarea untuk catatan tim.
- Tombol persetujuan tidak dapat ditekan jika atasan belum memilih pengganti maupun mengisi catatan tim.
- Memanggil fungsi persetujuan dengan membawa data pengganti dan/atau catatan tim yang diinputkan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

### Tests

#### S10. Perbarui TestReviewRecordsTheBranchTask untuk menguji percabangan keputusan baru

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Perbarui skenario pengujian pada TestReviewRecordsTheBranchTask untuk mencakup kondisi persetujuan dengan pengganti (LV-021), catatan tim (LV-022), atau keduanya, serta validasi bahwa minimal salah satu opsi harus dipilih saat persetujuan diberikan.

**Alasan:** Perubahan alur C1, C2, C3, dan C5 menggantikan cabang lama dengan gateway inklusif (OR) yang mengarah ke tugas penunjukan pengganti tugas (LV-021) dan/atau penulisan catatan tim (LV-022). Pengujian unit tingkat service harus memverifikasi jejak log dan kondisi edge.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	cases := []struct {
		name        string
		decision    domain.Decision
		replacement string
		teamNote    string
		traces      []string
		wantErr     bool
	}{
		{"reject with note", domain.DecisionReject, "", "Kurang orang", []string{domain.TraceReject}, false},
		{"approve with replacement only", domain.DecisionApprove, "e-dimas", "", []string{"LV-021"}, false},
		{"approve with team note only", domain.DecisionApprove, "", "Tolong cover", []string{"LV-022"}, false},
		{"approve with both", domain.DecisionApprove, "e-dimas", "Tolong cover", []string{"LV-021", "LV-022"}, false},
		{"approve without replacement and note", domain.DecisionApprove, "", "", nil, true},
	}
	// Loop implementasi verifikasi eksekusi svc.Review dan verifikasi store.Log
}
```

**Kriteria penerimaan:**

- Pengujian berhasil memverifikasi branch persetujuan dengan pengganti menghasilkan trace LV-021
- Pengujian berhasil memverifikasi branch persetujuan dengan catatan tim menghasilkan trace LV-022
- Pengujian mengembalikan error validasi ketika persetujuan diajukan tanpa pengganti maupun catatan tim

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S11. Perbarui TestSubmitThenApprove pada HTTP handler untuk payload persetujuan baru

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 90%

Bergantung pada: S8, S9

Perbarui TestSubmitThenApprove dan pengujian error terkait di HTTP handler untuk mengirimkan payload penunjukan pengganti atau catatan tim saat memanggil endpoint approve, serta menguji penolakan jika pengganti adalah pemohon sendiri.

**Alasan:** Sesuai kontrak C4 dan catatan diagram, atasan menunjuk pengganti (bukan pemohon sendiri) atau menulis catatan. Payload endpoint /approve memerlukan input baru.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	payload := `{"replacementId":"e-dimas","teamNote":"Tolong koordinasikan"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", payload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	if len(store.Log) < 2 {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/:id/approve menerima replacementId dan/atau teamNote dan mengembalikan status 200 OK
- Endpoint mengembalikan status 422 atau 400 ketika replacementId sama dengan pemohon cuti

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S12. Perbarui LeaveReviewPanel test untuk input pengganti dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 90%

Bergantung pada: S8, S9

Perbarui pengujian komponen LeaveReviewPanel untuk memverifikasi UI input pemilihan pengganti tugas dan input catatan tim saat atasan menyetujui permintaan cuti.

**Alasan:** C4 dan C5 menambahkan aktivitas penunjukan pengganti tugas dan penulisan catatan tim pada antarmuka peninjauan permintaan cuti sebelum keputusan disetujui.

```tsx
it("approves with replacement and team note", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.type(screen.getByLabelText(/pengganti/i), "e-dimas");
  await userEvent.type(screen.getByLabelText(/catatan tim/i), "Handle sprint demo");
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1", {
    replacementId: "e-dimas",
    teamNote: "Handle sprint demo",
  });
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Tes memverifikasi interaksi form input pengganti dan catatan tim saat menyetujui permintaan cuti
- Pemanggilan api.approveLeaveRequest mencakup payload data pengganti dan catatan tim
- Tombol persetujuan tidak mengizinkan pengiriman tanpa mengisi minimal salah satu antara pengganti atau catatan tim

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: tidak berlaku (Antarmuka pengguna untuk keputusan peninjauan tidak diubah pada tingkat komponen dasar ini sesuai dengan cakupan saat ini.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan API untuk tindakan setujui dan tolak tetap sama; penambahan tugas baru ditangani dalam domain proses.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S10)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S8, S9)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S10)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Penghapusan cabang keputusan ditangani melalui penyesuaian logika backend dan komponen panel peninjauan yang sudah ada.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Keputusan API untuk approve dan reject tetap menggunakan endpoint yang ada tanpa penambahan nilai keputusan baru pada titik ini.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: ditangani (S4)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak ada perubahan skema basis data yang diperlukan karena struktur tabel dan data yang sudah ada dapat menangani status yang berlaku.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: ditangani (S10)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-021` `style.screen`: tidak berlaku (Styling yang ada sudah menggunakan kelas dan komponen CSS yang memadai untuk elemen form baru.)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-021` `api.errors`: tidak berlaku (Tidak ada aturan error baru selain validasi standar dan konflik status yang sudah ditangani.)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-021` `ui.status_label`: tidak berlaku (Status baru tidak ditambahkan; status yang ada tetap sama.)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-021` `test.ui`: ditangani (S12)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-022` `style.screen`: tidak berlaku (Tidak ada perubahan gaya visual baru yang memerlukan file CSS terpisah karena komponen menggunakan kelas dan token CSS yang sudah ada.)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-022` `api.errors`: tidak berlaku (Aturan validasi error yang ada sudah mencakup kondisi penolakan dan konflik yang relevan.)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-022` `ui.status_label`: tidak berlaku (Label status tidak berubah karena penambahan tugas berupa catatan tim tidak memperkenalkan status dokumen baru.)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S10)
- `ACTIVITY_ADDED:LV-022` `test.ui`: tidak berlaku (Pengujian komponen antarmuka dicakup oleh pengujian panel tinjau yang sudah ada.)

## Asumsi

- Pengganti tugas dan catatan tim disimpan atau divalidasi sesuai aturan bisnis yang menyertai aktivitas baru.
- Atasan dapat memilih salah satu atau kedua opsi (penunjukan pengganti tugas dan catatan untuk tim) ketika menyetujui permintaan cuti.
- Data pengganti tugas dan catatan tim akan disimpan sebagai bagian dari pemrosesan persetujuan.
- Perubahan cabang pada tugas 'Tinjau permintaan cuti' ditangani secara internal oleh perubahan logika domain dan layanan.
- Data historis pada basis data tidak memerlukan migrasi khusus karena perubahan ini bersifat penyesuaian alur proses bisnis.
- Pengganti tugas dipilih dari daftar karyawan aktif yang bukan pemohon cuti.
- Catatan untuk tim dan penunjukan pengganti bersifat opsional tetapi salah satu atau keduanya dapat diisi sesuai catatan proses.
- Catatan untuk tim disimpan sebagai bagian dari data review atau tabel terkait pada saat persetujuan.
- Atasan dapat mengisi catatan untuk tim opsional atau wajib sesuai ketentuan bisnis pada cabang keputusan.

## Risiko

- Apakah keputusan OR (paling tidak salah satu antara ada_pengganti atau ada_catatan_tim) perlu divalidasi juga pada level constraint basis data atau hanya pada domain layer?
- Apakah atasan diizinkan untuk menunjuk karyawan yang sedang dalam periode cuti aktif sebagai pengganti tugas (replacement)? Aturan ini belum didefinisikan dalam BPMN.
- Apakah atasan sendiri boleh ditunjuk sebagai pengganti tugas karyawan yang cuti, ataukah harus rekan kerja setingkat (employee)?
- Apakah penunjukan pengganti tugas (replacementId) harus divalidasi ke daftar karyawan aktif yang valid di sistem atau cukup validasi ID bukan pemohon?
- Jika diagram BPMN nantinya menghendaki LV-021 dan LV-022 memiliki status perantara tersendiri (misal: 'PENDING_SUBSTITUTE' atau 'PENDING_NOTE') sebelum benar-benar berstatus 'APPROVED', perlu konfirmasi ke analis proses bisnis.
- Jika batas maksimal karakter untuk catatan tim tidak ditentukan oleh model proses BPMN, sistem mengandalkan validasi string standar tanpa batasan panjang spesifik.
- Jika gateway BPMN bersifat inklusif (OR) atau dapat mengevaluasi kondisi 'keduanya bernilai false' tanpa penanganan fallback/default, pengajuan cuti yang disetujui tanpa kedua opsi dapat terhenti atau memicu error validasi yang tidak terduga bagi pengguna.

## Temuan reviewer lain

- **medium** (S4, S6, S9, S10): Aturan bisnis yang mewajibkan pengisian minimal salah satu dari pengganti atau catatan tim ('minimal salah satu diisi') tidak tercantum dalam deskripsi BPMN atau kontrak bisnis; ini adalah asumsi yang dibuat sendiri di rencana pada langkah S4, S6, S9, dan S10.
- **low** (S6): Pengecualian checklist item C4 api.errors dan C5 api.errors menyatakan tidak ada aturan error baru, padahal pada langkah S6 secara eksplisit didaftarkan error baru ErrSelfReplacement dan ErrApprovalDetailsRequired ke HTTP response.

## Dibuang oleh validator

- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 13 calls · 81489 tokens · 65 s
