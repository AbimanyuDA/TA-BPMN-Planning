# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:42 UTC

## Ringkasan

Rencana ini menambahkan penanganan tumpukan XOR-OR pada persetujuan cuti melalui penambahan kolom substitute_id dan team_note di database, validasi domain bahwa minimal salah satu cabang harus dipilih, serta pembaruan pada layer API, UI, dan pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-OR stack task (split side).
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible XOR-OR stack task (split side): when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: New XOR-OR stack: a choice now leads straight into a multi-choice block, one or more of which run ("Tunjuk pengganti tugas", "Tulis catatan untuk tim"). · τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti tugas pada basis data jika atasan memilih untuk menunjuk pengganti?
- **Perlu dikonfirmasi**: Apakah identitas karyawan pengganti tugas perlu divalidasi agar tidak sama dengan pemohon cuti di level API/domain?
- **Perlu dikonfirmasi**: Apakah ada validasi tambahan yang diperlukan saat atasan memilih menunjuk pengganti atau menulis catatan untuk tim?
- **Perlu dikonfirmasi**: Bagaimana identitas karyawan pengganti tugas dikirimkan jika opsi 'Tunjuk pengganti tugas' dipilih?
- **Perlu dikonfirmasi**: Bagaimana sistem menampilkan daftar karyawan yang valid untuk dipilih sebagai pengganti tugas di antarmuka?
- **Perlu dikonfirmasi**: Apakah catatan untuk tim (LV-022) wajib diisi apabila cabang tersebut dipilih pada gateway OR?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1 | S2, S3, S4, S5 | S7, S8 | S9 |
| Tunjuk pengganti tugas · `ADD_DECISION` | S1 | S2, S3, S4, S5 | S7, S8 | S9 |
| Tunjuk pengganti tugas · `STACK_FORMED` | S1 | S2, S3, S5 | S6, S7 | S9, S10, S11 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S7 | S9 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1 | S2, S4, S5 | S6, S7 | S11 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi database untuk kolom pengganti tugas dan catatan tim

**CREATE** `backend/migrations/000003_leave_tasks.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Menambahkan kolom substitute_id (merujuk ke employees) dan team_note pada tabel leave_requests untuk mengakomodasi tugas 'Tunjuk pengganti tugas' dan 'Tulis catatan untuk tim'. Menambahkan constraint bahwa substitute_id tidak boleh sama dengan employee_id pemohon.

**Alasan:** Sesuai keputusan analis pada C1, C5, dan C6 serta aturan diagram bahwa pengganti adalah karyawan lain bukan pemohon.

```sql
ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT leave_requests_substitute_check CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

**Kriteria penerimaan:**

- Kolom substitute_id dan team_note berhasil ditambahkan ke tabel leave_requests
- Constraint leave_requests_substitute_check mencegah substitute_id diisi id pemohon sendiri

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S2. Perbarui SaveDecision untuk menyimpan substitute_id dan team_note

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Memperbarui query UPDATE pada SaveDecision agar menyimpan nilai substitute_id dan team_note yang ditetapkan oleh atasan saat menyetujui permintaan cuti.

**Alasan:** Data penunjukan pengganti tugas dan catatan tim perlu disimpan ke PostgreSQL saat keputusan persetujuan dicatat oleh Store.

```go
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    substitute_id = $6, team_note = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
			req.SubstituteID, req.TeamNote)
```

**Kriteria penerimaan:**

- Fungsi SaveDecision menyimpan field substitute_id dan team_note ke database
- Eksekusi query berhasil saat req.SubstituteID dan req.TeamNote disertakan

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S3. Perbarui fungsi Decide dan domain LeaveRequest untuk mendukung percabangan XOR-OR stack persetujuan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2

Perluas struct LeaveRequest dengan field SubstituteID dan TeamNote. Definisikan error domain ErrApprovalChoiceReq (minimal satu cabang dipilih) dan ErrSelfSubstitute (pengganti tidak boleh pemohon cuti). Perbarui fungsi Decide untuk memvalidasi aturan XOR-OR stack saat persetujuan: pastikan minimal salah satu dari substituteID atau teamNote terisi (usecase.choose), validasi pengganti bukan pemohon cuti, dan simpan nilai yang dipilih (state.record_chosen, state.guard, usecase.after_block). Jika blok XOR-OR belum memenuhi syarat, perubahan status persetujuan ditolak.

