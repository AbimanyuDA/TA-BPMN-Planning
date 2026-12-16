# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_add_hr_and_preapproval_steps.up.sql

Buat migrasi skema untuk peran HR dan data tahapan sebelum persetujuan atasan

Perbarui constraint role pada tabel employees agar mendukung 'hr', tambahkan kolom pendukung alur cuti panjang (hr_verifier_id, substitute_id) dan alur cuti singkat (notified_teammates, handover_notes) pada leave_requests, serta perbarui check constraint role.

- Migrasi 000003_add_hr_and_preapproval_steps.up.sql berhasil dijalankan pada database postgres tanpa error syntax
- Penyisipan karyawan dengan role 'hr' berhasil
- Check constraint check_substitute_not_requester menolak jika substitute_id sama dengan employee_id

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hr'));

ALTER TABLE leave_requests
    ADD COLUMN hr_verified_by TEXT REFERENCES employees (id),
    ADD COLUMN hr_verified_at TIMESTAMPTZ,
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN notified_team BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN handover_completed BOOLEAN NOT NULL DEFAULT FALSE,
    ADD CONSTRAINT check_substitute_not_requester CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_add_hr_and_preapproval_steps.down.sql

Buat migrasi rollback untuk penambahan peran HR dan field pre-approval

Hapus kolom-kolom baru pada tabel leave_requests dan kembalikan constraint role employees ke ('employee', 'manager').

- Migrasi down berhasil dieksekusi dan mengembalikan skema leave_requests dan employees ke kondisi sebelum migrasi 000003

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_substitute_not_requester,
    DROP COLUMN IF EXISTS hr_verified_by,
    DROP COLUMN IF EXISTS hr_verified_at,
    DROP COLUMN IF EXISTS substitute_id,
    DROP COLUMN IF EXISTS notified_team,
    DROP COLUMN IF EXISTS handover_completed;

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · scan

Perbarui fungsi scan dan query adapter PostgreSQL

Sesuaikan pemindaian (Scan) dan kueri terkait LeaveRequest pada adapter PostgreSQL agar menyertakan kolom verifikasi HR, pengganti tugas, serta status notifikasi/handover.

- Fungsi scan dapat memindai seluruh kolom dari tabel leave_requests termasuk kolom baru tanpa error mismatch column count

```go
func scan(row pgx.Row) (domain.LeaveRequest, error) {
	var r domain.LeaveRequest
	err := row.Scan(&r.ID, &r.EmployeeID, &r.EmployeeName, &r.StartDate, &r.EndDate, &r.Days, &r.Reason,
		&r.Status, &r.ReviewerID, &r.ReviewNote, &r.CreatedAt, &r.DecidedAt,
		&r.HRVerifiedBy, &r.HRVerifiedAt, &r.SubstituteID, &r.NotifiedTeam, &r.HandoverCompleted)
	return r, err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · Role

Tambahkan peran HRD dan konstanta trace BPMN baru pada domain model

Perbarui definisi konstanta Role dengan menambahkan RoleHRD ('hrd') sesuai lane LANE-LV-HR dan catatan NOTE-LV-015. Tambahkan juga konstanta trace BPMN untuk task LV-015 (TraceHRVerify), LV-016 (TraceAssignSubstitute), LV-017 (TraceNotifyTeam), dan LV-018 (TraceHandoverWork).

- Konstanta RoleHRD bernilai 'hrd' tersedia di domain leave_request.
- Konstanta TraceHRVerify, TraceAssignSubstitute, TraceNotifyTeam, TraceHandoverWork sesuai dengan ID flow node BPMN.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit            = "LV-001"
	TraceApprove           = "LV-003"
	TraceReject            = "LV-004"
	TraceHRVerify          = "LV-015"
	TraceAssignSubstitute  = "LV-016"
	TraceNotifyTeam        = "LV-017"
	TraceHandoverWork      = "LV-018"
)
```

## S5 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · AssignSubstitute

Tambahkan fungsi validasi penunjukan pengganti tugas (LV-016)

Implementasikan fungsi domain untuk task LV-016 yang memvalidasi bahwa karyawan pengganti bukan pemohon cuti itu sendiri sebagaimana ditentukan pada NOTE-LV-016.

- Fungsi ValidateSubstitute mengembalikan error jika ID pengganti sama dengan ID pemohon.
- Fungsi ValidateSubstitute sukses jika substituteID berbeda dari employeeID.

