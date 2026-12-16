# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_handover_plan.up.sql

Tambahkan kolom rencana serah terima pada tabel leave_requests

Buat migrasi baru untuk menambahkan kolom `handover_to` (referensi ke tabel employees) dan `handover_notes` pada tabel `leave_requests` guna mendukung penyimpanan data rencana serah terima sesuai tugas LV-020.

- Kolom handover_to dan handover_notes berhasil ditambahkan ke tabel leave_requests setelah migrasi up dijalankan.
- Foreign key handover_to merujuk ke tabel employees(id).

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_to TEXT REFERENCES employees (id),
    ADD COLUMN handover_notes TEXT NOT NULL DEFAULT '';
```

## S2 [db] CREATE backend/migrations/000003_handover_plan.down.sql

Buat migrasi rollback untuk kolom rencana serah terima

Buat file migrasi down untuk menghapus kolom `handover_to` dan `handover_notes` dari tabel `leave_requests` jika migrasi dibatalkan.

- Migrasi down berhasil dijalankan dan menghapus kolom handover_notes serta handover_to tanpa error.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS handover_notes,
    DROP COLUMN IF EXISTS handover_to;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri SQL dan fungsi scan untuk menyertakan data serah terima

Perbarui konstanta query `selectRequest`, fungsi `scan`, query insert pada `Create`, serta tambahkan method untuk memperbarui rencana serah terima (SaveHandover/UpdateHandover) di adapter postgres.

- selectRequest mengembalikan field handover_to dan handover_notes.
- Store dapat mengeksekusi penyimpanan rencana serah terima ke database.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, COALESCE(r.handover_to, ''), r.handover_notes, r.created_at, r.decided_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) SaveHandover(ctx context.Context, id string, handoverTo string, notes string) error {
	_, err := s.Pool.Exec(ctx, `UPDATE leave_requests SET handover_to = $2, handover_notes = $3 WHERE id = $1`, id, handoverTo, notes)
	return err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · HandoverPlan

Tambah tipe HandoverPlan, trace constant, error, dan method domain Handover

Definisikan trace constant TraceHandover untuk task LV-020, tambahkan field HandoverPlan pada LeaveRequest jika diperlukan, error validasi handover (ErrHandoverRequired, ErrSubstituteRequired), serta metode untuk memvalidasi dan mengisi rencana serah terima.

- TraceHandover terdefinisi bernilai LV-020
- SubmitHandover mengembalikan error jika actor bukan pemilik pengajuan atau jika substitute/tasks kosong

```go
const TraceHandover = "LV-020"

var (
	ErrHandoverRequired   = errors.New("handover tasks required")
	ErrSubstituteRequired = errors.New("substitute required")
)

type HandoverPlan struct {
	SubstituteID string `json:"substitute_id"`
	Tasks        string `json:"tasks"`
}

