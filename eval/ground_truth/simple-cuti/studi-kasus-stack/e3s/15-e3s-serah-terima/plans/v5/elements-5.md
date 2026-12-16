# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_handover_plan.up.sql

Buat migrasi skema untuk rencana serah terima

Menambahkan kolom `handover_to` (referensi ke tabel `employees`) dan `handover_tasks` (teks pekerjaan yang diserahkan) ke dalam tabel `leave_requests`. Kolom ini bersifat opsional saat pengajuan awal dan dapat diisi oleh karyawan.

- Migrasi 000003_handover_plan.up.sql berhasil dieksekusi pada database PostgreSQL.
- Tabel leave_requests memiliki kolom handover_to dan handover_tasks dengan foreign key yang valid ke employees(id).

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_to TEXT REFERENCES employees (id),
    ADD COLUMN handover_tasks TEXT NOT NULL DEFAULT '';
```

## S2 [db] CREATE backend/migrations/000003_handover_plan.down.sql

Buat migrasi rollback untuk rencana serah terima

Menghapus kolom `handover_to` dan `handover_tasks` dari tabel `leave_requests` saat migrasi dibatalkan/di-rollback.

- Migrasi rollback 000003_handover_plan.down.sql dapat dieksekusi tanpa error dan mengembalikan skema tabel leave_requests ke kondisi sebelumnya.

```sql
ALTER TABLE leave_requests
    DROP COLUMN handover_tasks,
    DROP COLUMN handover_to;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri select, scanning, dan tambahkan fungsi penyimpanan serah terima di Postgres Store

Memperbarui konstanta `selectRequest` dan fungsi `scan` agar menyertakan kolom `handover_to` dan `handover_tasks`. Menambahkan method baru `SaveHandover(ctx context.Context, id, handoverTo, handoverTasks, trace string) error` untuk memperbarui rencana serah terima ke database sekaligus mencatat event log pada transaksi yang sama.

