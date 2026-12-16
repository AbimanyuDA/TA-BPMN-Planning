# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_handover_plan.up.sql

Buat migrasi skema tabel untuk rencana serah terima

Menambahkan kolom atau relasi yang menyimpan data rencana serah terima pekerjaan sesuai task LV-020 (siapa yang menggantikan dan pekerjaan apa yang diserahkan). Tambahkan kolom handover_to_id yang mereferensikan employees(id) dan handover_tasks (TEXT) pada tabel leave_requests, atau buat tabel terpisah jika dibutuhkan. Sesuai catatan: rencana serah terima menyebut siapa yang menggantikan dan pekerjaan apa yang diserahkan.

- Migrasi berhasil dieksekusi tanpa error pada database PostgreSQL
- Kolom handover_to_id memiliki foreign key ke employees(id)
- Kolom handover_tasks bertipe TEXT dengan nilai default kosong

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_to_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_tasks TEXT NOT NULL DEFAULT '';
```

## S2 [db] CREATE backend/migrations/000003_handover_plan.down.sql

Buat file rollback migrasi untuk rencana serah terima

Menghapus kolom handover_to_id dan handover_tasks dari tabel leave_requests saat migrasi di-rollback.

- Migrasi rollback menghapus kolom handover_tasks dan handover_to_id tanpa menyisakan relasi yatim

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS handover_tasks,
    DROP COLUMN IF EXISTS handover_to_id;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui select query dan scan helper untuk membaca data serah terima

Perbarui konstanta selectRequest dan fungsi scan(row pgx.Row) agar menyertakan kolom handover_to_id dan handover_tasks pada pemetaan domain.LeaveRequest. Serta tambahkan fungsi SaveHandoverPlan untuk memperbarui data serah terima.

- Fungsi scan membaca kolom handover_to_id dan handover_tasks ke struct LeaveRequest tanpa error
- Method SaveHandover memperbarui kolom rencana serah terima dan mencatat audit event dalam satu transaksi

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.handover_to_id, ''), r.handover_tasks
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) SaveHandover(ctx context.Context, id, handoverTo, tasks, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
UPDATE leave_requests SET handover_to_id = $1, handover_tasks = $2 WHERE id = $3::uuid`,
			handoverTo, tasks, id)
		if err != nil { return err }
		return event(ctx, tx, id, actorID, trace, "HANDOVER_SUBMITTED", nil)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model LeaveRequest, konstanta Trace, dan validasi serah terima di layer domain

Tambahkan konstanta TraceHandover = "LV-020", error baru ErrHandoverToRequired dan ErrHandoverTasksRequired jika diperlukan. Tambahkan field HandoverToID string dan HandoverTasks string pada struct LeaveRequest. Buat method domain SubmitHandover atau fungsi validasi untuk memastikan rencana serah terima menyebut siapa yang menggantikan dan pekerjaan apa yang diserahkan oleh pemohon cuti.

- LeaveRequest memiliki field HandoverToID dan HandoverTasks
- Tersedia konstanta TraceHandover bernilai 'LV-020'

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceHandover = "LV-020"
)

var (
	ErrHandoverToRequired    = errors.New("handover employee is required")
	ErrHandoverTasksRequired = errors.New("handover tasks description is required")
)

