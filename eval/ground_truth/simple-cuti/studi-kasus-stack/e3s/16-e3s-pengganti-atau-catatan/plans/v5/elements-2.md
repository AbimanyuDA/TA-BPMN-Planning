# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_add_handover_and_team_note.up.sql

Tambah kolom handover_employee_id dan team_note pada tabel leave_requests

Buat migrasi SQL baru untuk menambahkan kolom handover_employee_id (TEXT, nullable, foreign key ke employees(id)) dan team_note (TEXT NOT NULL DEFAULT '') pada tabel leave_requests. Tambahkan pula batasan CHECK bahwa jika status bernilai 'APPROVED', setidaknya salah satu dari handover_employee_id tidak NULL atau team_note tidak kosong (inclusive gateway: atasan menunjuk pengganti, menulis catatan untuk tim, atau keduanya). Pastikan pula batasan CHECK bahwa handover_employee_id tidak boleh sama dengan employee_id pemohon.

- Migrasi 000003_add_handover_and_team_note.up.sql dapat dijalankan tanpa galat pada database postgres.
- Kolom handover_employee_id mereferensikan employees(id) dan bernilai NULL saat pemohon pertama kali mengajukan cuti.
- Permintaan cuti dengan status 'APPROVED' ditolak oleh database jika handover_employee_id bernilai NULL dan team_note bernilai string kosong ('').
- Pemberian handover_employee_id yang bernilai sama dengan employee_id ditolak oleh constraint chk_leave_requests_handover_not_requester.

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_employee_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '';

ALTER TABLE leave_requests
    ADD CONSTRAINT chk_leave_requests_handover_not_requester
        CHECK (handover_employee_id IS NULL OR handover_employee_id <> employee_id),
    ADD CONSTRAINT chk_leave_requests_approval_handover_or_note
        CHECK (status <> 'APPROVED' OR (handover_employee_id IS NOT NULL OR team_note <> ''));
```

## S2 [db] CREATE backend/migrations/000003_add_handover_and_team_note.down.sql

Hapus kolom handover_employee_id dan team_note dari tabel leave_requests

Buat skrip migrasi rollback untuk menghapus kolom handover_employee_id dan team_note beserta batasan constraint yang telah ditambahkan pada migrasi up.

- Migrasi down berhasil dijalankan dan mengembalikan struktur tabel leave_requests ke kondisi migrasi 000002.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_leave_requests_approval_handover_or_note,
    DROP CONSTRAINT IF EXISTS chk_leave_requests_handover_not_requester,
    DROP COLUMN IF EXISTS handover_employee_id,
    DROP COLUMN IF EXISTS team_note;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui pemindaian dan pembaruan data persetujuan cuti di PostgreSQL Store

Perbarui query SELECT dan UPDATE (pada persetujuan/review cuti) di dalam Store agar membaca serta menyimpan kolom handover_employee_id dan team_note ke dalam struct model LeaveRequest.

- Pemanggilan fungsi persetujuan di Store menyimpan nilai handover_employee_id dan team_note ke basis data.
- Fungsi query pemanggilan data LeaveRequest memetakan kembali nilai handover_employee_id dan team_note ke struct domain.

```go
// In queries reading leave_requests:
// SELECT id, employee_id, start_date, end_date, days, reason, status, reviewer_id, review_note, created_at, decided_at, handover_employee_id, team_note FROM leave_requests

// When updating approval status:
const updateApprovalQuery = `
UPDATE leave_requests
SET status = $1, reviewer_id = $2, review_note = $3, decided_at = $4, handover_employee_id = $5, team_note = $6
WHERE id = $7::uuid`;

// Executed with: req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt, req.HandoverEmployeeID, req.TeamNote, req.ID
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model LeaveRequest, konstanta error, trace, dan logika Approve pada domain

Tambahkan field HandoverEmployeeID (*string) dan TeamNote (string) pada struct LeaveRequest. Definisikan error domain baru: ErrHandoverOrNoteRequired (jika saat approval kedua opsi kosong) dan ErrHandoverSelf (jika atasan menunjuk pemohon cuti itu sendiri sebagai pengganti). Tambahkan konstanta trace BPMN: TraceHandover = "LV-021" dan TraceTeamNote = "LV-022". Perbarui metode Approve (atau buat fungsi pembantu review approval) agar memvalidasi bahwa minimal salah satu dari handover employee ID atau team note terisi, serta memastikan handover employee bukan pemohon cuti.

