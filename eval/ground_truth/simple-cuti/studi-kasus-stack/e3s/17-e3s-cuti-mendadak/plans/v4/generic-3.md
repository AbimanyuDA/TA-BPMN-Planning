# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 18:43 UTC

## Ringkasan

Rencana ini menambahkan opsi pengajuan cuti mendadak dan penunjukan rekan cadangan pada alur permintaan cuti, mencakup migrasi basis data, pembaruan domain model, validasi di usecase dan HTTP handler, serta penyesuaian form di frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Mendadak" leading to an invisible stack task.
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `ACTIVITY_ADDED:LV-023`: Added "Tulis alasan cuti mendadak" (Karyawan).
- `ACTIVITY_ADDED:LV-024`: Added "Tunjuk rekan cadangan" (Karyawan).
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana struktur data penyimpanan untuk penunjukan rekan cadangan di basis data apakah perlu kolom baru pada tabel leave_requests?
- **Perlu dikonfirmasi**: Bagaimana aturan validasi spesifik untuk alasan cuti mendadak yang dibatasi maksimal 300 karakter pada domain?
- **Perlu dikonfirmasi**: Apakah penunjukan rekan cadangan wajib dilakukan saat pengajuan cuti mendadak?
- **Perlu dikonfirmasi**: Apakah validasi panjang karakter maksimal 300 karakter perlu divalidasi di sisi frontend dan backend secara bersamaan?
- **Perlu dikonfirmasi**: Bagaimana sistem harus menangani jika karyawan yang ditunjuk sebagai rekan cadangan sedang cuti juga?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9 | S10 |
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9 | S10 |
| Tulis alasan cuti mendadak · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S11, S12 |
| Tunjuk rekan cadangan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S12, S13 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk mendukung cuti mendadak dan rekan cadangan

**CREATE** `backend/migrations/000003_emergency_leave.up.sql` · disimpulkan · 95%

Menambahkan kolom is_emergency, emergency_reason (maksimal 300 karakter), dan backup_colleague_id (referensi ke employees) pada tabel leave_requests, serta menambahkan constraint bahwa backup_colleague_id tidak boleh sama dengan employee_id.

**Alasan:** Sesuai perubahan C1, C2, C3, dan C4, alur cuti mendadak memerlukan pencatatan alasan mendadak (maks 300 karakter) dan penunjukan rekan cadangan yang bukan pemohon cuti itu sendiri. Migrasi baru 000003 dibuat mengikuti penomoran terakhir 000002.

```sql
ALTER TABLE leave_requests
    ADD COLUMN is_emergency BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN emergency_reason TEXT CHECK (emergency_reason IS NULL OR char_length(emergency_reason) BETWEEN 1 AND 300),
    ADD COLUMN backup_colleague_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_backup_not_requester CHECK (backup_colleague_id IS NULL OR backup_colleague_id <> employee_id);
```

**Kriteria penerimaan:**

- Kolom is_emergency, emergency_reason, dan backup_colleague_id berhasil ditambahkan ke leave_requests
- emergency_reason menolak nilai string dengan panjang lebih dari 300 karakter
- Constraint menolak jika backup_colleague_id bernilai sama dengan employee_id

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S2. Buat migrasi rollback untuk perubahan kolom cuti mendadak dan rekan cadangan

**CREATE** `backend/migrations/000003_emergency_leave.down.sql` · disimpulkan · 95%

Menghapus constraint check_backup_not_requester dan kolom is_emergency, emergency_reason, serta backup_colleague_id dari tabel leave_requests.

**Alasan:** Setiap file up migration harus memiliki pasangan down migration untuk memungkinkan rollback skema secara bersih.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_backup_not_requester,
    DROP COLUMN IF EXISTS backup_colleague_id,
    DROP COLUMN IF EXISTS emergency_reason,
    DROP COLUMN IF EXISTS is_emergency;
```

**Kriteria penerimaan:**

- Migrasi rollback berhasil dieksekusi tanpa error
- Kolom is_emergency, emergency_reason, dan backup_colleague_id terhapus dari leave_requests

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui Store.Create untuk menyimpan kolom cuti mendadak dan rekan cadangan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 90%

Menyesuaikan query INSERT pada method Create di Store agar menyertakan nilai is_emergency, emergency_reason, dan backup_colleague_id.

**Alasan:** Adapter postgres perlu menyimpan data tambahan yang dihasilkan dari gateway cuti mendadak, pengisian alasan cuti mendadak, dan pemilihan rekan cadangan ke dalam basis data.

```go
if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (
    employee_id, start_date, end_date, days, reason, status,
    is_emergency, emergency_reason, backup_colleague_id, created_at
)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
RETURNING id::text`,
    req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status,
    req.IsEmergency, req.EmergencyReason, req.BackupColleagueID, req.CreatedAt,
).Scan(&created.ID); err != nil {
    return err
}
```