- selectRequest memuat kolom handover_to dan handover_tasks.
- scan membaca r.HandoverTo dan r.HandoverTasks tanpa panic atau error tipe data.
- SaveHandover berhasil memperbarui data di tabel leave_requests dan menambahkan entri di leave_events.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.handover_to, ''), r.handover_tasks
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) SaveHandover(ctx context.Context, id, actorID, handoverTo, handoverTasks, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		cmd, err := tx.Exec(ctx, `
UPDATE leave_requests
SET handover_to = $2, handover_tasks = $3
WHERE id = $1`, id, handoverTo, handoverTasks)
		if err != nil {
			return err
		}
		if cmd.RowsAffected() == 0 {
			return domain.ErrNotFound
		}
		return event(ctx, tx, id, actorID, trace, "HANDOVER_SUBMITTED", map[string]string{
			"handover_to": handoverTo,
			"handover_tasks": handoverTasks,
		})
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Tambahkan konstanta TraceHandover, error validasi, dan perbarui struktur LeaveRequest

Tambahkan trace constant `TraceHandover = "LV-020"` untuk melacak eksekusi tugas 'Isi rencana serah terima'. Tambahkan kolom `HandoverTo string` dan `HandoverTasks string` pada struct `LeaveRequest`. Definisikan error domain `ErrHandoverRequired` untuk memvalidasi kelengkapan data rencana serah terima.

- Struct `LeaveRequest` memiliki field `HandoverTo` bertipe string dan `HandoverTasks` bertipe string.
- Konstanta `TraceHandover` bernilai `"LV-020"` tersedia.
- `ErrHandoverRequired` terdefinisi sebagai error domain.

```go
const (
	TraceSubmit   = "LV-001"
	TraceApprove  = "LV-003"
	TraceReject   = "LV-004"
	TraceHandover = "LV-020"
)

var (
	ErrHandoverRequired = errors.New("handover_to and handover_tasks are required")
)

type LeaveRequest struct {
	ID            string
	EmployeeID    string
	EmployeeName  string
	StartDate     time.Time
	EndDate       time.Time
	Days          int
	Reason        string
	Status        Status
	ReviewerID    string
	ReviewNote    string
	CreatedAt     time.Time
	DecidedAt     *time.Time
	HandoverTo    string
	HandoverTasks string
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service.SubmitHandover

Tambahkan interface Store.SaveHandover dan method Service.SubmitHandover

Perbarui interface `Store` pada package application dengan menambahkan method signature `SaveHandover(ctx context.Context, id, actorID, handoverTo, handoverTasks, trace string) error` dan `Get(ctx context.Context, id string) (domain.LeaveRequest, error)`. Definisikan `SubmitHandoverInput` (berisi field `HandoverTo` dan `HandoverTasks`). Implementasikan method `SubmitHandover(ctx context.Context, actorID, requestID string, in SubmitHandoverInput) (domain.LeaveRequest, error)` yang memvalidasi bahwa aktor adalah pemilik permintaan cuti (`actor.ID == req.EmployeeID`), field serah terima tidak kosong, dan memanggil `Store.SaveHandover` menggunakan trace `domain.TraceHandover`.

- Pemanggilan `SubmitHandover` dengan `HandoverTo` atau `HandoverTasks` kosong menghasilkan `domain.ErrHandoverRequired`.
- Pemanggilan `SubmitHandover` oleh pengguna selain pemohon menghasilkan `domain.ErrForbidden`.
- Pemanggilan valid menyimpan rencana serah terima ke store dengan `trace` bernilai `LV-020` dan mengembalikan data permintaan cuti yang diperbarui.

```go
type SubmitHandoverInput struct {
	HandoverTo    string `json:"handover_to"`
	HandoverTasks string `json:"handover_tasks"`
}

func (s Service) SubmitHandover(ctx context.Context, actorID, id string, in SubmitHandoverInput) (domain.LeaveRequest, error) {
	handoverTo := strings.TrimSpace(in.HandoverTo)
	handoverTasks := strings.TrimSpace(in.HandoverTasks)
	if handoverTo == "" || handoverTasks == "" {
		return domain.LeaveRequest{}, domain.ErrHandoverRequired
	}
	req, err := s.Store.Get(ctx, id)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actorID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	if err := s.Store.SaveHandover(ctx, id, actorID, handoverTo, handoverTasks, domain.TraceHandover); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Get(ctx, id)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler.Register

Daftarkan route dan handler endpoint pengisian rencana serah terima

Tambahkan method `submitHandover(w http.ResponseWriter, r *http.Request)` pada struct `Handler` dan daftarkan rutenya pada `Register(mux *http.ServeMux)` dengan endpoint `POST /leave-requests/{id}/handover`. Handler mendekode `application.SubmitHandoverInput`, mengekstrak request ID dari path (menggunakan `r.PathValue("id")`), memanggil `h.Service.SubmitHandover`, dan mengembalikan status 200 OK dengan payload `{"data": updated}` jika berhasil.

- Endpoint `POST /leave-requests/{id}/handover` dapat diakses dan merespons 200 OK dengan format JSON `{"data": LeaveRequest}` saat input valid.
- Jika request body tidak valid atau field yang dibutuhkan kosong, merespons error status 400 Bad Request.
- Jika actor yang mengirim request bukan pemohon cuti, merespons error status 403 Forbidden.

```go
// Pada Handler.Register:
mux.HandleFunc("POST /leave-requests/{id}/handover", h.submitHandover)

// Handler method:
func (h Handler) submitHandover(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.SubmitHandoverInput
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

Tambahkan tipe field handover dan fungsi client API untuk serah terima

Perbarui interface `LeaveRequest` pada `frontend/lib/api.ts` dengan menyertakan `handover_to?: string` dan `handover_tasks?: string`. Tambahkan fungsi `submitHandoverPlan(actorId: string, id: string, handoverTo: string, handoverTasks: string): Promise<LeaveRequest>` yang melakukan request POST ke `/leave-requests/${id}/handover`.

- Interface `LeaveRequest` memuat properti `handover_to` dan `handover_tasks`.
- Fungsi `submitHandoverPlan` mengirimkan HTTP POST ke `/leave-requests/${id}/handover` dengan payload JSON `{ handover_to, handover_tasks }` dan header identitas actor yang sesuai.

```typescript
export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: string;
  reviewer_id: string;
  review_note: string;
  created_at: string;
  decided_at?: string | null;
  handover_to?: string;
  handover_tasks?: string;
}

/** LV-020 Isi rencana serah terima */
export function submitHandoverPlan(
  actorId: string,
  id: string,
  handoverTo: string,
  handoverTasks: string
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify({
      handover_to: handoverTo,
      handover_tasks: handoverTasks,
    }),
  });
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan styling untuk kartu dan item serah terima

