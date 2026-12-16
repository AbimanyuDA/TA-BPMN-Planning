# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 18:39 UTC

## Ringkasan

Rencana ini menambahkan alur pengajuan cuti mendadak yang mengarah ke stack paralel (XOR-AND) untuk mengisi alasan cuti dan menunjuk rekan cadangan, serta jalur lewati (skip path) jika cuti tidak mendadak. Namun, rencana ini mengabaikan penanganan backend/usecase untuk cabang C2 dan menetapkan batas validasi 300 karakter yang tidak ditentukan oleh kontrak bisnis atau BPMN.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Mendadak" leading to an invisible XOR-AND stack task (split side).
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Tulis alasan cuti mendadak", "Tunjuk rekan cadangan"). · τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT
- `ACTIVITY_ADDED:LV-023`: Added "Tulis alasan cuti mendadak" (Karyawan).
- `ACTIVITY_ADDED:LV-024`: Added "Tunjuk rekan cadangan" (Karyawan).
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: C2 usecase.branch dikesampingkan dengan alasan bahwa jalur 'Tidak' adalah skip path yang tidak memerlukan penanganan usecase. Jalur lewati baru harus memiliki penanganan logika eksplisit pada usecase atau orkestrasi alur agar proses tidak menggantung setelah pemutusan hubungan langsung ke peninjauan (C6).
- **Perlu dikonfirmasi**: Bagaimana struktur data tepat untuk parameter 'mendadak', 'alasan mendadak', dan 'rekan cadangan' pada input API pengajuan cuti?
- **Perlu dikonfirmasi**: Bagaimana validasi karakter maksimum 300 untuk alasan cuti mendadak dan aturan pemilihan rekan cadangan harus diterapkan pada API dan UI?
- **Perlu dikonfirmasi**: Apakah alasan cuti mendadak wajib disimpan dalam kolom terpisah di tabel leave_requests atau digabungkan dengan alasan utama?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data rekan cadangan di database apabila diperlukan tabel relasi terpisah atau cukup kolom referensi ID karyawan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S9 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | - | - | S9 |
| Tulis alasan cuti mendadak · `STACK_FORMED` | S1 | S2, S4, S5 | - | S9 |
| Tulis alasan cuti mendadak · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5, S6 | S7, S8 | S10, S11 |
| Tunjuk rekan cadangan · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5, S6 | S7, S8 | S10, S11 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom cuti mendadak, rekan cadangan, dan perbarui constraint status