**Kriteria penerimaan:**

- Method Create menyimpan req.IsEmergency, req.EmergencyReason, dan req.BackupColleagueID ke tabel leave_requests
- Semua tes adapter Create tetap berjalan sukses dengan kolom-kolom baru

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)

#### S4. Perbarui model LeaveRequest dan validasi NewRequest untuk menangani cuti mendadak dan rekan cadangan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan field UrgentReason dan BackupEmployeeID pada LeaveRequest. Memperbarui konstruktor NewRequest untuk memvalidasi bahwa jika cuti mendadak diajukan, alasan mendadak wajib diisi dan maksimal 300 karakter, serta jika rekan cadangan dipilih maka tidak boleh sama dengan pemohon.

**Alasan:** Sesuai aturan C1, C2, C3, dan C4, pengajuan cuti dapat berupa cuti mendadak yang mewajibkan penulisan alasan hingga 300 karakter serta penunjukan rekan cadangan selain pemohon.

```go
var (
	ErrUrgentReasonRequired = errors.New("alasan cuti mendadak wajib diisi")
	ErrUrgentReasonTooLong  = errors.New("alasan cuti mendadak maksimal 300 karakter")
	ErrInvalidBackupEmployee = errors.New("rekan cadangan tidak boleh diri sendiri")
)

func NewRequest(employee Employee, start, end time.Time, reason string, isUrgent bool, urgentReason string, backupEmployeeID string, now time.Time) (LeaveRequest, error) {
	// existing validation...
	if isUrgent {
		urgentReason = strings.TrimSpace(urgentReason)
		if urgentReason == "" {
			return LeaveRequest{}, ErrUrgentReasonRequired
		}
		if len([]rune(urgentReason)) > 300 {
			return LeaveRequest{}, ErrUrgentReasonTooLong
		}
		if backupEmployeeID == employee.ID {
			return LeaveRequest{}, ErrInvalidBackupEmployee
		}
	}
	// return LeaveRequest with IsUrgent, UrgentReason, BackupEmployeeID
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan error ErrUrgentReasonRequired jika isUrgent bernilai true namun urgentReason kosong
- NewRequest menghasilkan error ErrUrgentReasonTooLong jika panjang karakter urgentReason melebihi 300
- NewRequest menghasilkan error ErrInvalidBackupEmployee jika backupEmployeeID sama dengan employee.ID
- LeaveRequest menyimpan nilai isUrgent, urgentReason, dan backupEmployeeID saat validasi berhasil

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui SubmitInput dan Service.Submit untuk alur percabangan cuti mendadak dan validasi rekan cadangan

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan field IsUrgent, UrgentReason, dan BackupEmployeeID pada SubmitInput. Memperbarui Service.Submit untuk memeriksa keberadaan rekan cadangan jika diisi dan memanggil domain.NewRequest dengan parameter yang diperbarui.

**Alasan:** Sesuai C1/C2 (gateway GW-LV-MENDADAK), C3 (alasan mendadak), dan C4 (rekan cadangan), usecase perlu menerima input tersebut dan menerapkan aturan bisnis.

```go
type SubmitInput struct {
	StartDate        string `json:"startDate"`
	EndDate          string `json:"endDate"`
	Reason           string `json:"reason"`
	IsUrgent         bool   `json:"isUrgent"`
	UrgentReason     string `json:"urgentReason"`
	BackupEmployeeID string `json:"backupEmployeeId"`
}

