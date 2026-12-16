# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:47 UTC

## Ringkasan

Rencana perubahan memperbarui alur persetujuan cuti dengan menambahkan pilihan penunjukan pengganti tugas (LV-021) dan/atau penulisan catatan untuk tim (LV-022) menggantikan persetujuan langsung (LV-003). Perubahan mencakup migrasi skema database baru, pembaruan domain model dan usecase service, endpoint HTTP handler, antarmuka pengguna frontend, serta penyesuaian pengujian unit di backend dan frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible stack task: when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana struktur data penyimpanan untuk pengganti tugas (LV-021) dan catatan tim (LV-022) pada tingkat basis data jika belum didefinisikan?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas dan catatan tim wajib diisi keduanya apabila salah satu dipilih, atau benar-benar independen sesuai pilihan atasan?
- **Perlu dikonfirmasi**: Bagaimana penanganan data riwayat untuk permintaan cuti yang sudah telanjur menggunakan cabang persetujuan lama sebelum migrasi?
- **Perlu dikonfirmasi**: Apakah nama field untuk menyimpan pengganti tugas dan catatan tim pada database sudah didefinisikan di tempat lain atau memerlukan kolom baru pada tabel leave_requests?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas dan penulisan catatan tim wajib diisi bersamaan jika salah satu dipilih, atau dapat dilakukan secara terpisah sesuai catatan pada diagram?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S1, S3, S4 | - | S10, S11 |
| Tunjuk pengganti tugas · `ADD_DECISION` | - | S1, S3, S4, S5 | S7 | S10, S11, S12 |
| Tinjau permintaan cuti · `REMOVE_BRANCH` | S2 | S3 | S7 | S10 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S2 | S1, S3, S4, S5 | S6, S7, S8, S9 | S10, S11, S12 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S2 | S1, S3, S4, S5 | S6, S7 | S10, S11, S12 |

## Langkah per lapisan

### Database

#### S2. Tambah kolom substitute_id dan team_note serta validasi integritas data persetujuan

**CREATE** `backend/migrations/000003_leave_notes_and_substitutes.up.sql` · disimpulkan · 95%

Buat migrasi baru 000003_leave_notes_and_substitutes.up.sql untuk menambahkan kolom substitute_id dan team_note pada tabel leave_requests, memastikan aturan bisnis bahwa pengganti bukan pemohon cuti, dan jika status disetujui (APPROVED) maka setidaknya salah satu dari substitute_id atau team_note harus terisi. Migrasi ini juga memastikan data lama yang sudah APPROVED tetap valid (misalnya dengan nilai default bila diperlukan).

**Alasan:** Sesuai aturan migrasi, berkas yang sudah ada tidak boleh diubah langsung. Migrasi baru ini memfasilitasi kebutuhan schema pada C4 dan C5 serta menjaga rekaman data keputusan lama pada C3 agar konsisten dengan aturan baru.

```sql
ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT leave_requests_substitute_diff CHECK (substitute_id IS NULL OR substitute_id <> employee_id),
    ADD CONSTRAINT leave_requests_approval_payload CHECK (
        status <> 'APPROVED' OR (substitute_id IS NOT NULL OR team_note <> '')
    );
```

**Kriteria penerimaan:**

- Kolom substitute_id bertipe TEXT dan team_note bertipe TEXT berhasil ditambahkan pada tabel leave_requests.
- Constraint leave_requests_substitute_diff menolak rekaman jika substitute_id sama dengan employee_id.
- Constraint leave_requests_approval_payload memastikan permintaan dengan status APPROVED memiliki substitute_id tidak null atau team_note tidak kosong.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S1. Perbarui SaveDecision untuk menyimpan substitute_id dan team_note saat persetujuan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Perbarui fungsi SaveDecision di PostgreSQL store untuk menyertakan nilai substitute_id dan team_note dalam klausa UPDATE ke tabel leave_requests, serta mengelola transisi status yang valid dari SUBMITTED ke status berikutnya (APPROVED atau REJECTED) dengan guard status atomik.