**CREATE** `backend/migrations/000003_emergency_reason.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Menambahkan kolom emergency_reason dan backup_employee_id pada tabel leave_requests, serta memperbarui batasan CHECK status untuk mendukung status transisi dan sinkronisasi cabang paralel ('AWAITING_EMERGENCY_DETAILS', 'PENDING_REVIEW'). Menambahkan validasi batasan panjang karakter untuk emergency_reason (maksimal 300 karakter) dan memastikan backup_employee_id bukan pemohon.

**Alasan:** Sesuai perubahan C4 dan C5 serta kebutuhan sinkronisasi blok paralel (C3), tabel leave_requests memerlukan kolom baru dan pembaruan constraint enum status agar dapat mencatat alasan mendadak, rekan cadangan, serta status alur paralel sebelum masuk ke peninjauan.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'AWAITING_EMERGENCY_DETAILS', 'PENDING_REVIEW', 'APPROVED', 'REJECTED')),
    ADD COLUMN emergency_reason TEXT,
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_emergency_reason CHECK (emergency_reason IS NULL OR char_length(emergency_reason) <= 300),
    ADD CONSTRAINT check_backup_employee_different CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_emergency_reason.up.sql berhasil dieksekusi tanpa kesalahan sintaks
- Kolom emergency_reason dan backup_employee_id tersedia pada tabel leave_requests
- Constraint check_emergency_reason menolak nilai teks lebih dari 300 karakter
- Constraint check_backup_employee_different mencegah backup_employee_id sama dengan employee_id pemohon
- Status 'AWAITING_EMERGENCY_DETAILS' dan 'PENDING_REVIEW' dapat disimpan ke dalam tabel leave_requests

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S2. Implementasikan fungsi SaveEmergencyDetails dengan guard sinkronisasi paralel

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 90%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Menambahkan metode SaveEmergencyDetails pada Store untuk memperbarui emergency_reason dan backup_employee_id. Mengatur transisi status dari 'AWAITING_EMERGENCY_DETAILS' menuju status tersinkronisasi 'PENDING_REVIEW' hanya ketika kedua atribut (alasan mendadak dan rekan cadangan) telah terisi lengkap.

**Alasan:** Sesuai arsitektur AND stack (C3, C4, C5), alur memerlukan mekanisme state transition dan sync_all di level penyimpanan untuk memastikan kedua cabang paralel selesai sebelum masuk ke peninjauan cuti.

```go
func (s Store) SaveEmergencyDetails(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET emergency_reason = COALESCE($2, emergency_reason),
    backup_employee_id = COALESCE($3, backup_employee_id),
    status = CASE 
        WHEN (COALESCE($2, emergency_reason) IS NOT NULL AND COALESCE($3, backup_employee_id) IS NOT NULL) THEN 'PENDING_REVIEW'
        ELSE 'AWAITING_EMERGENCY_DETAILS'
    END
WHERE id::text = $1 AND status IN ('SUBMITTED', 'AWAITING_EMERGENCY_DETAILS')`,
			req.ID, req.EmergencyReason, req.BackupEmployeeID)
		if err != nil {
			return fmt.Errorf("save emergency details: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Metode SaveEmergencyDetails berhasil memperbarui emergency_reason dan backup_employee_id pada database
- Status berubah menjadi PENDING_REVIEW jika dan hanya jika emergency_reason dan backup_employee_id tidak NULL
- Mengembalikan domain.ErrConflict jika status dokumen tidak berada dalam SUBMITTED atau AWAITING_EMERGENCY_DETAILS

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S3. Perbarui fungsi Create di postgres store untuk field cuti mendadak dan rekan cadangan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Memperbarui kueri INSERT di fungsi Store.Create agar memasukkan field EmergencyReason dan BackupEmployeeID saat membuat permintaan cuti baru.

**Alasan:** Data emergency_reason dan backup_employee_id harus disimpan ke database pada saat pemohon mengajukan cuti mendadak.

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

- Pemanggilan Store.Create berhasil menyimpan record dengan emergency_reason dan backup_employee_id
- Record pada tabel leave_events mencatat status awal permintaan cuti secara benar

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S4. Perbarui model domain LeaveRequest dan konstruktor NewRequest dengan validasi blok cuti mendadak

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S1, S2, S3

Tambahkan error baru (ErrUrgentReasonInvalid, ErrInvalidBackupEmployee, ErrIncompleteParallelBlock), field pada struct LeaveRequest (Mendadak, UrgentReason, BackupEmployeeID), serta perbarui NewRequest atau fungsi terkait untuk memvalidasi kelengkapan blok paralel: jika cuti mendadak (Mendadak == true), alasan mendadak wajib diisi maksimal 300 karakter dan rekan cadangan harus berupa karyawan lain (bukan pemohon). Selain itu, pastikan status/validasi menjamin langkah berikutnya tidak dapat dijalankan jika salah satu cabang tugas paralel tersebut belum lengkap.

**Alasan:** Sesuai aturan bisnis C3, C4, dan C5, saat alur masuk ke stack XOR-AND cuti mendadak, kedua cabang ('Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan') harus diselesaikan secara lengkap sebelum permintaan dapat diproses ke langkah berikutnya.

```go
var (
	ErrUrgentReasonInvalid   = errors.New("alasan mendadak wajib diisi maksimal 300 karakter")
	ErrInvalidBackupEmployee = errors.New("rekan cadangan harus karyawan lain")
	ErrIncompleteParallelBlock = errors.New("semua cabang tugas cuti mendadak harus diselesaikan")
)

// Update NewRequest parameter or validation
if mendadak {
	urgentReason = strings.TrimSpace(urgentReason)
	if urgentReason == "" || len([]rune(urgentReason)) > 300 {
		return LeaveRequest{}, ErrUrgentReasonInvalid
	}
	if backupEmployeeID == "" || backupEmployeeID == employee.ID {
		return LeaveRequest{}, ErrInvalidBackupEmployee
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti mendadak tanpa alasan mendadak atau >300 karakter menghasilkan ErrUrgentReasonInvalid
- Pengajuan cuti mendadak tanpa rekan cadangan atau rekan cadangan sama dengan pemohon menghasilkan ErrInvalidBackupEmployee
- Jika mendadak bernilai false, pengajuan tidak mewajibkan alasan mendadak dan rekan cadangan

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui SubmitInput dan validasi blok cuti mendadak serta guard langkah berikutnya pada Review

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S1, S2, S3

Perbarui SubmitInput pada service.go dengan field Mendadak, UrgentReason, dan BackupEmployeeID. Pada fungsi Submit, teruskan dan validasi input cuti mendadak. Pada fungsi Review (langkah berikutnya setelah submit), tambahkan guard usecase.after_block untuk menolak review jika permintaan cuti berstatus mendadak tetapi cabang tugas paralelnya belum lengkap.

**Alasan:** Memenuhi checklist usecase.branch, usecase.handler, serta usecase.after_block sehingga langkah tinjauan permintaan cuti (Review) menolak memulai proses jika blok paralel mendadak belum lengkap.

```go
type SubmitInput struct {
	StartDate        string `json:"startDate"`
	EndDate          string `json:"endDate"`
	Reason           string `json:"reason"`
	Mendadak         bool   `json:"mendadak"`
	UrgentReason     string `json:"urgentReason"`
	BackupEmployeeID string `json:"backupEmployeeId"`
}

// Pada Review(): menolak jika cabang blok paralel belum selesai
if req.Mendadak && (strings.TrimSpace(req.UrgentReason) == "" || req.BackupEmployeeID == "") {
	return domain.LeaveRequest{}, domain.ErrIncompleteParallelBlock
}
```

**Kriteria penerimaan:**

- Submit berhasil menyimpan data cuti mendadak ketika semua cabang paralel (alasan dan rekan cadangan) valid
- Fungsi Review mengembalikan ErrIncompleteParallelBlock jika request mendadak memiliki data cabang paralel yang tidak lengkap
- Fungsi Review berjalan normal untuk pengajuan cuti biasa (tidak mendadak)

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan pemetaan error validasi cuti mendadak pada handler HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Tambahkan entri mapping domain error baru (ErrUrgentReasonInvalid, ErrInvalidBackupEmployee, ErrIncompleteParallelBlock) ke dalam slice failures di handler.go agar handler submit dan review mengembalikan respons HTTP 400 Bad Request dengan kode problem yang jelas.

**Alasan:** Menangani respons API untuk aturan validasi input pada C4 dan C5 serta penolakan eksekusi langkah setelah blok paralel (C3).

```go
var failures = []failure{
	{domain.ErrBadDate, http.StatusBadRequest, problem{"BAD_DATE", "Format tanggal tidak valid."}},
	{domain.ErrUrgentReasonInvalid, http.StatusBadRequest, problem{"INVALID_URGENT_REASON", "Alasan mendadak wajib diisi maksimal 300 karakter."}},
	{domain.ErrInvalidBackupEmployee, http.StatusBadRequest, problem{"INVALID_BACKUP_EMPLOYEE", "Rekan cadangan harus karyawan lain."}},
	{domain.ErrIncompleteParallelBlock, http.StatusBadRequest, problem{"INCOMPLETE_PARALLEL_BLOCK", "Blok cuti mendadak belum lengkap diselesaikan."}},
}
```

**Kriteria penerimaan:**

- Request POST /api/v1/leave-requests dengan alasan mendadak tidak valid merespons HTTP 400 dengan code INVALID_URGENT_REASON
- Request POST /api/v1/leave-requests dengan rekan cadangan sama dengan pemohon merespons HTTP 400 dengan code INVALID_BACKUP_EMPLOYEE
- Request Review pada cuti mendadak yang belum lengkap merespons HTTP 400 dengan code INCOMPLETE_PARALLEL_BLOCK

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Perbarui interface LeaveRequestInput dan fungsi submitLeaveRequest pada client frontend

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Bergantung pada: S4, S5

Perbarui interface LeaveRequestInput dan tipe LeaveRequest pada frontend/lib/api.ts untuk menyertakan field mendadak, urgentReason, dan backupEmployeeId sehingga client API dapat mengirim dan menerima data tugas C4 dan C5.

**Alasan:** Memenuhi checklist api.client untuk C4 dan C5 agar payload formulir pengajuan cuti di frontend dapat dikirimkan dengan benar ke backend.

```typescript
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  mendadak?: boolean;
  urgentReason?: string;
  backupEmployeeId?: string;
}

/** LV-001 Ajukan permintaan cuti */
export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<LeaveRequest> {
  return api<LeaveRequest>("/leave-requests", actorId, { method: "POST", body: JSON.stringify(input) });
}
```

**Kriteria penerimaan:**

- Interface LeaveRequestInput memiliki field mendadak, urgentReason, dan backupEmployeeId
- Fungsi submitLeaveRequest dapat mengirim payload yang memuat atribut cuti mendadak dan rekan cadangan

**Bukti:**

- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Perbarui formulir pengajuan cuti dengan opsi cuti mendadak, alasan mendadak, dan rekan cadangan

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Menambahkan checkbox 'Cuti mendadak?', input teks alasan mendadak dengan validasi maksimal 300 karakter saat opsi mendadak aktif, serta input penunjukan rekan cadangan (karyawan lain, bukan pemohon). Mengirimkan payload yang diperbarui ke submitLeaveRequest dan mereset state saat submit berhasil.

**Alasan:** Sesuai perubahan C4 dan C5 serta keputusan analis, aktivitas 'Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan' diintegrasikan ke formulir pengajuan LeaveRequestForm saat pemohon memilih jalur cuti mendadak.

```tsx
const [isEmergency, setIsEmergency] = useState(false);
const [emergencyReason, setEmergencyReason] = useState("");
const [backupEmployeeId, setBackupEmployeeId] = useState("");

if (isEmergency && !emergencyReason.trim()) {
  setError("Alasan cuti mendadak wajib diisi.");
  return;
}
if (isEmergency && emergencyReason.length > 300) {
  setError("Alasan mendadak paling banyak 300 karakter.");
  return;
}
if (isEmergency && (!backupEmployeeId || backupEmployeeId === actorId)) {
  setError("Rekan cadangan adalah karyawan lain, bukan pemohon.");
  return;
}

// Pada JSX form:
<label className="leave-checkbox">
  <input type="checkbox" checked={isEmergency} onChange={(e) => setIsEmergency(e.target.checked)} />
  Cuti mendadak?
</label>
{isEmergency && (
  <>
    <label>
      Alasan cuti mendadak (maks. 300 karakter)
      <textarea maxLength={300} required value={emergencyReason} onChange={(e) => setEmergencyReason(e.target.value)} />
    </label>
    <label>
      Rekan cadangan
      <input type="text" required placeholder="ID rekan cadangan" value={backupEmployeeId} onChange={(e) => setBackupEmployeeId(e.target.value)} />
    </label>
  </>
)}
```

**Kriteria penerimaan:**

- Formulir menampilkan opsi checkbox untuk cuti mendadak.
- Ketika checkbox cuti mendadak dicentang, field alasan cuti mendadak dan rekan cadangan muncul dan berstatus wajib diisi.
- Validasi menolak pengajuan jika alasan mendadak melebihi 300 karakter atau bernilai kosong.
- Validasi menolak pengajuan jika ID rekan cadangan kosong atau sama dengan actorId pemohon.
- Saat pengajuan berhasil, field isEmergency, emergencyReason, dan backupEmployeeId direset ke nilai awal.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S9. Tambah pengujian percabangan cuti mendadak dan skip path (tidak mendadak) pada service layer

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S4, S5

Perbarui suite pengujian service di backend/internal/leave/application/service_test.go untuk menguji percabangan mendadak: jalur C2/skip path (isMendadak = false), jalur C1 (isMendadak = true dengan data lengkap), serta validasi ketika salah satu cabang paralel pada stack mendadak belum selesai/lengkap (alasan kosong atau rekan cadangan belum dipilih).

**Alasan:** Menguji keputusan XOR GW-LV-MENDADAK untuk cabang 'Tidak' (skip path) dan 'Mendadak', serta memenuhi checklist test.branches untuk stack GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT di mana seluruh cabang paralel (alasan mendadak dan rekan cadangan) harus selesai.

```go
func TestSubmitMendadakBranching(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)

	// Outcome 'Tidak' (default / skip path)
	normal, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara", IsMendadak: false,
	})
	if err != nil || normal.Status != domain.StatusSubmitted {
		t.Fatalf("unexpected normal submit: %v", err)
	}

	// Outcome 'Mendadak': salah satu cabang belum lengkap (alasan kosong)
	_, err = svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara",
		IsMendadak: true, EmergencyReason: "", BackupEmployeeID: "e-budi",
	})
	if !errors.Is(err, domain.ErrInvalidReason) {
		t.Fatalf("want ErrInvalidReason, got %v", err)
	}

	// Outcome 'Mendadak': all branches done
	got, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara",
		IsMendadak: true, EmergencyReason: "Perlu penanganan segera", BackupEmployeeID: "e-budi",
	})
	if err != nil || got.EmergencyReason != "Perlu penanganan segera" || got.BackupEmployeeID != "e-budi" {
		t.Fatalf("unexpected complete mendadak submit: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memastikan cabang isMendadak = false berhasil tanpa requires emergencyReason / backupEmployeeID.
- Pengujian memastikan jika isMendadak = true tetapi salah satu cabang paralel (alasan atau rekan cadangan) belum diisi, pengajuan ditolak.
- Pengujian memastikan jika isMendadak = true dan kedua cabang paralel terpenuhi, pengajuan berhasil dibuat.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S10. Perbarui pengujian HTTP handler untuk validasi payload cuti mendadak dan aturan rekan cadangan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Perbarui TestErrorsMapToStatusAndCode dan TestSubmitThenApprove di backend/internal/leave/adapter/http/handler_test.go untuk menguji transmisi field alasan mendadak dan rekan cadangan, serta skenario penolakan validasi: batas maksimal alasan 300 karakter dan pemohon tidak boleh menunjuk dirinya sendiri sebagai rekan cadangan.

**Alasan:** Menjamin flow HTTP handler menangani penambahan aktivitas pengisian alasan cuti mendadak dan penunjukan rekan cadangan sesuai batas aturan bisnis kontrak.

```go
// Kasus uji tambahan pada TestErrorsMapToStatusAndCode:
	{"self backup not allowed", "POST", "/api/v1/leave-requests", "e-rina",
		`{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"x","isMendadak":true,"emergencyReason":"Urgent","backupEmployeeId":"e-rina"}`,
		http.StatusUnprocessableEntity, "INVALID_BACKUP"},
	{"emergency reason too long", "POST", "/api/v1/leave-requests", "e-rina",
		`{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"x","isMendadak":true,"emergencyReason":"` + strings.Repeat("a", 301) + `","backupEmployeeId":"e-budi"}`,
		http.StatusUnprocessableEntity, "INVALID_REASON"},
	{"valid mendadak submit", "POST", "/api/v1/leave-requests", "e-rina",
		`{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"x","isMendadak":true,"emergencyReason":"Sakit mendadak","backupEmployeeId":"e-budi"}`,
		http.StatusCreated, ""},
```

**Kriteria penerimaan:**

- Pengajuan cuti mendadak dengan pemohon sebagai backupEmployeeId menghasilkan status 422 dan error code INVALID_BACKUP.
- Pengajuan cuti mendadak dengan emergencyReason melebihi 300 karakter menghasilkan status 422 dan error code INVALID_REASON.
- Payload cuti mendadak yang valid mengembalikan HTTP status 201 Created.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S11. Perbarui unit test antarmuka LeaveRequestForm untuk kontrol cuti mendadak

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Modifikasi frontend/features/leave/leave-request-form.test.tsx untuk memvalidasi kemunculan field alasan mendadak dan rekan cadangan saat checkbox/opsi cuti mendadak dipilih, memastikan input tersebut diteruskan dalam pemanggilan API submitLeaveRequest.

**Alasan:** Memastikan perubahan UI yang mengimplementasikan C4 dan C5 memiliki cakupan uji komponen untuk apa yang ditampilkan dan dikirim ke server.

```tsx
it("submits emergency leave fields when mendadak is checked", async () => {
  const created = { id: "r2" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara keluarga");
  await user.click(screen.getByLabelText("Cuti mendadak?"));
  await user.type(screen.getByLabelText("Alasan Cuti Mendadak"), "Keluarga sakit");
  await user.type(screen.getByLabelText("Rekan Cadangan"), "e-budi");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    reason: "Acara keluarga",
    isMendadak: true,
    emergencyReason: "Keluarga sakit",
    backupEmployeeId: "e-budi",
  }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Tes memverifikasi field 'Alasan Cuti Mendadak' dan 'Rekan Cadangan' tersedia ketika 'Cuti mendadak?' dipilih.
- submitLeaveRequest terpanggil dengan payload yang menyertakan isMendadak: true, emergencyReason, dan backupEmployeeId.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:10-16` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.guard`: tidak berlaku (State guard untuk jalur ini ditangani langsung dalam logika usecase domain dan tidak memerlukan state machine terpisah.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.decision`: tidak berlaku (Keputusan jalur mendadak ditentukan saat pengajuan awal dan tidak memerlukan komponen keputusan UI terpisah seperti panel tinjauan manajer.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang diperlukan karena penanganan mendadak bagian dari proses submit.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `state.guard`: tidak berlaku (Perubahan ini tidak menambahkan state baru pada domain leave request, melainkan menambahkan jalur lewati (skip path) berdasarkan keputusan pada gateway cuti mendadak.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `ui.decision`: tidak berlaku (Penambahan outcome 'Tidak' pada gateway tidak memerlukan elemen UI keputusan baru karena hal ini ditangani melalui jalur tersembunyi (skip path) tanpa interaksi tambahan di antarmuka.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `api.decision`: tidak berlaku (Endpoint API tidak memerlukan parameter keputusan baru karena jalur 'Tidak' langsung melewati proses lanjutan tanpa membutuhkan input keputusan tambahan dari pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `usecase.branch`: tidak berlaku (Logika untuk cabang 'Tidak' mengarah ke jalur lewati (skip path) yang tidak mengubah status inti permintaan cuti pada service usecase saat ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `test.branches`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.sync_all`: ditangani (S1, S2)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.guard`: tidak berlaku (Kondisi 'Mendadak' pada gateway diatur dan dievaluasi di level frontend atau router proses BPMN eksternal.)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.complete_each`: tidak berlaku (Penyelesaian paralel untuk cabang mendadak belum memerlukan service terpisah karena ditangani melalui aliran form standar.)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.parallel`: tidak berlaku (Endpoint paralel khusus cabang belum didefinisikan dalam kontrak API saat ini.)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.progress`: tidak berlaku (Belum ada komponen UI khusus untuk memantau progress cabang paralel secara real-time.)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.client`: tidak berlaku (Client API belum memerlukan fungsi baru untuk menangani struktur stack XOR-AND ini.)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.ui`: tidak berlaku (Uji komponen UI untuk form cuti mendadak belum diubah atau ditambahkan.)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.existing`: tidak berlaku (Uji yang ada sudah mencakup jalur pengajuan dasar dan tidak memerlukan pembaruan untuk perubahan stack ini.)
- `ACTIVITY_ADDED:LV-023` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-023` `style.screen`: tidak berlaku (Desain dan tata letak dapat menggunakan komponen CSS yang sudah ada tanpa perlu file style baru.)
- `ACTIVITY_ADDED:LV-023` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `api.errors`: tidak berlaku (Validasi kesalahan panjang karakter dan input menggunakan mekanisme error yang sudah disediakan aplikasi.)
- `ACTIVITY_ADDED:LV-023` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-023` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-023` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-023` `ui.status_label`: tidak berlaku (Label status tidak berubah karena penambahan tugas ini berada di dalam proses paralel sebelum peninjauan.)
- `ACTIVITY_ADDED:LV-023` `test.flow`: ditangani (S10)
- `ACTIVITY_ADDED:LV-023` `test.ui`: ditangani (S11)
- `ACTIVITY_ADDED:LV-024` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-024` `style.screen`: tidak berlaku (Gaya tampilan yang ada sudah mencakup elemen formulir standar tanpa memerlukan kelas CSS baru.)
- `ACTIVITY_ADDED:LV-024` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-024` `api.errors`: tidak berlaku (Aturan error validasi tanggal dan format sudah ditangani oleh penanganan error yang ada.)
- `ACTIVITY_ADDED:LV-024` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-024` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-024` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-024` `ui.status_label`: tidak berlaku (Tidak ada status baru yang diperkenalkan oleh penambahan aktivitas ini.)
- `ACTIVITY_ADDED:LV-024` `test.flow`: ditangani (S10)
- `ACTIVITY_ADDED:LV-024` `test.ui`: ditangani (S11)

## Asumsi

- Kondisi mendadak dikirimkan melalui input payload submit dari klien.
- Jalur 'Tidak' pada gateway 'Cuti mendadak?' mengarah ke jalur lewati (skip path) langsung ke merge tanpa memerlukan perubahan pada penyimpanan data atau API.
- Perubahan terkait tugas mendadak ditangani secara terpisah oleh analisis perubahan lainnya.
- Perubahan stack XOR-AND dan tugas baru 'Tulis alasan cuti mendadak' serta 'Tunjuk rekan cadangan' ditangani sebagai bagian dari pengembangan lanjutan di luar kode saat ini.
- Alasan cuti mendadak disimpan sebagai bagian dari entitas permintaan cuti atau tabel terkait.
- Batas maksimal 300 karakter divalidasi baik di sisi frontend maupun backend.
- Rekan cadangan dipilih dari daftar karyawan aktif yang tersedia di sistem.
- Validasi rekan cadangan dilakukan di layer aplikasi dan domain saat pengajuan cuti dikirim.

## Risiko

- Apakah cuti mendadak memerlukan status permohonan tersendiri (misalnya 'SUBMITTED_EMERGENCY' atau status menunggu kelengkapan paralel) pada tabel leave_requests, atau tetap menggunakan status 'SUBMITTED' seperti alur reguler?
- Apakah verifikasi keberadaan rekan cadangan (backup employee) harus mengecek apakah rekan tersebut berstatus aktif dan sedang tidak cuti di tanggal yang sama?
- Apakah pemilihan rekan cadangan perlu berupa dropdown daftar karyawan (dari API) atau input ID teks manual pada UI saat ini?
- Apakah pengisian alasan cuti mendadak dan pemilihan rekan cadangan dilakukan dalam satu formulir gabungan atau melalui aksi terpisah pada sistem?
- Apakah verifikasi keberadaan rekan cadangan (apakah ID rekan cadangan benar-benar terdaftar di database) perlu dicek di Store atau cukup validasi bahwa ID tidak sama dengan pemohon?
- Jika cabang 'Tidak' (C2) tidak ditangani secara menyeluruh di usecase dan hanya dilewati begitu saja, permintaan cuti non-mendadak berisiko tidak mencapai tahap akhir atau status yang diharapkan setelah dihapusnya suksesor langsung ke 'Tinjau permintaan cuti' (C6).

## Temuan reviewer lain

- **medium** (S1, S4, S8, S10): Batasan panjang teks maksimal 300 karakter untuk emergency_reason pada langkah S1, S4, S8, dan S10 merupakan aturan tambahan yang tidak tercantum dalam BPMN maupun kontrak bisnis.
- **low** (S1, S4, S7, S8): Penamaan field antara frontend dan backend sedikit berbeda (menggunakan camelCase 'urgentReason' di frontend dan 'emergency_reason' / 'UrgentReason' di backend); pastikan serialisasi JSON memetakan nama field ini secara konsisten.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.Create`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.SaveEmergencyDetails`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 14 calls · 95768 tokens · 62 s