- LeaveRequest memiliki field HandoverEmployeeID (*string) dan TeamNote (string).
- Pemanggilan persetujuan tanpa handover employee dan tanpa team note menghasilkan ErrHandoverOrNoteRequired.
- Pemanggilan persetujuan dengan handover employee sama dengan requester menghasilkan ErrHandoverSelf.

```go
var (
	ErrHandoverOrNoteRequired = errors.New("handover employee or team note is required")
	ErrHandoverSelf           = errors.New("handover employee cannot be requester")
)

const (
	TraceHandover = "LV-021"
	TraceTeamNote = "LV-022"
)

type LeaveRequest struct {
	// ... existing fields ...
	HandoverEmployeeID *string   `json:"handover_employee_id,omitempty"`
	TeamNote           string    `json:"team_note"`
}

func (r LeaveRequest) Approve(reviewer Employee, handoverID *string, teamNote string, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	teamNote = strings.TrimSpace(teamNote)
	if (handoverID == nil || *handoverID == "") && teamNote == "" {
		return LeaveRequest{}, ErrHandoverOrNoteRequired
	}
	if handoverID != nil && *handoverID == r.EmployeeID {
		return LeaveRequest{}, ErrHandoverSelf
	}
	r.Status = StatusApproved
	r.ReviewerID = &reviewer.ID
	r.DecidedAt = &now
	r.HandoverEmployeeID = handoverID
	r.TeamNote = teamNote
	return r, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · ReviewInput

Perbarui ReviewInput dan Service.Approve/Review untuk memproses pengganti dan catatan tim

Perbarui struct ReviewInput pada package application dengan menambahkan HandoverEmployeeID (*string) dan TeamNote (string). Pada metode Review/Approve di Service, teruskan nilai HandoverEmployeeID dan TeamNote ke domain LeaveRequest. Jika HandoverEmployeeID disediakan, verifikasi bahwa karyawan pengganti tersebut valid di sistem. Simpan perubahan melalui Store dan sertakan event trace sesuai task BPMN yang dijalankan (TraceApprove, TraceHandover, dan/atau TraceTeamNote).

- ReviewInput memuat field HandoverEmployeeID dan TeamNote.
- Service.Approve berhasil memproses penunjukan pengganti tugas dan catatan tim dan menyimpannya melalui Store.
- Error domain dikembalikan jika validasi pengganti atau catatan tim tidak terpenuhi.

```go
type ReviewInput struct {
	Decision           domain.Decision `json:"decision"`
	ReviewNote         string          `json:"review_note"`
	HandoverEmployeeID *string         `json:"handover_employee_id"`
	TeamNote           string          `json:"team_note"`
}

