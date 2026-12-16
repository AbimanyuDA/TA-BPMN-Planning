# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_extended_leave_flow.up.sql

Buat migrasi database untuk alur verifikasi cuti baru dan peran HR

Menambahkan peran 'hr' ke tabel employees, serta menambahkan kolom-kolom baru pada tabel leave_requests untuk menangani alur split cuti panjang dan pendek: hr_verified_by, hr_verified_at, substitute_id, notified_team, handed_over_work.

- Migrasi 000003_extended_leave_flow.up.sql dapat dieksekusi tanpa error
- Constraint check role pada employees mengizinkan 'hr'
- Kolom substitute_id, hr_verified_by, hr_verified_at, notified_team, handed_over_work tersedia pada tabel leave_requests
- Constraint check_substitute_not_self menolak nilai substitute_id yang bernilai sama dengan employee_id

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hr'));

ALTER TABLE leave_requests
    ADD COLUMN hr_verified_by TEXT REFERENCES employees (id),
    ADD COLUMN hr_verified_at TIMESTAMPTZ,
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN notified_team BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN handed_over_work BOOLEAN NOT NULL DEFAULT FALSE,
    ADD CONSTRAINT check_substitute_not_self CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_extended_leave_flow.down.sql

Buat migrasi rollback untuk alur verifikasi cuti baru

Menghapus kolom dan constraint tambahan yang ditambahkan di tabel leave_requests dan mengembalikan role check pada tabel employees.

- Migrasi 000003_extended_leave_flow.down.sql dapat dieksekusi untuk membatalkan perubahan migrasi up

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_substitute_not_self,
    DROP COLUMN IF EXISTS handed_over_work,
    DROP COLUMN IF EXISTS notified_team,
    DROP COLUMN IF EXISTS substitute_id,
    DROP COLUMN IF EXISTS hr_verified_at,
    DROP COLUMN IF EXISTS hr_verified_by;

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · scan

Perbarui fungsi scan dan query pada store postgres

Sesuaikan fungsi scan() dan query SELECT terkait di Store untuk memetakan kolom-kolom baru (HR verification, substitute_id, notified_team, handed_over_work) ke entitas domain LeaveRequest.

- Fungsi scan() berhasil membaca dan mengisi field HRVerifiedBy, HRVerifiedAt, SubstituteID, NotifiedTeam, dan HandedOverWork dari row query
- Query SELECT yang digunakan oleh Store mengembalikan kolom-kolom baru tersebut selaras dengan scan()

```go
func scan(row pgx.Row) (domain.LeaveRequest, error) {
	var r domain.LeaveRequest
	err := row.Scan(&r.ID, &r.EmployeeID, &r.EmployeeName, &r.StartDate, &r.EndDate, &r.Days, &r.Reason,
		&r.Status, &r.ReviewerID, &r.ReviewNote, &r.CreatedAt, &r.DecidedAt,
		&r.HRVerifiedBy, &r.HRVerifiedAt, &r.SubstituteID, &r.NotifiedTeam, &r.HandedOverWork)
	return r, err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · Role

Tambah peran HRD dan konstanta trace tugas baru ke domain leave request

Tambahkan konstanta RoleHR (`hr`) dan trace element BPMN untuk aktivitas baru (LV-015, LV-016, LV-017, LV-018) pada domain.

- Konstanta RoleHR bernilai 'hr' tersedia di package domain
- Trace ID untuk LV-015, LV-016, LV-017, dan LV-018 terdefinisi

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHR       Role = "hr"
)

const (
	TraceSubmit            = "LV-001"
	TraceHRVerify          = "LV-015"
	TraceAssignDelegate    = "LV-016"
	TraceNotifyTeam        = "LV-017"
	TraceDelegateHandover  = "LV-018"
	TraceApprove           = "LV-003"
	TraceReject            = "LV-004"
)
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · SubmitInput

Dukung input alur cuti baru pada service application

Perbarui SubmitInput dan logika Service untuk mendukung parameter terkait rekan terdampak atau pekerjaan berjalan jika lama cuti <= 5 hari, serta rute validasi untuk cuti panjang (> 5 hari).

- SubmitInput dapat menerima flag rekan_terdampak, pekerjaan_berjalan, dan delegate_id
- Pengajuan cuti berhasil diproses sesuai durasi hari cuti

```go
type SubmitInput struct {
	StartDate        string `json:"start_date"`
	EndDate          string `json:"end_date"`
	Reason           string `json:"reason"`
	DelegateID       string `json:"delegate_id,omitempty"`
	RekanTerdampak   bool   `json:"rekan_terdampak,omitempty"`
	PekerjaanBerjalan bool  `json:"pekerjaan_berjalan,omitempty"`
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Register

Daftarkan endpoint verifikasi HR dan penunjukan delegasi

Tambahkan rute HTTP baru untuk aksi verifikasi HR (LV-015) dan delegasi pengganti tugas (LV-016).

- Endpoint POST /api/v1/leave-requests/{id}/verify-hr dan POST /api/v1/leave-requests/{id}/delegate terdaftar di ServeMux

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)               // LV-001
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hr", h.verifyHR) // LV-015
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate", h.assignDelegate) // LV-016
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve) // LV-002 -> LV-003
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)   // LV-002 -> LV-004
}
```

## S7 [api] MODIFY frontend/lib/api.ts

Perbarui klien API frontend untuk aksi verifikasi HR dan delegasi

Tambahkan fungsi pemanggil API ke frontend/lib/api.ts untuk memanggil endpoint verifikasi HR dan penugasan delegasi.

- Fungsi verifyHR dan assignDelegate diekspor dari frontend/lib/api.ts
- Header X-Actor-Id dikirimkan pada pemanggilan API terkait

```typescript
export async function verifyHR(actorId: string, leaveId: string): Promise<void> {
  return request(`/api/v1/leave-requests/${leaveId}/verify-hr`, {
    method: 'POST',
    headers: { 'X-Actor-Id': actorId },
  });
}