**Alasan:** Aktivitas penunjukan pengganti tugas dan penulisan catatan untuk tim dilakukan saat persetujuan (SaveDecision). Guard status pada UPDATE menjaga konsistensi transisi status dokumen cuti.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    substitute_id = $6, team_note = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
			req.SubstituteID, req.TeamNote)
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

- SaveDecision memperbarui kolom substitute_id dan team_note pada database.
- SaveDecision mengembalikan domain.ErrConflict jika status permintaan bukan SUBMITTED (mencegah double decision / concurrency conflict).
- Event jejak (trace) dan status baru tercatat pada tabel leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S3. Perbarui fungsi Decide dan domain model untuk mendukung penunjukan pengganti dan catatan tim saat persetujuan cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Tambahkan error sentinel baru ErrSelfSubstitute dan ErrApprovalChoiceRequired pada domain. Perluas struct LeaveRequest dengan field SubstituteID dan TeamNote. Modifikasi signature dan implementasi fungsi Decide agar menerima substituteID dan teamNote. Tambahkan validasi: jika keputusan adalah DecisionApprove, atasan wajib menyertakan pengganti tugas (substituteID), catatan untuk tim (teamNote), atau keduanya. Jika substituteID diberikan, pastikan substituteID bukan employeeID pemohon cuti.

**Alasan:** Sesuai aturan bisnis baru pada gateway GW-LV-PILIH-SPLIT (C2) dan aktivitas LV-021 (C4) serta LV-022 (C5), cabang persetujuan langsung (C3) diubah menjadi percabangan yang mensyaratkan atasan menunjuk karyawan lain sebagai pengganti, memberikan catatan tim, atau keduanya (C1).

```go
var (
	ErrSelfSubstitute         = errors.New("substitute cannot be requester")
	ErrApprovalChoiceRequired = errors.New("must provide substitute or team note")
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note, substituteID, teamNote string, now time.Time) (LeaveRequest, error) {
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
	substituteID = strings.TrimSpace(substituteID)
	teamNote = strings.TrimSpace(teamNote)
	next := req
	switch decision {
	case DecisionApprove:
		if substituteID == "" && teamNote == "" {
			return LeaveRequest{}, ErrApprovalChoiceRequired
		}
		if substituteID != "" && substituteID == req.EmployeeID {
			return LeaveRequest{}, ErrSelfSubstitute
		}
		next.Status = StatusApproved
		next.SubstituteID = substituteID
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

- Decide mengembalikan ErrApprovalChoiceRequired jika decision == DecisionApprove dan kedua parameter substituteID serta teamNote kosong.
- Decide mengembalikan ErrSelfSubstitute jika substituteID sama dengan req.EmployeeID.
- Decide berhasil mengubah status menjadi StatusApproved dan menetapkan SubstituteID serta TeamNote jika salah satu atau keduanya diisi dengan benar.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S4. Perbarui method Review pada Service untuk meneruskan dan memvalidasi pengganti tugas serta catatan tim

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Perbarui signature method Review pada Service untuk menerima substituteID dan teamNote. Jika substituteID diisi, validasi keberadaan data karyawan pengganti melalui s.Store.Employee(ctx, substituteID) sebelum memanggil domain.Decide. Teruskan substituteID dan teamNote ke domain.Decide dan simpan hasilnya melalui s.Store.SaveDecision.

**Alasan:** Method Review bertindak sebagai usecase handler untuk proses peninjauan (LV-002) dan orkestrasi aktivitas LV-021 serta LV-022. Memastikan pengganti tugas benar-benar terdaftar di sistem sebelum keputusan disimpan.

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
	if substituteID != "" {
		if _, err := s.Store.Employee(ctx, substituteID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	decided, err := domain.Decide(req, reviewer, decision, note, substituteID, teamNote, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	trace := decision.Trace()
	if err := s.Store.SaveDecision(ctx, decided, trace);\ err != nil {
		return domain.LeaveRequest{}, err
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Service.Review mengembalikan error jika substituteID tidak ditemukan di Store.
- Service.Review meneruskan substituteID dan teamNote ke domain.Decide.
- Keputusan yang valid tersimpan melalui Store.SaveDecision dengan trace yang sesuai.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Perbarui struct reviewInput, mapping error HTTP, dan pemanggilan Review pada HTTP Handler

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Perbarui struct reviewInput dengan menambahkan field `SubstituteID string json:"substituteId"` dan `TeamNote string json:"teamNote"`. Tambahkan pemetaan error domain baru (domain.ErrSelfSubstitute dan domain.ErrApprovalChoiceRequired) ke dalam tabel `failures` dengan HTTP status 400 (Bad Request) dan kode error yang sesuai ("SELF_SUBSTITUTE" dan "APPROVAL_CHOICE_REQUIRED"). Sesuaikan pemanggilan h.Service.Review di method review untuk menyertakan in.SubstituteID dan in.TeamNote.

**Alasan:** Endpoint HTTP harus menerima atribut keputusan baru (LV-021 dan LV-022) serta menangani error validasi spesifik untuk mencegah terjadinya status 500 saat atasan melanggar aturan bisnis pengganti atau catatan tim.

```go
type reviewInput struct {
	Note         string `json:"note"`
	SubstituteID string `json:"substituteId"`
	TeamNote     string `json:"teamNote"`
}