Menambahkan style untuk form serah terima (.leave-handover-item, .leave-handover-fields) agar formulir pengisian rencana serah terima pada daftar serah terima tampil selaras dengan kartu review dan kartu form lainnya.

- Class .leave-handover, .leave-handover__item, dan .leave-handover__fields terdefinisi di frontend/features/leave/leave.css
- Layout form serah terima rapi dan konsisten dengan komponen .leave-review__item

```css
.leave-handover {
  list-style: none;
  padding: 0;
  margin: 0;
  display: grid;
  gap: 16px;
}

.leave-handover__item {
  padding: 16px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  display: grid;
  gap: 12px;
  background: var(--color-surface);
}

.leave-handover__fields {
  display: grid;
  gap: 8px;
}
```

## S9 [ui] CREATE frontend/features/leave/leave-handover-panel.tsx · LeaveHandoverPanel

Buat komponen panel rencana serah terima untuk tugas LV-020

Buat komponen `LeaveHandoverPanel` dan subkomponen `HandoverItem` yang menampilkan daftar permohonan cuti milik karyawan yang bersangkutan (`actorId === r.employee_id`) yang belum memiliki serah terima (`!r.handover_to || !r.handover_tasks`). Form mengizinkan pemilihan karyawan pengganti dari daftar karyawan (selain diri sendiri) dan pengisian pekerjaan yang diserahkan, kemudian memanggil `submitHandoverPlan` dari `frontend/lib/api.ts`.

- Menampilkan daftar cuti milik aktor yang belum diisi serah terimanya
- Menampilkan dropdown pemilihan pengganti (daftar karyawan selain aktor)
- Memanggil submitHandoverPlan saat tombol simpan diklik dan menjalankan callback onSubmitted saat berhasil
- Menampilkan pesan error jika pengisian gagal atau form tidak lengkap

```tsx
import { useState, type FormEvent } from "react";
import { submitHandoverPlan, type Employee, type LeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface Props {
  actorId: string;
  employees: Employee[];
  requests: LeaveRequest[];
  onSubmitted: (req: LeaveRequest) => void;
}

export function LeaveHandoverPanel({ actorId, employees, requests, onSubmitted }: Props) {
  const pendingHandover = requests.filter(
    (r) => r.employee_id === actorId && (!r.handover_to || !r.handover_tasks)
  );
  if (pendingHandover.length === 0) return null;

  return (
    <section className="leave-card" aria-labelledby="handover-title">
      <h2 id="handover-title">Isi Rencana Serah Terima (LV-020)</h2>
      <ul className="leave-handover">
        {pendingHandover.map((r) => (
          <HandoverItem key={r.id} actorId={actorId} request={r} employees={employees} onSubmitted={onSubmitted} />
        ))}
      </ul>
    </section>
  );
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi serah terima pada daftar riwayat cuti

Perbarui tabel riwayat permintaan cuti untuk menampilkan informasi serah terima (nama atau ID pengganti serta status kelengkapan serah terima) pada kolom baru atau di samping catatan.

- Header tabel memiliki kolom 'Serah Terima'
- Baris tabel menampilkan identitas pengganti jika sudah diisi, atau 'Belum diisi' jika belum ada

```tsx
                  <tr>
                    {showEmployee && <th scope="col">Karyawan</th>}
                    <th scope="col">Tanggal</th>
                    <th scope="col">Hari</th>
                    <th scope="col">Status</th>
                    <th scope="col">Serah Terima</th>
                    <th scope="col">Catatan</th>
                  </tr>
                </thead>
                <tbody>
                  {requests.map((r) => (
                    <tr key={r.id}>
                      {showEmployee && <td>{r.employee_name}</td>}
                      <td>{formatRange(r.start_date, r.end_date)}</td>
                      <td>{r.days}</td>
                      <td>
                        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
                      </td>
                      <td>{r.handover_to ? `Pengganti: ${r.handover_to}` : <span className="leave-muted">Belum diisi</span>}</td>
                      <td className="leave-muted">{r.review_note || "—"}</td>
                    </tr>
                  ))}