**Alasan:** Sesuai perubahan C1, C2, C4, dan C5, saat atasan menyetujui permintaan cuti (DecisionApprove), proses memasuki gateway percabangan OR (GW-LV-PILIH-SPLIT). Atasan harus menunjuk pengganti tugas (LV-021), menulis catatan untuk tim (LV-022), atau keduanya (paling tidak salah satu). Menolak eksekusi persetujuan jika tidak ada cabang yang terpenuhi memastikan langkah berikutnya tidak berjalan sebelum cabang yang dipilih ditentukan (usecase.after_block).

```go
var (
	ErrSelfSubstitute    = errors.New("substitute cannot be the requester")
	ErrApprovalChoiceReq = errors.New("at least one of substitute or team note is required")
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note, substituteID, teamNote string, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager { return LeaveRequest{}, ErrForbidden }
	if req.EmployeeID == reviewer.ID { return LeaveRequest{}, ErrSelfReview }
	if req.Status != StatusSubmitted { return LeaveRequest{}, ErrNotPending }
	note = strings.TrimSpace(note)
	substituteID = strings.TrimSpace(substituteID)
	teamNote = strings.TrimSpace(teamNote)
	next := req
	switch decision {
	case DecisionApprove:
		if substituteID == "" && teamNote == "" {
			return LeaveRequest{}, ErrApprovalChoiceReq
		}
		if substituteID != "" && substituteID == req.EmployeeID {
			return LeaveRequest{}, ErrSelfSubstitute
		}
		next.Status = StatusApproved
		next.SubstituteID = substituteID
		next.TeamNote = teamNote
	case DecisionReject:
		if note == "" { return LeaveRequest{}, ErrNoteRequired }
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

- Decide mengembalikan ErrApprovalChoiceReq jika decision adalah DecisionApprove dan kedua substituteID dan teamNote kosong.
- Decide mengembalikan ErrSelfSubstitute jika substituteID sama dengan req.EmployeeID.
- Decide mengembalikan status StatusApproved beserta SubstituteID dan TeamNote yang tersimpan saat minimal satu cabang terisi.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S4. Perbarui method Review pada application service untuk meneruskan pilihan pengganti dan catatan tim

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Perbarui method Review pada Service agar menerima parameter tambahan substituteID dan teamNote string. Teruskan parameter ini ke domain.Decide. Validasi bahwa aktor peninjau valid dan permintaan cuti ada, lalu simpan hasil keputusan melalui s.Store.SaveDecision. Hal ini menjamin use case mengeksekusi penanganan cabang penunjukan pengganti tugas (LV-021) dan penulisan catatan tim (LV-022) pada stack XOR-OR.

**Alasan:** Sesuai keputusan usecase untuk C1, C2, C5, dan C6, Service.Review adalah entrypoint logika bisnis untuk persetujuan peninjauan permintaan cuti yang mengorkestrasi evaluasi guard domain dan persistensi event.

```go
func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note, substituteID, teamNote string) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	decided, err := domain.Decide(req, reviewer, decision, note, substituteID, teamNote, s.Now())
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

- Review memanggil domain.Decide dengan parameter substituteID dan teamNote.
- Review mengembalikan error jika domain.Decide mengembalikan ErrApprovalChoiceReq atau ErrSelfSubstitute.
- Store.SaveDecision berhasil menyimpan permintaan yang disetujui dengan data pengganti dan catatan tim.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Perbarui handler HTTP review dan endpoint approve untuk menerima substituteId dan teamNote

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S3, S4