func (r LeaveRequest) SubmitHandover(actor Employee, substituteID, tasks string) (LeaveRequest, error) {
	if actor.ID != r.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	substituteID = strings.TrimSpace(substituteID)
	tasks = strings.TrimSpace(tasks)
	if substituteID == "" {
		return LeaveRequest{}, ErrSubstituteRequired
	}
	if tasks == "" {
		return LeaveRequest{}, ErrHandoverRequired
	}
	r.Handover = &HandoverPlan{SubstituteID: substituteID, Tasks: tasks}
	return r,
	nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · SubmitHandover

Tambah metode SubmitHandover pada Service

Tambahkan struct HandoverInput dan metode SubmitHandover pada Service untuk mengeksekusi use case pengisian rencana serah terima oleh karyawan.

- Service memiliki metode SubmitHandover yang menerima context, actorID, requestID, dan HandoverInput
- Menyimpan pembaruan ke store dengan trace domain.TraceHandover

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
	req, err := s.Store.Get(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	updated, err := req.SubmitHandover(actor, in.SubstituteID, in.Tasks)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Save(ctx, updated, domain.TraceHandover)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · submitHandover

Tambah endpoint HTTP handler untuk submit rencana serah terima

Tambahkan method submitHandover pada Handler HTTP untuk membaca route /leave-requests/{id}/handover dan memanggil Service.SubmitHandover.

- Handler submitHandover mem-parsing input HandoverInput dari body request
- Memanggil Service.SubmitHandover dan mengembalikan HTTP 200 dengan payload data hasil pembaruan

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

Tambah API client function submitHandoverPlan di frontend

Tambahkan function submitHandoverPlan dan interface HandoverPlanInput ke pustaka klien HTTP frontend untuk memanggil endpoint rencana serah terima.

- Fungsi submitHandoverPlan tersedia dan melakukan POST ke endpoint /leave-requests/${id}/handover dengan payload JSON yang sesuai

```ts
export interface HandoverPlanInput {
  substitute_id: string;
  tasks: string;
}

/** LV-020 Isi rencana serah terima */
export function submitHandoverPlan(actorId: string, id: string, input: HandoverPlanInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] CREATE frontend/features/leave/leave-handover-panel.tsx · LeaveHandoverPanel

Buat komponen panel pengisian rencana serah terima tugas

Implementasikan komponen UI formulir serah terima tugas untuk task LV-020 'Isi rencana serah terima'. Menampilkan daftar permohonan cuti milik karyawan saat ini yang memerlukan rencana serah terima dan menyediakan form input nama/ID pengganti serta rincian pekerjaan yang diserahkan.

- Komponen LeaveHandoverPanel hanya menampilkan permohonan milik actorId yang belum memiliki rencana serah terima.
- Menyediakan input/select pengganti dan textarea deskripsi pekerjaan yang diserahkan.
- Memanggil callback onHandoverSubmitted saat rencana serah terima berhasil dikirim.

```tsx
import { useState, type FormEvent } from "react";
import type { LeaveRequest, Employee } from "./types";

interface LeaveHandoverPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  colleagues: Employee[];
  onHandoverSubmitted: (request: LeaveRequest) => void;
}

export function LeaveHandoverPanel({ actorId, requests, colleagues, onHandoverSubmitted }: LeaveHandoverPanelProps) {
  const pendingHandover = requests.filter((r) => r.employeeId === actorId && !r.handoverPlan);
  if (pendingHandover.length === 0) return null;

  return (
    <section className="leave-card leave-handover" aria-labelledby="leave-handover-title">
      <h2 id="leave-handover-title">Isi Rencana Serah Terima</h2>
      <ul className="leave-review">
        {pendingHandover.map((req) => (
          <HandoverItem key={req.id} actorId={actorId} request={req} colleagues={colleagues} onSubmit={onHandoverSubmitted} />
        ))}
      </ul>
    </section>
  );
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Tampilkan panel rencana serah terima di workspace cuti

Sematkan LeaveHandoverPanel pada tampilan LeaveWorkspace agar karyawan (lane Karyawan) dapat melihat dan mengisi rencana serah terima untuk pengajuan cuti mereka.

- LeaveHandoverPanel dimuat di dalam LeaveWorkspace dengan data permohonan terkini dan daftar rekan kerja.
- Saat formulir serah terima berhasil disubmit, reload dipanggil untuk memperbarui data pengajuan cuti.

```tsx
import { LeaveHandoverPanel } from "./leave-handover-panel";

// di dalam return LeaveWorkspace:
<div className="leave-grid">
  <div>
    <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
    <LeaveHandoverPanel
      actorId={actorId}
      requests={requests}
      colleagues={employees.filter((e) => e.id !== actorId)}
      onHandoverSubmitted={reload}
    />
  </div>
  {/* Kolom riwayat dan panel review */}
</div>
```

## S10 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan CSS untuk panel serah terima tugas

Tambahkan styling kelas .leave-handover dan elemen form rencana serah terima agar konsisten dengan kartu formulir dan review panel yang ada.

- Kelas .leave-handover memiliki margin dan layout yang rapi di bawah formulir pengajuan cuti.
- Elemen input dan textarea di dalam form serah terima mengikuti ukuran serta spasi yang konsisten dengan tema desain.

```css
.leave-handover {
  margin-top: 24px;
  display: grid;
  gap: var(--space);
}

.leave-handover__form {
  display: grid;
  gap: 12px;
  margin-top: 8px;
}

.leave-handover__form textarea {
  min-height: 80px;
}
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestHandoverPlan

Tambah unit test untuk pengisian rencana serah terima pada LeaveRequest domain

Menambahkan test case baru di file leave_request_test.go untuk memvalidasi fungsi penambahan/pengisian rencana serah terima (handover plan) mencakup pengganti dan rincian pekerjaan sesuai tugas LV-020, serta validasi bahwa hanya pemohon cuti yang dapat mengisi rencana tersebut dan rencana tidak boleh kosong.

- Test `TestSetHandoverPlan` lolos ketika dijalankan dengan `go test ./backend/internal/leave/domain/...`
- Pengisian handover plan dengan delegasi dan deskripsi pekerjaan berhasil diperbarui pada entitas
- Aktor selain pemohon cuti ditolak dengan error `ErrForbidden`

```go
func TestSetHandoverPlan(t *testing.T) {
	req, err := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}

	err = req.SetHandoverPlan(rina, "e-doni", "Mengurus deployment dan support")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.HandoverTo != "e-doni" || req.HandoverTasks != "Mengurus deployment dan support" {
		t.Fatalf("unexpected handover data: %+v", req)
	}

	err = req.SetHandoverPlan(budi, "e-doni", "Tugas")
	if !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitHandoverPlan

Tambah test kasus serah terima pada application service

Menambahkan unit test `TestSubmitHandoverPlan` pada service_test.go untuk memverifikasi pemanggilan method serah terima pada service, memastikan event audit/trace tersimpan dengan kode trace 'LV-020' ke dalam log store.

- `go test ./backend/internal/leave/application/...` berjalan sukses
- Trace log kedua tercatat dengan nilai 'LV-020'
- Field HandoverTo dan Tasks terisi sesuai HandoverInput

```go
func TestSubmitHandoverPlanStoresTrace(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("submit: %v", err)
	}

	hInput := HandoverInput{SubstituteID: "e-doni", Tasks: "Project A handover"}
	updated, err := svc.SubmitHandover(context.Background(), "e-rina", req.ID, hInput)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if updated.HandoverTo != "e-doni" {
		t.Fatalf("expected substitute e-doni, got %s", updated.HandoverTo)
	}
	if len(store.Log) < 2 || store.Log[1].Trace != "LV-020" {
		t.Fatalf("want LV-020 event in log, got %+v", store.Log)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitHandoverEndpoint

Tambah integrasi test HTTP untuk endpoint serah terima

Menambahkan test pada `handler_test.go` untuk menguji pemanggilan HTTP endpoint serah terima rencana kerja (misalnya POST `/api/v1/leave-requests/{id}/handover`), memastikan status HTTP 200 OK dan log trace 'LV-020' tersimpan di store.

- Eksekusi `go test ./backend/internal/leave/adapter/http/...` berhasil
- Endpoint merespons dengan HTTP status 200 OK
- Trace ID 'LV-020' diverifikasi ada di log store

```go
func TestSubmitHandoverPlanEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	handoverBody := `{"substituteId":"e-doni","tasks":"Handover support tiket"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", handoverBody)
	if code != http.StatusOK {
		t.Fatalf("handover: %d %v", code, body)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-020" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

## S14 [test] CREATE frontend/features/leave/leave-handover-form.test.tsx

Tambah unit test komponen form serah terima

Membuat file pengujian unit baru untuk form input rencana serah terima (`LeaveHandoverForm`) dengan Vitest dan Testing Library, memverifikasi submit form dengan field karyawan pengganti dan pekerjaan yang diserahkan.

- Test suite lolos saat dijalankan dengan `pnpm test` / vitest
- Form serah terima memanggil fungsi API `submitHandoverPlan` dengan argumen yang benar
- Callback `onSubmitted` dipanggil setelah respons berhasil diterima

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  it("submits substitute and tasks as the actor", async () => {
    const updated = { id: "r1", handoverTo: "e-doni", handoverTasks: "Support tiket" } as any;
    const submit = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue(updated);
    const onSubmitted = vi.fn();

    render(<LeaveHandoverForm requestId="r1" actorId="e-rina" onSubmitted={onSubmitted} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Pengganti"), "e-doni");
    await user.type(screen.getByLabelText("Rincian Pekerjaan"), "Support tiket");
    await user.click(screen.getByRole("button", { name: "Kirim Rencana Serah Terima" }));

    expect(submit).toHaveBeenCalledWith("e-rina", "r1", {
      substituteId: "e-doni",
      tasks: "Support tiket",
    });
    expect(onSubmitted).toHaveBeenCalledWith(updated);
  });
});
```

## Risiko

- BPMN menyebutkan 'Cuti baru final setelah rencana ini diisi', namun tidak menjelaskan apakah status cuti berubah menjadi nilai baru (misalnya COMPLETED/FINAL) atau tetap APPROVED saat kedua percabangan parallel gateway selesai.
- Kapan persisnya task LV-020 harus dijalankan relatif terhadap review manajer tidak dijelaskan secara rinci di BPMN selain berada di percabangan parallel gateway GW-LV-SERAH-SPLIT dan GW-LV-SERAH-JOIN; kondisi status cuti final perlu konfirmasi apakah membutuhkan status perantara baru sebelum join selesai.
- BPMN tidak mendefinisikan secara spesifik apakah rencana serah terima dapat diisi sebelum persetujuan manajer selesai atau apakah harus bersamaan (paralel gateway), sehingga alur UI mengizinkan pengisian kapan pun selama status pengajuan masih aktif dan belum final.
- Apakah pengisian rencana serah terima (LV-020) wajib dilakukan sebelum persetujuan atasan (LV-003) atau dapat dilakukan secara paralel sebelum join gateway GW-LV-SERAH-JOIN?
- Bagaimana perilaku status cuti saat persetujuan atasan sudah selesai namun rencana serah terima belum diisi; apakah ada status perantara khusus sebelum final?
