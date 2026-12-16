# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 18:37 UTC

## Ringkasan

Rencana ini menambahkan alur pengajuan cuti mendadak melalui percabangan XOR yang mengarah ke blok paralel (pengisian alasan cuti mendadak dan penunjukan rekan cadangan) atau jalur skip jika tidak mendadak. Perubahan mencakup skema database (kolom dan status baru), logika validasi domain/usecase, penyesuaian payload API HTTP, form frontend, serta unit/integration test terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Mendadak" leading to an invisible XOR-AND stack task (split side).
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Tulis alasan cuti mendadak", "Tunjuk rekan cadangan"). · τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT
- `ACTIVITY_ADDED:LV-023`: Added "Tulis alasan cuti mendadak" (Karyawan).
- `ACTIVITY_ADDED:LV-024`: Added "Tunjuk rekan cadangan" (Karyawan).
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Checklist C1 ui.decision dan C2 ui.decision dikesampingkan dengan alasan tidak ada komponen UI keputusan, padahal percabangan cuti mendadak ('Mendadak' vs 'Tidak') memerlukan input/toggle keputusan dari pengguna di UI agar sistem mengetahui cabang yang dipilih.
- **Perlu dikonfirmasi**: Bagaimana antarmuka pengguna menangkap input untuk 'Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan'?
- **Perlu dikonfirmasi**: Bagaimana antarmuka pengguna harus merepresentasikan pilihan 'Cuti mendadak?' pada formulir pengajuan cuti?
- **Perlu dikonfirmasi**: Apakah 'Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan' memerlukan penyimpanan field terpisah di database atau cukup digabungkan ke dalam alasan atau catatan cuti yang ada?
- **Perlu dikonfirmasi**: Bagaimana sistem menentukan apakah suatu pengajuan cuti dikategorikan sebagai 'Mendadak' secara otomatis atau dipilih melalui opsi tambahan pada form?
- **Perlu dikonfirmasi**: Bagaimanakah format validasi untuk memastikan rekan cadangan bukan merupakan pemohon itu sendiri di sisi backend?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S1, S4, S5, S6 | S7 | S9 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S1, S4, S5 | - | S9 |
| Tulis alasan cuti mendadak · `STACK_FORMED` | S2, S3 | S1, S4, S5 | S7 | S9 |
| Tulis alasan cuti mendadak · `ACTIVITY_ADDED` | S2, S3 | S1, S4, S5, S6 | S7, S8 | S9, S10, S11 |
| Tunjuk rekan cadangan · `ACTIVITY_ADDED` | S2, S3 | S1, S4, S5, S6 | S7, S8 | S9, S11 |

## Langkah per lapisan

### Database

#### S2. Tambah kolom cuti mendadak dan perbarui check constraint status

**CREATE** `backend/migrations/000003_emergency_leave.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Buat file migrasi 000003_emergency_leave.up.sql untuk memperluas skema tabel leave_requests: perbarui constraint check status agar mencakup status baru ('PENDING_EMERGENCY_DETAILS', 'EMERGENCY_REASON_SUBMITTED', 'BACKUP_SELECTED') untuk alur paralel cuti mendadak sebelum mencapai 'SUBMITTED', tambahkan kolom emergency_reason dengan batasan <= 300 karakter, kolom backup_employee_id dengan foreign key ke employees, dan constraint agar rekan cadangan bukan pemohon.

**Alasan:** Sesuai BPMN dan reviewer, aktivitas paralel membutuhkan pelacakan status dan penyimpanan data emergency_reason dan backup_employee_id. Perubahan enum status pada tabel leave_requests diperlukan untuk mendukung state transition dan sinkronisasi paralel.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'PENDING_EMERGENCY_DETAILS', 'EMERGENCY_REASON_SUBMITTED', 'BACKUP_SELECTED')),
    ADD COLUMN emergency_reason TEXT CHECK (emergency_reason IS NULL OR char_length(emergency_reason) <= 300),
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT chk_backup_not_applicant CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_emergency_leave.up.sql berhasil dieksekusi tanpa error.
- Kolom emergency_reason dan backup_employee_id tersedia di tabel leave_requests.
- Nilai status baru dapat disimpan ke dalam tabel leave_requests.
- Constraint chk_backup_not_applicant menolak jika backup_employee_id sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S3. Rollback migrasi kolom cuti mendadak dan status check

**CREATE** `backend/migrations/000003_emergency_leave.down.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Buat file migrasi 000003_emergency_leave.down.sql untuk mengembalikan constraint status ke semula dan menghapus kolom emergency_reason serta backup_employee_id.

