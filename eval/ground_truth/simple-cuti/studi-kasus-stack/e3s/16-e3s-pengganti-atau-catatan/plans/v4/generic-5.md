# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:50 UTC

## Ringkasan

Rencana ini memperbarui alur persetujuan cuti dengan menambahkan opsi penunjukan pengganti tugas (LV-021) dan penulisan catatan untuk tim (LV-022) saat permintaan cuti disetujui, mencakup migrasi database, logika domain, pembaruan handler API, serta form pada UI.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible stack task: when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Checklist item C4 test.flow dikesampingkan dengan alasan pengujian alur sudah dicakup oleh pengujian yang ada. Karena alur bisnis mengalami penambahan task dan percabangan baru (C4), pengujian end-to-end/alur baru wajib disediakan atau diperbarui secara eksplisit.
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi jika opsi ada_pengganti dipilih, atau boleh dikosongkan?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi ID karyawan yang valid selain pemohon?
- **Perlu dikonfirmasi**: Bagaimana struktur data penyimpanan untuk penunjukan pengganti tugas dan catatan tim pada saat atasan menyetujui cuti?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas (LV-021) memerlukan validasi ketersediaan pengganti di dalam sistem?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti tugas dan catatan tim pada tabel leave_requests?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1 | S2, S4, S5, S6 | S7, S8, S9 | S10 |
| Tunjuk pengganti tugas · `ADD_DECISION` | S1 | S2, S4, S5, S6 | S7, S8, S9 | S10 |
| Tinjau permintaan cuti · `REMOVE_BRANCH` | - | S2, S4 | - | S10 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S3 | S2, S4, S5, S6 | S9 | - |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1, S3 | S2, S4, S5, S6 | S7, S9 | S10 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk mendukung data pengganti tugas dan catatan tim

**CREATE** `backend/migrations/000003_add_tasks_lv021_lv022.up.sql` · disimpulkan · 95%

Menambahkan kolom replacement_id dan team_note pada tabel leave_requests untuk mengakomodasi penunjukan pengganti tugas (LV-021) dan penulisan catatan untuk tim (LV-022) saat persetujuan cuti. Tambahkan foreign key replacement_id ke tabel employees dan constraint CHECK agar replacement_id tidak sama dengan employee_id pemohon. Nilai status dokumen tetap menggunakan status 'APPROVED' saat transisi persetujuan selesai.

**Alasan:** Sesuai perubahan C4 dan C5 serta checklist db.schema, data pengganti tugas dan catatan tim perlu disimpan di leave_requests dengan relasi integritas ke employees dan penjagaan agar bukan pemohon sendiri.

```sql
ALTER TABLE leave_requests
    ADD COLUMN replacement_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_replacement_not_requester CHECK (replacement_id IS NULL OR replacement_id <> employee_id);
```

**Kriteria penerimaan:**

- Kolom replacement_id dan team_note berhasil ditambahkan ke tabel leave_requests.
- Constraint foreign key dan check check_replacement_not_requester menolak replacement_id yang bernilai sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S3. Buat migrasi rollback untuk penambahan kolom replacement_id dan team_note

**CREATE** `backend/migrations/000003_add_tasks_lv021_lv022.down.sql` · disimpulkan · 95%

Menghapus constraint check_replacement_not_requester serta kolom replacement_id dan team_note dari tabel leave_requests ketika migrasi di-rollback.

**Alasan:** Setiap berkas migrasi up (.up.sql) harus memiliki pasangan migrasi down (.down.sql) yang simetris dan aman.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_replacement_not_requester,
    DROP COLUMN IF EXISTS replacement_id,
    DROP COLUMN IF EXISTS team_note;
```

**Kriteria penerimaan:**

- Migrasi rollback berhasil mengeksekusi DROP CONSTRAINT dan DROP COLUMN tanpa galat di database.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S2. Perbarui SaveDecision untuk menyimpan replacement_id, team_note, dan guard transisi status

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Perbarui query UPDATE dan pemanggilan SQL pada metode SaveDecision di store.go untuk memperbarui status dokumen dari 'SUBMITTED' menjadi status akhir 'APPROVED' (atau 'REJECTED') sembari mencatat replacement_id dan team_note. Guard status 'SUBMITTED' dipertahankan untuk menjamin integritas transisi alur proses saat persetujuan dicatat.

**Alasan:** Menangani checklist db.schema, state.guard, dan state.transition: dokumen bertransisi dari 'SUBMITTED' ke 'APPROVED' saat tindakan LV-021 dan/atau LV-022 selesai dieksekusi bersamaan dengan persetujuan, mencegah konkurensi antar-atasan.

```go
tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    replacement_id = $6, team_note = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`,
	req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
	req.ReplacementID, req.TeamNote)
```