// di dalam func (s Service) Submit:
	if in.IsUrgent && in.BackupEmployeeID != "" {
		if _, err := s.Store.Employee(ctx, in.BackupEmployeeID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.IsUrgent, in.UrgentReason, in.BackupEmployeeID, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
```

**Kriteria penerimaan:**

- SubmitInput mendukung field isUrgent, urgentReason, dan backupEmployeeId
- Service.Submit memvalidasi rekan cadangan terdaftar di sistem jika backupEmployeeId disediakan
- Service.Submit meneruskan field cuti mendadak ke domain.NewRequest

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S6. Daftarkan pemetaan kegagalan baru dan pastikan handler submit menerima atribut cuti mendadak

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Memperbarui tabel failures di handler HTTP untuk memetakan ErrUrgentReasonRequired, ErrUrgentReasonTooLong, dan ErrInvalidBackupEmployee ke respons HTTP 400 Bad Request.

**Alasan:** Handler memanggil decode(&in) dan Service.Submit. Ketika validasi domain/usecase mendeteksi pelanggaran aturan, fail() harus memetakan ke kode status HTTP 400 sesuai mekanisme standar.

```go
var failures = []struct {
	err     error
	status  int
	problem problem
}{
	// existing mappings...
	{domain.ErrUrgentReasonRequired, http.StatusBadRequest, problem{"URGENT_REASON_REQUIRED", "Alasan cuti mendadak wajib diisi."}},
	{domain.ErrUrgentReasonTooLong, http.StatusBadRequest, problem{"URGENT_REASON_TOO_LONG", "Alasan cuti mendadak maksimal 300 karakter."}},
	{domain.ErrInvalidBackupEmployee, http.StatusBadRequest, problem{"INVALID_BACKUP_EMPLOYEE", "Rekan cadangan harus karyawan lain."}},
}
```

**Kriteria penerimaan:**

- Request pengajuan cuti dengan alasan mendadak kosong mengembalikan status 400 dan code URGENT_REASON_REQUIRED
- Request dengan alasan mendadak lebih dari 300 karakter mengembalikan status 400 dan code URGENT_REASON_TOO_LONG
- Request dengan rekan cadangan bernilai sama dengan pemohon mengembalikan status 400 dan code INVALID_BACKUP_EMPLOYEE

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Perbarui LeaveRequestInput pada frontend client untuk menyertakan field cuti mendadak dan rekan cadangan

**MODIFY** `frontend/lib/api.ts` · `LeaveRequestInput` · disimpulkan · 95%

Bergantung pada: S4, S5

Menambahkan field isUrgent, urgentReason, dan backupEmployeeId opsional pada antarmuka LeaveRequestInput dan LeaveRequest pada client SDK.

**Alasan:** Komponen UI frontend memerlukan kontrak tipe yang diperbarui untuk mengirim dan menerima data pengajuan cuti mendadak.

```ts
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
  isUrgent: boolean;
  urgentReason?: string;
  backupEmployeeId?: string;
  status: string;
  createdAt: string;
}
```

**Kriteria penerimaan:**

- LeaveRequestInput menerima property isUrgent, urgentReason, dan backupEmployeeId
- submitLeaveRequest mengirimkan payload JSON yang berisi field baru tersebut tanpa error tipe TypeScript

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Tambahkan opsi cuti mendadak, input alasan mendadak, dan pemilihan rekan cadangan pada LeaveRequestForm

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Memperbarui komponen formulir pengajuan cuti dengan menambahkan state `isMendadak`, `emergencyReason`, dan `backupEmployeeId`. Jika opsi cuti mendadak dicentang atau dipilih, tampilkan input alasan mendadak (wajib diisi, maksimal 300 karakter) dan pilihan dropdown rekan cadangan (karyawan lain selain pemohon/actorId). Validasi bahwa rekan cadangan bukan pemohon dan sertakan data tambahan ke payload pengiriman.

**Alasan:** Sesuai keputusan BPMN (C1, C2, C3, C4) dan berkas eksisting frontend/features/leave/leave-request-form.tsx, pemohon perlu memilih apakah cuti bersifat mendadak, mengisi alasan cuti mendadak dengan limit 300 karakter, dan menunjuk rekan cadangan yang bukan dirinya sendiri.

```tsx
export function LeaveRequestForm({ actorId, employees, onSubmitted }: LeaveRequestFormProps) {
  const [isMendadak, setIsMendadak] = useState(false);
  const [emergencyReason, setEmergencyReason] = useState("");
  const [backupEmployeeId, setBackupEmployeeId] = useState("");
  // ... existing dates and reason state

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isMendadak && (!emergencyReason || emergencyReason.length > 300)) {
      setError("Alasan mendadak wajib diisi dan maksimal 300 karakter.");
      return;
    }
    if (isMendadak && (!backupEmployeeId || backupEmployeeId === actorId)) {
      setError("Rekan cadangan harus dipilih dan bukan pemohon.");
      return;
    }
    // submitLeaveRequest(actorId, { startDate, endDate, reason, isMendadak, emergencyReason, backupEmployeeId })
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      {/* existing dates and reason */}
      <label className="leave-checkbox">
        <input type="checkbox" checked={isMendadak} onChange={(e) => setIsMendadak(e.target.checked)} />
        Cuti mendadak?
      </label>
      {isMendadak && (
        <>
          <label>Alasan cuti mendadak
            <textarea maxLength={300} required value={emergencyReason} onChange={(e) => setEmergencyReason(e.target.value)} />
          </label>
          <label>Rekan cadangan
            <select required value={backupEmployeeId} onChange={(e) => setBackupEmployeeId(e.target.value)}>
              <option value="">Pilih rekan cadangan</option>
              {employees.filter((emp) => emp.id !== actorId).map((emp) => (
                <option key={emp.id} value={emp.id}>{emp.name}</option>
              ))}
            </select>
          </label>
        </>
      )}
      {/* submit button */}
    </form>
  );
}
```

**Kriteria penerimaan:**

- Terdapat opsi untuk menandai apakah cuti bersifat mendadak atau tidak.
- Ketika cuti mendadak dipilih, input alasan cuti mendadak ditampilkan dengan batas maksimal 300 karakter dan bersifat wajib.
- Dropdown rekan cadangan hanya menampilkan karyawan selain pemohon (actorId).
- Formulir menolak pengiriman dan menampilkan pesan kesalahan jika alasan mendadak kosong/melebihi 300 karakter atau rekan cadangan belum dipilih.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Teruskan daftar karyawan ke LeaveRequestForm di LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Memperbarui pemanggilan komponen LeaveRequestForm di dalam LeaveWorkspace agar mem-passing daftar `employees` yang sudah dimuat dari API, sehingga LeaveRequestForm dapat menyaring dan menampilkan daftar kandidat rekan cadangan.

**Alasan:** LeaveWorkspace sudah memiliki state `employees` dari `listEmployees()`. Komponen form memerlukan daftar tersebut untuk menampilkan dropdown pemilihan rekan cadangan.

```tsx
      <div className="leave-grid">
        <div className="leave-grid__sidebar">
          {!manager && (
            <LeaveRequestForm
              actorId={actorId}
              employees={employees}
              onSubmitted={() => reload()}
            />
          )}
        </div>