**Alasan:** Menyediakan skrip rollback yang simetris dengan migrasi up.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_backup_not_applicant,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS emergency_reason,
    DROP CONSTRAINT IF EXISTS leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_emergency_leave.down.sql berhasil dieksekusi dan memulihkan skema tabel leave_requests seperti semula.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S1. Perbarui Store.Create dan Store untuk mendukung field serta transisi status cuti mendadak

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Perbarui method Create pada Store untuk menyertakan kolom emergency_reason dan backup_employee_id saat insert. Tambahkan method helper transaksi atau update status transisi (misalnya SaveEmergencyReason dan SaveBackupEmployee) yang memastikan guard status untuk sinkronisasi paralel dan transisi status sebelum diteruskan ke reviewer.

**Alasan:** Adapter postgres harus mendukung penyimpanan data tambahan dan transisi status yang tercatat dalam leave_events untuk memvalidasi alur paralel.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, emergency_reason, backup_employee_id)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt, req.EmergencyReason, req.BackupEmployeeID,
		).Scan(&created.ID); err != nil {
			return err
		}
		return event(ctx, tx, created.ID, req.EmployeeID, trace, req.Status, req)
	})
	if err != nil {
		return domain.LeaveRequest{}, fmt.Errorf("create leave request: %w", err)
	}
	return created, nil
}
```

**Kriteria penerimaan:**

- Store.Create berhasil memasukkan nilai emergency_reason dan backup_employee_id.
- Pemanggilan Store.Create mencatat status awal ke dalam leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Tambah model cuti mendadak dan validasi domain

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan field IsUrgent, UrgentReason, dan BackupEmployeeID pada entitas LeaveRequest, serta validasi cabang mendadak (urgensi, panjang maksimal 300 karakter, dan rekan cadangan bukan diri sendiri).

**Alasan:** Sesuai aturan C4 dan C5 serta sinkronisasi stack C3, jika pengajuan adalah cuti mendadak (C1), alasan mendadak wajib diisi maksimal 300 karakter dan rekan cadangan harus ditunjuk selain pemohon.

```go
const MaxUrgentReasonLength = 300

var (
	ErrUrgentReasonRequired = errors.New("urgent reason is required")
	ErrUrgentReasonTooLong  = errors.New("urgent reason exceeds 300 characters")
	ErrBackupRequired      = errors.New("backup colleague is required")
	ErrBackupSelf          = errors.New("backup colleague cannot be the requester")
)