type LeaveRequest struct {
	// ... existing fields ...
	HandoverToID  string
	HandoverTasks string
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan method HandoverPlan pada application service

Definisikan input struct HandoverInput (HandoverToID string, HandoverTasks string) dan tambahkan method SubmitHandover(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) pada Service. Method memeriksa bahwa aktor adalah pemilik permintaan cuti, memvalidasi bahwa handoverToID dan handoverTasks tidak kosong, lalu memanggil s.Store.SaveHandover(ctx, requestID, in.HandoverToID, in.HandoverTasks, actorID, domain.TraceHandover) dan mengembalikan request yang sudah diperbarui.

- Aktor bukan pemilik permintaan cuti ditolak dengan ErrForbidden
- HandoverToID dan HandoverTasks wajib diisi dan disimpan menggunakan s.Store.SaveHandover dengan trace domain.TraceHandover
- Mengembalikan data LeaveRequest terbaru setelah tersimpan

```go
type HandoverInput struct {
	HandoverToID  string `json:"handover_to_id"`
	HandoverTasks string `json:"handover_tasks"`
}

func (s Service) SubmitHandover(ctx context.Context, actorID, reqID string, in HandoverInput) (domain.LeaveRequest, error) {
	req, err := s.Store.FindByID(ctx, reqID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actorID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	in.HandoverTasks = strings.TrimSpace(in.HandoverTasks)
	in.HandoverToID = strings.TrimSpace(in.HandoverToID)
	if in.HandoverToID == "" {
		return domain.LeaveRequest{}, domain.ErrHandoverToRequired
	}
	if in.HandoverTasks == "" {
		return domain.LeaveRequest{}, domain.ErrHandoverTasksRequired
	}
	err = s.Store.SaveHandover(ctx, reqID, in.HandoverToID, in.HandoverTasks, actorID, domain.TraceHandover)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.FindByID(ctx, reqID)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint HTTP POST /leave-requests/{id}/handover dan handler fungsinya

Tambahkan route 'POST /leave-requests/{id}/handover' pada Register(mux *http.ServeMux). Implementasikan method handover(w http.ResponseWriter, r *http.Request) yang membaca path value id, mendecode application.HandoverInput, memanggil Service.SubmitHandover, lalu membalas dengan status 200 OK dan payload JSON data LeaveRequest.

- Endpoint POST /leave-requests/{id}/handover memproses request valid dan merespons HTTP 200 dengan objek data cuti terbaru
- Request body yang invalid atau error dari application service ditangani oleh fungsi fail(w, r, err)

```go
func (h Handler) Register(mux *http.ServeMux) {
	// ... existing routes ...
	mux.HandleFunc("POST /leave-requests/{id}/handover", h.handover)
}

func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.HandoverInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.SubmitHandover(r.Context(), actor(r), id, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · submitHandoverPlan

Tambahkan fungsi client API submitHandoverPlan dan perbarui tipe data di frontend

Perbarui interface LeaveRequest dengan field handoverToId?: string dan handoverTasks?: string. Buat fungsi submitHandoverPlan(actorId: string, id: string, handoverToId: string, handoverTasks: string): Promise<LeaveRequest> yang memanggil POST /leave-requests/${id}/handover.

- Fungsi submitHandoverPlan memanggil endpoint POST /leave-requests/:id/handover dengan header X-Actor-ID dan payload JSON yang sesuai
- Interface LeaveRequest memuat field handoverToId dan handoverTasks

```ts
export interface LeaveRequest {
  // ... existing fields ...
  handoverToId?: string;
  handoverTasks?: string;
}

/** LV-020 Isi rencana serah terima */
export function submitHandoverPlan(
  actorId: string,
  id: string,
  handoverToId: string,
  handoverTasks: string
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify({ handover_to_id: handoverToId, handover_tasks: handoverTasks }),
  });
}
```

## S8 [ui] CREATE frontend/features/leave/leave-handover-panel.tsx · LeaveHandoverPanel

Buat komponen panel rencana serah terima untuk karyawan

Buat komponen UI `LeaveHandoverPanel` yang menampilkan daftar permintaan cuti milik aktor (karyawan) yang belum memiliki rencana serah terima (`!r.handoverToId || !r.handoverTasks`), beserta formulir untuk memilih karyawan pengganti (`handoverToId`) dari daftar `employees` dan input teks deskripsi pekerjaan yang diserahkan (`handoverTasks`). Ketika disimpan, komponen memanggil `submitHandoverPlan` dari `frontend/lib/api.ts` dan memicu callback `onSaved(updated)` untuk memperbarui status.

- Menampilkan daftar pengajuan cuti milik pengguna yang belum memiliki serah terima
- Menyediakan pilihan karyawan pengganti dan textarea untuk deskripsi tugas
- Memanggil `submitHandoverPlan` saat formulir diserahkan dan memanggil `onSaved` setelah respons berhasil

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { submitHandoverPlan, type Employee, type LeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHandoverPanelProps {
  actorId: string;
  employees: Employee[];
  requests: LeaveRequest[];
  onSaved: (req: LeaveRequest) => void;
}

export function LeaveHandoverPanel({ actorId, employees, requests, onSaved }: LeaveHandoverPanelProps) {
  const needsHandover = requests.filter(
    (r) => r.employeeId === actorId && (!r.handoverToId || !r.handoverTasks)
  );
  if (needsHandover.length === 0) return null;

  return (
    <section className="leave-card" aria-labelledby="leave-handover-title">
      <h2 id="leave-handover-title">Isi rencana serah terima</h2>
      <ul className="leave-review">
        {needsHandover.map((r) => (
          <HandoverItem key={r.id} actorId={actorId} request={r} employees={employees} onSaved={onSaved} />
        ))}
      </ul>
    </section>
  );
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan LeaveHandoverPanel ke dalam tampilan workspace cuti

Impor `LeaveHandoverPanel` ke dalam `LeaveWorkspace`. Tempatkan komponen di tampilan karyawan atau pada grid yang relevan, berikan props `actorId`, `employees`, `requests`, dan handler update untuk memperbarui state `requests` setelah pengisian serah terima berhasil.

- Panel rencana serah terima muncul pada halaman jika ada cuti yang memerlukan serah terima
- Setelah rencana serah terima berhasil dikirim, data permintaan cuti di daftar terbarui

```tsx
import { LeaveHandoverPanel } from "./leave-handover-panel";

// di dalam LeaveWorkspace:
const handleHandoverSaved = (updated: LeaveRequest) => {
  setRequests((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
};

// dalam return JSX di kolom/grid karyawan:
<LeaveHandoverPanel
  actorId={actorId}
  employees={employees}
  requests={requests}
  onSaved={handleHandoverSaved}
/>
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi serah terima pada tabel daftar cuti

Tambahkan kolom 'Serah Terima' pada `LeaveList` untuk menampilkan status atau karyawan pengganti dan ringkasan serah terima dari properti `r.handoverToId` dan `r.handoverTasks`.

- Kolom serah terima muncul di tabel daftar permintaan cuti
- Menampilkan 'Sudah diisi' jika `handoverToId` ada dan 'Belum diisi' jika kosong

```tsx
// Tambahkan header:
<th scope="col">Serah Terima</th>

// Tambahkan cell di row:
<td className="leave-muted">
  {r.handoverToId ? (
    <span title={r.handoverTasks}>Sudah diisi</span>
  ) : (
    <span className="leave-status leave-status--submitted">Belum diisi</span>
  )}
</td>
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan styling untuk formulir dan item serah terima

Tambahkan aturan CSS untuk kelas-kelas spesifik serah terima bila diperlukan, memastikan layout form serah terima tersusun rapi di dalam card panel.

- Komponen serah terima menggunakan spasi dan styling yang konsisten dengan tema kartu aplikasi

```css
.leave-handover__item {
  display: grid;
  gap: 12px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--color-line);
}

.leave-handover__actions {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
}
```

## S12 [test] MODIFY backend/internal/leave/leavetest/store.go · Store.SaveHandover

Tambahkan method SaveHandover pada test store in-memory

Perbarui `backend/internal/leave/leavetest/store.go` dengan mengimplementasikan method `SaveHandover(ctx context.Context, id, handoverTo, tasks, actorID, trace string) error` dan method `FindByID(ctx context.Context, id string) (domain.LeaveRequest, error)` (atau delegasikan ke `Request`). Update properti `HandoverToID` dan `HandoverTasks` pada map `Saved[id]`, serta simpan trace event (`trace`) ke dalam slice `Log` agar service test dan handler test dapat memverifikasi penyimpanan rencana serah terima.

- Store in-memory mengimplementasikan `SaveHandover` dan `FindByID` sesuai signature pada application service.
- `s.Saved[id]` terupdate dengan `HandoverToID` dan `HandoverTasks` yang sesuai.
- Event baru tercatat pada `s.Log` dengan trace `domain.TraceHandover` (LV-020).

```go
func (s *Store) FindByID(ctx context.Context, id string) (domain.LeaveRequest, error) {
	return s.Request(ctx, id)
}

func (s *Store) SaveHandover(_ context.Context, id, handoverTo, tasks, actorID, trace string) error {
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.HandoverToID = handoverTo
	r.HandoverTasks = tasks
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitHandover

Tambahkan unit test untuk method SubmitHandover pada Service

Tambahkan test function `TestSubmitHandover` pada `backend/internal/leave/application/service_test.go`. Uji skenario sukses di mana aktor memasukkan `HandoverToID` dan `HandoverTasks`, pastikan request terupdate dan event trace `domain.TraceHandover` ("LV-020") tercatat di `store.Log`. Tambahkan juga skenario penolakan jika aktor bukan pemohon cuti (`domain.ErrForbidden`), jika `HandoverToID` kosong (`domain.ErrHandoverToRequired`), atau jika `HandoverTasks` kosong (`domain.ErrHandoverTasksRequired`).

- Test `TestSubmitHandover` lolos tanpa error.
- Pemanggilan dengan field kosong mengembalikan error domain yang tepat.
- Pemanggilan dari user bukan pemilik permintaan cuti ditolak dengan `ErrForbidden`.
- Trace log diverifikasi memuat `LV-020`.

```go
func TestSubmitHandover(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("submit: %v", err)
	}

	hover := HandoverInput{HandoverToID: "e-dimas", HandoverTasks: "Handle support tickets"}
	updated, err := svc.SubmitHandover(context.Background(), "e-rina", req.ID, hover)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if updated.HandoverToID != "e-dimas" || updated.HandoverTasks != "Handle support tickets" {
		t.Fatalf("unexpected result: %+v", updated)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != domain.TraceHandover {
		t.Fatalf("want LV-020 event, got %+v", store.Log)
	}

	// Test rejection when actor is not owner
	_, err = svc.SubmitHandover(context.Background(), "e-budi", req.ID, hover)
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitHandoverEndpoint

Tambahkan HTTP handler test untuk endpoint POST /leave-requests/{id}/handover

Tambahkan unit/integration test HTTP pada `backend/internal/leave/adapter/http/handler_test.go` untuk memverifikasi endpoint `POST /leave-requests/{id}/handover`. Buat permohonan cuti terlebih dahulu via `call(..., "POST", "/leave-requests", "e-rina", ...)` (atau gunakan path route yang didaftarkan), lalu panggil `POST /leave-requests/{id}/handover` dengan payload JSON `{"handover_to_id":"e-dimas","handover_tasks":"Mengerjakan tiket bug"}` dan header aktor `e-rina`. Pastikan response status adalah 200 OK dan body data memuat data `handover_to_id` dan `handover_tasks`.

- Request `POST /leave-requests/{id}/handover` mengembalikan status 200 OK.
- Response JSON berisi objek data yang mencantumkan field serah terima.
- Log event mencatat trace `LV-020`.

```go
func TestSubmitHandoverEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	handoverPayload := `{"handover_to_id":"e-dimas","handover_tasks":"Deploy release patch"}`
	code, body = call(t, h, "POST", "/leave-requests/"+id+"/handover", "e-rina", handoverPayload)
	if code != http.StatusOK {
		t.Fatalf("handover: %d %v", code, body)
	}
	data := body["data"].(map[string]any)
	if data["handover_to_id"] != "e-dimas" || data["handover_tasks"] != "Deploy release patch" {
		t.Fatalf("unexpected response: %+v", data)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-020" {
		t.Fatalf("unexpected log: %+v", store.Log)
	}
}
```

## S15 [test] MODIFY frontend/lib/api.test.ts · describe('api')

Tambahkan unit test frontend untuk client API submitHandoverPlan

Tambahkan pengujian di `frontend/lib/api.test.ts` untuk memverifikasi fungsi `submitHandoverPlan`. Uji bahwa request mengirimkan method POST ke `/leave-requests/${id}/handover`, header `X-Actor-Id` terisi id aktor, dan body JSON memuat `{ handover_to_id, handover_tasks }`.

- Unit test `submitHandoverPlan` berjalan sukses.
- URL, method HTTP, header, dan format JSON body diverifikasi sesuai implementasi client API.

```ts
it("submits the handover plan as the actor", async () => {
  const fetchMock = reply(200, { data: { id: "r1", handoverToId: "e-dimas", handoverTasks: "Pekerjaan tiket" } });
  const res = await submitHandoverPlan("e-rina", "r1", "e-dimas", "Pekerjaan tiket");

  expect(res).toEqual({ id: "r1", handoverToId: "e-dimas", handoverTasks: "Pekerjaan tiket" });
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/handover");
  expect(init.method).toBe("POST");
  expect(init.headers["X-Actor-Id"]).toBe("e-rina");
  expect(JSON.parse(init.body)).toEqual({ handover_to_id: "e-dimas", handover_tasks: "Pekerjaan tiket" });
});
```

## S16 [test] CREATE frontend/features/leave/leave-handover-panel.test.tsx

Buat unit test komponen LeaveHandoverPanel

Buat file pengujian baru `frontend/features/leave/leave-handover-panel.test.tsx` untuk menguji fungsionalitas komponen `LeaveHandoverPanel`. Uji skenario: (1) Menampilkan form rencana serah terima hanya untuk request milik aktor yang belum memiliki serah terima (`!handoverToId || !handoverTasks`), (2) Tidak me-render apapun jika semua permohonan sudah memiliki serah terima, (3) Memvalidasi pemilihan pengganti dan pengisian deskripsi pekerjaan sebelum submit, dan memanggil `submitHandoverPlan` dengan argumen yang benar saat form di-submit.

- Komponen menampilkan form pengisian rencana serah terima untuk permohonan yang belum lengkap serah terimanya.
- Pemanggilan `submitHandoverPlan` tervalidasi dengan data pilihan pengganti dan deskripsi pekerjaan.
- `onSaved` terpanggil setelah response berhasil diterima.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverPanel } from "./leave-handover-panel";

const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];
const request: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Acara keluarga",
  status: "SUBMITTED",
  createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverPanel", () => {
  it("renders handover form and submits updated handover plan", async () => {
    const submitMock = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({
      ...request,
      handoverToId: "e-dimas",
      handoverTasks: "Bantu support tiket",
    });
    const onSaved = vi.fn();
    render(<LeaveHandoverPanel actorId="e-rina" employees={employees} requests={[request]} onSaved={onSaved} />);

    expect(screen.getByRole("heading", { name: "Isi rencana serah terima" })).toBeInTheDocument();
    const user = userEvent.setup();
    await user.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await user.type(screen.getByRole("textbox"), "Bantu support tiket");
    await user.click(screen.getByRole("button", { name: /simpan|kirim/i }));

    expect(submitMock).toHaveBeenCalledWith("e-rina", "r1", "e-dimas", "Bantu support tiket");
    expect(onSaved).toHaveBeenCalled();
  });
});
```

## Risiko

- Apakah status cuti memiliki enum baru (misalnya 'HANDOVER_PENDING' atau 'FINAL') saat rencana serah terima belum diisi, mengingat BPMN hanya mencatat 'Cuti baru final setelah rencana ini diisi' tanpa mengubah constraint CHECK status secara eksplisit?
- Apakah rencana serah terima wajib diisi langsung saat pengajuan cuti awal atau dapat diisi kapan saja sebelum persetujuan akhir manajer?
- BPMN mencatat 'Cuti baru final setelah rencana ini diisi', namun BPMN tidak mendefinisikan perubahan status eksplisit (misal status baru seperti PENDING_HANDOVER) atau apakah persetujuan manajer harus menunggu rencana serah terima ini. Diperlukan konfirmasi proses apakah serah terima memblokir transisi status tertentu.
- Apakah pengisian rencana serah terima dapat dilakukan sebelum atau harus sesudah persetujuan manajer? Diagram BPMN menambahkan parallelGateway, sehingga pengisian serah terima dan peninjauan manajer dapat berjalan secara paralel, tetapi konfirmasi ke pembuat model BPMN disarankan.
- BPMN menyebut 'Cuti baru final setelah rencana ini diisi', namun BPMN tidak menspesifikasikan status eksplisit baru untuk permohonan cuti (misal: apakah status persetujuan manager menunggu serah terima diisi atau keduanya berjalan paralel via parallelGateway). Rencana pengujian mengasumsikan serah terima dapat diisi pada permohonan milik pemohon cuti yang aktif.