```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan LeaveHandoverPanel ke dalam workspace cuti

Import `LeaveHandoverPanel` dan render di dalam `LeaveWorkspace` untuk aktor yang sedang aktif, memberikan props `actorId`, `employees`, `requests`, dan callback `reload` ketika serah terima berhasil disubmit.

- LeaveHandoverPanel dirender pada tampilan pengguna
- Setelah serah terima berhasil disubmit, daftar permintaan cuti direload secara otomatis

```tsx
          <div className="leave-grid">
            <div className="leave-grid__sidebar">
              <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
              <LeaveHandoverPanel
                actorId={actorId}
                employees={employees}
                requests={requests}
                onSubmitted={reload}
              />
            </div>
            <div className="leave-grid__main">
              {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
```

## S12 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui mock leavetest.Store untuk mendukung Get dan SaveHandover

Tambahkan method Get(ctx context.Context, id string) (domain.LeaveRequest, error) dan SaveHandover(ctx context.Context, id, actorID, handoverTo, handoverTasks, trace string) error pada mock Store leavetest. Implementasi method SaveHandover harus memperbarui data pemohon di map Saved dan mencatat entri Event ke slice Log dengan trace yang diberikan, sehingga mock memenuhi interface application.Store yang diperbarui.

- leavetest.Store mengimplementasikan method Get dan SaveHandover sesuai kontrak interface application.Store.
- Pemanggilan SaveHandover memperbarui field HandoverTo dan HandoverTasks pada rincian data Saved serta menambahkan entri ke Log.

```go
func (s *Store) Get(ctx context.Context, id string) (domain.LeaveRequest, error) {
	return s.Request(ctx, id)
}

func (s *Store) SaveHandover(_ context.Context, id, actorID, handoverTo, handoverTasks, trace string) error {
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.HandoverTo = handoverTo
	r.HandoverTasks = handoverTasks
	s.Saved[id] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return nil
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestSubmitHandover

Tambahkan pengujian unit service untuk SubmitHandover

Tambahkan unit test untuk method SubmitHandover pada Service. Uji kasus sukses di mana aktor (karyawan pemilik cuti) berhasil menyimpan rencana serah terima dan menghasilkan trace domain.TraceHandover ("LV-020") pada store log. Uji kasus penolakan ketika input handoverTo atau handoverTasks kosong (domain.ErrHandoverRequired), dan ketika aktor yang mencoba serah terima bukan pemilik cuti (domain.ErrForbidden).

- TestSubmitHandoverSuccess memverifikasi pembaruan field serah terima dan keberadaan event dengan trace domain.TraceHandover ("LV-020").
- TestSubmitHandoverRejectsForbiddenAndEmpty memvalidasi penolakan dengan domain.ErrForbidden jika aktor bukan pemilik cuti, dan domain.ErrHandoverRequired jika field serah terima kosong.

```go
func TestSubmitHandoverSuccess(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}

	updated, err := svc.SubmitHandover(context.Background(), "e-rina", req.ID, SubmitHandoverInput{
		HandoverTo:    "e-dimas",
		HandoverTasks: "Handle deployment & daily sync",
	})
	if err != nil {
		t.Fatalf("submit handover error: %v", err)
	}
	if updated.HandoverTo != "e-dimas" || updated.HandoverTasks != "Handle deployment & daily sync" {
		t.Fatalf("unexpected updated handover: %+v", updated)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != domain.TraceHandover {
		t.Fatalf("want LV-020 trace event, got %+v", store.Log)
	}
}

func TestSubmitHandoverRejectsForbiddenAndEmpty(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)

	_, err := svc.SubmitHandover(context.Background(), "e-dimas", req.ID, SubmitHandoverInput{HandoverTo: "e-budi", HandoverTasks: "Tasks"})
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	_, err = svc.SubmitHandover(context.Background(), "e-rina", req.ID, SubmitHandoverInput{HandoverTo: "", HandoverTasks: ""})
	if !errors.Is(err, domain.ErrHandoverRequired) {
		t.Fatalf("want ErrHandoverRequired, got %v", err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitHandoverHandler

Tambahkan pengujian handler HTTP endpoint POST /leave-requests/{id}/handover

Tambahkan pengujian integration-level handler HTTP untuk endpoint POST /leave-requests/{id}/handover. Verifikasi bahwa permintaan dengan X-Actor-Id pemilik cuti dan payload JSON serah terima yang valid mengembalikan HTTP 200 OK dengan field data yang terisi handover_to dan handover_tasks. Uji juga skenario ketika request dikirim oleh aktor lain menghasilkan respons error (403 Forbidden).

- Endpoint POST /leave-requests/{id}/handover mengembalikan status HTTP 200 OK dan payload data terisi jika dipanggil pemilik cuti.
- Mengembalikan status HTTP 403 jika aktor header bukan pemilik permintaan cuti.

```go
func TestSubmitHandoverHandler(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	bodyHandover := `{"handover_to":"e-dimas","handover_tasks":"Tugas operasional harian"}`
	code, res := call(t, h, "POST", "/leave-requests/"+id+"/handover", "e-rina", bodyHandover)
	if code != http.StatusOK {
		t.Fatalf("handover failed: status %d body %v", code, res)
	}
	data := res["data"].(map[string]any)
	if data["handover_to"] != "e-dimas" || data["handover_tasks"] != "Tugas operasional harian" {
		t.Fatalf("handover data mismatch: %v", data)
	}

	// Aktor lain tidak diperbolehkan
	code, _ = call(t, h, "POST", "/leave-requests/"+id+"/handover", "e-dimas", bodyHandover)
	if code != http.StatusForbidden {
		t.Fatalf("expected 403 Forbidden, got %d", code)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestSaveHandoverAndTrace

Tambahkan pengujian integrasi database untuk SaveHandover pada postgres.Store

Tambahkan pengujian integrasi database pada postgres.Store untuk method SaveHandover. Uji bahwa SaveHandover berhasil memperbarui kolom handover_to dan handover_tasks di tabel leave_requests, mencatat event 'HANDOVER_SUBMITTED' dengan trace 'LV-020' pada tabel leave_events, serta mengembalikan data serah terima yang benar saat dibaca kembali via method Request.

- SaveHandover berhasil mengupdate kolom handover_to dan handover_tasks di basis data Postgres.
- Event HANDOVER_SUBMITTED dengan trace LV-020 tersimpan di tabel leave_events.
- Method store.Request mengembalikan data dengan nilai HandoverTo dan HandoverTasks yang sesuai.

```go
func TestSaveHandoverAndTrace(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")

	req, _ := domain.NewRequest(rina, time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC), "Acara keluarga", now)
	created, err := store.Create(ctx, req, domain.TraceSubmit)
	if err != nil {
		t.Fatalf("create: %v", err)
	}

	err = store.SaveHandover(ctx, created.ID, "e-rina", "e-dimas", "Serah terima tugas deployment", domain.TraceHandover)
	if err != nil {
		t.Fatalf("save handover: %v", err)
	}

	loaded, err := store.Request(ctx, created.ID)
	if err != nil || loaded.HandoverTo != "e-dimas" || loaded.HandoverTasks != "Serah terima tugas deployment" {
		t.Fatalf("loaded handover mismatch: %+v err: %v", loaded, err)
	}

	var trace string
	err = pool.QueryRow(ctx, `SELECT trace FROM leave_events WHERE request_id = $1::uuid AND event_type = 'HANDOVER_SUBMITTED'`, created.ID).Scan(&trace)
	if err != nil || trace != domain.TraceHandover {
		t.Fatalf("expected trace LV-020, got %q, err: %v", trace, err)
	}
}
```

## S16 [test] CREATE frontend/features/leave/leave-handover-panel.test.tsx

Buat pengujian komponen LeaveHandoverPanel

Buat file pengujian untuk komponen LeaveHandoverPanel. Uji skenario: 1) Menyembunyikan form jika tidak ada cuti milik user yang pending serah terima; 2) Menampilkan form serah terima untuk permohonan milik user yang belum memiliki rencana serah terima; 3) Memanggil API submitHandoverPlan dengan argumen actorId, requestId, pengganti, dan pekerjaan serah terima saat form disubmit.

- LeaveHandoverPanel tidak merender elemen saat semua permintaan cuti sudah memiliki rencana serah terima.
- LeaveHandoverPanel memanggil submitHandoverPlan dengan parameter id pengganti dan deskripsi tugas yang diisi karyawan.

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

const baseRequest: api.LeaveRequest = {
  id: "r1",
  employee_id: "e-rina",
  employee_name: "Rina",
  start_date: "2026-11-17T00:00:00Z",
  end_date: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Acara",
  status: "SUBMITTED",
  reviewer_id: "",
  review_note: "",
  created_at: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverPanel", () => {
  it("renders nothing when there is no pending handover for the actor", () => {
    const completed = { ...baseRequest, handover_to: "e-dimas", handover_tasks: "Docs" };
    const { container } = render(
      <LeaveHandoverPanel actorId="e-rina" employees={employees} requests={[completed]} onSubmitted={vi.fn()} />
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("submits handover plan with chosen delegate and tasks", async () => {
    const submitSpy = vi.spyOn(api, "submitHandoverPlan").mockResolvedValue({ ...baseRequest, handover_to: "e-dimas" });
    const onSubmitted = vi.fn();
    render(
      <LeaveHandoverPanel actorId="e-rina" employees={employees} requests={[baseRequest]} onSubmitted={onSubmitted} />
    );
    const user = userEvent.setup();
    await user.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await user.type(screen.getByRole("textbox"), "Selesaikan bug issue-12");
    await user.click(screen.getByRole("button", { name: /simpan rencana|serahkan/i }));

    expect(submitSpy).toHaveBeenCalledWith("e-rina", "r1", "e-dimas", "Selesaikan bug issue-12");
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

## Risiko

- Apakah pengisian rencana serah terima (LV-020) mengubah status cuti spesifik sebelum GW-LV-SERAH-JOIN atau tetap dalam status approval saat ini? Catatan menyebutkan 'Cuti baru final setelah rencana ini diisi'.
- Catatan BPMN menyebutkan 'Cuti baru final setelah rencana ini diisi' bersamaan dengan parallel gateway (GW-LV-SERAH-SPLIT dan GW-LV-SERAH-JOIN), namun belum dispesifikasikan secara eksplisit apakah status permintaan cuti baru berubah menjadi APPROVED saat kedua cabang (review manajer dan rencana serah terima) selesai atau jika ada status perantara khusus sebelum final.
- BPMN menyatakan bahwa cuti baru 'final' setelah serah terima diisi, tetapi status transisi 'FINAL' belum didefinisikan dalam enum domain/database sehingga UI hanya merefleksikan pengisian field serah terima.
- Apakah pengisian rencana serah terima (LV-020) diperbolehkan sebelum atau sesudah permohonan disetujui (GW-LV-SERAH-SPLIT paralel dengan alur persetujuan manager)? Catatan BPMN hanya menyatakan 'Cuti baru final setelah rencana ini diisi', tetapi tidak mendefinisikan status khusus seperti 'FINALIZED' atau batas waktu pengisian.
