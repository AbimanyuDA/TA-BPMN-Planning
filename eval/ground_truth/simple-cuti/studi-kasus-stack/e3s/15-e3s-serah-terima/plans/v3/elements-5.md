# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_handover_plan.up.sql

Tambahkan kolom rencana serah terima pada tabel leave_requests

Buat migrasi baru untuk menambahkan kolom handover_delegatee_id dan handover_notes pada tabel leave_requests guna mendukung tugas LV-020 (Isi rencana serah terima).

- Migrasi 000003_handover_plan.up.sql berhasil dijalankan pada database postgres.
- Kolom handover_delegatee_id dan handover_notes ada di tabel leave_requests dengan foreign key yang valid ke tabel employees.

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_delegatee_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_notes TEXT NOT NULL DEFAULT '';
```

## S2 [db] CREATE backend/migrations/000003_handover_plan.down.sql

Hapus kolom rencana serah terima pada tabel leave_requests saat rollback

Buat script rollback migrasi untuk menghapus kolom handover_delegatee_id dan handover_notes dari leave_requests.

- Migrasi rollback 000003_handover_plan.down.sql berhasil dijalankan dan menghapus kolom yang ditambahkan.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS handover_delegatee_id,
    DROP COLUMN IF EXISTS handover_notes;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui kueri dan pemindaian data serah terima di adapter Postgres

Perbarui selectRequest, fungsi scan, dan fungsi Create / Update yang relevan di adapter postgres agar menyertakan handover_delegatee_id dan handover_notes.

- Fungsi pembacaan data di Store membaca kolom handover_delegatee_id dan handover_notes tanpa error.
- Hasil scan memetakan nilai kolom serah terima ke domain.LeaveRequest.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.handover_delegatee_id, ''), r.handover_notes
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func scan(row pgx.Row) (domain.LeaveRequest, error) {
	var r domain.LeaveRequest
	err := row.Scan(&r.ID, &r.EmployeeID, &r.EmployeeName, &r.StartDate, &r.EndDate, &r.Days, &r.Reason,
		&r.Status, &r.ReviewerID, &r.ReviewNote, &r.CreatedAt, &r.DecidedAt,
		&r.HandoverDelegateeID, &r.HandoverNotes)
	return r, err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · Handover

Tambah model dan fungsi domain untuk pengisian rencana serah terima

Tambahkan konstanta TraceHandover ("LV-020"), field serah terima (handover_to dan handover_task) pada struct LeaveRequest atau entitas terkait, serta method Handover/SetHandover yang memvalidasi bahwa rencana serah terima diisi oleh pemohon (karyawan bersangkutan), nama pengganti tidak kosong, dan deskripsi pekerjaan tidak kosong.

- Fungsi SubmitHandover mengembalikan error jika employee bukan pemilik permohonan cuti
- Fungsi SubmitHandover menolak input jika handoverTo atau handoverTask kosong
- TraceHandover bernilai 'LV-020'

```go
const TraceHandover = "LV-020"

var (
	ErrHandoverToRequired   = errors.New("handover substitute is required")
	ErrHandoverTaskRequired = errors.New("handover task description is required")
)

