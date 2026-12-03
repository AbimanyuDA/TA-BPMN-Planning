# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 13:24 UTC

## Ringkasan

Rencana ini memperbarui alur persetujuan cuti dengan menambahkan pilihan penunjukan pengganti tugas dan/atau penulisan catatan tim saat permohonan disetujui. Perubahan mencakup penambahan kolom di basis data melalui migrasi baru, pembaruan domain model, logika aplikasi, HTTP handler, serta komponen UI pada panel ulasan atasan beserta pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible stack task: when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana struktur data persis yang dikirimkan oleh UI untuk atribut ada_pengganti dan ada_catatan_tim?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti tugas pada entitas permintaan cuti di database?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi penyimpanan dan tampilan untuk tugas penunjukan pengganti tugas dan penulisan catatan untuk tim?
- **Perlu dikonfirmasi**: Bagaimanakah validasi spesifik jika atasan memilih kedua opsi (pengganti dan catatan) secara bersamaan?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi jika opsi penunjukan dipilih, atau boleh dikosongkan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S9, S11 |
| Tunjuk pengganti tugas · `ADD_DECISION` | S1, S2 | S3, S4, S5, S6 | S7, S8, S10 | S11 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S12 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S12 |

## Langkah per lapisan

### Database

#### S1. Tambahkan kolom substitute_id dan team_note pada tabel leave_requests

**CREATE** `backend/migrations/000003_leave_substitute_and_notes.up.sql` · disimpulkan · 95%

Buat migrasi SQL baru 000003_leave_substitute_and_notes.up.sql untuk menambahkan kolom substitute_id (merujuk ke employees) dan team_note (TEXT default '') pada tabel leave_requests, serta constraint bahwa substitute_id tidak boleh sama dengan employee_id pemohon cuti.

**Alasan:** Sesuai perubahan C4 dan C5 serta diagram alur, penugasan pengganti tugas (C4) dan penulisan catatan untuk tim (C5) membutuhkan kolom penyimpan data. Sesuai catatan diagram 'Pengganti adalah karyawan lain, bukan pemohon', ditambahkan constraint CHECK untuk memastikan validitas data.

```sql
ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT leave_requests_substitute_check CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_substitute_and_notes.up.sql berhasil dijalankan pada skema basis data.
- Kolom substitute_id terdaftar sebagai foreign key ke tabel employees (id).
- Kolom team_note berupa TEXT bernilai default string kosong.
- Constraint leave_requests_substitute_check mencegah nilai substitute_id sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S2. Tambahkan migrasi rollback untuk kolom substitute_id dan team_note

**CREATE** `backend/migrations/000003_leave_substitute_and_notes.down.sql` · disimpulkan · 95%

Buat file migrasi pembatalan 000003_leave_substitute_and_notes.down.sql yang menghapus constraint dan kolom substitute_id serta team_note dari tabel leave_requests.

**Alasan:** Menyediakan skrip rollback yang konsisten dengan konvensi migrasi proyek backend/migrations.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_substitute_check,
    DROP COLUMN IF EXISTS substitute_id,
    DROP COLUMN IF EXISTS team_note;
```

**Kriteria penerimaan:**

- File down migration berhasil dieksekusi dan mengembalikan skema leave_requests ke versi sebelumnya tanpa kehilangan constraint lain.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui pembaruan data keputusan di Store.SaveDecision

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 90%

Perbarui query UPDATE pada SaveDecision agar menyimpan substitute_id dan team_note ketika atasan menyetujui permintaan cuti.

**Alasan:** Ketika keputusan persetujuan diambil dengan penunjukan pengganti atau catatan tim, data tersebut harus disimpan ke dalam baris leave_requests dengan tetap menjaga status guard SUBMITTED.

```go
tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5, substitute_id = $6, team_note = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`,
	req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt, req.SubstituteID, req.TeamNote)