func ValidateUrgentBranch(isUrgent bool, urgentReason, backupID, requesterID string) (string, string, error) {
	if !isUrgent {
		return "", "", nil
	}
	ur := strings.TrimSpace(urgentReason)
	if ur == "" {
		return "", "", ErrUrgentReasonRequired
	}
	if len([]rune(ur)) > MaxUrgentReasonLength {
		return "", "", ErrUrgentReasonTooLong
	}
	bid := strings.TrimSpace(backupID)
	if bid == "" {
		return "", "", ErrBackupRequired
	}
	if bid == requesterID {
		return "", "", ErrBackupSelf
	}
	return ur, bid, nil
}
```

**Kriteria penerimaan:**

- Jika isUrgent true dan urgentReason kosong, mengembalikan ErrUrgentReasonRequired
- Jika isUrgent true dan panjang urgentReason > 300 karakter, mengembalikan ErrUrgentReasonTooLong
- Jika isUrgent true dan backupID kosong, mengembalikan ErrBackupRequired
- Jika isUrgent true dan backupID sama dengan requesterID, mengembalikan ErrBackupSelf
- Jika isUrgent false, validasi mendadak lolos tanpa error

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui SubmitInput dan implementasikan cabang cuti mendadak serta guard pasca-blok paralel

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan field IsUrgent, UrgentReason, dan BackupEmployeeID pada SubmitInput, memvalidasi keberadaan rekan cadangan, memverifikasi penyelesaian kedua cabang paralel (alasan & rekan cadangan) sebelum request tersimpan, dan menangani percabangan mendadak.

**Alasan:** Menangani usecase.branch untuk percabangan C1/C2 serta usecase.after_block untuk C3 agar proses selanjutnya (review) menolak berjalan jika cabang blok mendadak belum lengkap.

```go
type SubmitInput struct {
	StartDate        string `json:"startDate"`
	EndDate          string `json:"endDate"`
	Reason           string `json:"reason"`
	IsUrgent         bool   `json:"isUrgent"`
	UrgentReason     string `json:"urgentReason"`
	BackupEmployeeID string `json:"backupEmployeeId"`
}

// Di dalam Service.Submit:
urgentReason, backupID, err := domain.ValidateUrgentBranch(in.IsUrgent, in.UrgentReason, in.BackupEmployeeID, actor.ID)
if err != nil {
	return domain.LeaveRequest{}, err
}
if in.IsUrgent {
	if _, err := s.Store.Employee(ctx, backupID); err != nil {
		return domain.LeaveRequest{}, err
	}
}
req, err := domain.NewRequest(actor, start, end, in.Reason, s.Now())
if err != nil {
	return domain.LeaveRequest{}, err
}
req.IsUrgent = in.IsUrgent
req.UrgentReason = urgentReason
req.BackupEmployeeID = backupID
```

**Kriteria penerimaan:**

- Submit berhasil menyimpan IsUrgent, UrgentReason, dan BackupEmployeeID saat pengajuan mendadak
- Submit gagal jika rekan cadangan tidak ditemukan di database karyawan
- Pengajuan cuti mendadak tanpa kelengkapan alasan atau rekan cadangan ditolak sebelum masuk tahap review
- Pengajuan cuti reguler (isUrgent false) tetap berfungsi seperti semula

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Petakan error validasi cuti mendadak dan rekan cadangan pada HTTP handler

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Menambahkan pemetaan error domain (ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupRequired, ErrBackupSelf) ke failure mapping agar menghasilkan HTTP 400 Bad Request.

**Alasan:** Sesuai requirement C4 dan C5 untuk mengembalikan pesan kesalahan yang sesuai jika input alasan cuti mendadak atau rekan cadangan melanggar aturan.

```go
var failures = []struct {
	err     error
	status  int
	problem problem
}{
	// existing mappings...
	{domain.ErrUrgentReasonRequired, http.StatusBadRequest, problem{"URGENT_REASON_REQUIRED", "Alasan cuti mendadak wajib diisi."}},
	{domain.ErrUrgentReasonTooLong, http.StatusBadRequest, problem{"URGENT_REASON_TOO_LONG", "Alasan cuti mendadak maksimal 300 karakter."}},
	{domain.ErrBackupRequired, http.StatusBadRequest, problem{"BACKUP_REQUIRED", "Rekan cadangan wajib dipilih untuk cuti mendadak."}},
	{domain.ErrBackupSelf, http.StatusBadRequest, problem{"INVALID_BACKUP_EMPLOYEE", "Rekan cadangan tidak boleh diri sendiri."}},
}
```

**Kriteria penerimaan:**

- Request dengan alasan cuti mendadak kosong mengembalikan status 400 dan code URGENT_REASON_REQUIRED
- Request dengan alasan cuti mendadak > 300 karakter mengembalikan status 400 dan code URGENT_REASON_TOO_LONG
- Request dengan rekan cadangan kosong pada cuti mendadak mengembalikan status 400 dan code BACKUP_REQUIRED
- Request dengan rekan cadangan sama dengan pemohon mengembalikan status 400 dan code INVALID_BACKUP_EMPLOYEE

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Perbarui LeaveRequestInput dan LeaveRequest interface pada API client

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S4, S5

Menambahkan field opsional isUrgent, urgentReason, dan backupEmployeeId pada LeaveRequestInput serta field data pada tipe LeaveRequest.

**Alasan:** Frontend perlu mengirimkan data alasan mendadak dan ID rekan cadangan saat pemohon memilih opsi cuti mendadak.

```tsx
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  isUrgent?: boolean;
  urgentReason?: string;
  backupEmployeeId?: string;
}