```go
var ErrSelfSubstitute = errors.New("pengganti tugas tidak boleh pemohon cuti")

func ValidateSubstitute(employeeID, substituteID string) error {
	if strings.TrimSpace(substituteID) == "" {
		return errors.New("pengganti tugas wajib diisi")
	}
	if employeeID == substituteID {
		return ErrSelfSubstitute
	}
	return nil
}
```

## S6 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui Service untuk mendukung alur verifikasi cuti panjang dan penunjukan pengganti

Tambahkan method pada Service untuk menangani verifikasi HR (LV-015) yang memeriksa peran HRD, serta penunjukan pengganti (LV-016) yang memeriksa validitas pengganti tugas.

- VerifyHR hanya dapat dijalankan oleh user dengan RoleHRD.
- AssignSubstitute menolak penunjukan jika pengganti sama dengan pemohon cuti.

```go
func (s Service) VerifyHR(ctx context.Context, actorID string, leaveID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	if actor.Role != domain.RoleHRD {
		return domain.ErrForbidden
	}
	// Simpan status/trace verifikasi HRD (LV-015)
	return nil
}

func (s Service) AssignSubstitute(ctx context.Context, actorID string, leaveID, substituteID string) error {
	req, err := s.Store.Get(ctx, leaveID)
	if err != nil {
		return err
	}
	if err := domain.ValidateSubstitute(req.EmployeeID, substituteID); err != nil {
		return err
	}
	// Simpan penunjukan pengganti (LV-016)
	return nil
}
```

## S7 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Register

Daftarkan endpoint HTTP untuk verifikasi HRD dan penunjukan pengganti

Tambahkan route dan handler POST /api/v1/leave-requests/{id}/verify-hr (LV-015) dan POST /api/v1/leave-requests/{id}/substitute (LV-016) pada Handler.

- Endpoint POST /api/v1/leave-requests/{id}/verify-hr terdaftar dan mengembalikan status 200/204 saat sukses.
- Endpoint POST /api/v1/leave-requests/{id}/substitute terdaftar dan memvalidasi payload pengganti.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hr", h.verifyHR)     // LV-015
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.substitute) // LV-016
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}
```

## S8 [api] MODIFY frontend/lib/api.ts

Perbarui client API frontend untuk mendukung endpoint baru

Tambahkan fungsi helper API pada frontend untuk memanggil endpoint verifikasi HRD (LV-015) dan penunjukan pengganti tugas (LV-016).

- Fungsi verifyHRLeaveRequest dan assignSubstitute tersedia dan mengirimkan request POST ke URL yang tepat.

```ts
export async function verifyHRLeaveRequest(id: string): Promise<void> {
  return request(`/api/v1/leave-requests/${id}/verify-hr`, {
    method: 'POST',
  });
}