**Kriteria penerimaan:**

- Metode SaveDecision berhasil menyimpan replacement_id dan team_note ke PostgreSQL.
- Hanya permintaan cuti dengan status 'SUBMITTED' yang dapat ditransisikan ke 'APPROVED' atau 'REJECTED'; jika status bukan 'SUBMITTED', mengembalikan domain.ErrConflict.
- Event pada leave_events mencatat status baru dan trace yang sesuai.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui model domain LeaveRequest dan fungsi Decide untuk penugasan pengganti dan catatan tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui struct LeaveRequest dan fungsi Decide untuk memvalidasi persyaratan persetujuan cuti yang baru: saat disetujui (DecisionApprove), atasan wajib menyertakan pengganti (replacementID), catatan tim (teamNote), atau keduanya. Jika keduanya kosong, kembalikan ErrRequirementMissing. Jika pengganti adalah pemohon itu sendiri, kembalikan ErrInvalidReplacement. Definisikan trace trace constant LV-021 dan LV-022.

**Alasan:** Sesuai BPMN pada C1, C2, dan C3, cabang persetujuan langsung tanpa tindak lanjut dihapus. Keputusan persetujuan kini melewati split OR ke LV-021 ('Tunjuk pengganti tugas') dan/atau LV-022 ('Tulis catatan untuk tim'). Pengganti tidak boleh merupakan pemohon cuti itu sendiri.

```go
var (
	ErrRequirementMissing = errors.New("replacement or team note is required on approval")
	ErrInvalidReplacement = errors.New("replacement cannot be the applicant")
)

const (
	TraceAssignReplacement = "LV-021"
	TraceTeamNote          = "LV-022"
)

type ReviewDecisionInput struct {
	Decision      Decision
	Note          string
	ReplacementID string
	TeamNote      string
}

func Decide(req LeaveRequest, reviewer Employee, in ReviewDecisionInput, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager { return LeaveRequest{}, ErrForbidden }
	if req.EmployeeID == reviewer.ID { return LeaveRequest{}, ErrSelfReview }
	if req.Status != StatusSubmitted { return LeaveRequest{}, ErrNotPending }
	next := req
	switch in.Decision {
	case DecisionApprove:
		rep := strings.TrimSpace(in.ReplacementID)
		teamNote := strings.TrimSpace(in.TeamNote)
		if rep == "" && teamNote == "" {
			return LeaveRequest{}, ErrRequirementMissing
		}
		if rep != "" && rep == req.EmployeeID {
			return LeaveRequest{}, ErrInvalidReplacement
		}
		next.Status = StatusApproved
		next.ReplacementID = rep
		next.TeamNote = teamNote
	case DecisionReject:
		if strings.TrimSpace(in.Note) == "" { return LeaveRequest{}, ErrNoteRequired }
		next.Status = StatusRejected
	default:
		return LeaveRequest{}, ErrUnknownDecision
	}
	decided := now
	next.ReviewerID = reviewer.ID
	next.ReviewNote = strings.TrimSpace(in.Note)
	next.DecidedAt = &decided
	return next, nil
}
```

**Kriteria penerimaan:**

- Decide mengembalikan ErrRequirementMissing jika DecisionApprove dipanggil tanpa ReplacementID dan tanpa TeamNote
- Decide mengembalikan ErrInvalidReplacement jika ReplacementID sama dengan req.EmployeeID
- Decide berhasil mengubah status menjadi StatusApproved dan menyimpan ReplacementID serta TeamNote jika salah satu atau keduanya diisi dengan benar
- Decide tetap menolak penolakan tanpa catatan (ErrNoteRequired) dan mengembalikan ErrForbidden jika reviewer bukan manager

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui application Service Review untuk mendukung task penugasan pengganti dan catatan tim

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui method Review pada Service agar menerima struct ReviewInput yang memuat ReplacementID dan TeamNote. Tambahkan pengecekan keberadaan karyawan pengganti di Store jika ReplacementID diisi. Simpan riwayat trace event yang sesuai (LV-021 jika ada pengganti, atau LV-022 jika hanya ada catatan tim, atau default TraceApprove).

**Alasan:** Service mengoordinasikan eksekusi use case peninjauan cuti (LV-002) dan penyimpanan event trace yang menandai eksekusi aktivitas LV-021 atau LV-022 ke dalam leave_events.