func (s Service) Approve(ctx context.Context, actorID, requestID string, handoverID *string, teamNote, note string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.FindByID(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if handoverID != nil && *handoverID != "" {
		if _, err := s.Store.FindEmployee(ctx, *handoverID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	approved, err := req.Approve(actor, handoverID, teamNote, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	approved.ReviewNote = note
	return s.Store.Update(ctx, approved, domain.TraceApprove)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · approve

Perbarui payload handler endpoint approve dan pemetaan error HTTP

Perbarui struct request payload pada handler HTTP untuk persetujuan cuti (POST /api/v1/leave-requests/{id}/approve) agar mendecode handover_employee_id (*string) dan team_note (string) dari JSON body. Tambahkan mapping kegagalan (failures) untuk ErrHandoverOrNoteRequired (HTTP 422 Unprocessable Entity atau HTTP 400 Bad Request: "Pengganti tugas atau catatan tim wajib diisi.") dan ErrHandoverSelf (HTTP 422 / HTTP 400: "Pengganti tugas tidak boleh pemohon cuti."). Teruskan nilai tersebut saat memanggil Service.

- Request POST /api/v1/leave-requests/{id}/approve dengan body JSON yang memuat handover_employee_id dan/atau team_note berhasil diproses dan mengembalikan HTTP 200.
- Request approve dengan handover_employee_id sama dengan ID pemohon mengembalikan HTTP 400 dengan kode problem HANDOVER_SELF.
- Request approve tanpa handover_employee_id dan tanpa team_note mengembalikan HTTP 400 dengan kode problem HANDOVER_OR_NOTE_REQUIRED.

```go
type approveRequest struct {
	ReviewNote         string  `json:"review_note"`
	HandoverEmployeeID *string `json:"handover_employee_id"`
	TeamNote           string  `json:"team_note"`
}

// Pada failures mapping:
// {domain.ErrHandoverOrNoteRequired, http.StatusBadRequest, problem{"HANDOVER_OR_NOTE_REQUIRED", "Pilih pengganti tugas, tulis catatan untuk tim, atau keduanya."}},
// {domain.ErrHandoverSelf, http.StatusBadRequest, problem{"HANDOVER_SELF", "Pengganti tugas tidak boleh pemohon sendiri."}},

func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in approveRequest
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.Approve(r.Context(), actor(r), id, in.HandoverEmployeeID, in.TeamNote, in.ReviewNote)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · approveLeaveRequest

Perbarui fungsi API client approveLeaveRequest untuk mengirimkan pengganti tugas dan catatan tim

Perbarui fungsi approveLeaveRequest pada client frontend agar menerima parameter opsional handoverEmployeeId dan teamNote serta menyertakannya dalam body request JSON saat melakukan panggilan ke POST /api/v1/leave-requests/{id}/approve. Perbarui pula tipe LeaveRequest di file api.ts agar memuat field handover_employee_id?: string | null dan team_note?: string.

- Tipe ApproveLeaveRequestPayload diekspor dengan properti review_note, handover_employee_id, dan team_note.
- approveLeaveRequest mengirimkan payload JSON ke endpoint persetujuan cuti dan mengembalikan data yang diperbarui.

```ts
export interface ApproveLeaveRequestPayload {
  review_note?: string;
  handover_employee_id?: string | null;
  team_note?: string;
}

export async function approveLeaveRequest(
  id: string,
  payload: ApproveLeaveRequestPayload
): Promise<LeaveRequest> {
  const res = await fetch(`/api/v1/leave-requests/${id}/approve`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw await parseApiError(res);
  }
  const { data } = await res.json();
  return data;
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan daftar karyawan ke LeaveReviewPanel dan LeaveList

Perbarui komponen LeaveWorkspace untuk meneruskan daftar karyawan (employees) ke komponen LeaveReviewPanel agar atasan dapat memilih pengganti tugas dari daftar karyawan rekan kerja (bukan pemohon), serta ke LeaveList untuk menampilkan nama karyawan pengganti.

- LeaveReviewPanel menerima prop employees
- LeaveList menerima prop employees untuk resolusi nama pengganti

```tsx
          {manager && (
            <LeaveReviewPanel
              actorId={actorId}
              requests={requests}
              employees={employees}
              onDecided={reload}
            />
          )}
          <LeaveList
            title={manager ? "Semua pengajuan cuti" : "Pengajuan cuti saya"}
            requests={requests}
            employees={employees}
            showEmployee={manager}
          />
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tambahkan input pemilihan pengganti tugas dan catatan tim pada panel persetujuan

Perbarui LeaveReviewPanelProps dan ReviewItemProps untuk menerima prop employees: Employee[]. Tambahkan form field untuk LV-021 (select dropdown pengganti tugas dengan daftar karyawan selain pemohon) dan LV-022 (textarea catatan untuk tim). Validasi bahwa saat menyetujui (approve), minimal salah satu opsi (pengganti atau catatan tim) telah diisi sebelum memanggil approveLeaveRequest. Teruskan handover_employee_id dan team_note ke fungsi API approveLeaveRequest.

- Dropdown pengganti tugas tidak menampilkan karyawan yang sedang mengajukan cuti (request.employeeId)
- Jika kedua field pengganti dan catatan tim kosong saat mengklik Setujui, pesan error lokal 'Pilih pengganti tugas, tulis catatan untuk tim, atau keduanya.' ditampilkan tanpa mengirim request API
- Payload approval berhasil dikirim dengan menyertakan handover_employee_id dan team_note

```tsx
  const [handoverId, setHandoverId] = useState("");
  const [teamNote, setTeamNote] = useState("");
  const candidates = employees.filter((e) => e.id !== request.employeeId);

  async function decide(decision: "approve" | "reject") {
    setError(null);
    if (decision === "reject" && note.trim() === "") {
      setError("Tuliskan alasan penolakan.");
      return;
    }
    if (decision === "approve" && !handoverId && teamNote.trim() === "") {
      setError("Pilih pengganti tugas, tulis catatan untuk tim, atau keduanya.");
      return;
    }
    setBusy(true);
    try {
      const decided =
        decision === "approve"
          ? await approveLeaveRequest(actorId, request.id, {
              review_note: note,
              handover_employee_id: handoverId || null,
              team_note: teamNote.trim(),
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

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi pengganti tugas dan catatan tim pada tabel daftar cuti

Perbarui LeaveListProps untuk menerima prop opsional employees?: Employee[]. Tambahkan kolom tabel atau rincian pada status disetujui untuk menampilkan informasi pengganti tugas (handover_employee_id dipetakan ke nama karyawan) serta catatan untuk tim (team_note).

- Kolom Pengganti & Catatan menampilkan nama karyawan pengganti bila handover_employee_id ada
- Catatan untuk tim ditampilkan bila team_note ada pada pengajuan cuti yang disetujui

```tsx
                    <th scope="col">Pengganti & Catatan</th>
                  </tr>
                </thead>
                <tbody>
                  {requests.map((r) => {
                    const handover = employees?.find((e) => e.id === r.handover_employee_id)?.name;
                    return (
                      <tr key={r.id}>
                        {showEmployee && <td>{r.employeeName}</td>}
                        <td>{formatRange(r.startDate, r.endDate)}</td>
                        <td>{r.days}</td>
                        <td>
                          <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
                        </td>
                        <td>
                          {r.status === "APPROVED" && (
                            <div className="leave-approval-info">
                              {handover && <div>Pengganti: {handover}</div>}
                              {r.team_note && <div className="leave-muted">Tim: {r.team_note}</div>}
                            </div>
                          )}
                          {r.reviewNote && <div className="leave-muted">{r.reviewNote}</div>}
                          {!handover && !r.team_note && !r.reviewNote && "—"}
                        </td>
                      </tr>
                    );
                  })}
```

## S11 [style] MODIFY frontend/features/leave/leave.css · .leave-approval-info

Tambahkan gaya styling untuk field handover, catatan tim, dan info persetujuan

Tambahkan kelas styling CSS .leave-review__extra-fields dan .leave-approval-info untuk menata tata letak kontrol input pengganti tugas, input catatan tim pada panel review, serta perataan tampilan informasinya di dalam tabel riwayat cuti.

- Kontrol input tambahan pada panel persetujuan tertata rapi dengan jarak antar elemen yang konsisten
- Info persetujuan cuti di dalam tabel ditampilkan dalam ukuran font yang proporsional

```css
.leave-review__extra {
  display: grid;
  gap: 10px;
  margin-top: 8px;
}

.leave-approval-info {
  display: grid;
  gap: 2px;
  font-size: 0.875rem;
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestApproveValidation

Perbarui unit test domain untuk validasi persetujuan cuti dengan handover dan catatan tim

Perbarui pengujian pemanggilan method Approve pada model domain LeaveRequest. Uji kasus ketika atasan menyetujui dengan hanya menunjuk pengganti tugas (handover_employee_id bukan pemohon), hanya mengisi catatan tim (team_note), atau mengisi keduanya sekaligus. Verifikasi pula bahwa jika kedua opsi kosong maka mengembalikan ErrHandoverOrNoteRequired, dan jika handover_employee_id sama dengan pemohon cuti maka mengembalikan ErrHandoverSelf.

- Test gagal jika req.Approve dipanggil tanpa handover dan tanpa team note.
- Test gagal jika handoverID sama dengan r.EmployeeID.
- Test berhasil jika salah satu atau keduanya diisi dan reviewer adalah manager.

```go
func TestApproveRequiresHandoverOrTeamNote(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	dimasID := "e-dimas"
	rinaID := rina.ID

	// Kedua opsi kosong ditolak
	if _, err := req.Approve(budi, nil, "", now); !errors.Is(err, ErrHandoverOrNoteRequired) {
		t.Fatalf("want ErrHandoverOrNoteRequired, got %v", err)
	}
	// Menunjuk diri sendiri ditolak
	if _, err := req.Approve(budi, &rinaID, "Catatan", now); !errors.Is(err, ErrHandoverSelf) {
		t.Fatalf("want ErrHandoverSelf, got %v", err)
	}
	// Berhasil jika ada pengganti yang valid
	approved, err := req.Approve(budi, &dimasID, "", now)
	if err != nil || approved.Status != StatusApproved || *approved.HandoverEmployeeID != dimasID {
		t.Fatalf("approval with handover failed: %v", err)
	}
	// Berhasil jika ada catatan tim
	approved2, err := req.Approve(budi, nil, "Semangat tim!", now)
	if err != nil || approved2.Status != StatusApproved || approved2.TeamNote != "Semangat tim!" {
		t.Fatalf("approval with note failed: %v", err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestApproveWithHandoverAndNote

Perbarui unit test layer aplikasi untuk alur Approve Service dengan handover dan team note

Perbarui dan tambahkan pengujian pada Service.Approve di service_test.go untuk memastikan Service meneruskan handover_employee_id dan team_note ke domain serta memvalidasi keberadaan pengganti di database (FindEmployee). Pastikan pemanggilan Service.Approve menyimpan status APPROVED beserta trace event persetujuan.

- Service.Approve berhasil menyimpan handover_employee_id dan team_note jika input valid.
- Service.Approve gagal jika handover_employee_id tidak ditemukan di store.

```go
func TestApproveWithHandoverAndTeamNote(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("submit: %v", err)
	}

	dimasID := "e-dimas"
	approved, err := svc.Approve(context.Background(), "e-budi", created.ID, &dimasID, "Harap backup tiket", "Disetujui")
	if err != nil {
		t.Fatalf("approve: %v", err)
	}
	if approved.Status != domain.StatusApproved || approved.HandoverEmployeeID == nil || *approved.HandoverEmployeeID != dimasID || approved.TeamNote != "Harap backup tiket" {
		t.Fatalf("unexpected approved request: %+v", approved)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui handler HTTP test untuk persetujuan dengan payload handover dan catatan tim

Perbarui TestSubmitThenApprove agar request body POST /api/v1/leave-requests/{id}/approve menyertakan handover_employee_id dan/atau team_note yang valid (misalnya `{"handover_employee_id":"e-dimas","team_note":"Catatan tim"}`). Tambahkan pula pengujian bahwa request approve dengan payload kosong `{}` mengembalikan status HTTP 400 Bad Request.

- POST ke endpoint approve tanpa handover_employee_id dan team_note menghasilkan status 400.
- POST ke endpoint approve dengan handover_employee_id 'e-dimas' menghasilkan status 200 OK dan status cuti APPROVED.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Kosong ditolak dengan 400
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusBadRequest {
		t.Fatalf("want 400 when empty, got %d", code)
	}

	// Payload valid diterima
	validApprove := `{"handover_employee_id":"e-dimas","team_note":"Koordinasikan kerjaan"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", validApprove)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestCreateDecideAndTrace

Perbarui integrasi Store PostgreSQL test untuk membaca dan menyimpan handover dan team_note

Perbarui pemanggilan Decide/Approve dan penyimpanan pada TestCreateDecideAndTrace di store_test.go dengan menyertakan nilai HandoverEmployeeID dan TeamNote. Verifikasi bahwa data yang dibaca kembali dari store memuat nilai handover_employee_id dan team_note yang sesuai.

- Kolom handover_employee_id dan team_note berhasil tersimpan ke PostgreSQL.
- store.Request mengembalikan data model dengan nilai HandoverEmployeeID dan TeamNote yang tepat.

```go
func TestStoreApprovalPersistsHandoverAndTeamNote(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")
	budi, _ := store.Employee(ctx, "e-budi")
	dimas, _ := store.Employee(ctx, "e-dimas")

	req, _ := domain.NewRequest(rina, time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC), "Acara", now)
	created, _ := store.Create(ctx, req, domain.TraceSubmit)

	approved, err := created.Approve(budi, &dimas.ID, "Tolong tim bantu ya", now.Add(time.Hour))
	if err != nil {
		t.Fatalf("approve: %v", err)
	}
	if err := store.SaveDecision(ctx, approved, domain.TraceApprove); err != nil {
		t.Fatalf("save decision: %v", err)
	}

	loaded, err := store.Request(ctx, created.ID)
	if err != nil || loaded.HandoverEmployeeID == nil || *loaded.HandoverEmployeeID != dimas.ID || loaded.TeamNote != "Tolong tim bantu ya" {
		t.Fatalf("loaded mismatch: %+v", loaded)
	}
}
```

## S16 [test] MODIFY frontend/lib/api.test.ts · api.test.ts

Perbarui unit test client frontend approveLeaveRequest

Perbarui atau tambahkan pengujian untuk fungsi approveLeaveRequest pada frontend/lib/api.test.ts guna memverifikasi bahwa payload handover_employee_id dan team_note disertakan dalam body JSON pada request POST /api/v1/leave-requests/{id}/approve.

- approveLeaveRequest mengirimkan JSON body dengan handover_employee_id dan team_note.
- Response data berhasil dikembalikan oleh fungsi.

```ts
it("sends handover_employee_id and team_note when approving", async () => {
  const fetchMock = reply(200, { data: { id: "r1", status: "APPROVED" } });
  const payload = {
    review_note: "OK",
    handover_employee_id: "e-dimas",
    team_note: "Koordinasikan tugas",
  };

  const res = await approveLeaveRequest("r1", payload);

  expect(res).toEqual({ id: "r1", status: "APPROVED" });
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/approve");
  expect(init.method).toBe("POST");
  expect(JSON.parse(init.body)).toEqual(payload);
});
```

## S17 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui unit test komponen LeaveReviewPanel untuk pemilihan pengganti tugas dan catatan tim

Perbarui unit test LeaveReviewPanel untuk meneruskan prop employees. Tambahkan test case validasi di mana atasan mencoba menekan tombol 'Setujui' tanpa memilih pengganti dan tanpa mengisi catatan tim (menampilkan pesan error 'Pilih pengganti tugas, tulis catatan untuk tim, atau keduanya.'). Tambahkan pula test case persetujuan berhasil saat pengganti dipilih atau catatan tim diisi.

- Test memastikan pesan peringatan muncul dan API approve tidak dipanggil jika kedua input kosong.
- Test memastikan approveLeaveRequest dipanggil saat dropdown pengganti tugas dipilih.

```tsx
const employees = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" as const },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" as const },
  { id: "e-budi", name: "Budi", role: "MANAGER" as const },
];

it("requires handover or team note before approving", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest");
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={employees} onDecided={vi.fn()} />);

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(screen.getByRole("alert")).toHaveTextContent("Pilih pengganti tugas, tulis catatan untuk tim, atau keduanya.");
  expect(approve).not.toHaveBeenCalled();
});

it("approves when handover employee is selected", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={employees} onDecided={onDecided} />);

  await userEvent.selectOptions(screen.getByLabelText(/pengganti tugas/i), "e-dimas");
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1", expect.objectContaining({ handover_employee_id: "e-dimas" }));
  expect(onDecided).toHaveBeenCalled();
});
```

## Risiko

- Apakah atasan dapat mengubah atau membatalkan penunjukan pengganti tugas dan catatan tim setelah persetujuan diajukan?
- Apakah terdapat batasan panjang karakter maksimum atau format spesifik untuk isi catatan tim (team_note)?
- Apakah karyawan pengganti tugas (handover employee) harus berstatus aktif atau berada di departemen/tim yang sama dengan pemohon? BPMN hanya mensyaratkan pengganti adalah karyawan lain dan bukan pemohon.
- Apakah catatan untuk tim (LV-022) dan nama pengganti tugas (LV-021) perlu ditampilkan juga di halaman publik / kalender tim atau cukup di tabel LeaveList pemohon dan atasan?
- Apakah karyawan pengganti (handover employee) harus mendapatkan notifikasi khusus setelah cuti disetujui? (BPMN saat ini tidak menentukan alur notifikasi pengganti).