// Tambahkan ke slice failures:
// {err: domain.ErrSelfSubstitute, status: http.StatusBadRequest, problem: problem{"SELF_SUBSTITUTE", "Pengganti adalah karyawan lain, bukan pemohon."}},
// {err: domain.ErrApprovalChoiceRequired, status: http.StatusBadRequest, problem: problem{"APPROVAL_CHOICE_REQUIRED", "Pilih pengganti, tulis catatan tim, atau keduanya."}},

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

- Request POST /leave-requests/{id}/approve menerima payload JSON dengan substituteId dan teamNote.
- Pelanggaran ErrSelfSubstitute mengembalikan HTTP 400 dengan error code SELF_SUBSTITUTE.
- Pelanggaran ErrApprovalChoiceRequired mengembalikan HTTP 400 dengan error code APPROVAL_CHOICE_REQUIRED.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S6. Perbarui fungsi approveLeaveRequest untuk menerima substituteId dan teamNote

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Bergantung pada: S3, S4

Definisikan interface ApproveLeaveInput yang memiliki opsi note, substituteId, dan teamNote. Ubah parameter fungsi approveLeaveRequest untuk menerima ApproveLeaveInput dan mengirimkannya sebagai request body pada panggilan endpoint approve.

**Alasan:** Klien frontend memerlukan kontrak API yang diperbarui agar atasan dapat memilih pengganti tugas (LV-021) dan/atau memasukkan catatan untuk tim (LV-022) saat menyetujui permohonan cuti.