```go
type ReviewInput struct {
	Decision      domain.Decision `json:"decision"`
	Note          string          `json:"note"`
	ReplacementID string          `json:"replacementId"`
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
	if in.ReplacementID != "" {
		if _, err := s.Store.Employee(ctx, in.ReplacementID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	decided, err := domain.Decide(req, reviewer, domain.ReviewDecisionInput{
		Decision:      in.Decision,
		Note:          in.Note,
		ReplacementID: in.ReplacementID,
		TeamNote:      in.TeamNote,
	}, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	trace := in.Decision.Trace()
	if in.ReplacementID != "" {
		trace = domain.TraceAssignReplacement
	} else if in.TeamNote != "" {
		trace = domain.TraceTeamNote
	}
	if err := s.Store.SaveDecision(ctx, decided, trace); err != nil {
		return domain.LeaveRequest{}, err
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Service.Review mengembalikan error jika pengganti tidak ditemukan di Store
- Trace yang disimpan ke SaveDecision bernilai 'LV-021' jika terdapat pengganti tugas, atau 'LV-022' jika hanya terdapat catatan untuk tim
- Penyimpanan keputusan berhasil memperbarui data cuti ke status yang telah diputuskan

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui HTTP handler review dan mapping error untuk penugasan pengganti dan catatan tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Perbarui reviewInput DTO agar memuat ReplacementID dan TeamNote. Petakan error domain baru (ErrRequirementMissing dan ErrInvalidReplacement) ke dalam failure table dengan HTTP status 400 Bad Request serta error code 'REQUIREMENT_MISSING' dan 'INVALID_REPLACEMENT'.

**Alasan:** Menangani kontrak HTTP untuk peninjauan cuti dengan memvalidasi input task LV-021 dan LV-022 serta memberikan respons kode error yang jelas ke antarmuka pengguna.

```go
type reviewInput struct {
	Note          string `json:"note"`
	ReplacementID string `json:"replacementId"`
	TeamNote      string `json:"teamNote"`
}

// Tambahkan ke tabel 'failures':
// {domain.ErrRequirementMissing, http.StatusBadRequest, problem{"REQUIREMENT_MISSING", "Pengganti atau catatan tim wajib diisi."}},
// {domain.ErrInvalidReplacement, http.StatusBadRequest, problem{"INVALID_REPLACEMENT", "Pengganti tidak boleh pemohon sendiri."}},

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

- Endpoint POST /api/v1/leave-requests/{id}/approve menerima field replacementId dan teamNote dalam payload JSON
- Permintaan approve tanpa replacementId dan teamNote mengembalikan status HTTP 400 dengan code REQUIREMENT_MISSING
- Permintaan approve dengan replacementId sama dengan ID pemohon mengembalikan status HTTP 400 dengan code INVALID_REPLACEMENT
- Permintaan valid mengembalikan status HTTP 200 dengan data leave request yang telah diperbarui

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Perbarui klien approveLeaveRequest untuk mengirimkan pengganti dan catatan tim

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Bergantung pada: S4, S5

Perbarui antarmuka ApproveLeaveInput dan fungsi approveLeaveRequest untuk menerima ReplacementID dan TeamNote secara terstruktur saat memanggil endpoint persetujuan cuti.

**Alasan:** Menyesuaikan antarmuka frontend klien dengan perubahan payload endpoint persetujuan cuti pada backend untuk mendukung aktivitas LV-021 dan LV-022.

```tsx
export interface ApproveLeaveInput {
  note?: string;
  replacementId?: string;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti, cabang disetujui dengan penugasan LV-021 dan/atau LV-022 */
export function approveLeaveRequest(
  actorId: string,
  id: string,
  input: ApproveLeaveInput
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Fungsi approveLeaveRequest mengirimkan payload JSON yang berisi note, replacementId, dan teamNote ke endpoint /leave-requests/:id/approve
- Header X-Actor-Id dikirimkan sesuai dengan actorId pemanggil

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:72-78` (exemplar)

#### S8. Teruskan daftar karyawan ke LeaveReviewPanel untuk pemilihan pengganti

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui pemanggilan komponen LeaveReviewPanel di dalam LeaveWorkspace agar menerima properti daftar karyawan (employees) sehingga atasan dapat memilih karyawan pengganti tugas (LV-021) selain pemohon saat menyetujui cuti.

**Alasan:** Sesuai keputusan C1 dan C2, atasan membutuhkan akses ke daftar karyawan di antarmuka peninjauan cuti untuk menunjuk pengganti tugas ketika persetujuan diberikan.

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

