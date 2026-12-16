# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_handover_plan.up.sql

Buat migrasi skema untuk field rencana serah terima dan status handover

Menambahkan kolom handover_to (referensi ke tabel employees) dan handover_notes pada tabel leave_requests, serta memperbarui batasan CHECK status untuk mendukung alur serah terima tugas jika status baru dibutuhkan atau memvalidasi kelengkapan serah terima.

- Migrasi 000003_handover_plan.up.sql berhasil dijalankan pada database PostgreSQL.
- Kolom handover_to dan handover_notes ada di tabel leave_requests dengan foreign key ke employees.

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_to TEXT REFERENCES employees (id),
    ADD COLUMN handover_notes TEXT NOT NULL DEFAULT '';
```

## S2 [db] CREATE backend/migrations/000003_handover_plan.down.sql

Buat rollback skema untuk field rencana serah terima

Menghapus kolom handover_notes dan handover_to dari tabel leave_requests saat migrasi dibatalkan.

- Migrasi 000003_handover_plan.down.sql dapat dieksekusi tanpa error dan mengembalikan skema leave_requests seperti semula.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS handover_notes,
    DROP COLUMN IF EXISTS handover_to;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri selectRequest dan fungsi scan serta Update untuk handover plan

Tambahkan kolom handover_to dan handover_notes pada kueri konstanta selectRequest, fungsi scan row pgx, serta tambahkan method repository untuk menyimpan rencana serah terima.

- Fungsi scan dapat memetakan kolom handover_to dan handover_notes ke struct domain.LeaveRequest.
- Kueri selectRequest mengambil kolom handover_to dan handover_notes dengan benar.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, COALESCE(r.handover_to, ''), r.handover_notes,
       r.created_at, r.decided_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func scan(row pgx.Row) (domain.LeaveRequest, error) {
	var r domain.LeaveRequest
	err := row.Scan(&r.ID, &r.EmployeeID, &r.EmployeeName, &r.StartDate, &r.EndDate, &r.Days, &r.Reason,
		&r.Status, &r.ReviewerID, &r.ReviewNote, &r.HandoverTo, &r.HandoverNotes, &r.CreatedAt, &r.DecidedAt)
	return r, err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model domain cuti dengan trace LV-020 dan validasi rencana serah terima

Tambahkan konstanta TraceHandover = "LV-020" serta method atau fungsi validasi rencana serah terima (HandoverPlan) yang memverifikasi pegawai pengganti dan rincian pekerjaan yang diserahkan sesuai catatan NOTE-LV-020.

- Konstanta TraceHandover bernilai 'LV-020'
- ValidateHandover mengembalikan error jika substituteID atau tasks kosong/whitespace

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceHandover = "LV-020"
)

var (
	ErrHandoverSubstituteRequired = errors.New("handover substitute is required")
	ErrHandoverTasksRequired      = errors.New("handover tasks description is required")
)

func ValidateHandover(substituteID string, tasks string) error {
	if strings.TrimSpace(substituteID) == "" {
		return ErrHandoverSubstituteRequired
	}
	if strings.TrimSpace(tasks) == "" {
		return ErrHandoverTasksRequired
	}
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service.SubmitHandover

Tambahkan use case pengisian rencana serah terima pada Service

Implementasikan input struct HandoverInput dan method SubmitHandover pada Service untuk mencatat penyerahan tugas (LV-020) sebelum atau saat finalisasi cuti disetujui.

- Hanya pemilik pengajuan cuti (req.EmployeeID == actor.ID) yang dapat mengisi serah terima
- Penyimpanan event mencatat TraceHandover (LV-020)

```go
type HandoverInput struct {
	SubstituteID string `json:"substitute_id"`
	Tasks        string `json:"tasks"`
}