```tsx
export interface ApproveLeaveInput {
  note?: string;
  substituteId?: string;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch dengan LV-021 dan LV-022 */
export function approveLeaveRequest(actorId: string, id: string, input: ApproveLeaveInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- approveLeaveRequest mengirimkan JSON body yang memuat note, substituteId, dan teamNote.
- Pemanggilan approveLeaveRequest dengan data valid mengembalikan Promise<LeaveRequest> yang telah berstatus disetujui.

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S7. Perbarui form ulasan cuti untuk mengakomodasi penunjukan pengganti tugas dan catatan tim serta menghapus persetujuan langsung tanpa opsi

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S5, S6

Modifikasi komponen form ulasan cuti di LeaveReviewPanel agar atasan dapat memilih pengganti tugas (LV-021) dan/atau menulis catatan untuk tim (LV-022) saat menyetujui permohonan cuti. Hilangkan persetujuan langsung tanpa opsi (C3). Validasi minimal salah satu opsi harus diisi dan pengganti bukan pemohon.

**Alasan:** Sesuai keputusan BPMN (GW-LV-PILIH-SPLIT) dan catatan proses, persetujuan langsung tanpa opsi dihapus (C3) dan digantikan oleh percabangan penunjukan pengganti tugas (LV-021) dan/atau catatan tim (LV-022), dengan syarat atasan memilih salah satu atau keduanya serta pengganti tidak boleh pemohon.

```tsx
export function ReviewItem({ actorId, request, onDecided, employees = [] }: ReviewItemProps) {
  const [delegateId, setDelegateId] = useState("");
  const [teamNote, setTeamNote] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function handleApprove(e: React.FormEvent) {
    e.preventDefault();
    if (!delegateId && !teamNote.trim()) {
      setError("Pilih pengganti tugas, tulis catatan untuk tim, atau keduanya.");
      return;
    }
    if (delegateId === request.employeeId) {
      setError("Pengganti adalah karyawan lain, bukan pemohon.");
      return;
    }
    await approveLeaveRequest(actorId, request.id, {
      delegateId: delegateId || undefined,
      teamNote: teamNote.trim() || undefined,
    });
    onDecided();
  }

  return (
    <li className="leave-review__item">
      <form onSubmit={handleApprove} className="leave-review__approval-form">
        <select value={delegateId} onChange={(e) => setDelegateId(e.target.value)} aria-label="Tunjuk pengganti tugas">
          <option value="">Pilih pengganti tugas...</option>
          {employees.filter((emp) => emp.id !== request.employeeId).map((emp) => (
            <option key={emp.id} value={emp.id}>{emp.name}</option>
          ))}
        </select>
        <textarea value={teamNote} onChange={(e) => setTeamNote(e.target.value)} placeholder="Tulis catatan untuk tim..." />
        {error && <p className="leave-error">{error}</p>}
        <button type="submit" className="leave-btn-approve">Setujui Permintaan</button>
      </form>
    </li>
  );
}
```

**Kriteria penerimaan:**

- Tombol persetujuan langsung tanpa opsi penunjukan pengganti atau catatan tim tidak lagi tersedia.
- Validasi form gagal jika atasan tidak memilih pengganti tugas dan tidak mengisi catatan tim.
- Validasi form gagal jika atasan memilih pemohon sebagai pengganti tugas.
- Persetujuan berhasil memanggil API dengan delegateId dan/atau teamNote yang ditentukan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S8. Tampilkan informasi penunjukan pengganti tugas pada daftar permohonan cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S5, S6

Perbarui komponen LeaveList untuk menambahkan kolom dan menampilkan nama karyawan pengganti tugas (LV-021) yang ditunjuk pada permohonan cuti yang disetujui.

**Alasan:** Perubahan LV-021 menambahkan informasi penunjukan pengganti tugas, sehingga daftar status cuti perlu menyajikan data pengganti tugas yang telah ditentukan atasan.

```tsx
<thead>
  <tr>
    {showEmployee && <th scope="col">Karyawan</th>}
    <th scope="col">Tanggal</th>
    <th scope="col">Hari</th>
    <th scope="col">Status</th>
    <th scope="col">Pengganti</th>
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
      <td>{r.delegateName || "—"}</td>
      <td className="leave-muted">{r.reviewNote || r.teamNote || "—"}</td>
    </tr>
  ))}
</tbody>
```

**Kriteria penerimaan:**

- Tabel daftar cuti menampilkan kolom baru 'Pengganti'.
- Menampilkan nama pengganti jika tersedia (delegateName), atau tanda strip '—' jika tidak ada pengganti.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S9. Tambahkan aturan gaya CSS untuk form penugasan pengganti dan catatan tim pada panel review

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Tambahkan kelas gaya CSS untuk form penunjukan pengganti tugas dan catatan tim pada item review cuti di leave.css menggunakan variabel dan token tema yang sudah ada.

**Alasan:** Elemen formulir baru pada panel review (LV-021 dan LV-022) membutuhkan tata letak dan ruang antarmuka yang rapi dengan memanfaatkan design tokens yang konsisten.

```css
.leave-review__approval-form {
  display: grid;
  gap: calc(var(--space) / 2);
  margin-top: 12px;
}

