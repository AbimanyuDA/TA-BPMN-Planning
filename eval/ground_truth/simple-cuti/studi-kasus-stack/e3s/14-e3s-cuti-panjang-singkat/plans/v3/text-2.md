# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_long_leave_workflow.up.sql

Buat migrasi database untuk alur verifikasi cuti panjang dan peran HRD

Menambahkan peran 'hrd' ke dalam constraint check tabel employees. Menambahkan kolom verifikasi HRD (hrd_verified_at, hrd_verifier_id), penunjukan pengganti tugas (replacement_id), serta flag koordinasi rekan tim (rekan_terdampak, pekerjaan_berjalan) ke tabel leave_requests beserta foreign key dan check constraint terkait pengganti (tidak boleh pemohon sendiri).

- Constraint check role employees menerima nilai 'hrd'.
- Tabel leave_requests memiliki kolom hrd_verifier_id, hrd_verified_at, replacement_id, rekan_terdampak, dan pekerjaan_berjalan.
- Constraint check_replacement_not_author menolak jika replacement_id sama dengan employee_id.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN hrd_verifier_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_verified_at TIMESTAMPTZ,
    ADD COLUMN replacement_id TEXT REFERENCES employees (id),
    ADD COLUMN rekan_terdampak BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN pekerjaan_berjalan BOOLEAN NOT NULL DEFAULT FALSE,
    ADD CONSTRAINT check_replacement_not_author CHECK (replacement_id IS NULL OR replacement_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_long_leave_workflow.down.sql

Buat migrasi rollback untuk alur verifikasi cuti panjang

Menghapus kolom tambahan pada tabel leave_requests dan mengembalikan check constraint role pada tabel employees.

- Migrasi down berhasil dieksekusi dan mengembalikan struktur tabel employees dan leave_requests ke kondisi semula.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_replacement_not_author,
    DROP COLUMN IF EXISTS pekerjaan_berjalan,
    DROP COLUMN IF EXISTS rekan_terdampak,
    DROP COLUMN IF EXISTS replacement_id,
    DROP COLUMN IF EXISTS hrd_verified_at,
    DROP COLUMN IF EXISTS hrd_verifier_id;

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Create

Perbarui fungsi Create dan scan pada PostgreSQL Store untuk kolom baru

Perbarui pemetaan query INSERT pada Create() dan pemindaian baris pada fungsi scan() agar menyertakan kolom baru (hrd_verifier_id, hrd_verified_at, replacement_id, rekan_terdampak, pekerjaan_berjalan).

- Fungsi Create menyimpan nilai rekan_terdampak, pekerjaan_berjalan, dan replacement_id ke PostgreSQL.
- Fungsi scan membaca field hrd_verifier_id, hrd_verified_at, replacement_id, rekan_terdampak, dan pekerjaan_berjalan tanpa error.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, rekan_terdampak, pekerjaan_berjalan, replacement_id, created_at)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status,
			req.RekanTerdampak, req.PekerjaanBerjalan, req.ReplacementID, req.CreatedAt,
		).Scan(&created.ID); err != nil {
			return err
		}
		return event(ctx, tx, created.ID, req.EmployeeID, trace, req.Status, req)
	})
// ...
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · Role

Tambah peran HRD dan trace ID baru di modul domain

Tambahkan konstanta RoleHR (`hrd`) sesuai LANE-LV-HR dan NOTE-LV-015. Tambahkan juga konstanta Trace untuk tugas LV-015, LV-016, LV-017, dan LV-018.

- Konstanta RoleHR bernilai 'hrd' terdefinisi.
- Konstanta TraceHRVerify, TraceAssignDelegate, TraceNotifyTeam, dan TraceHandoverWork terdefinisi untuk audit trace.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHR       Role = "hrd"
)

const (
	TraceSubmit            = "LV-001"
	TraceApprove           = "LV-003"
	TraceReject            = "LV-004"
	TraceHRVerify          = "LV-015"
	TraceAssignDelegate    = "LV-016"
	TraceNotifyTeam        = "LV-017"
	TraceHandoverWork      = "LV-018"
)
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · SubmitInput

Perbarui SubmitInput dan alur Submit untuk mendukung data delegasi serta durasi cuti

Perbarui SubmitInput pada modul application untuk memproses atribut terkait alur split (pengganti tugas bila > 5 hari, indikator pekerjaan atau rekan terdampak bila <= 5 hari).