// SubmitHandover is LV-020 (Isi rencana serah terima).
func (s Service) SubmitHandover(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := domain.ValidateHandover(in.SubstituteID, in.Tasks); err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.FindByID(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actor.ID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	return s.Store.UpdateHandover(ctx, requestID, in.SubstituteID, in.Tasks, domain.TraceHandover)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler.submitHandover

Tambahkan HTTP handler endpoint untuk pengisian rencana serah terima

Buat handler HTTP submitHandover untuk rute POST /leave-requests/{id}/handover yang memanggil Service.SubmitHandover.

- Request POST /leave-requests/{id}/handover dengan payload JSON valid berhasil mengembalikan status HTTP 200 dan data cuti terbarui
- Payload yang tidak valid ditolak dengan format response error decode

```go
func (h Handler) submitHandover(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.HandoverInput
	if !decode(w, r, &in) {
		return
	}
	updated, err := h.Service.SubmitHandover(r.Context(), actor(r), id, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · submitHandoverPlan

Tambahkan fungsi client API untuk submit rencana serah terima cuti

Tambahkan fungsi submitHandoverPlan di lib API frontend untuk memanggil endpoint POST /leave-requests/{id}/handover.

- Fungsi submitHandoverPlan mengirim request HTTP POST ke /leave-requests/${id}/handover dengan body input serah terima dan actorId di header

```typescript
export interface HandoverInput {
  substitute_id: string;
  tasks: string;
}

/** LV-020 Isi rencana serah terima */
export function submitHandoverPlan(actorId: string, id: string, input: HandoverInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css · .leave-handover

Tambahkan gaya styling untuk komponen formulir serah terima

Menambahkan kelas CSS .leave-handover, .leave-handover__item, dan badge status tambahan jika diperlukan untuk mendukung user task pengisian rencana serah terima.

- Kelas .leave-handover dan .leave-handover__item terdefinisi di leave.css
- Formulir serah terima memiliki visual layout dan spasi yang konsisten dengan .leave-card dan .leave-form

```css
.leave-handover {
  display: grid;
  gap: var(--space);
  margin-top: 16px;
}

.leave-handover__item {
  display: grid;
  gap: 12px;
  padding: 16px;
  background: var(--color-surface);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}
```

## S9 [ui] CREATE frontend/features/leave/leave-handover-panel.tsx · LeaveHandoverPanel

Buat komponen formulir rencana serah terima cuti

Membuat komponen LeaveHandoverPanel untuk menangani task LV-020 (Isi rencana serah terima). Komponen ini menampilkan permintaan cuti pemohon yang disetujui atasan namun belum melengkapi rencana serah terima (pekerjaan dan pengganti).

- Komponen LeaveHandoverPanel merender daftar cuti pemohon yang perlu rencana serah terima
- Formulir menyediakan pilihan pengganti dan input pekerjaan yang diserahkan sesuai anotasi NOTE-LV-020

```tsx
import React, { useState } from "react";
import type { LeaveRequest, Employee } from "@/lib/api";

interface LeaveHandoverPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  colleagues: Employee[];
  onSubmitHandover: (id: string, handoverToId: string, notes: string) => Promise<void>;
}

export function LeaveHandoverPanel({ actorId, requests, colleagues, onSubmitHandover }: LeaveHandoverPanelProps) {
  const pendingHandover = requests.filter((r) => r.employeeId === actorId && !r.handoverCompleted && r.status === "APPROVED");
  if (pendingHandover.length === 0) return null;

  return (
    <section className="leave-card leave-handover" aria-labelledby="handover-title">
      <h2 id="handover-title">Isi rencana serah terima</h2>
      {pendingHandover.map((req) => (
        <HandoverItem key={req.id} request={req} colleagues={colleagues} onSubmit={onSubmitHandover} />
      ))}
    </section>
  );
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan panel serah terima ke dalam LeaveWorkspace

Menyematkan komponen LeaveHandoverPanel ke dalam workspace cuti karyawan ketika melihat halaman cuti dan menyediakan handler untuk submit rencana serah terima.

- LeaveHandoverPanel ditampilkan pada antarmuka LeaveWorkspace
- Setelah rencana serah terima dikirim, daftar cuti memuat ulang state terbaru

```tsx
import { LeaveHandoverPanel } from "./leave-handover-panel";

// di dalam LeaveWorkspace:
<div className="leave-grid">
  <div className="leave-grid__sidebar">
    <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
    <LeaveHandoverPanel
      actorId={actorId}
      requests={requests}
      colleagues={employees.filter((e) => e.id !== actorId)}
      onSubmitHandover={async (id, handoverToId, notes) => {
        /* call submit handover API */
        reload();
      }}
    />
  </div>
  <div className="leave-grid__main">
    {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
    <LeaveHistoryTable requests={requests} />
  </div>
</div>
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestSubmitHandoverPlan

Tambah unit test domain untuk pengisian rencana serah terima

Menambahkan pengujian method domain pengisian rencana serah terima (LV-020): memastikan pegawai yang mengajukan dapat mengisi delegasi dan rincian pekerjaan, validasi field wajib diisi, serta memastikan pemohon yang bukan pemilik permintaan atau status permintaan yang belum disetujui akan ditolak.

- Test lolos ketika pemohon cuti mengisi delegasi dan rincian tugas secara valid pada permintaan yang telah disetujui.
- Test gagal/mengembalikan error saat field delegasi atau rincian tugas kosong, atau jika dilakukan bukan oleh pemohon.

```go
func TestSubmitHandoverPlan(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara", now)
	_ = req.Approve(budi, "OK", now)

	err := req.SubmitHandover(rina, "e-siti", "Penanganan tiket klien", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.HandoverDelegateID != "e-siti" || req.HandoverTasks != "Penanganan tiket klien" {
		t.Fatalf("handover data mismatch: %+v", req)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitHandoverPlanTrace

Tambah unit test service application untuk serah terima dan pencatatan audit log trace LV-020

Menambahkan test case pada application service untuk alur serah terima, memastikan service memvalidasi status, memperbarui data permintaan cuti, dan mencatat event audit trail dengan trace LV-020 ke event store.

- Audit log pada store mencatat event dengan trace bernilai 'LV-020'.
- Data permintaan cuti pada store terbarui dengan detail delegasi dan tugas.

```go
func TestSubmitHandoverPlanStoresTrace(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Approve(context.Background(), "e-budi", req.ID, "Disetujui")

	updated, err := svc.SubmitHandover(context.Background(), "e-rina", req.ID, HandoverInput{
		DelegateID: "e-siti",
		Tasks: "Backup tugas operasional",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if updated.HandoverDelegateID != "e-siti" {
		t.Fatalf("delegate mismatch: %+v", updated)
	}
	if len(store.Log) < 3 || store.Log[len(store.Log)-1].Trace != "LV-020" {
		t.Fatalf("expected last event trace LV-020, got %+v", store.Log)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitHandoverPlanEndpoint

Tambah test HTTP handler untuk endpoint serah terima LV-020

Menambahkan pengujian HTTP endpoint POST /api/v1/leave-requests/{id}/handover dengan payload delegasi pengganti dan rincian serah terima serta header actor.

- Endpoint POST mengembalikan status 200 OK saat input valid dikirim oleh pemohon cuti.
- Store log mencatat trace LV-020 dari eksekusi handler.

```go
func TestSubmitHandoverPlanEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	handoverPayload := `{"delegateId":"e-siti","tasks":"Serah terima tiket bantuan"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", handoverPayload)
	if code != http.StatusOK {
		t.Fatalf("handover: %d %v", code, body)
	}
	if store.Log[len(store.Log)-1].Trace != "LV-020" {
		t.Fatalf("expected LV-020 in store log, got %+v", store.Log)
	}
}
```

## S14 [test] CREATE frontend/features/leave/leave-handover-form.test.tsx

Buat unit test komponen UI formulir serah terima LV-020

Membuat pengujian komponen frontend React untuk form pengisian rencana serah terima pekerjaan (LV-020). Menguji validasi form input delegasi dan catatan serah terima serta pemanggilan fungsi API yang sesuai.

- Tes memverifikasi field input pengganti dan pekerjaan dapat diisi oleh pengguna.
- Fungsi API submitLeaveHandover dipanggil dengan parameter yang benar saat form dikirimkan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  it("submits delegate and handover tasks for approved request", async () => {
    const submitHandover = vi.spyOn(api, "submitLeaveHandover").mockResolvedValue({ id: "r1" } as api.LeaveRequest);
    const onSubmitted = vi.fn();
    render(<LeaveHandoverForm requestId="r1" actorId="e-rina" onSubmitted={onSubmitted} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Pengganti"), "e-siti");
    await user.type(screen.getByLabelText("Pekerjaan yang diserahkan"), "Backup operasional");
    await user.click(screen.getByRole("button", { name: "Kirim Serah Terima" }));

    expect(submitHandover).toHaveBeenCalledWith("e-rina", "r1", {
      delegateId: "e-siti",
      tasks: "Backup operasional"
    });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

## Risiko

- Apakah pengisian serah terima tugas (LV-020) membutuhkan status peralihan khusus di database (misalnya 'HANDOVER_PENDING' atau 'AWAITING_HANDOVER') atau tetap menggunakan status 'APPROVED' dengan pengecekan kelengkapan kolom handover_to?
- Apakah pengganti cuti (handover_to) memiliki syarat tertentu, seperti tidak boleh diri sendiri atau harus dari divisi yang sama?
- BPMN menyatakan 'Cuti baru final setelah rencana ini diisi', namun BPMN menggunakan parallel gateway (GW-LV-SERAH-SPLIT dan GW-LV-SERAH-JOIN) di mana approval manajer dan pengisian serah terima berjalan paralel. Perlu konfirmasi apakah status pengajuan cuti memiliki status intermediate (misal: AWAITING_HANDOVER) sebelum menjadi APPROVED.
- Apakah status cuti saat menunggu rencana serah terima memiliki label status khusus (misalnya HANDOVER_PENDING) atau tetap status APPROVED dengan penanda flag belum final?
- Apakah delegasi pengganti pada rencana serah terima (LV-020) harus divalidasi ke daftar karyawan aktif tertentu atau cukup string pengenal bebas?
- Apakah ada batas waktu (timeout/SLA) bagi pegawai untuk mengisi rencana serah terima setelah cuti disetujui sebelum cuti dibatalkan secara otomatis?