```

**Kriteria penerimaan:**

- LeaveRequestForm menerima prop `employees` dari LeaveWorkspace.
- Daftar karyawan yang dimuat di LeaveWorkspace berhasil dioper ke form pengajuan cuti.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S10. Uji percabangan alur pengajuan cuti mendadak dan tidak mendadak

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Perbarui unit test pengajuan cuti di application service untuk memverifikasi pencatatan event dan kondisi percabangan ketika pengajuan cuti ditandai mendadak (Mendadak) vs normal (Tidak).

**Alasan:** Memenuhi checklist test.branches untuk keputusan gateway GW-LV-MENDADAK pada C1 dan C2.

```go
func TestSubmitBranchesEmergencyAndRegular(t *testing.T) {
	cases := []struct {
		name        string
		isEmergency bool
		emergencyReason string
		backupID    string
	}{
		{"regular leave", false, "", ""},
		{"emergency leave", true, "Keluarga sakit mendadak", "e-dimas"},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			store := leavetest.NewStore()
			svc := service(store)
			in := SubmitInput{
				StartDate:       "2026-11-17",
				EndDate:         "2026-11-19",
				Reason:          "Acara keluarga",
				IsEmergency:     tc.isEmergency,
				EmergencyReason: tc.emergencyReason,
				BackupID:        tc.backupID,
			}
			got, err := svc.Submit(context.Background(), "e-rina", in)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.IsEmergency != tc.isEmergency {
				t.Fatalf("want isEmergency %v, got %v", tc.isEmergency, got.IsEmergency)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti dengan IsEmergency: false diproses sebagai jalur reguler tanpa eror
- Pengajuan cuti dengan IsEmergency: true mencatat flag mendadak dan atribut terkait dengan benar

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S11. Uji validasi alasan cuti mendadak pada application service

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Tambahkan unit test di service_test.go untuk memastikan validasi alasan cuti mendadak: wajib diisi dan maksimal 300 karakter jika opsi cuti mendadak dipilih.

**Alasan:** Memenuhi checklist test.flow untuk C3 (aktivitas 'Tulis alasan cuti mendadak') sesuai aturan batas 300 karakter.

```go
func TestSubmitValidationForEmergencyReason(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	longReason := strings.Repeat("a", 301)

	_, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara", IsEmergency: true, EmergencyReason: "", BackupID: "e-dimas",
	})
	if !errors.Is(err, ErrEmergencyReasonRequired) {
		t.Fatalf("want ErrEmergencyReasonRequired, got %v", err)
	}

	_, err = svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara", IsEmergency: true, EmergencyReason: longReason, BackupID: "e-dimas",
	})
	if !errors.Is(err, ErrEmergencyReasonTooLong) {
		t.Fatalf("want ErrEmergencyReasonTooLong, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Permintaan ditolak dengan ErrEmergencyReasonRequired saat IsEmergency bernilai true namun EmergencyReason kosong
- Permintaan ditolak dengan ErrEmergencyReasonTooLong saat panjang EmergencyReason melebihi 300 karakter

**Bukti:**

- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S12. Uji komponen LeaveRequestForm untuk input cuti mendadak, alasan 300 karakter, dan rekan cadangan

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Tambahkan pengujian UI pada leave-request-form.test.tsx untuk memverifikasi penampilan serta pengiriman field alasan cuti mendadak (C3) dan penunjukan rekan cadangan (C4), termasuk batas 300 karakter dan payload yang dikirim ke API.

**Alasan:** Memenuhi checklist test.ui untuk aktivitas C3 dan C4, memastikan tampilan form bereaksi terhadap opsi mendadak dan meneruskan field emergencyReason serta backupId ke API.

```tsx
it("renders emergency reason and backup fields and submits them to api", async () => {
  const user = userEvent.setup();
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara keluarga");
  await user.click(screen.getByLabelText(/cuti mendadak/i));

  const emergencyReasonInput = screen.getByLabelText(/alasan mendadak/i);
  const backupSelect = screen.getByLabelText(/rekan cadangan/i);
  expect(emergencyReasonInput).toBeInTheDocument();
  expect(backupSelect).toBeInTheDocument();

  await user.type(emergencyReasonInput, "Keluarga sakit");
  await user.selectOptions(backupSelect, "e-dimas");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    isEmergency: true,
    emergencyReason: "Keluarga sakit",
    backupId: "e-dimas",
  }));
});