.leave-review__approval-form select,
.leave-review__approval-form textarea {
  width: 100%;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  padding: 8px 12px;
  background: var(--color-surface);
  color: var(--color-ink);
}

.leave-review__approval-form .leave-error {
  color: var(--color-rejected);
  font-size: 0.875rem;
  margin: 0;
}

.leave-btn-approve {
  background: var(--color-accent);
  color: #fff;
  border: none;
  border-radius: var(--radius);
  padding: 8px 16px;
  cursor: pointer;
}

.leave-btn-approve:hover {
  background: var(--color-accent-hover);
}
```

**Kriteria penerimaan:**

- Form pada review panel memiliki margin, gap, dan styling kontrol form yang selaras dengan theme tokens.
- Pesan error tampil dengan warna var(--color-rejected).
- Tombol aksi persetujuan menggunakan warna var(--color-accent) dan transisi hover.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S10. Perbarui TestReviewRecordsTheBranchTask untuk menguji percabangan baru persetujuan cuti

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Sesuaikan fungsi TestReviewRecordsTheBranchTask untuk menguji skenario persetujuan dengan parameter baru (pengganti tugas dan catatan tim). Verifikasi bahwa trace LV-021 terekam saat ada penunjukan pengganti tugas, trace LV-022 saat ada catatan tim, serta periksa kondisi batas (edge condition) saat keduanya diisi maupun saat salah satu tidak diisi.

**Alasan:** Perubahan BPMN C1-C5 menghapus jalur langsung persetujuan lama (LV-003) dan mengarahkan keputusan persetujuan ke gateway OR GW-LV-PILIH-SPLIT yang menghasilkan trace aktivitas LV-021 ('Tunjuk pengganti tugas') dan/atau LV-022 ('Tulis catatan untuk tim'). Pengujian unit service harus memastikan rekaman trace sesuai dengan kombinasi input pengganti dan catatan tim.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		name     string
		decision domain.Decision
		note     string
		replacee string
		teamNote string
		status   domain.Status
		trace    string
	}{
		{"approve with replacement", domain.DecisionApprove, "", "e-dimas", "", domain.StatusApproved, "LV-021"},
		{"approve with team note", domain.DecisionApprove, "", "", "Harap backup tiket", domain.StatusApproved, "LV-022"},
		{"reject with note", domain.DecisionReject, "Tim sedang kurang orang", "", "", domain.StatusRejected, domain.TraceReject},
	} {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			svc := service(store)
			created, _ := svc.Submit(context.Background(), "e-rina", input)

			got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note, c.replacee, c.teamNote)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Status != c.status || store.Log[1].Trace != c.trace {
				t.Fatalf("got %s with trace %s, want status %s trace %s", got.Status, store.Log[1].Trace, c.status, c.trace)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask lolos eksekusi untuk skenario penunjukan pengganti tugas (LV-021) dan skenario catatan tim (LV-022)
- Skenario penolakan tetap merekam TraceReject (LV-004) dan status REJECTED
- Pemberian parameter Review mencakup replacee dan teamNote tanpa memicu error kompilasi

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S11. Perbarui TestSubmitThenApprove pada HTTP handler test dengan payload pengganti dan catatan tim

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Perbarui payload JSON pada endpoint POST /api/v1/leave-requests/:id/approve di handler_test.go agar menyertakan payload pengganti dan/atau catatan tim, serta periksa trace log aktivitas yang dihasilkan (LV-021 atau LV-022 menggantikan LV-003).

**Alasan:** Handler endpoint persetujuan cuti sekarang menerima parameter pengganti dan catatan tim sesuai diagram C2, C4, dan C5. Pengujian handler perlu memverifikasi penerimaan payload dan status trace log yang benar.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	bodyJSON := `{"replacementId":"e-dimas","teamNote":"Tolong cover tiket"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", bodyJSON)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	if len(store.Log) != 2 || (store.Log[1].Trace != "LV-021" && store.Log[1].Trace != "LV-022") {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Panggilan approve dengan payload replacementId dan teamNote mengembalikan status 200 OK dan status cuti APPROVED
- Trace yang tersimpan di store.Log bukan lagi LV-003 melainkan LV-021 atau LV-022

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S12. Perbarui unit test LeaveReviewPanel untuk input pengganti tugas, catatan tim, dan validasi minimal salah satu

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Perbarui pengujian komponen frontend LeaveReviewPanel untuk memverifikasi penambahan input penunjukan pengganti tugas (LV-021) dan catatan untuk tim (LV-022). Tambahkan kasus uji: memastikan atasan tidak dapat menunjuk pemohon sendiri sebagai pengganti, memverifikasi tombol persetujuan mengirimkan data pengganti/catatan ke fungsi API approveLeaveRequest, serta memverifikasi validasi bahwa minimal salah satu (pengganti atau catatan tim) harus diisi saat persetujuan.

**Alasan:** BPMN C2, C4, dan C5 menetapkan bahwa saat menyetujui, atasan harus menunjuk pengganti, menulis catatan tim, atau keduanya (minimal salah satu), dan pengganti tidak boleh pemohon cuti itu sendiri. Pengujian komponen frontend harus menguji tampilan elemen form ini dan payload yang dikirim.

```tsx
describe("LeaveReviewPanel approval details", () => {
  it("submits approval with replacement and team note", async () => {
    const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
    const onDecided = vi.fn();
    render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

    await userEvent.type(screen.getByLabelText(/Pengganti/i), "e-dimas");
    await userEvent.type(screen.getByLabelText(/Catatan Tim/i), "Harap backup tiket");
    await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

    expect(approve).toHaveBeenCalledWith("e-budi", "r1", expect.objectContaining({
      replacementId: "e-dimas",
      teamNote: "Harap backup tiket",
    }));
    expect(onDecided).toHaveBeenCalled();
  });

  it("prevents selecting the applicant as the replacement", async () => {
    render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);
    await userEvent.type(screen.getByLabelText(/Pengganti/i), base.employeeId);
    await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
    expect(screen.getByRole("alert")).toHaveTextContent(/Pengganti tidak boleh pemohon cuti/i);
  });
});
```

**Kriteria penerimaan:**

- Pengujian memverifikasi approveLeaveRequest menerima payload pengganti tugas dan catatan tim
- Pengujian memverifikasi pesan validasi muncul jika pengganti yang diisi sama dengan pemohon cuti
- Pengujian memverifikasi form menolak persetujuan jika pengganti dan catatan tim keduanya kosong

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: tidak berlaku (Antarmuka pengguna untuk panel ulasan akan ditangani secara terpisah oleh tugas lain dalam perubahan ini.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: tidak berlaku (Keputusan dasar API untuk review tetap menggunakan endpoint yang ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S10, S11)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S3)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S7)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S5)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S10, S11)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: ditangani (S7)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Keputusan API untuk persetujuan tetap ada tetapi mengarah ke alur proses yang baru melalui stack tugas.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: ditangani (S3)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: ditangani (S2)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: ditangani (S10)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-021` `style.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-021` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `api.errors`: ditangani (S5)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S2)
- `ACTIVITY_ADDED:LV-021` `ui.status_label`: ditangani (S8)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S10, S11, S12)
- `ACTIVITY_ADDED:LV-021` `test.ui`: ditangani (S12)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-022` `style.screen`: tidak berlaku (Komponen UI yang ada sudah menggunakan kelas dan token gaya yang memadai dari berkas CSS yang tersedia tanpa perlu lembar gaya baru.)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-022` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `api.errors`: ditangani (S5)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S2)
- `ACTIVITY_ADDED:LV-022` `ui.status_label`: tidak berlaku (Label status tidak berubah karena status baru tidak ditambahkan; hanya ada penambahan tugas (user task) di bawah status disetujui.)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S10, S11, S12)
- `ACTIVITY_ADDED:LV-022` `test.ui`: ditangani (S12)

## Asumsi

- Atribut pengganti tugas dan catatan tim akan ditangani sesuai dengan spesifikasi tugas lain yang terkait dalam perubahan ini.
- Pengganti tugas dan catatan tim dapat dikirimkan secara opsional atau wajib berdasarkan kondisi yang diatur dalam catatan diagram.
- Data pengganti dan catatan tim disimpan sebagai bagian dari pemrosesan persetujuan cuti di backend.
- Perubahan alur proses mengikuti spesifikasi BPMN yang diperbarui di mana persetujuan kini memicu tugas lanjutan.
- Tugas penunjukan pengganti tugas (LV-021) dan penulisan catatan untuk tim (LV-022) merupakan bagian dari proses peninjauan persetujuan cuti yang sekarang memerlukan input tambahan pada antarmuka peninjauan oleh atasan.
- Pengganti tugas dipilih dari daftar karyawan aktif selain pemohon.
- Catatan untuk tim bersifat opsional atau wajib berdasarkan ketentuan OR gateway pada diagram.

## Risiko

- Aturan bahwa atasan wajib mengisi paling tidak salah satu antara pengganti atau catatan tim ('Paling tidak salah satu') belum ditegakkan di level database CHECK constraint, perlu konfirmasi apakah perlu CHECK (status <> 'APPROVED' OR substitute_id IS NOT NULL OR team_note <> '') di BPMN/database.
- Apakah tugas penunjukan pengganti (LV-021) dan penulisan catatan tim (LV-022) harus disimpan sebagai event terpisah dengan trace masing-masing pada leave_events, atau cukup disimpan sekaligus di dalam event persetujuan?
- Apakah daftar seluruh karyawan (employees) perlu di-pass dari LeaveWorkspace ke LeaveReviewPanel untuk memilih pengganti tugas, atau panel mengambil data karyawan sendiri?
- Jika kedua kondisi (ada_pengganti dan ada_catatan_tim) bernilai true secara bersamaan, urutan perekaman trace aktivitas (LV-021 dan LV-022) pada log event perlu dikonfirmasi terhadap spesifikasi BPMN.
- Bagaimana menangani rekaman data lama pada database yang sudah berstatus 'APPROVED' namun tidak memiliki substitute_id maupun team_note? Migrasi saat ini mengizinkan nilai default team_note = '' untuk data historis, tetapi jika di-update ulang aturan baru akan diterapkan.
- Jika substituteID yang dikirimkan tidak valid atau bukan karyawan aktif, Service.Review akan mengembalikan error dari s.Store.Employee; pastikan Store.Employee mengembalikan error yang terdaftar di failures jika ingin menghasilkan kode HTTP 400/404 spesifik dan bukan 500.
- Apakah ketersediaan karyawan pengganti perlu dicek terhadap permohonan cuti lain yang bertabrakan pada rentang tanggal yang sama? Saat ini aturan tersebut belum didefinisikan dalam BPMN.
- Jika kedua opsi (pengganti tugas dan catatan tim) diisi bersamaan oleh atasan, perlu dipastikan apakah event trace audit backend memprioritaskan LV-021 atau mencatat kedua trace secara berurutan; pengujian saat ini mengasumsikan salah satu atau keduanya dapat valid.
- Penanganan data lama yang berstatus APPROVED saat migrasi memerlukan nilai default atau pengecualian constraint agar proses migrasi tidak gagal.

## Dibuang oleh validator

- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 15 calls · 93605 tokens · 74 s