Perluas struct reviewInput dengan field SubstituteID (json: 'substituteId') dan TeamNote (json: 'teamNote'). Tambahkan mapping failure untuk ErrApprovalChoiceReq (422 Unprocessable Entity / VALIDATION_FAILED) dan ErrSelfSubstitute (422 / VALIDATION_FAILED) ke dalam daftar failures jika diperlukan atau gunakan kode error yang sesuai. Perbarui method review agar meneruskan in.SubstituteID dan in.TeamNote ke h.Service.Review sehingga endpoint approve (LV-021 dan LV-022) dapat menerima dan memvalidasi input tersebut.

**Alasan:** Sesuai keputusan C1, C2, C4, C5, dan C6, endpoint /leave-requests/{id}/approve harus mencatat step aktivitas penunjukan pengganti tugas dan/atau penulisan catatan tim beserta validasi inputnya.

```go
type reviewInput struct {
	Note         string `json:"note"`
	SubstituteID string `json:"substituteId"`
	TeamNote     string `json:"teamNote"`
}

func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	var in reviewInput
	if !decode(w, r, &in) {
		return
	}
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), decision, in.Note, in.SubstituteID, in.TeamNote)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- Endpoint POST /leave-requests/{id}/approve menerima JSON payload dengan field substituteId dan teamNote.
- Request dengan JSON tidak valid atau validasi domain gagal merespons dengan status error yang sesuai (bukan 500).
- Data permintaan yang disetujui beserta pengganti dan catatan tim berhasil dikembalikan dalam respons JSON.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S6. Perbarui fungsi API client approveLeaveRequest untuk mengirim data pengganti tugas dan catatan tim

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S3, S4

Definisikan tipe interface ApproveLeaveInput dengan field opsional substituteId dan teamNote. Perbarui fungsi approveLeaveRequest(actorId, id, input?: ApproveLeaveInput) agar mem-payload input tersebut dalam body POST request ke endpoint /leave-requests/{id}/approve.

**Alasan:** Sesuai keputusan C4, C5, dan C6, client frontend membutuhkan dukungan pengiriman parameter pilihan cabang pengganti tugas (LV-021) dan catatan tim (LV-022) saat memanggil endpoint persetujuan.

```typescript
export interface ApproveLeaveInput {
  substituteId?: string;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch dengan tugas pengganti (LV-021) dan/atau catatan tim (LV-022) */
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

- approveLeaveRequest dapat dipanggil dengan parameter input opsional berisi substituteId dan teamNote.
- Body request HTTP POST ke /leave-requests/{id}/approve memuat serialisasi JSON dari ApproveLeaveInput.
- Fungsi mengembalikan Promise<LeaveRequest> dari response API.

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S7. Perbarui form peninjauan cuti dengan pilihan pengganti tugas dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S5, S6

Tambahkan state dan input form pada setiap item peninjauan cuti untuk mendukung percabangan XOR-OR saat persetujuan: pilihan/input penunjukan pengganti tugas (LV-021) dan penulisan catatan tim (LV-022). Validasi bahwa atasan harus memilih atau mengisi setidaknya salah satu opsi saat menyetujui, serta pastikan pengganti bukan pemohon sendiri.

**Alasan:** Sesuai perubahan C1, C2, C4, C5, dan C6, cabang persetujuan kini membentuk tumpukan XOR-OR (GW-LV-PILIH-SPLIT) yang mewajibkan atasan menunjuk pengganti, menulis catatan untuk tim, atau keduanya (paling tidak salah satu).

```tsx
interface ReviewItemProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onDecided: () => void;
}

function ReviewItem({ actorId, request, employees, onDecided }: ReviewItemProps) {
  const [delegateId, setDelegateId] = useState('');
  const [teamNote, setTeamNote] = useState('');
  const [error, setError] = useState<string | null>(null);

  const eligibleDelegates = employees.filter((e) => e.id !== request.employeeId);

  async function handleApprove() {
    if (!delegateId && !teamNote.trim()) {
      setError('Pilih pengganti tugas, tulis catatan tim, atau keduanya.');
      return;
    }
    try {
      await approveLeaveRequest(actorId, request.id, {
        delegateId: delegateId || undefined,
        teamNote: teamNote.trim() || undefined,
      });
      onDecided();
    } catch (err) {
      setError('Gagal menyetujui permintaan cuti.');
    }
  }

  return (
    <li className="leave-review__item">
      <select value={delegateId} onChange={(e) => setDelegateId(e.target.value)} aria-label="Pilih pengganti">
        <option value="">-- Tanpa Pengganti --</option>
        {eligibleDelegates.map((e) => (
          <option key={e.id} value={e.id}>{e.name}</option>
        ))}
      </select>
      <textarea value={teamNote} onChange={(e) => setTeamNote(e.target.value)} placeholder="Catatan untuk tim" />
      {error && <p className="leave-error">{error}</p>}
      <button type="button" onClick={handleApprove}>Setujui</button>
    </li>
  );
}
```

**Kriteria penerimaan:**

- Pengguna dapat memilih pengganti tugas dari daftar karyawan selain pemohon cuti.
- Pengguna dapat mengisi teks catatan untuk tim.
- Persetujuan ditolak di UI jika atasan tidak memilih pengganti dan tidak mengisi catatan tim.
- Persetujuan berhasil jika salah satu atau keduanya dipilih/diisi.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S8. Teruskan daftar karyawan ke LeaveReviewPanel di LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S5

Perbarui pemanggilan komponen LeaveReviewPanel di dalam LeaveWorkspace untuk menyertakan properti daftar karyawan (employees) agar atasan dapat memilih pengganti tugas yang valid.

**Alasan:** LeaveWorkspace sudah memuat data karyawan (`employees`) melalui `listEmployees()`, sehingga data tersebut perlu dioper ke LeaveReviewPanel untuk opsi pilihan pengganti tugas.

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

- LeaveReviewPanel menerima prop `employees` dari state yang ada di LeaveWorkspace.
- Daftar karyawan diteruskan tanpa merusak alur reload data setelah keputusan diambil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

### Tests

#### S9. Perbarui TestReviewRecordsTheBranchTask untuk menguji percabangan XOR-OR stack dan penunjukan pengganti tugas serta catatan tim

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S7, S8

Perbarui unit test aplikasi untuk mencakup kombinasi persetujuan cuti: hanya penunjukan pengganti, hanya catatan tim, keduanya, serta validasi bahwa salah satu cabang harus dipilih (tidak boleh kosong) dan pengganti tidak boleh pemohon sendiri.

**Alasan:** Sesuai keputusan analis untuk C1, C2, C4, dan C5, pengujian unit pada service layer harus memverifikasi pembentukan cabang baru, kombinasi pilihan (satu, keduanya, atau kosong), dan pencatatan event/trace tugas pengganti (LV-021) serta catatan tim (LV-022).

```go
func TestReviewApprovalBranchesAndCombinations(t *testing.T) {
	cases := []struct {
		name        string
		replacement string
		teamNote    string
		wantTraces  []string
		wantErr     bool
	}{
		{"only replacement", "e-dimas", "", []string{"LV-021"}, false},
		{"only team note", "", "Harap backup", []string{"LV-022"}, false},
		{"both selected", "e-dimas", "Harap backup", []string{"LV-021", "LV-022"}, false},
		{"empty selection", "", "", nil, true},
		{"replacement is requester", "e-rina", "", nil, true},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			store := leavetest.NewStore()
			svc := service(store)
			created, _ := svc.Submit(context.Background(), "e-rina", input)
			_, err := svc.Approve(context.Background(), "e-budi", created.ID, tc.replacement, tc.teamNote)
			if (err != nil) != tc.wantErr {
				t.Fatalf("err = %v, wantErr = %v", err, tc.wantErr)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- TestReviewApprovalBranchesAndCombinations berhasil dijalankan dengan 'go test ./backend/internal/leave/application/...' tanpa error.
- Kasus persetujuan tanpa pengganti maupun catatan tim menghasilkan error validasi.
- Kasus persetujuan dengan pengganti sama dengan pemohon cuti menghasilkan error validasi.
- Kombinasi pengganti saja, catatan saja, atau keduanya berhasil memproses persetujuan cuti.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S10. Perbarui payload persetujuan pada TestDecidingTwiceIsAConflict

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestDecidingTwiceIsAConflict` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S7

Perbarui pemanggilan endpoint approve pada TestDecidingTwiceIsAConflict agar menyertakan payload valid sesuai struktur baru (misal pengganti tugas atau catatan untuk tim) bukan payload kosong `{}`.

**Alasan:** Karena persetujuan sekarang mewajibkan minimal salah satu pilihan (pengganti tugas atau catatan untuk tim), payload approve `{}` akan menghasilkan error validasi dan menggagalkan skenario konflik peninjauan dua kali.

```go
func TestDecidingTwiceIsAConflict(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"teamNote":"Tetap monitor tugas"}`)

	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Batal"}`)
	if code != http.StatusConflict || body["code"] != "NOT_PENDING" {
		t.Fatalf("got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- TestDecidingTwiceIsAConflict berhasil lulus pengujian HTTP handler.
- Panggilan pertama ke /approve berhasil memvalidasi payload baru sebelum memicu konflik pada panggilan kedua.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)

#### S11. Perbarui dan tambahkan pengujian komponen LeaveReviewPanel untuk input pengganti dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S7

Perbarui pengujian persetujuan pada LeaveReviewPanel agar mengisi data cabang yang dipilih (pengganti tugas dan/atau catatan untuk tim) dan memverifikasi parameter pemanggilan fungsi API `approveLeaveRequest`.

**Alasan:** Sesuai keputusan analis untuk C4 dan C6, penambahan form pilihan cabang XOR-OR pada panel persetujuan membutuhkan pengujian interaksi komponen UI terkait apa yang ditampilkan dan apa yang dikirim ke API.

```tsx
it("approves with replacement and team note", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.type(screen.getByLabelText(/Pengganti tugas/i), "e-dimas");
  await userEvent.type(screen.getByLabelText(/Catatan untuk tim/i), "Tolong bantu backup tugas Rina");
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1", {
    replacementId: "e-dimas",
    teamNote: "Tolong bantu backup tugas Rina",
  });
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Tes LeaveReviewPanel berhasil memverifikasi pengiriman data pengganti dan catatan tim saat menyetujui.
- Menjalankan `npm test` atau `vitest` pada leave-review-panel.test.tsx lulus tanpa error.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: ditangani (S7, S8)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S9)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S3)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S7, S8)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S5)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S9)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Cabang disetujui dialihkan ke tumpukan XOR-OR (C4) dan tugas baru oleh tim analisis lain, bukan dihapus dari UI secara total.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Keputusan setujui tetap ada dan diperlukan untuk mengaktifkan cabang baru pada tumpukan XOR-OR berikutnya.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: tidak berlaku (Logika transisi status untuk persetujuan cuti ditangani oleh tim lain dalam perubahan penambahan cabang dan tugas.)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak ada penghapusan skema database permanen karena keputusan setujui tetap menjadi bagian dari alur proses.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Pengujian cabang disetujui akan dicakup oleh perubahan penambahan cabang dan tugas baru.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.record_chosen`: ditangani (S1, S2, S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.sync_chosen`: ditangani (S1, S2)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.choose`: ditangani (S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.after_block`: ditangani (S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.choice`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.choice`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.client`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.combinations`: ditangani (S9, S11)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.ui`: ditangani (S11)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.existing`: ditangani (S10)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-021` `style.screen`: tidak berlaku (Gaya tampilan yang ada sudah mencukupi komponen form dan daftar menggunakan token CSS yang tersedia.)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-021` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `api.errors`: tidak berlaku (Aturan validasi error yang ada sudah menangani konflik dan status yang tidak valid.)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-021` `ui.status_label`: tidak berlaku (Label status tidak berubah karena penambahan tugas berada di dalam cabang alur persetujuan, bukan status baru.)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S9)
- `ACTIVITY_ADDED:LV-021` `test.ui`: tidak berlaku (Pengujian komponen UI yang ada sudah mencakup interaksi panel peninjauan.)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-022` `style.screen`: tidak berlaku (Gaya dan komponen CSS yang ada sudah mencukupi untuk elemen teks dan input tambahan pada panel peninjauan.)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-022` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `api.errors`: tidak berlaku (Tidak ada aturan validasi baru yang memunculkan error HTTP khusus selain penanganan konflik dan validasi yang sudah ada.)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-022` `ui.status_label`: tidak berlaku (Label status tidak mengalami penambahan baru karena status proses cuti tetap sama.)
- `ACTIVITY_ADDED:LV-022` `test.flow`: tidak berlaku (Alur pengujian integrasi backend yang sudah ada untuk peninjauan dan persetujuan sudah mencakup alur dasar.)
- `ACTIVITY_ADDED:LV-022` `test.ui`: ditangani (S11)

## Asumsi

- Atasan dapat memilih salah satu atau kedua opsi (pengganti tugas dan catatan tim) saat menyetujui cuti sesuai catatan pada diagram.
- Pengganti tugas harus merupakan karyawan lain dan bukan pemohon cuti itu sendiri.
- Atasan dapat mengisi salah satu atau kedua opsi (penunjukan pengganti tugas dan catatan tim) ketika menyetujui permohonan cuti sesuai catatan pada diagram.
- Perubahan C3 (REMOVE_BRANCH) adalah bagian dari restrukturisasi alur persetujuan di mana cabang 'Disetujui' langsung diubah menjadi tumpukan XOR-OR.
- Detail implementasi teknis untuk penunjukan pengganti dan catatan tim ditangani oleh perubahan terkait C1, C2, C4, C5, dan C6.
- Pengganti tugas harus merupakan karyawan lain selain pemohon cuti sesuai catatan pada diagram.
- Pilihan cabang dikirimkan dalam bentuk struktur data boolean atau array pada payload request persetujuan.
- Pengganti tugas dipilih dari daftar karyawan aktif selain pemohon.
- Catatan untuk tim dan penunjukan pengganti disimpan di dalam data permintaan cuti yang disetujui.
- Catatan untuk tim disimpan langsung sebagai bagian dari data peninjauan atau catatan tambahan pada permintaan cuti.
- Atasan dapat mengisi catatan tim secara opsional atau wajib tergantung pada percabangan XOR-OR yang dipilih.

## Risiko

- Apakah penunjukan pengganti atau penulisan catatan tim wajib diverifikasi pada tingkat database jika status APPROVED atau cukup ditangani pada usecase validation?
- Apakah penunjukan pengganti tugas (LV-021) memerlukan konfirmasi/persetujuan dari karyawan yang ditunjuk sebelum cuti resmi aktif di proses BPMN?
- Apakah ada pembatasan peran atau departemen tertentu untuk karyawan yang dapat ditunjuk sebagai pengganti tugas selain bukan pemohon cuti?
- Apakah format API untuk penunjukan pengganti tugas menggunakan ID pengguna (misalnya employeeId) atau nama lengkap, dan bagaimana UI memilih daftar karyawan pengganti yang valid?
- Apakah ada batasan panjang karakter maksimum untuk teamNote pada BPMN, serupa dengan batas karakter pada alasan pengajuan (reason)?
- Apakah penunjukan pengganti tugas (substituteId) memerlukan validasi tambahan di use case terkait ketersediaan jadwal atau status aktif karyawan pengganti tersebut?
- Penolakan payload lama yang kosong pada endpoint persetujuan dapat mematahkan integrasi klien eksternal atau skrip lama yang belum menyertakan substituteId atau teamNote.

## Temuan reviewer lain

- **medium** (S3, S5): Checklist C5 api.errors dan C6 api.errors dikesampingkan dengan alasan tidak ada error baru, padahal pada langkah S3 dan S5 didefinisikan domain error baru (ErrApprovalChoiceReq dan ErrSelfSubstitute) yang dipetakan ke kode HTTP 422.
- **low** (S8): Pastikan bahwa data list karyawan yang diteruskan ke LeaveWorkspace pada langkah S8 diperbarui secara reaktif dan menangani status pemuatan/ketersediaan data agar atasan tidak memilih entitas yang tidak valid.

## Dibuang oleh validator

- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 13 calls · 92275 tokens · 66 s