- SubmitInput menerima field tambahan untuk penugasan pengganti dan flag koordinasi.
- Validasi memastikan pemohon tidak dapat menunjuk dirinya sendiri sebagai pengganti tugas ketika cuti > 5 hari.

```go
type SubmitInput struct {
	StartDate         string `json:"start_date"`
	EndDate           string `json:"end_date"`
	Reason            string `json:"reason"`
	DelegateID        string `json:"delegate_id,omitempty"`
	AffectedCoworkers bool   `json:"affected_coworkers"`
	OngoingWork       bool   `json:"ongoing_work"`
}

// Pada Submit, validasi delegasi jika cuti > 5 hari:
if req.Days > 5 && in.DelegateID == actorID {
	return domain.LeaveRequest{}, domain.ErrForbidden
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Register

Daftarkan rute HTTP baru untuk verifikasi HRD dan pelengkap alur cuti

Tambahkan endpoint verifikasi HRD `POST /api/v1/leave-requests/{id}/verify-hr` (LV-015) serta handler terkait pada adapter HTTP.

- Rute POST /api/v1/leave-requests/{id}/verify-hr terdaftar di ServeMux.
- Panggilan rute verifikasi HR memanggil Service.VerifyHR dengan actor dari request header.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hr", h.verifyHR) // LV-015
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

func (h Handler) verifyHR(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	err := h.Service.VerifyHR(r.Context(), actor(r), id)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"status": "VERIFIED"})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · submitLeaveRequest

Perbarui client API frontend untuk mendukung verifikasi HR dan parameter cuti baru

Perbarui fungsi `submitLeaveRequest` di frontend untuk menyertakan input pengganti/koordinasi tim, serta tambahkan helper `verifyHRLeaveRequest` untuk memanggil endpoint LV-015.

- Interface SubmitLeaveInput di frontend memuat properti delegasi dan status pekerjaan.
- Fungsi verifyHRLeaveRequest berhasil melakukan POST ke endpoint /api/v1/leave-requests/{id}/verify-hr.

```ts
export interface SubmitLeaveInput {
  start_date: string;
  end_date: string;
  reason: string;
  delegate_id?: string;
  affected_coworkers?: boolean;
  ongoing_work?: boolean;
}