export async function assignSubstitute(id: string, substituteId: string): Promise<void> {
  return request(`/api/v1/leave-requests/${id}/substitute`, {
    method: 'POST',
    body: JSON.stringify({ substitute_id: substituteId }),
  });
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Perbarui formulir pengajuan cuti dengan opsi kondisi rekan terdampak dan pekerjaan berjalan

Menambahkan state dan input checkbox untuk 'rekan_terdampak' (LV-017) dan 'pekerjaan_berjalan' (LV-018) pada LeaveRequestForm saat durasi cuti <= 5 hari, serta mengirimkannya pada submitLeaveRequest.

- Checkbox untuk rekan terdampak dan pekerjaan berjalan muncul pada formulir pengajuan.
- Payload pengajuan cuti menyertakan nilai boolean rekanTerdampak dan pekerjaanBerjalan saat dikirim.

```tsx
const [rekanTerdampak, setRekanTerdampak] = useState(false);
const [pekerjaanBerjalan, setPekerjaanBerjalan] = useState(false);

// di dalam submit:
const created = await submitLeaveRequest(actorId, {
  startDate,
  endDate,
  reason,
  rekanTerdampak,
  pekerjaanBerjalan
});

// elemen JSX di dalam form:
<div className="leave-form__checkboxes">
  <label className="leave-checkbox">
    <input type="checkbox" checked={rekanTerdampak} onChange={(e) => setRekanTerdampak(e.target.checked)} />
    Kabari rekan satu tim terdampak
  </label>
  <label className="leave-checkbox">
    <input type="checkbox" checked={pekerjaanBerjalan} onChange={(e) => setPekerjaanBerjalan(e.target.checked)} />
    Titipkan pekerjaan berjalan ke rekan
  </label>
</div>
```

## S10 [ui] CREATE frontend/features/leave/leave-hr-panel.tsx · LeaveHRPanel

Buat komponen panel verifikasi HRD

Membuat komponen antarmuka pengguna untuk tugas verifikasi HRD (LV-015) yang menampilkan daftar permintaan cuti > 5 hari yang menunggu verifikasi HRD.

- Komponen merender daftar pengajuan cuti yang memerlukan verifikasi HRD.
- Terdapat tombol verifikasi untuk memproses permintaan terkait.

```tsx
export function LeaveHRPanel({ actorId, requests, onVerified }: LeaveHRPanelProps) {
  const pending = requests.filter((r) => r.status === "PENDING_HR");
  return (
    <section className="leave-card" aria-labelledby="leave-hr-title">
      <h2 id="leave-hr-title">Verifikasi HRD</h2>
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((r) => (
            <li key={r.id} className="leave-review__item">
              <p className="leave-review__who">{r.employeeName} · {r.days} hari</p>
              <p className="leave-muted">{r.startDate} - {r.endDate}</p>
              <button type="button" className="leave-button" onClick={() => onVerified(r.id)}>
                Verifikasi Permintaan
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S11 [ui] CREATE frontend/features/leave/leave-delegate-panel.tsx · LeaveDelegatePanel

Buat komponen penunjukan pengganti tugas oleh atasan

Membuat komponen antarmuka pengguna untuk tugas LV-016 'Tunjuk pengganti tugas' yang dilakukan atasan untuk permintaan cuti panjang (> 5 hari).

- Komponen menampilkan daftar pengajuan cuti yang membutuhkan penunjukan pengganti tugas.
- Atasan dapat memilih karyawan pengganti tugas (bukan pemohon) dan menyimpan penunjukan.

```tsx
export function LeaveDelegatePanel({ actorId, requests, onAssigned }: LeaveDelegatePanelProps) {
  const needingSubstitute = requests.filter((r) => r.status === "PENDING_SUBSTITUTE");
  return (
    <section className="leave-card" aria-labelledby="leave-delegate-title">
      <h2 id="leave-delegate-title">Tunjuk Pengganti Tugas</h2>
      {needingSubstitute.length === 0 ? (
        <p className="leave-muted">Tidak ada delegasi yang diperlukan.</p>
      ) : (
        <ul className="leave-review">
          {needingSubstitute.map((r) => (
            <SubstituteItem key={r.id} request={r} actorId={actorId} onAssigned={onAssigned} />
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S12 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan CSS untuk kontrol checkbox dan formulir delegasi

Menambahkan styling CSS untuk .leave-form__checkboxes, .leave-checkbox, dan tombol aksi tambahan pada panel HRD dan delegasi tugas.

- Checkbox tertata rapi di dalam kartu formulir cuti.
- Tombol verifikasi dan penunjukan pengganti tugas memiliki gaya yang konsisten dengan tema yang ada.

```css
.leave-form__checkboxes {
  display: grid;
  gap: 8px;
  margin-top: 8px;
}

.leave-checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  cursor: pointer;
}

.leave-button {
  align-self: start;
  padding: 6px 12px;
  border-radius: 6px;
  font-size: 0.875rem;
  cursor: pointer;
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestBranchingOrRoles

Tambah unit test validasi aturan cuti panjang dan penunjukan pengganti tugas

Menambahkan pengujian domain untuk memastikan aturan terkait penunjukan pengganti tugas (LV-016: pengganti adalah karyawan lain, bukan pemohon) dan peran verifikasi HRD (LV-015: pengguna dengan peran HRD) serta percabangan lama cuti > 5 hari.

- Test gagal jika pemohon ditunjuk sebagai pengganti dirinya sendiri sesuai NOTE-LV-016.
- Test berhasil jika pengganti ditunjuk adalah karyawan lain.

```go
func TestAssignSubstituteCannotBeRequester(t *testing.T) {
	req := pending
	// Pengganti tidak boleh merupakan pemohon sendiri (NOTE-LV-016)
	_, err := AssignSubstitute(req, rina, rina.ID)
	if !errors.Is(err, ErrInvalidSubstitute) {
		t.Fatalf("want ErrInvalidSubstitute, got %v", err)
	}
	got, err := AssignSubstitute(req, budi, "e-other")
	if err != nil || got.SubstituteID != "e-other" {
		t.Fatalf("unexpected assign substitute: %+v, %v", got, err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitRoutingLongAndShortLeave

Tambah unit test alur cuti panjang (> 5 hari) dan cuti singkat pada application service

Menambahkan skenario pengetesan pada service layer untuk memastikan permintaan dengan durasi lebih dari 5 hari mengalirkan status/tahap verifikasi HRD dan penunjukan pengganti, sedangkan durasi <= 5 hari mengalirkan tugas koordinasi rekan.

- Pengajuan dengan durasi > 5 hari diproses dengan kalkulasi hari yang benar.
- Event log atau status mencatat rute yang sesuai dengan durasi pengajuan cuti.

```go
func TestSubmitLongLeaveRoutesToVerificationAndSubstitute(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// 6 hari cuti (> 5 hari)
	got, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-10", EndDate: "2026-11-15", Reason: "Cuti panjang",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days <= 5 {
		t.Fatalf("expected days > 5, got %d", got.Days)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("unexpected status: %v", got.Status)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestHRVerificationAndSubstituteEndpoints

Tambah integration test endpoint verifikasi HRD dan penunjukan pengganti tugas

Menguji endpoint API untuk tindakan verifikasi oleh HRD (LV-015) yang hanya boleh diakses oleh pengguna HRD, dan penunjukan pengganti tugas (LV-016) sebelum masuk ke persetujuan atasan (LV-002).

- Endpoint verifikasi HRD mengembalikan status 403 saat diakses oleh peran non-HRD.
- Endpoint verifikasi HRD berhasil saat diakses oleh peran HRD.

```go
func TestHRVerificationRequiresHRRole(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	// Submit pengajuan > 5 hari
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", longLeavePayload)
	if code != http.StatusCreated { t.Fatalf("submit failed: %d", code) }
	id := body["data"].(map[string]any)["id"].(string)

	// Non-HR mencoba verifikasi HRD
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-budi", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 Forbidden for non-HR, got %d", code)
	}
}
```

## S16 [test] CREATE frontend/features/leave/leave-substitute-picker.test.tsx · LeaveSubstitutePickerTest

Buat unit test komponen penunjukan pengganti tugas karyawan

Menguji form/komponen penunjukan pengganti tugas (LV-016) agar memvalidasi bahwa pemohon tidak dapat memilih dirinya sendiri sebagai pengganti, serta memanggil fungsi callback saat submit berhasil.

- Komponen menampilkan peringatan validasi ketika ID pemohon dipilih sebagai pengganti.
- Callback onSelect dipanggil ketika karyawan lain yang valid dipilih.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { LeaveSubstitutePicker } from "./leave-substitute-picker";

describe("LeaveSubstitutePicker", () => {
  it("prevents selecting the requester as substitute", async () => {
    const onSelect = vi.fn();
    render(<LeaveSubstitutePicker requesterId="e-rina" onSelect={onSelect} />);
    
    const input = screen.getByLabelText("Pilih Pengganti");
    await userEvent.type(input, "e-rina");
    await userEvent.click(screen.getByRole("button", { name: "Simpan" }));
    
    expect(screen.getByRole("alert")).toHaveTextContent("Pengganti adalah karyawan lain, bukan pemohon.");
    expect(onSelect).not.toHaveBeenCalled();
  });
});
```

## Risiko

- BPMN mendefinisikan inclusive gateway GW-LV-SINGKAT-SPLIT dengan kondisi rekan_terdampak dan pekerjaan_berjalan, namun belum merinci struktur penyimpanan khusus untuk data dampak dan serah terima pekerjaan selain boolean flag / field dasar.
- Apakah task LV-017 (Kabari rekan satu tim) dan LV-018 (Titipkan pekerjaan ke rekan) memerlukan input interaktif dari pengguna atau sekadar notifikasi sistem otomatis? BPMN memodelkannya sebagai userTask dengan inclusive gateway namun tidak merinci payload yang dibutuhkan.
- Bagaimana kondisi join pada GW-LV-PANJANG-JOIN dan GW-LV-SINGKAT-JOIN dipantau sebelum atasan dapat melakukan review (LV-002)? Apakah diperlukan status perantara baru pada state machine permintaan cuti?
- Apakah tugas LV-017 (Kabari rekan satu tim) dan LV-018 (Titipkan pekerjaan ke rekan) memerlukan layar konfirmasi interaktif tersendiri bagi pemohon setelah pengajuan dikirim, atau cukup diinisiasi melalui input checklist saat pengajuan cuti awal?
- Apakah verifikasi HRD (LV-015) memiliki opsi tolak langsung di tingkat HRD sebelum mencapai atasan (LV-002), mengingat BPMN langsung mengalirkan hasil join paralel ke peninjauan at?
- Apakah kondisi inclusive gateway GW-LV-SINGKAT-SPLIT ('rekan_terdampak' dan 'pekerjaan_berjalan') diinput oleh pemohon saat submit atau ditentukan secara otomatis oleh sistem belum didefinisikan secara eksplisit dalam BPMN.