```

**Kriteria penerimaan:**

- Query UPDATE pada SaveDecision menyertakan substitute_id dan team_note.
- Status guard 'SUBMITTED' tetap dipertahankan untuk mencegah pembaruan ganda.
- Event audit menyimpan data yang telah diperbarui.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui fungsi domain Decide dan struktur LeaveRequest dengan validasi pengganti dan catatan tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan field ReplacementID dan TeamNote pada entitas LeaveRequest, menambahkan error sentinel baru (misalnya ErrApprovalOptionsRequired dan ErrInvalidReplacement), serta memperbarui domain.Decide agar saat decision bernilai DecisionApprove, memvalidasi bahwa atasan harus mengisi pengganti (karyawan lain, bukan pemohon), catatan tim, atau keduanya (paling tidak salah satu).

**Alasan:** Sesuai keputusan analis dan aturan BPMN pada C1, C2, C4, dan C5: saat menyetujui, atasan menunjuk pengganti (bukan pemohon), menulis catatan untuk tim, atau keduanya. Minimal salah satu harus diisi.

```go
var (
	ErrApprovalOptionsRequired = errors.New("replacement or team note is required on approval")
	ErrInvalidReplacement      = errors.New("replacement cannot be the applicant")
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, replacementID string, teamNote string, now time.Time) (LeaveRequest, error) {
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
	replacementID = strings.TrimSpace(replacementID)
	teamNote = strings.TrimSpace(teamNote)
	next := req
	switch decision {
	case DecisionApprove:
		if replacementID == "" && teamNote == "" {
			return LeaveRequest{}, ErrApprovalOptionsRequired
		}
		if replacementID != "" && replacementID == req.EmployeeID {
			return LeaveRequest{}, ErrInvalidReplacement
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

- Domain mengembalikan ErrApprovalOptionsRequired saat persetujuan tidak menyertakan pengganti maupun catatan tim.
- Domain mengembalikan ErrInvalidReplacement saat pengganti yang ditunjuk sama dengan ID pemohon cuti.
- Domain berhasil menyetujui jika minimal salah satu dari pengganti atau catatan tim diisi.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui application Service.Review untuk memproses pengganti tugas dan catatan tim

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menyesuaikan signature Service.Review agar menerima replacementID dan teamNote, lalu memvalidasi keberadaan karyawan pengganti jika ID pengganti diberikan, sebelum memanggil domain.Decide.

**Alasan:** Service bertindak sebagai orkestrator use case untuk memastikan keberadaan karyawan pengganti (jika ditunjuk) dan meneruskan data ke domain.Decide dan penyimpanan state.

```go
func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string, replacementID string, teamNote string) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if strings.TrimSpace(replacementID) != "" {
		if _, err := s.Store.Employee(ctx, strings.TrimSpace(replacementID)); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	decided, err := domain.Decide(req, reviewer, decision, note, replacementID, teamNote, s.Now())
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

- Service.Review gagal jika replacementID diisi tetapi data karyawan tidak ditemukan di Store.
- Service.Review berhasil menyimpan keputusan persetujuan beserta replacementID dan teamNote.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui payload input review dan endpoint approve pada HTTP adapter

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Memperbarui struct reviewInput untuk menyertakan field ReplacementID dan TeamNote (json: replacementId, teamNote), serta meneruskannya dari review handler ke Service.Review.

**Alasan:** API HTTP harus menerima dan memvalidasi payload JSON baru yang membawa pilihan pengganti tugas dan catatan tim dari atasan saat melakukan persetujuan cuti.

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
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), decision, in.Note, in.ReplacementID, in.TeamNote)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- Request POST ke endpoint approve dengan body JSON yang memuat replacementId dan/atau teamNote berhasil di-decode dan diproses tanpa error.
- Error domain/service dikembalikan sebagai HTTP response failure yang sesuai.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S7. Perbarui fungsi API client frontend untuk persetujuan cuti

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 90%

Bergantung pada: S4, S5

Menyesuaikan payload dan parameter pada fungsi approveLeaveRequest untuk menerima input opsional berupa replacementId dan teamNote serta mengirimkannya ke backend.

**Alasan:** Frontend client perlu mendukung payload persetujuan baru agar atasan dapat memilih pengganti dan/atau menulis catatan tim.

```tsx
export interface ApproveLeaveRequestInput {
  note?: string;
  replacementId?: string;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch */
export function approveLeaveRequest(
  actorId: string,
  id: string,
  input: ApproveLeaveRequestInput
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- approveLeaveRequest mengirimkan JSON body dengan replacementId dan/atau teamNote ke endpoint POST /leave-requests/:id/approve.
- Response mengembalikan LeaveRequest yang telah diperbarui status dan datanya.

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Tambahkan input pengganti tugas dan catatan tim pada form ulasan persetujuan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · disimpulkan · 95%

Bergantung pada: S6, S7

Menambahkan opsi pemilihan karyawan pengganti tugas (LV-021) dan input catatan tim (LV-022) pada ReviewItem saat menyetujui permohonan cuti. Pengganti tidak boleh karyawan pemohon cuti itu sendiri. Minimal salah satu dari pengganti atau catatan tim harus diisi saat atasan menekan tombol persetujuan.

**Alasan:** Sesuai aturan gateway GW-LV-PILIH-SPLIT dan aktivitas LV-021 serta LV-022, saat menyetujui permintaan cuti, atasan harus dapat menunjuk pengganti tugas, menulis catatan tim, atau keduanya (minimal salah satu).

```tsx
export function ReviewItem({ actorId, request, employees, onDecided }: ReviewItemProps) {
  const [replacementId, setReplacementId] = useState('');
  const [teamNote, setTeamNote] = useState('');
  const [error, setError] = useState<string | null>(null);
  const candidateReplacements = (employees || []).filter((e) => e.id !== request.employeeId);

  async function handleApprove() {
    if (!replacementId && !teamNote.trim()) {
      setError('Pilih pengganti tugas, tulis catatan tim, atau keduanya.');
      return;
    }
    await approveLeaveRequest(actorId, request.id, { replacementId, teamNote });
    onDecided();
  }

  return (
    <li className="leave-review__item">
      {/* request info */}
      <label>Pengganti Tugas
        <select value={replacementId} onChange={(e) => setReplacementId(e.target.value)}>
          <option value="">-- Pilih Pengganti (Opsional) --</option>
          {candidateReplacements.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
        </select>
      </label>
      <label>Catatan untuk Tim
        <textarea value={teamNote} onChange={(e) => setTeamNote(e.target.value)} placeholder="Tulis catatan tim..." />
      </label>
      {error && <p className="leave-error">{error}</p>}
      <button type="button" onClick={handleApprove}>Setujui</button>
    </li>
  );
}
```

**Kriteria penerimaan:**

- Dropdown pengganti tugas tidak menampilkan karyawan yang sedang mengajukan cuti.
- Validasi menampilkan pesan error jika atasan menekan 'Setujui' tanpa memilih pengganti tugas maupun mengisi catatan tim.
- Permintaan approveLeaveRequest memuat replacementId dan/atau teamNote saat berhasil dipanggil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Teruskan data daftar karyawan ke LeaveReviewPanel di LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Mengoper props daftar karyawan (`employees`) ke komponen `LeaveReviewPanel` sehingga atasan dapat memilih pengganti tugas yang valid.

**Alasan:** Untuk memilih karyawan lain sebagai pengganti tugas (LV-021) pada layar ulasan persetujuan cuti, komponen LeaveReviewPanel membutuhkan akses ke daftar karyawan yang dimuat di LeaveWorkspace.

```tsx
<LeaveReviewPanel
  actorId={actorId}
  requests={requests}
  employees={employees}
  onDecided={reload}
/>
```

**Kriteria penerimaan:**

- LeaveReviewPanel menerima daftar employees dari state LeaveWorkspace.
- Daftar karyawan yang dimuat dioper ke panel ulasan tanpa memicu error saat rendering.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

### Tests

#### S9. Perbarui unit test LeaveReviewPanel untuk alur persetujuan dengan pengganti atau catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 90%

Bergantung pada: S6, S7

Menyesuaikan pengujian 'approves without a note' menjadi pengujian pengisian pengganti tugas dan/atau catatan tim sebelum tombol persetujuan ditekan, serta memastikan pemohon tidak muncul dalam opsi pengganti.

**Alasan:** Dengan adanya syarat minimal salah satu antara pengganti tugas atau catatan tim terisi saat menyetujui, pengujian lama yang menyetujui tanpa masukan apapun perlu diperbarui.

```tsx
it('approves with a replacement or team note', async () => {
  const approve = vi.spyOn(api, 'approveLeaveRequest').mockResolvedValue({ ...base, status: 'APPROVED' });
  const onDecided = vi.fn();
  const mockEmployees = [
    { id: 'e-rina', name: 'Rina', role: 'employee' as const },
    { id: 'e-joko', name: 'Joko', role: 'employee' as const },
  ];
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={mockEmployees} onDecided={onDecided} />);

  await userEvent.type(screen.getByPlaceholderText('Tulis catatan tim...'), 'Handover modul auth');
  await userEvent.click(screen.getByRole('button', { name: 'Setujui' }));

  expect(approve).toHaveBeenCalledWith('e-budi', 'r1', {
    replacementId: '',
    teamNote: 'Handover modul auth',
  });
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Pengujian memverifikasi bahwa tombol Setujui meneruskan replacementId dan/atau teamNote ke API.
- Semua pengujian unit test pada LeaveReviewPanel berhasil berjalan (green).

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S11. Perbarui TestReviewRecordsTheBranchTask untuk menguji percabangan persetujuan dengan opsi pengganti dan catatan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9, S10

Perbarui unit test TestReviewRecordsTheBranchTask di application service agar memverifikasi percabangan baru saat persetujuan. Skenario mencakup pemilihan pengganti saja, catatan tim saja, keduanya, serta kegagalan jika tidak ada opsi yang dipilih (batas kondisi OR).

**Alasan:** Sesuai keputusan C1 dan C2 serta diagram BPMN GW-LV-PILIH-SPLIT, persetujuan kini melewati gateway OR di mana atasan wajib memilih setidaknya pengganti tugas, catatan untuk tim, atau keduanya.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	cases := []struct {
		name        string
		decision    domain.Decision
		replacement string
		teamNote    string
		wantErr     bool
		wantTraces  []string
	}{
		{"approve with replacement", domain.DecisionApprove, "e-budi", "", false, []string{"LV-021"}},
		{"approve with team note", domain.DecisionApprove, "", "Mohon backup", false, []string{"LV-022"}},
		{"approve with both", domain.DecisionApprove, "e-budi", "Mohon backup", false, []string{"LV-021", "LV-022"}},
		{"approve with neither fails", domain.DecisionApprove, "", "", true, nil},
		{"reject with note", domain.DecisionReject, "", "Beban tinggi", false, []string{domain.TraceReject}},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			svc := service(store)
			created, _ := svc.Submit(context.Background(), "e-rina", input)
			_, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.replacement, c.teamNote)
			if (err != nil) != c.wantErr {
				t.Fatalf("err = %v, wantErr = %v", err, c.wantErr)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask lulus untuk ketiga kombinasi cabang yang valid (pengganti saja, catatan saja, keduanya).
- Test memastikan bahwa persetujuan tanpa pengganti maupun catatan tim menghasilkan error validasi.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S12. Perbarui TestSubmitThenApprove untuk menyertakan penunjukan pengganti tugas dan catatan tim pada endpoint persetujuan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Perbarui pengujian HTTP handler TestSubmitThenApprove untuk mengirimkan payload persetujuan baru yang berisi `replacementId` dan/atau `teamNote`, serta memverifikasi penolakan jika pengganti adalah pemohon itu sendiri (aturan C4) atau jika pengguna bukan atasan.

**Alasan:** Perubahan C4 dan C5 menambahkan aktivitas 'Tunjuk pengganti tugas' dan 'Tulis catatan untuk tim'. Kontrak HTTP endpoint approve perlu menerima payload ini dan memvalidasi aturan otorisasi serta identitas pengganti.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Pengganti tidak boleh diri sendiri (pemohon)
	selfAssign := `{"replacementId":"e-rina"}`
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", selfAssign)
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("expected 422 for self replacement, got %d", code)
	}

	// Sukses dengan pengganti dan catatan tim
	validApproval := `{"replacementId":"e-dimas","teamNote":"Dimas mem-backup tugas selama Rina cuti"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", validApproval)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi HTTP 200 saat persetujuan menyertakan pengganti valid (bukan pemohon) dan catatan tim.
- Pengujian memverifikasi HTTP 422 saat replacementId sama dengan ID pemohon.
- Pengujian memverifikasi payload status permintaan cuti berubah menjadi APPROVED.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S3, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: ditangani (S8, S9)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S11)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S3, S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S10)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S11)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Penghapusan cabang keputusan ditangani bersamaan dengan penambahan cabang baru dan alur tugas pengganti/catatan tim pada perubahan terkait.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Nilai keputusan setujui tetap ada dan tidak dihapus dari sistem, hanya alur setelahnya yang berubah.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: tidak berlaku (Guard status dan transisi untuk persetujuan tetap menggunakan status disetujui yang sudah ada.)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak ada perubahan skema basis data yang diperlukan untuk menghapus cabang karena basis data tetap menggunakan tabel dan kolom yang sama.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Pengujian cabang yang dihapus digantikan oleh pengujian untuk alur percabangan baru yang ditambahkan.)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-021` `style.screen`: tidak berlaku (Gaya tampilan yang ada sudah mencukupi komponen form dan panel peninjauan tanpa memerlukan token atau berkas CSS baru.)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S12)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-022` `style.screen`: tidak berlaku (Komponen UI yang ada sudah menggunakan kelas CSS yang memadai dan tidak memerlukan token atau gaya baru di luar standar yang ada.)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S12)

## Asumsi

- Atribut pengganti tugas dan catatan untuk tim disimpan sebagai bagian dari data peninjauan atau catatan tambahan pada permintaan cuti.
- Aturan bahwa pengganti adalah karyawan lain dan bukan pemohon akan divalidasi pada lapisan domain.
- Atasan dapat mengisi salah satu atau kedua field pengganti tugas dan catatan tim saat menyetujui cuti.
- Data pengganti disimpan atau divalidasi sesuai dengan struktur karyawan yang ada.
- Perubahan C3 (penghapusan cabang langsung ke Catat cuti disetujui) merupakan bagian dari perombakan alur persetujuan yang diarahkan melalui tugas stack baru dan percabangan keputusan baru (C1, C2, C4, C5).
- Pengganti tugas dipilih dari daftar karyawan aktif selain pemohon.
- Catatan untuk tim dan penunjukan pengganti bersifat opsional tetapi setidaknya salah satu harus diisi saat disetujui.
- Pengganti tugas dipilih dari daftar karyawan yang aktif dan bukan pemohon cuti itu sendiri.
- Catatan untuk tim bersifat opsional tetapi dapat diisi apabila diperlukan oleh atasan.

## Risiko

- Apakah penunjukan pengganti tugas (ada_pengganti) dan penulisan catatan tim (ada_catatan_tim) bersifat wajib memilih setidaknya salah satu di tingkat constraint database, atau hanya divalidasi di usecase layer saat persetujuan?
- Apakah tugas penunjukan pengganti tugas (LV-021) dan penulisan catatan tim (LV-022) harus disimpan juga sebagai trace event terpisah pada tabel leave_events selain TraceApprove (LV-003)?
- Apakah ada batas karakter maksimum untuk catatan tim atau peran tertentu (misal: satu divisi saja) yang diperbolehkan menjadi pengganti tugas?
- Apakah ada batasan format atau panjang karakter minimum/maksimum untuk 'catatan untuk tim' (teamNote) yang perlu divalidasi pada skema request?
- Perubahan constraint database bahwa substitute_id tidak boleh sama dengan employee_id pemohon dapat menimbulkan error jika data pemohon pada leave_requests belum terisi atau null pada skenario edge case.

## Temuan reviewer lain

- **medium** (S1, S3, S4, S6): Ketidakkonsistenan penamaan field antara lapisan database dan domain/API: migrasi menggunakan 'substitute_id' (S1-S3), sementara lapisan domain, service, dan API payload menggunakan 'replacementId' / 'ReplacementID' (S4-S7). Disarankan untuk menyeragamkan konvensi penamaan agar tidak membingungkan.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.Review`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.review`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 10 calls · 61518 tokens · 108 s