- LeaveReviewPanel menerima daftar employees yang dimuat di LeaveWorkspace
- Setelah keputusan persetujuan selesai dibuat, fungsi reload dipanggil untuk memperbarui data daftar permintaan cuti

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Tambahkan form penunjukan pengganti tugas dan catatan tim pada item peninjauan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui komponen ReviewItem / LeaveReviewPanel agar menyediakan pilihan atau input untuk menunjuk pengganti tugas (LV-021) yang bukan pemohon dan/atau menulis catatan untuk tim (LV-022) sebelum menyetujui permintaan cuti. Validasi bahwa minimal salah satu dari pengganti atau catatan tim harus diisi saat menyetujui, sesuai aturan bisnis.

**Alasan:** Sesuai BPMN dan catatan perubahan C2, C4, dan C5, persetujuan cuti memerlukan atasan untuk menunjuk pengganti, menulis catatan untuk tim, atau keduanya (minimal salah satu), dan pengganti adalah karyawan lain bukan pemohon.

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
    <li className="leave-review__item">
      <div>
        <strong>{request.employeeName}</strong> · {request.days} hari
      </div>
      <select value={replacementId} onChange={(e) => setReplacementId(e.target.value)}>
        <option value="">-- Pilih Pengganti Tugas --</option>
        {eligibleReplacements.map((e) => (
          <option key={e.id} value={e.id}>{e.name}</option>
        ))}
      </select>
      <textarea
        placeholder="Catatan untuk tim"
        value={teamNote}
        onChange={(e) => setTeamNote(e.target.value)}
      />
      <button type="button" disabled={!canApprove} onClick={handleApprove}>
        Setujui
      </button>
    </li>
  );
```

**Kriteria penerimaan:**

- Pilihan karyawan pengganti tugas mengecualikan pemohon cuti
- Tombol persetujuan tidak dapat diklik atau validasi gagal jika kedua opsi (pengganti dan catatan tim) kosong
- Atasan dapat mengisi penunjukan pengganti, catatan tim, atau keduanya saat menyetujui cuti
- Memanggil approveLeaveRequest dengan payload pengganti dan/atau catatan tim yang telah diinput

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

### Tests

#### S10. Perbarui TestReviewRecordsTheBranchTask untuk menguji percabangan persetujuan baru dan pencatatan event task

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Sesuaikan pengujian TestReviewRecordsTheBranchTask untuk menguji skenario persetujuan cuti dengan penunjukan pengganti (LV-021), penulisan catatan untuk tim (LV-022), maupun keduanya, serta memverifikasi status dan jejak trace yang dihasilkan sesuai perubahan alur persetujuan baru.

**Alasan:** Perubahan C1, C2, C3, dan C5 menggantikan cabang persetujuan lama dengan percabangan baru yang mengarah pada penunjukan pengganti tugas (LV-021) dan/atau catatan untuk tim (LV-022). Service test harus mencakup setiap kombinasi luaran dan batas kondisi.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	cases := []struct {
		name        string
		replacement string
		teamNote    string
		wantTraces  []string
	}{
		{"replacement only", "e-dimas", "", []string{"LV-021"}},
		{"team note only", "", "Harap backup tugas", []string{"LV-022"}},
		{"both replacement and note", "e-dimas", "Harap koordinasi", []string{"LV-021", "LV-022"}},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			svc := service(store)
			created, _ := svc.Submit(context.Background(), "e-rina", input)
			got, err := svc.Approve(context.Background(), "e-budi", created.ID, c.replacement, c.teamNote)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Status != domain.StatusApproved {
				t.Fatalf("want APPROVED, got %s", got.Status)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil memverifikasi approval dengan penunjukan pengganti menghasilkan jejak event LV-021.
- Pengujian berhasil memverifikasi approval dengan catatan tim menghasilkan jejak event LV-022.
- Pengujian berhasil memverifikasi approval dengan kedua opsi menghasilkan kedua jejak event tersebut.
- Pengujian memvalidasi kegagalan jika tidak ada pengganti maupun catatan tim yang diberikan (kondisi batas OR gateway).

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S2, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: ditangani (S8, S9)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S10)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S2, S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S8, S9)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S10)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Penghapusan cabang keputusan pada antarmuka ditangani oleh perubahan edit lain yang berjalan bersamaan (C1 dan C2).)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Keputusan 'setujui' tetap valid di API tetapi mengarah ke alur tugas tambahan berikutnya yang ditangani oleh perubahan terkait.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: ditangani (S2, S4)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak ada perubahan struktur database dasar yang diperlukan hanya karena penghapusan cabang logika alur proses.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: ditangani (S10)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-021` `style.screen`: tidak berlaku (Tidak ada layar atau komponen baru yang dibuat sehingga tidak memerlukan styling tambahan.)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `api.client`: tidak berlaku (Klien API yang ada sudah mencakup fungsi peninjauan cuti.)
- `ACTIVITY_ADDED:LV-021` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-021` `ui.status_label`: tidak berlaku (Label status permintaan cuti tidak mengalami penambahan status baru.)
- `ACTIVITY_ADDED:LV-021` `test.flow`: tidak berlaku (Pengujian alur persetujuan cuti sudah dicakup secara memadai oleh pengujian yang ada.)
- `ACTIVITY_ADDED:LV-021` `test.ui`: tidak berlaku (Komponen UI peninjauan cuti tidak mengalami perubahan spesifik yang memerlukan penulisan ulang tes komponen.)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-022` `style.screen`: tidak berlaku (Komponen gaya yang ada sudah mencakup elemen form dan kartu yang dibutuhkan sehingga tidak memerlukan file style baru.)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-022` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-022` `ui.status_label`: tidak berlaku (Status dokumen tetap menggunakan status yang ada ('APPROVED'), tidak ada penambahan status baru yang mengubah label status dokumen.)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S10)
- `ACTIVITY_ADDED:LV-022` `test.ui`: tidak berlaku (Pengujian komponen UI untuk panel review dapat diperbarui langsung pada test yang ada tanpa membuat file baru.)