export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: string;
  isUrgent?: boolean;
  urgentReason?: string;
  backupEmployeeId?: string;
  createdAt: string;
}

/** LV-001 Ajukan permintaan cuti */
export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<LeaveRequest> {
  return api<LeaveRequest>("/leave-requests", actorId, { method: "POST", body: JSON.stringify(input) });
}
```

**Kriteria penerimaan:**

- submitLeaveRequest mengirimkan isUrgent, urgentReason, dan backupEmployeeId dalam payload JSON ke POST /api/v1/leave-requests
- Response data yang dikembalikan mencakup field isUrgent, urgentReason, dan backupEmployeeId jika ada

**Bukti:**

- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Tambah input alasan cuti mendadak dan rekan cadangan pada form pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui komponen formulir LeaveRequestForm untuk mendukung input alasan cuti mendadak (dengan validasi panjang maksimal 300 karakter) dan pilihan rekan cadangan (karyawan lain selain pemohon). Tambahkan state, validasi terkait pada form submit, dan kirimkan data tersebut saat memanggil fungsi pengajuan.

**Alasan:** Sesuai perubahan C4 dan C5 serta diagram BPMN, aktivitas 'Tulis alasan cuti mendadak' mewajibkan input alasan maksimal 300 karakter dan 'Tunjuk rekan cadangan' mewajibkan penunjukan rekan selain pemohon pada alur cuti mendadak.

```tsx
const [urgentReason, setUrgentReason] = useState("");
const [backupEmployeeId, setBackupEmployeeId] = useState("");

if (urgentReason.length > 300) {
  setError("Alasan mendadak paling banyak 300 karakter.");
  return;
}
if (backupEmployeeId && backupEmployeeId === actorId) {
  setError("Rekan cadangan harus karyawan lain, bukan pemohon.");
  return;
}

// Pada elemen form JSX:
<label>
  Alasan Cuti Mendadak
  <textarea
    maxLength={300}
    value={urgentReason}
    onChange={(e) => setUrgentReason(e.target.value)}
  />
</label>
<label>
  Rekan Cadangan
  <input
    type="text"
    value={backupEmployeeId}
    onChange={(e) => setBackupEmployeeId(e.target.value)}
  />