it("validates emergency reason 300 characters limit", async () => {
  const user = userEvent.setup();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);
  await user.click(screen.getByLabelText(/cuti mendadak/i));
  await user.type(screen.getByLabelText(/alasan mendadak/i), "a".repeat(301));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(screen.getByRole("alert")).toHaveTextContent(/paling banyak 300 karakter/i);
});
```

**Kriteria penerimaan:**

- Field input alasan mendadak dan rekan cadangan muncul saat opsi cuti mendadak diaktifkan
- Form menolak pengiriman dan menampilkan pesan validasi jika alasan mendadak melebihi 300 karakter
- Fungsi submitLeaveRequest dipanggil dengan data isEmergency, emergencyReason, dan backupId yang sesuai

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S13. Uji penunjukan rekan cadangan dan validasi bukan pemohon via HTTP handler

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Perbarui handler_test.go untuk menguji pengiriman payload penunjukan rekan cadangan (backup employee) dan penolakan HTTP 422 saat pemohon menunjuk dirinya sendiri sebagai rekan cadangan.

**Alasan:** Memenuhi checklist test.flow untuk C4 (aktivitas 'Tunjuk rekan cadangan') sesuai kontrak bisnis 'Rekan cadangan adalah karyawan lain, bukan pemohon'.

```go
func TestSubmitWithBackupEmployee(t *testing.T) {
	h := server(leavetest.NewStore())

	// Rekan cadangan diri sendiri harus ditolak
	selfBackupPayload := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Emergency","isEmergency":true,"emergencyReason":"Sakit","backupId":"e-rina"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", selfBackupPayload)
	if code != http.StatusUnprocessableEntity || body["code"] != "INVALID_BACKUP" {
		t.Fatalf("want 422 INVALID_BACKUP, got %d %v", code, body)
	}

	// Rekan cadangan karyawan lain harus diterima
	validBackupPayload := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Emergency","isEmergency":true,"emergencyReason":"Sakit","backupId":"e-dimas"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests", "e-rina", validBackupPayload)
	if code != http.StatusCreated {
		t.Fatalf("want 201 Created, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Request POST /api/v1/leave-requests mengembalikan status 422 dan code INVALID_BACKUP jika backupId sama dengan ID pemohon
- Request POST /api/v1/leave-requests mengembalikan status 201 Created saat backupId adalah karyawan lain

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.guard`: ditangani (S1, S3, S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.decision`: ditangani (S8, S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S10)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `state.guard`: ditangani (S1, S3, S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `ui.decision`: ditangani (S8, S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `test.branches`: ditangani (S10)
- `ACTIVITY_ADDED:LV-023` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-023` `style.screen`: tidak berlaku (Gaya tampilan yang ada sudah mencukupi untuk form input teks baru tanpa memerlukan token atau kelas CSS tambahan.)
- `ACTIVITY_ADDED:LV-023` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-023` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-023` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-023` `ui.status_label`: tidak berlaku (Status permintaan cuti tidak bertambah, sehingga label status yang ada tidak perlu diubah.)
- `ACTIVITY_ADDED:LV-023` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-023` `test.ui`: ditangani (S12)
- `ACTIVITY_ADDED:LV-024` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-024` `style.screen`: tidak berlaku (Gaya tata letak yang ada pada leave.css dan globals.css sudah cukup menampung elemen input tambahan tanpa memerlukan kelas baru.)
- `ACTIVITY_ADDED:LV-024` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-024` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-024` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-024` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-024` `ui.status_label`: tidak berlaku (Tidak ada status baru yang ditambahkan ke dalam proses ini.)
- `ACTIVITY_ADDED:LV-024` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-024` `test.ui`: ditangani (S12)

## Asumsi

- Kondisi 'mendadak' ditentukan berdasarkan input dari pengguna pada formulir pengajuan cuti.
- Batas karakter untuk alasan cuti mendadak adalah maksimal 300 karakter sesuai catatan diagram.
- Flag atau parameter mendadak dikirimkan melalui input service submit saat pengajuan cuti.
- Jalur 'Tidak' pada gateway GW-LV-MENDADAK mengarah langsung ke jalur normal tanpa task tambahan.
- Alasan cuti mendadak wajib diisi dan dibatasi maksimal 300 karakter sesuai catatan pada diagram.
- Pengisian alasan cuti mendadak dilakukan dalam alur pengajuan cuti yang sama oleh karyawan.
- Rekan cadangan dipilih dari daftar karyawan aktif yang ada di sistem.
- Validasi bahwa rekan cadangan bukan pemohon itu sendiri dilakukan di level domain/usecase.

## Risiko

- Apakah tugas 'Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan' diisi saat pengajuan awal atau melalui tahapan status draft/pending terpisah sebelum berlanjut ke peninjauan?
- Apakah rekan cadangan wajib diisi untuk semua cuti mendadak atau bersifat opsional jika tidak ada rekan yang tersedia?
- Apakah rekan cadangan harus memiliki departemen atau peran yang sama dengan pemohon cuti?
- Apakah pemohon diizinkan mengubah status cuti mendadak atau rekan cadangan setelah permohonan diajukan?
- Apakah penunjukan rekan cadangan hanya berlaku jika cuti bersifat mendadak atau berlaku juga untuk semua pengajuan cuti regular?
- Apakah penunjukan rekan cadangan wajib dilakukan hanya saat cuti mendadak atau juga opsional pada cuti reguler perlu konfirmasi BPMN.
- Jika data seluruh karyawan berukuran besar, mem-passing seluruh daftar karyawan langsung ke komponen LeaveRequestForm berpotensi membebani performa browser jika tanpa mekanisme pencarian/pagination.

## Temuan reviewer lain

- **medium** (S6, S13): Pada langkah S6 handler memetakan ErrInvalidBackupEmployee ke HTTP 400 Bad Request, namun pada langkah pengujian S13 disebutkan ekspektasi respons HTTP 422 jika pemohon menunjuk dirinya sendiri.
- **medium** (S1, S4, S5, S7, S8): Terdapat ketidakkonsistenan penamaan field antara lapisan database/UI (`is_emergency` / `emergencyReason`) dan lapisan usecase/API (`IsUrgent` / `UrgentReason`). Sebaiknya distandarkan ke satu konvensi penamaan.
- **low** (S1, S4, S8, S11, S12): Batasan panjang teks alasan mendadak maksimal 300 karakter ditentukan dalam rencana langkah, namun perlu dipastikan apakah batas ini merupakan spesifikasi eksplisit dari bisnis.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmit`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 11 calls · 73536 tokens · 76 s