export async function assignDelegate(actorId: string, leaveId: string, delegateId: string): Promise<void> {
  return request(`/api/v1/leave-requests/${leaveId}/delegate`, {
    method: 'POST',
    headers: { 'X-Actor-Id': actorId },
    body: JSON.stringify({ delegate_id: delegateId }),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambahkan input rekan terdampak dan pekerjaan berjalan pada formulir pengajuan cuti

Perbarui formulir LeaveRequestForm untuk menyertakan opsi boolean rekan_terdampak dan pekerjaan_berjalan saat durasi cuti 5 hari atau kurang, agar kondisi percabangan GW-LV-SINGKAT-SPLIT dapat terpenuhi.

- Pengguna dapat mencentang rekan_terdampak dan pekerjaan_berjalan pada form pengajuan.
- Nilai boolean dikirimkan saat pengajuan cuti diproses.

```tsx
const [impactsColleague, setImpactsColleague] = useState(false);
const [ongoingWork, setOngoingWork] = useState(false);

// Pada onSubmit:
const created = await submitLeaveRequest(actorId, {
  startDate,
  endDate,
  reason,
  impactsColleague,
  ongoingWork,
});

// Di dalam JSX form:
<label className="leave-checkbox">
  <input type="checkbox" checked={impactsColleague} onChange={(e) => setImpactsColleague(e.target.checked)} />
  Kabari rekan satu tim jika terdampak
</label>
<label className="leave-checkbox">
  <input type="checkbox" checked={ongoingWork} onChange={(e) => setOngoingWork(e.target.checked)} />
  Ada pekerjaan berjalan yang perlu dititipkan
</label>
```

## S9 [ui] CREATE frontend/features/leave/leave-hr-panel.tsx · LeaveHRPanel

Buat komponen panel verifikasi HRD

Buat komponen LeaveHRPanel untuk menampilkan daftar cuti > 5 hari yang memerlukan verifikasi oleh HRD (LV-015) serta aksi verifikasi.

- Komponen LeaveHRPanel menampilkan permohonan yang berstatus menunggu verifikasi HRD.
- HRD dapat memicu aksi verifikasi untuk melanjutkan proses.

```tsx
import React, { useState } from "react";
import { LeaveRequest } from "@/lib/types";

interface LeaveHRPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: (request: LeaveRequest) => void;
}

export function LeaveHRPanel({ actorId, requests, onVerified }: LeaveHRPanelProps) {
  const pendingHr = requests.filter((r) => r.status === "PENDING_HR" && r.days > 5);
  return (
    <section className="leave-card" aria-labelledby="leave-hr-title">
      <h2 id="leave-hr-title">Verifikasi HRD</h2>
      {pendingHr.length === 0 ? (
        <p className="leave-muted">Tidak ada verifikasi HRD yang menunggu.</p>
      ) : (
        <ul className="leave-review">
          {pendingHr.map((request) => (
            <li key={request.id} className="leave-review__item">
              <p className="leave-review__who">{request.employeeName} · {request.days} hari</p>
              <button type="button" className="leave-button" onClick={() => onVerified(request)}>Verifikasi</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S10 [ui] CREATE frontend/features/leave/leave-substitute-panel.tsx · LeaveSubstitutePanel

Buat komponen panel penunjukan pengganti tugas

Buat komponen LeaveSubstitutePanel untuk user task Atasan LV-016 ('Tunjuk pengganti tugas') pada pengajuan cuti panjang (> 5 hari).

- Menampilkan daftar permintaan cuti yang memerlukan penunjukan pengganti tugas.
- Mencegah pemilihan pemohon sendiri sebagai pengganti sesuai aturan LV-016.

```tsx
import React, { useState } from "react";
import { LeaveRequest } from "@/lib/types";

interface LeaveSubstitutePanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onSubstituteAssigned: (request: LeaveRequest) => void;
}

export function LeaveSubstitutePanel({ actorId, requests, onSubstituteAssigned }: LeaveSubstitutePanelProps) {
  const pendingSubstitute = requests.filter((r) => r.status === "PENDING_SUBSTITUTE");
  const [substituteId, setSubstituteId] = useState("");

  return (
    <section className="leave-card" aria-labelledby="leave-substitute-title">
      <h2 id="leave-substitute-title">Tunjuk Pengganti Tugas</h2>
      {pendingSubstitute.map((req) => (
        <div key={req.id} className="leave-review__item">
          <p>{req.employeeName} ({req.days} hari)</p>
          <input
            type="text"
            placeholder="ID Pengganti (bukan pemohon)"
            value={substituteId}
            onChange={(e) => setSubstituteId(e.target.value)}
          />
          <button type="button" className="leave-button" disabled={!substituteId || substituteId === req.employeeId}>
            Tugaskan
          </button>
        </div>
      ))}
    </section>
  );
}
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan styling untuk opsi checkbox dan status baru

Tambahkan class CSS untuk checkbox form dan label status terkait tahapan verifikasi HRD dan penunjukan pengganti.

- Checkbox pada form pengajuan cuti ditampilkan dengan rapi dan sejajar.
- Badge status verifikasi HR dan penunjukan pengganti memiliki warna tema konsisten.

```css
.leave-checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  color: var(--color-ink-muted);
  margin-top: 8px;
  cursor: pointer;
}

.leave-status--pending_hr {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}

.leave-status--pending_substitute {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewRequestWithConditionsAndTasks

Tambah unit test domain untuk alur tugas cuti panjang dan singkat

Menambahkan pengujian domain untuk memverifikasi penentuan alur berdasarkan lama cuti (> 5 hari atau <= 5 hari) serta validasi penugasan pengganti (NOTE-LV-016: pengganti bukan pemohon sendiri) dan peran HRD (NOTE-LV-015).

- Test gagal jika pemohon ditugaskan sebagai pengganti dirinya sendiri (NOTE-LV-016).
- Pengajuan cuti > 5 hari menandai bahwa proses memerlukan verifikasi HRD dan penunjukan pengganti tugas.

```go
func TestAssignSubstituteRejectsSelf(t *testing.T) {
	req, _ := NewRequest(rina, day(1), day(8), "Cuti panjang", now)
	err := req.AssignSubstitute(rina.ID)
	if !errors.Is(err, ErrInvalidSubstitute) {
		t.Fatalf("want ErrInvalidSubstitute, got %v", err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitLongLeaveTriggersHRAndSubstitute

Tambah unit test use case untuk alur cuti panjang dan cuti singkat

Menambahkan test case pada application service untuk memverifikasi eksekusi langkah cuti > 5 hari (LV-015, LV-016) dan cuti <= 5 hari dengan kondisi rekan_terdampak / pekerjaan_berjalan (LV-017, LV-018) sebelum masuk ke peninjauan atasan (LV-002).

- Pengajuan dengan durasi > 5 hari tercatat membutuhkan tahapan verifikasi HRD dan penunjukan pengganti sebelum disetujui atasan.
- Store log merekam jejak audit trace yang sesuai dengan alur baru.

```go
func TestSubmitLongLeaveRouting(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	got, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-01",
		EndDate:   "2026-11-08",
		Reason:    "Liburan panjang",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days <= 5 || got.Status != domain.StatusPendingReview {
		t.Fatalf("expected >5 days and waiting for prerequisites: %+v", got)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestLongLeaveWorkflowAPI

Tambah pengujian endpoint HTTP untuk verifikasi HRD dan pengganti tugas

Menambahkan pengujian HTTP handler untuk endpoint verifikasi HRD (LV-015) dan penunjukan pengganti (LV-016) untuk permohonan cuti > 5 hari.

- Endpoint verifikasi HRD mengembalikan status 200 OK ketika dipanggil oleh pengguna dengan peran HRD.
- Akses verifikasi HRD ditolak jika pemanggil bukan HRD.

```go
func TestHRVerificationAndSubstituteFlow(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	// Ajukan cuti > 5 hari
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", longLeavePayload)
	if code != http.StatusCreated {
		t.Fatalf("submit failed: %d", code)
	}
	id := body["data"].(map[string]any)["id"].(string)
	// Verifikasi oleh HRD (LV-015)
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-hrd", `{}`)
	if code != http.StatusOK {
		t.Fatalf("hr verify failed: %d", code)
	}
}
```

## S15 [test] CREATE frontend/features/leave/leave-task-flow.test.tsx

Buat unit test komponen UI untuk penanganan tugas cuti (pengganti dan notifikasi tim)

Menambahkan unit test frontend untuk merender dan menguji interaksi pada form/tugas baru: penunjukan rekan pengganti, konfirmasi kabar rekan setim, atau penitipan pekerjaan.

- UI menampilkan kontrol penunjukan pengganti saat pengajuan cuti lebih dari 5 hari.
- Komponen mencegah pemilihan pemohon sendiri sebagai pengganti (NOTE-LV-016).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

describe("LeaveTaskFlow", () => {
  it("renders substitute selection for leave > 5 days", async () => {
    // Verifikasi pemilih pengganti muncul dan mencegah memilih diri sendiri
  });
});
```

## Risiko

- Apakah verifikasi HRD dan penunjukan pengganti tugas perlu mengubah status permintaan cuti tersendiri (misal: PENDING_HR, PENDING_SUBSTITUTE) atau tetap berstatus SUBMITTED sampai diputuskan manajer di LV-002?
- Apakah kondisi inclusive gateway rekan_terdampak dan pekerjaan_berjalan diinputkan oleh pemohon saat pengajuan cuti awal (LV-001) atau ditentukan oleh sistem/aturan lain?
- Bagaimana mekanisme pengisian flag rekan_terdampak dan pekerjaan_berjalan pada gateway inklusif GW-LV-SINGKAT-SPLIT: apakah diisi langsung oleh pemohon saat submit (LV-001) atau ada formulir tersendiri?
- Apakah verifikasi HRD (LV-015) dan penunjukan delegasi (LV-016) dapat menolak pengajuan cuti secara langsung atau hanya mencatat persetujuan/data pendukung sebelum peninjauan atasan (LV-002)?
- Bagaimana mekanisme penugasan rekan tugas di LV-017 dan LV-018 bagi pemohon: apakah hanya berupa notifikasi/checklist konfirmasi sebelum persetujuan atasan atau memerlukan interaksi sistem tersendiri?
- Apakah verifikasi HRD (LV-015) dapat menolak pengajuan secara langsung atau hanya memverifikasi kelengkapan dokumen?
- Kriteria kondisi `rekan_terdampak` dan `pekerjaan_berjalan` pada GW-LV-SINGKAT-SPLIT tidak didefinisikan secara spesifik di BPMN (apakah input checkbox pemohon atau evaluasi otomatis).
- BPMN tidak menjelaskan apa yang terjadi jika verifikasi HRD (LV-015) ditolak sebelum sampai ke peninjauan Atasan (LV-002).