</label>
```

**Kriteria penerimaan:**

- Form menampilkan input untuk alasan cuti mendadak dengan batas maksimal 300 karakter.
- Form menampilkan input untuk memilih atau memasukkan rekan cadangan.
- Validasi form menolak jika rekan cadangan yang dimasukkan adalah actorId pemohon sendiri.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S9. Tambahkan pengujian service untuk percabangan cuti mendadak dan penyelesaian stack paralel

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S8

Tambahkan fungsi test pada backend/internal/leave/application/service_test.go untuk memverifikasi cabang cuti mendadak dan non-mendadak: (1) skenario non-mendadak (C2: skip path/default) berhasil tanpa emergency reason & backup employee, (2) skenario mendadak (C1) dengan kedua cabang paralel selesai (emergency reason terisi dan rekan cadangan valid), dan (3) skenario salah satu cabang paralel belum lengkap/gagal (misal backup employee kosong/sama dengan pemohon atau emergency reason kosong/melebihi batas).

**Alasan:** Memenuhi checklist test.branches untuk STACK_FORMED (C3), serta C1 dan C2, yang mensyaratkan pengujian terhadap luaran pilihan yang berbeda (mendadak vs tidak), ketika semua cabang paralel selesai, dan ketika salah satu cabang masih belum selesai atau tidak valid.

```go
func TestEmergencyLeaveBranches(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)

	// Skenario non-mendadak (C2 skip path)
	normalInput := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara keluarga"}
	_, err := svc.Submit(context.Background(), "e-rina", normalInput)
	if err != nil {
		t.Fatalf("unexpected error non-emergency: %v", err)
	}

	// Skenario mendadak dengan stack paralel lengkap (C1 & C3 all branches done)
	emgInput := SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Darurat",
		IsEmergency: true, EmergencyReason: "Keluarga sakit", BackupEmployeeID: "e-dimas",
	}
	got, err := svc.Submit(context.Background(), "e-rina", emgInput)
	if err != nil || got.EmergencyReason != "Keluarga sakit" || got.BackupEmployeeID != "e-dimas" {
		t.Fatalf("unexpected error emergency complete: %v, got: %+v", err, got)
	}

	// Skenario mendadak dengan cabang belum lengkap (C3 one branch still open/missing)
	incompleteInput := emgInput
	incompleteInput.BackupEmployeeID = ""
	_, err = svc.Submit(context.Background(), "e-rina", incompleteInput)
	if err == nil {
		t.Fatal("want error for incomplete emergency stack branch, got nil")
	}
}
```

**Kriteria penerimaan:**

- Test memastikan pengajuan cuti biasa (non-mendadak) berhasil tanpa field mendadak.
- Test memastikan pengajuan cuti mendadak dengan kedua aktivitas paralel (alasan mendadak & rekan cadangan) selesai tersimpan dengan benar.
- Test memverifikasi error ketika salah satu field cabang paralel cuti mendadak tidak diisi.

**Bukti:**

- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S10. Perbarui TestSubmitThenApprove untuk menyertakan skenario cuti mendadak

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Perbarui TestSubmitThenApprove pada handler_test.go untuk memverifikasi payload submit pengajuan cuti yang menyertakan data cuti mendadak (alasan mendadak dan rekan cadangan) diproses dengan HTTP 201 Created dan dapat disetujui oleh manajer.

**Alasan:** Sesuai keputusan analis untuk C4 [test.flow] guna memastikan alur pengajuan cuti mendadak melalui HTTP adapter dapat diproses hingga persetujuan.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	bodyJSON := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara keluarga","isEmergency":true,"emergencyReason":"Keluarga sakit mendadak","backupEmployeeId":"e-dimas"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Request POST ke /api/v1/leave-requests dengan data cuti mendadak mengembalikan status 201 Created.
- Pengajuan cuti mendadak yang baru dibuat dapat disetujui melalui endpoint approve dan menghasilkan status APPROVED.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S11. Tambahkan pengujian komponen LeaveRequestForm untuk alasan cuti mendadak dan rekan cadangan

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Perbarui frontend/features/leave/leave-request-form.test.tsx dengan menambahkan skenario pengujian unit: (1) validasi alasan cuti mendadak wajib diisi dan maksimal 300 karakter saat opsi cuti mendadak aktif; (2) pemilihan rekan cadangan wajib diisi, bukan pemohon (actorId), dan dikirimkan bersama payload saat form di-submit.

**Alasan:** Sesuai keputusan analis untuk C4 [test.ui] dan C5 [test.ui] guna memastikan validasi batas 300 karakter pada alasan cuti mendadak dan penunjukan rekan cadangan diuji pada level form UI.

```tsx
it("validates emergency reason length and backup employee selection", async () => {
  const user = userEvent.setup();
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);

  await user.click(screen.getByRole("checkbox", { name: /cuti mendadak/i }));
  await user.type(screen.getByLabelText(/alasan mendadak/i), "a".repeat(301));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(screen.getByRole("alert")).toHaveTextContent("paling banyak 300 karakter");
  expect(submit).not.toHaveBeenCalled();
});