func (r LeaveRequest) SubmitHandover(employee Employee, handoverTo, handoverTask string) (LeaveRequest, error) {
	if employee.ID != r.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	handoverTo = strings.TrimSpace(handoverTo)
	if handoverTo == "" {
		return LeaveRequest{}, ErrHandoverToRequired
	}
	handoverTask = strings.TrimSpace(handoverTask)
	if handoverTask == "" {
		return LeaveRequest{}, ErrHandoverTaskRequired
	}
	r.HandoverTo = handoverTo
	r.HandoverTask = handoverTask
	return r, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · SubmitHandover

Implementasikan application service SubmitHandover

Tambahkan struct HandoverInput dan method SubmitHandover pada Service. Method memverifikasi aktor karyawan, mengambil entitas cuti, memanggil logika domain SubmitHandover, lalu menyimpannya ke Store dengan trace domain.TraceHandover.

- Method Service.SubmitHandover berhasil memperbarui data permohonan cuti jika input valid dan aktor sesuai
- Event tersimpan dengan trace tag 'LV-020'

```go
type HandoverInput struct {
	HandoverTo   string `json:"handover_to"`
	HandoverTask string `json:"handover_task"`
}

// SubmitHandover is LV-020 (Isi rencana serah terima).
func (s Service) SubmitHandover(ctx context.Context, actorID string, leaveID string, in HandoverInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.GetByID(ctx, leaveID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	updated, err := req.SubmitHandover(actor, in.HandoverTo, in.HandoverTask)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Update(ctx, updated, domain.TraceHandover)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · submitHandover

Tambah HTTP handler untuk endpoint serah terima cuti

Tambahkan handler `submitHandover` yang membaca leave ID dari URL parameter, mem-parsing body ke `application.HandoverInput` menggunakan fungsi decode, memanggil `s.Service.SubmitHandover`, dan mengembalikan respons JSON.

- Permintaan POST ke handler serah terima berhasil mendecode input HandoverInput
- Mengembalikan status 200 OK dengan payload data LeaveRequest yang diperbarui jika sukses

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

Tambah fungsi pemanggilan API serah terima cuti pada frontend

Tambahkan interface HandoverInput dan fungsi `submitHandoverPlan` pada frontend/lib/api.ts yang mengirim POST request ke endpoint serah terima cuti dengan id permohonan.

- Fungsi submitHandoverPlan mengirimkan method POST ke URL `/leave-requests/${id}/handover` dengan payload JSON yang sesuai
- Mengembalikan Promise<LeaveRequest>

```ts
export interface HandoverInput {
  handover_to: string;
  handover_task: string;
}

/** LV-020 Isi rencana serah terima */
export function submitHandoverPlan(actorId: string, id: string, input: HandoverInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] CREATE frontend/features/leave/leave-handover-panel.tsx · LeaveHandoverPanel

Buat komponen panel pengisian rencana serah terima tugas

Implementasikan komponen UI untuk tugas LV-020 (Isi rencana serah terima). Komponen ini menampilkan daftar cuti milik karyawan saat ini yang memerlukan rencana serah terima dan menyediakan form input nama pengganti serta rincian pekerjaan yang diserahkan.

- Komponen merender judul 'Isi rencana serah terima'
- Menampilkan daftar permintaan cuti karyawan yang belum memiliki serah terima
- Menyediakan field input untuk nama pengganti dan pekerjaan yang diserahkan

```tsx
export function LeaveHandoverPanel({ actorId, requests, onHandoverSubmitted }: LeaveHandoverPanelProps) {
  const pending = requests.filter((r) => r.employeeId === actorId && !r.handoverPlan && r.status !== 'REJECTED');
  return (
    <section className="leave-card" aria-labelledby="handover-title">
      <h2 id="handover-title">Isi rencana serah terima</h2>
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada rencana serah terima yang perlu diisi.</p>
      ) : (
        <ul className="leave-handover-list">
          {pending.map((req) => (
            <HandoverItem key={req.id} actorId={actorId} request={req} onHandoverSubmitted={onHandoverSubmitted} />
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Tampilkan panel serah terima tugas pada layar utama cuti

Impor dan tampilkan komponen LeaveHandoverPanel di dalam LeaveWorkspace di sisi grid karyawan agar karyawan dapat melihat dan mengisi serah terima tugas sesuai alur LV-020.

- Panel LeaveHandoverPanel muncul pada tampilan saat user bertindak sebagai karyawan
- Pemanggilan reload dieksekusi setelah pengisian rencana serah terima berhasil disubmit

```tsx
import { LeaveHandoverPanel } from "./leave-handover-panel";

// di dalam render LeaveWorkspace, dalam kolom/grid karyawan:
<LeaveRequestForm actorId={actorId} onSubmitted={reload} />
<LeaveHandoverPanel actorId={actorId} requests={requests} onHandoverSubmitted={reload} />
```

## S10 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya CSS untuk form dan daftar rencana serah terima

Definisikan aturan gaya untuk kelas .leave-handover-list dan elemen-elemen di dalam panel serah terima agar konsisten dengan tata letak form dan kartu pengajuan cuti yang sudah ada.

- Kelas CSS .leave-handover-list dan .leave-handover__item terdefinisi
- Tampilan form serah terima selaras dengan form dan panel lain pada fitur cuti

```css
.leave-handover-list {
  list-style: none;
  padding: 0;
  margin: var(--space) 0 0;
  display: grid;
  gap: var(--space);
}

.leave-handover__item {
  padding: 12px 0;
  border-bottom: 1px solid var(--color-line);
  display: grid;
  gap: 8px;
}
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestSubmitHandoverPlan

Tambah unit test untuk pengisian rencana serah terima pada domain

Tambahkan unit test di domain leave_request_test.go untuk menguji pemanggilan metode serah terima (LV-020). Uji validasi input (pengganti tidak boleh kosong, rincian pekerjaan wajib diisi) serta perubahan state serah terima.

- Test `TestSubmitHandoverPlan` lolos dan memverifikasi validasi serta penyimpanan data serah terima pada entity `LeaveRequest`.

```go
func TestSubmitHandoverPlan(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara keluarga", now)

	t.Run("success with valid handover details", func(t *testing.T) {
		err := req.SubmitHandover(rina, "e-budi", "Menangani tiket klien", now)
		if err != nil {
			t.Fatalf("unexpected error: %v", err)
		}
		if req.HandoverTo != "e-budi" || req.HandoverTasks != "Menangani tiket klien" {
			t.Fatalf("unexpected handover data: %+v", req)
		}
	})

	t.Run("rejects empty delegate or tasks", func(t *testing.T) {
		err := req.SubmitHandover(rina, "", "", now)
		if !errors.Is(err, ErrHandoverRequired) {
			t.Fatalf("want ErrHandoverRequired, got %v", err)
		}
	})
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitHandoverPlanService

Tambah integration/unit test service untuk pengisian rencana serah terima dan trace LV-020

Tambahkan skenario pengujian di service_test.go untuk metode SubmitHandover pada Application Service, memastikan event audit/trace tersimpan dengan kode LV-020.

- Memanggil service `SubmitHandover` berhasil dan log audit mencatat trace `LV-020`.

```go
func TestSubmitHandoverPlan(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	got, _ := svc.Submit(context.Background(), "e-rina", input)

	err := svc.SubmitHandover(context.Background(), "e-rina", got.ID, SubmitHandoverInput{
		SubstituteID: "e-budi",
		Tasks:        "Mengurus operasional harian",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}

	lastEvent := store.Log[len(store.Log)-1]
	if lastEvent.Trace != "LV-020" {
		t.Fatalf("want LV-020 trace event, got %s", lastEvent.Trace)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitHandoverEndpoint

Tambah HTTP handler test untuk endpoint serah terima

Tambahkan pengujian HTTP handler di handler_test.go untuk endpoint POST /api/v1/leave-requests/{id}/handover, mencakup authorization actor dan status kode respons.

- Endpoint POST /api/v1/leave-requests/{id}/handover merespons dengan HTTP 200 dan payload sukses.

```go
func TestSubmitHandoverEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	handoverBody := `{"substituteId":"e-budi","tasks":"Tiket dan deploy harian"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", handoverBody)
	if code != http.StatusOK {
		t.Fatalf("handover: %d %v", code, body)
	}
	if store.Log[len(store.Log)-1].Trace != "LV-020" {
		t.Fatalf("expected trace LV-020 in store log")
	}
}
```

## S14 [test] CREATE frontend/features/leave/leave-handover-form.test.tsx

Buat komponen test untuk form rencana serah terima

Buat file pengujian React Testing Library untuk form rencana serah terima, menguji validasi field pengganti dan deskripsi pekerjaan serah terima serta pemanggilan API terkait.

- Form serah terima me-render input pengganti dan tugas serta memanggil API submitLeaveHandover dengan argumen yang benar.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  it("submits substitute and tasks for the request", async () => {
    const user = userEvent.setup();
    const submitHandover = vi.spyOn(api, "submitLeaveHandover").mockResolvedValue({} as any);
    const onComplete = vi.fn();

    render(<LeaveHandoverForm requestId="r1" actorId="e-rina" onComplete={onComplete} />);

    await user.type(screen.getByLabelText("Pengganti"), "e-budi");
    await user.type(screen.getByLabelText("Pekerjaan yang Diserahkan"), "Tiket dan laporan");
    await user.click(screen.getByRole("button", { name: "Simpan Rencana" }));

    expect(submitHandover).toHaveBeenCalledWith("r1", "e-rina", {
      substituteId: "e-budi",
      tasks: "Tiket dan laporan",
    });
    expect(onComplete).toHaveBeenCalled();
  });
});
```

## Risiko

- Apakah ada status cuti baru yang harus dimasukkan ke CHECK constraint status (misalnya HANDOVER_PENDING atau sejenisnya) atau status cuti tetap menggunakan status yang ada hingga rencana serah terima selesai?
- Apakah pengisian rencana serah terima dapat dilakukan bersamaan saat pembuatan permohonan atau harus melalui mutasi/endpoint terpisah setelah pengajuan?
- Kapan rencana serah terima (LV-020) harus diisi oleh Karyawan relatif terhadap review Manajer tidak ditentukan secara urutan sekuensial (menggunakan parallel gateway), sehingga apakah persetujuan manajer boleh terjadi mendahului pengisian rencana serah terima perlu konfirmasi spesifikasi bisnis.
- Apakah pengisian rencana serah terima (LV-020) dilakukan paralel langsung bersamaan saat pengajuan cuti dibuat atau baru bisa diisi setelah peninjauan manajer?
- Apakah karyawan pengganti dipilih dari daftar pegawai yang ada (select input) atau diisi teks bebas?
- Apakah rencana serah terima (LV-020) harus diisi sebelum atau sesudah approval manajer, atau dapat berjalan bersamaan secara asinkron di parallel gateway (GW-LV-SERAH-SPLIT hingga GW-LV-SERAH-JOIN)?
- Apakah cuti memiliki status perantara baru (misalnya 'HANDOVER_SUBMITTED' atau menunggu approval dan serah terima secara bersamaan) sebelum mencapai status final 'APPROVED'?