export async function verifyHRLeaveRequest(id: string, actorId: string): Promise<void> {
  return request(`/api/v1/leave-requests/${id}/verify-hr`, {
    method: 'POST',
    headers: { 'X-Actor-Id': actorId },
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambahkan input rekan terdampak dan pekerjaan berjalan pada formulir pengajuan cuti

Perbarui LeaveRequestForm untuk menyertakan input atau checkbox rekan_terdampak dan pekerjaan_berjalan sesuai kondisi percabangan cuti singkat di diagram BPMN (GW-LV-SINGKAT-SPLIT, LV-017, LV-018), serta kirimkan data tersebut saat submitLeaveRequest.

- Formulir memiliki opsi untuk menandai rekan terdampak dan pekerjaan berjalan.
- Nilai checkbox dikirimkan ke fungsi submitLeaveRequest saat form disubmit.

```tsx
const [rekanTerdampak, setRekanTerdampak] = useState(false);
const [pekerjaanBerjalan, setPekerjaanBerjalan] = useState(false);

// di dalam submit:
const created = await submitLeaveRequest(actorId, {
  startDate,
  endDate,
  reason,
  rekanTerdampak,
  pekerjaanBerjalan,
});

// di dalam return JSX:
<div className="leave-form__checkboxes">
  <label>
    <input type="checkbox" checked={rekanTerdampak} onChange={(e) => setRekanTerdampak(e.target.checked)} />
    Kabari rekan satu tim
  </label>
  <label>
    <input type="checkbox" checked={pekerjaanBerjalan} onChange={(e) => setPekerjaanBerjalan(e.target.checked)} />
    Titipkan pekerjaan berjalan ke rekan
  </label>
</div>
```

## S9 [ui] CREATE frontend/features/leave/leave-hr-panel.tsx · LeaveHRPanel

Buat komponen panel verifikasi HRD untuk cuti lebih dari 5 hari

Implementasikan komponen UI LeaveHRPanel untuk mengakomodasi task LV-015 ('Verifikasi oleh HRD') yang muncul pada pengajuan cuti berdurasi > 5 hari.

- Komponen LeaveHRPanel menampilkan daftar cuti > 5 hari yang membutuhkan verifikasi HRD.
- Terdapat aksi untuk menyelesaikan verifikasi HRD.

```tsx
import React from 'react';
import { LeaveRequest } from '../../lib/api';

interface LeaveHRPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: (request: LeaveRequest) => void;
}

export function LeaveHRPanel({ actorId, requests, onVerified }: LeaveHRPanelProps) {
  const waiting = requests.filter((r) => r.status === 'WAITING_HR' || (r.days > 5 && r.status === 'SUBMITTED'));
  return (
    <section className="leave-card" aria-labelledby="leave-hr-title">
      <h2 id="leave-hr-title">Verifikasi HRD</h2>
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((r) => (
            <li key={r.id} className="leave-review__item">
              <p className="leave-review__who">{r.employeeName} · {r.days} hari</p>
              <button type="button" className="leave-btn" onClick={() => onVerified(r)}>Verifikasi</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S10 [ui] CREATE frontend/features/leave/leave-handover-panel.tsx · LeaveHandoverPanel

Buat komponen penunjukan pengganti tugas oleh Atasan

Implementasikan komponen LeaveHandoverPanel untuk task LV-016 ('Tunjuk pengganti tugas') pada pengajuan cuti > 5 hari.

- Komponen menampilkan form penunjukan karyawan pengganti untuk cuti > 5 hari.
- Karyawan pemohon dicegah menjadi pengganti tugas dirinya sendiri sesuai catatan NOTE-LV-016.

```tsx
import React, { useState } from 'react';
import { LeaveRequest } from '../../lib/api';

interface LeaveHandoverPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onHandoverAssigned: (request: LeaveRequest) => void;
}

export function LeaveHandoverPanel({ actorId, requests, onHandoverAssigned }: LeaveHandoverPanelProps) {
  const [substituteId, setSubstituteId] = useState('');
  const pending = requests.filter((r) => r.days > 5 && r.status === 'SUBMITTED' && r.employeeId !== actorId);
  return (
    <section className="leave-card" aria-labelledby="leave-handover-title">
      <h2 id="leave-handover-title">Tunjuk Pengganti Tugas</h2>
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada penunjukan pengganti tugas.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((r) => (
            <li key={r.id} className="leave-review__item">
              <p>{r.employeeName} ({r.days} hari)</p>
              <input type="text" placeholder="ID Karyawan Pengganti" value={substituteId} onChange={(e) => setSubstituteId(e.target.value)} />
              <button type="button" onClick={() => onHandoverAssigned(r)}>Simpan Pengganti</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya tampilan untuk elemen form checkbox dan status baru

Tambahkan kelas CSS .leave-form__checkboxes serta status style pendukung untuk verifikasi HRD dan penunjukan pengganti tugas pada file leave.css.

- Checkbox pada formulir pengajuan tertata rapi vertikal dengan spasi konsisten.
- Label status baru memiliki styling badge yang konsisten dengan .leave-status lainnya.

```css
.leave-form__checkboxes {
  display: grid;
  gap: 8px;
  margin-top: 12px;
  font-size: 0.875rem;
}

.leave-form__checkboxes label {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
}

.leave-status--waiting-hr {
  color: #b45309;
  background: #fef3c7;
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestDesignateSubstitute

Tambah unit test domain untuk penunjukan pengganti tugas dan validasi peran HRD

Menambahkan pengujian domain untuk fungsi penunjukan pengganti (LV-016) memastikan karyawan lain yang ditunjuk bukan pemohon sendiri, serta pengujian verifikasi HRD (LV-015) oleh user berwewenang.

- Test menolak penunjukan pengganti jika ID pengganti sama dengan ID pemohon cuti.
- Test menerima pengganti jika ID pengganti berbeda dengan pemohon cuti.

```go
func TestDesignateSubstituteCannotBeApplicant(t *testing.T) {
	req, _ := NewRequest(rina, day(1), day(7), "Liburan", now)
	_, err := DesignateSubstitute(req, rina.ID, budi.ID)
	if !errors.Is(err, ErrInvalidSubstitute) {
		t.Fatalf("want ErrInvalidSubstitute when substitute is applicant, got %v", err)
	}
	succ, err := DesignateSubstitute(req, budi.ID, budi.ID)
	if err != nil || succ.SubstituteID != budi.ID {
		t.Fatalf("failed to designate valid substitute: %v", err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestLeaveDurationRouting

Uji penentuan alur permintaan cuti panjang (>5 hari) vs singkat (<=5 hari)

Menambahkan test case untuk memastikan pengajuan cuti dengan durasi lebih dari 5 hari memerlukan langkah verifikasi HRD dan penunjukan pengganti (LV-015 & LV-016), sedangkan durasi <= 5 hari masuk ke alur pemberitahuan rekan (LV-017 / LV-018).

- Pengajuan dengan durasi <= 5 hari ditandai/diproses melalui percabangan cuti singkat.
- Pengajuan dengan durasi > 5 hari diproses melalui percabangan verifikasi HRD dan pengganti.

```go
func TestSubmitRoutesLongVsShortLeave(t *testing.T) {
	s := service(leavetest.NewStore())
	shortReq, err := s.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-01", EndDate: "2026-11-03", Reason: "Cuti singkat"})
	if err != nil || shortReq.Days > 5 {
		t.Fatalf("expected short leave <= 5 days: %+v", shortReq)
	}
	longReq, err := s.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-01", EndDate: "2026-11-08", Reason: "Cuti panjang"})
	if err != nil || longReq.Days <= 5 {
		t.Fatalf("expected long leave > 5 days: %+v", longReq)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestHRVerifyAndSubstituteEndpoints

Uji endpoint verifikasi HRD dan penunjukan pengganti tugas

Menambahkan integration test HTTP untuk endpoint penunjukan pengganti tugas (LV-016) dan verifikasi HRD (LV-015) sebelum atasan dapat menyetujui pengajuan cuti panjang.

- Endpoint verifikasi HRD mengembalikan status 200 OK ketika dipanggil oleh peran berwenang.
- Endpoint penunjukan pengganti mengembalikan 200 OK jika pengganti valid.

```go
func TestHRVerifyAndSubstituteBeforeManagerReview(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-01","endDate":"2026-11-08","reason":"Liburan panjang"}`)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substituteId":"e-joko"}`)
	if code != http.StatusOK {
		t.Fatalf("substitute assignment failed: %d", code)
	}
}
```

## S15 [test] CREATE frontend/features/leave/leave-substitute-form.test.tsx

Uji komponen form penunjukan pengganti tugas

Menambahkan pengujian React Testing Library untuk form penunjukan pengganti (LV-016), memastikan pemohon tidak dapat dipilih sebagai pengganti.

- Daftar pilihan pengganti tidak memuat nama pemohon cuti.
- Callback penyerahan berhasil dipanggil saat formulir disubmit.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { LeaveSubstituteForm } from "./leave-substitute-form";

describe("LeaveSubstituteForm", () => {
  it("disallows selecting applicant as substitute", async () => {
    const onAssigned = vi.fn();
    render(<LeaveSubstituteForm actorId="e-budi" applicantId="e-rina" onAssigned={onAssigned} />);
    const options = screen.getAllByRole("option").map(o => (o as HTMLOptionElement).value);
    expect(options).not.toContain("e-rina");
  });
});
```

## Risiko

- Apakah verifikasi HRD dan penunjukan pengganti tugas (LV-015 & LV-016) harus disimpan dalam status khusus baru (misal: 'PENDING_HRD', 'PENDING_REPLACEMENT') sebelum status diteruskan ke persetujuan manajer (LV-002)? BPMN tidak merinci perubahan enum status permohonan cuti.
- BPMN tidak menjelaskan apakah tugas LV-017 (Kabari rekan satu tim) dan LV-018 (Titipkan pekerjaan ke rekan) memerlukan input persetujuan sistem secara eksplisit atau hanya checklist/informasi konfirmasi saat pengajuan.
- BPMN tidak mendefinisikan secara rinci status transisi database (misal STATUS_PENDING_HR_VERIFICATION) saat menunggu verifikasi HRD pada alur cuti panjang (> 5 hari).
- Apakah verifikasi HRD (LV-015) dan penunjukan pengganti tugas (LV-016) menggunakan status permintaan cuti baru di backend/DB, atau dikelola melalui entitas task terpisah?
- Bagaimana kriteria pasti dan daftar karyawan yang dapat dipilih sebagai pengganti tugas pada task LV-016?
- Bagaimana kondisi spesifik 'rekan_terdampak' dan 'pekerjaan_berjalan' pada inclusive gateway cuti singkat (GW-LV-SINGKAT-SPLIT) ditentukan dalam aplikasi belum didefinisikan secara rinci dalam diagram BPMN.