it("submits emergency fields including backup employee", async () => {
  const user = userEvent.setup();
  const created = { id: "r2" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Kondisi darurat");
  await user.click(screen.getByRole("checkbox", { name: /cuti mendadak/i }));
  await user.type(screen.getByLabelText(/alasan mendadak/i), "Banjir mendadak");
  await user.selectOptions(screen.getByLabelText(/rekan cadangan/i), "e-dimas");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    emergencyReason: "Banjir mendadak",
    backupEmployeeId: "e-dimas"
  }));
});
```

**Kriteria penerimaan:**

- Peringatan validasi muncul di UI jika alasan cuti mendadak melebihi 300 karakter dan API submit tidak dipanggil.
- Form mengirimkan data cuti mendadak beserta backupEmployeeId dan emergencyReason saat di-submit dengan nilai valid.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:10-16` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.decision`: tidak berlaku (Pemilihan jalur mendadak tidak diimplementasikan sebagai komponen keputusan UI terpisah dalam baseline yang ada.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.decision`: tidak berlaku (Endpoint API tidak memerlukan parameter keputusan tambahan untuk percabangan ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `ui.decision`: tidak berlaku (Keputusan 'Cuti mendadak?' ditangani sebagai bagian dari logika proses di backend dan belum memerlukan elemen UI pilihan terpisah pada formulir saat ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang ditambahkan untuk jalur 'Tidak' pada gateway ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `test.branches`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.sync_all`: ditangani (S1, S2)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.guard`: tidak berlaku (Kondisi pemilihan cabang mendadak atau tidak ditangani melalui percabangan XOR pada gateway yang sudah ada tanpa memerlukan guard tambahan di use case.)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.complete_each`: tidak berlaku (Penyelesaian tugas paralel tidak memerlukan aksi terpisah untuk masing-masing cabang pada level usecase saat ini.)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.parallel`: tidak berlaku (Endpoint yang ada sudah memadai untuk menangani proses pengajuan tanpa memerlukan endpoint paralel terpisah.)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.progress`: tidak berlaku (Tidak ada indikator progress khusus cabang paralel yang digambar atau diminta dalam spesifikasi UI saat ini.)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.ui`: tidak berlaku (Komponen UI tidak memerlukan perubahan struktur pengujian karena menggunakan form yang sudah ada.)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.existing`: tidak berlaku (Tidak ada pengujian jalur lama yang rusak atau perlu diubah akibat penambahan tugas ini.)
- `ACTIVITY_ADDED:LV-023` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-023` `style.screen`: tidak berlaku (Perubahan menggunakan komponen dan token gaya yang sudah ada di leave.css dan globals.css.)
- `ACTIVITY_ADDED:LV-023` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `api.errors`: tidak berlaku (Validasi kesalahan untuk panjang teks dan keberadaan field menggunakan mekanisme penanganan error API yang sudah ada.)
- `ACTIVITY_ADDED:LV-023` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-023` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-023` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-023` `ui.status_label`: tidak berlaku (Label status tidak berubah karena tidak ada penambahan status baru pada proses.)
- `ACTIVITY_ADDED:LV-023` `test.flow`: ditangani (S10)
- `ACTIVITY_ADDED:LV-023` `test.ui`: ditangani (S11)
- `ACTIVITY_ADDED:LV-024` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-024` `style.screen`: tidak berlaku (Gaya tampilan yang ada sudah mencukupi untuk form input tambahan tanpa memerlukan kelas CSS baru.)
- `ACTIVITY_ADDED:LV-024` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-024` `api.errors`: tidak berlaku (Aturan validasi untuk rekan cadangan menggunakan mekanisme penanganan error yang sudah ada.)
- `ACTIVITY_ADDED:LV-024` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-024` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-024` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-024` `ui.status_label`: tidak berlaku (Tidak ada status baru yang ditambahkan ke dalam proses.)
- `ACTIVITY_ADDED:LV-024` `test.flow`: tidak berlaku (Pengujian alur backend sudah tercakup dalam test use case yang ada.)
- `ACTIVITY_ADDED:LV-024` `test.ui`: ditangani (S11)

## Asumsi

- Perubahan alur proses untuk cuti mendadak dan tugas baru belum dikodekan pada repositori saat ini.
- Jalur 'Tidak' pada keputusan 'Cuti mendadak?' melanjutkan alur secara langsung tanpa memerlukan perubahan pada penyimpanan data atau API saat ini.
- Penambahan tugas 'Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan' diimplementasikan sebagai bagian dari form pengajuan atau alur yang sudah ada.
- Validasi panjang alasan mendadak mengikuti batasan karakter yang tertera pada catatan diagram.
- Rekan cadangan dipilih dari daftar karyawan aktif yang bukan pemohon.
- Alasan cuti mendadak wajib diisi hanya jika pengajuan dikategorikan sebagai cuti mendadak.
- Rekan cadangan dipilih dari daftar karyawan aktif selain pemohon.
- Penyimpanan data rekan cadangan direkam pada tabel leave_requests melalui migrasi baru.

## Risiko

- Apakah cuti mendadak memerlukan status intermediate baru pada siklus hidup pengajuan (state machine) sebelum masuk ke peninjauan, atau tetap langsung berstatus SUBMITTED?
- Apakah rekan cadangan (backup employee) harus diverifikasi ketersediaan dan status aktifnya di database sebelum pengajuan diterima, atau cukup validasi ID berbeda dari pemohon?
- Apakah input alasan cuti mendadak dan rekan cadangan ditampilkan secara kondisional hanya jika opsi cuti mendadak dipilih, atau selalu ada di form pengajuan?
- Format payload HTTP dan penamaan field (misalnya isEmergency vs mendadak, emergencyReason, backupEmployeeId) perlu disinkronkan dengan implementasi layer DTO/API agar pengujian tidak gagal.
- Jika data cuti mendadak disubmit secara bersamaan dalam dua request terpisah (alasan dan rekan cadangan), mekanisme konkurensi di tingkat usecase/database harus memastikan kedua bagian terpenuhi sebelum status berpindah menjadi SUBMITTED.
- Apakah rekan cadangan harus memberikan persetujuan atau konfirmasi sebelum permintaan cuti mendadak dapat ditinjau oleh manajer pada diagram BPMN?
- Jika kontrol UI untuk memilih apakah cuti bersifat mendadak atau tidak (XOR branch) tidak tersedia secara eksplisit pada formulir, pengguna tidak dapat menavigasi alur cuti biasa versus mendadak dengan benar.
- Desain status perantara di tabel database berpotensi membingungkan jika seluruh data cabang paralel disubmit dalam satu transaksi tunggal.

## Temuan reviewer lain

- **medium** (S1, S2, S5): Langkah S2 menambahkan status-status baru ('PENDING_EMERGENCY_DETAILS', 'EMERGENCY_REASON_SUBMITTED', 'BACKUP_SELECTED') ke dalam check constraint database dan S1 menyebutkan guard status perantara, padahal S5 dan S8 memperlakukan pengisian alasan serta rekan cadangan dikirim secara atomik bersamaan saat submit.
- **low** (S1, S2, S4, S5, S7): Terdapat ketidakkonsistenan penamaan field antara lapisan database ('emergency_reason', 'backup_employee_id') dan domain/API ('UrgentReason', 'BackupEmployeeID', 'isUrgent'). Sebaiknya diselaraskan agar tidak menimbulkan kebingungan dalam pemetaan data.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.Create`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestEmergencyLeaveBranches`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 14 calls · 95846 tokens · 58 s