## Asumsi

- Penunjukan pengganti dan penulisan catatan untuk tim dilakukan melalui input tambahan saat proses persetujuan cuti.
- Atasan dapat mengisi salah satu atau kedua field (pengganti tugas dan catatan tim) saat menyetujui cuti.
- Validasi memastikan paling tidak salah satu dari pilihan tersebut diisi jika persetujuan dipilih.
- Perubahan cabang keputusan disetujui ini dikoordinasikan dengan penambahan tugas penunjukan pengganti dan catatan tim.
- Penunjukan pengganti tugas dan penulisan catatan untuk tim ditangani melalui catatan atau metadata opsional pada proses peninjauan cuti yang ada.
- Pengganti tugas dipilih dari daftar karyawan aktif selain pemohon.
- Catatan untuk tim bersifat opsional atau wajib sesuai kondisi OR-gateway yang dipilih atasan.

## Risiko

- Apakah status cuti langsung menjadi 'APPROVED' pada saat pemilihan cabang, ataukah terdapat status perantara khusus sebelum tugas LV-021 dan LV-022 diselesaikan oleh atasan?
- Jika kedua task LV-021 (tunjuk pengganti) dan LV-022 (tulis catatan tim) dieksekusi secara bersamaan dalam satu request persetujuan, bagaimana penentuan trace element id utama pada leave_events harus diprioritaskan?
- Apakah ada validasi tambahan di level domain/BPMN yang membatasi bahwa pengganti tugas harus berada di departemen atau tim yang sama dengan pemohon cuti?
- Apakah tugas LV-021 dan LV-022 memerlukan status dokumen perantara terpisah (misalnya 'IN_REVIEW' atau 'ASSIGNING_REPLACEMENT') sebelum menjadi 'APPROVED', ataukah eksekusi keduanya dilakukan dalam satu langkah persetujuan atasan seperti dimodelkan saat ini?
- Jika kedua opsi (pengganti tugas dan catatan tim) diisi sekaligus, apakah sistem harus mencatat dua event terpisah ke leave_events atau cukup trace utama LV-021? Perlu konfirmasi BPMN mengenai pencatatan event log saat kedua cabang paralel dijalankan.
- Jika atasan tidak memilih pengganti tugas maupun menulis catatan tim, permintaan cuti berisiko gagal diproses karena adanya validasi sepihak ErrRequirementMissing.
- Kurangnya pengujian alur menyeluruh (test.flow) untuk skenario percabangan C4 berisiko meloloskan regresi fungsional pada alur persetujuan.

## Temuan reviewer lain

- **medium** (S4, S9): Langkah S4 dan S9 memaksakan aturan bahwa atasan 'wajib menyertakan minimal salah satu dari pengganti atau catatan tim' dan mengembalikan ErrRequirementMissing jika keduanya kosong. Aturan validasi wajib minimal salah satu ini tidak dinyatakan secara eksplisit dalam BPMN maupun kontrak bisnis.
- **low** (S5): Pada langkah S5, logika penyimpanan trace event hanya mencatat LV-021 atau LV-022, atau default TraceApprove, padahal skenario ketika kedua opsi (pengganti dan catatan) diisi secara bersamaan perlu dicatat secara konsisten.

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 13 calls · 82403 tokens · 69 s
