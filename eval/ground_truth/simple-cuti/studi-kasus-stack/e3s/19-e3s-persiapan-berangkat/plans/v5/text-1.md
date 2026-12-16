# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_handover_preparation.up.sql

Buat migrasi skema tabel persiapan cuti dan kolom status baru

Menambahkan kolom dan tabel untuk mencatat persiapan keberangkatan cuti panjang (>= 5 hari). Menambahkan kolom atau tabel pendukung jika diperlukan, serta memperbarui constraint status pada leave_requests jika terdapat status transisi persiapan. Berdasarkan BPMN, setelah disetujui (LV-003), jika lama cuti >= 5 hari, pemohon wajib melakukan persiapan: pengembalian barang inventaris (maks 200 karakter) dan/atau pengalihan surel kantor (ke karyawan lain). Buat tabel `leave_preparations` yang mereferensikan `leave_requests(id)` dan `employees(id)` dengan kolom `inventory_returned` (TEXT, maks 200 karakter) dan `email_delegatee_id` (TEXT REFERENCES employees(id)), serta waktu pengisian.

- Migrasi 000003_handover_preparation.up.sql dapat dijalankan tanpa error di PostgreSQL
- Tabel leave_preparations memiliki foreign key ke leave_requests dan employees
- Constraint panjang inventory_notes tidak melebihi 200 karakter
- Check constraint memastikan minimal satu persiapan dipilih (inventory_notes atau email_delegatee_id tidak bernilai NULL)

```sql
CREATE TABLE leave_preparations (
    request_id UUID PRIMARY KEY REFERENCES leave_requests(id) ON DELETE CASCADE,
    inventory_notes VARCHAR(200),
    email_delegatee_id TEXT REFERENCES employees(id),
    submitted_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_prep_not_empty CHECK (
        inventory_notes IS NOT NULL OR email_delegatee_id IS NOT NULL
    )
);
```

## S2 [db] CREATE backend/migrations/000003_handover_preparation.down.sql

Buat migrasi rollback tabel persiapan cuti

Menghapus tabel `leave_preparations` yang dibuat pada file up migration.

- Migrasi down dapat dijalankan dan menghapus tabel leave_preparations dengan bersih

```sql
DROP TABLE IF EXISTS leave_preparations;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Tambahkan method penyimpanan dan pembacaan persiapan cuti pada Store postgres

Memperbarui Store PostgreSQL untuk menambahkan fungsi `SavePreparation(ctx context.Context, prep domain.LeavePreparation) error` dan membaca data persiapan saat mengambil detail permohonan cuti. Operasi penyimpanan persiapan harus memvalidasi bahwa delegasi bukan pemohon sendiri dan mencatat audit event jika berlaku.

- Fungsi SavePreparation berhasil mengeksekusi insert/update ke tabel leave_preparations
- Query mengembalikan error terbungkus dengan format 'save preparation: %w'

```go
func (s Store) SavePreparation(ctx context.Context, prep domain.LeavePreparation) error {
	query := `
		INSERT INTO leave_preparations (request_id, inventory_notes, email_delegatee_id, submitted_at)
		VALUES ($1, $2, $3, $4)
		ON CONFLICT (request_id) DO UPDATE 
		SET inventory_notes = EXCLUDED.inventory_notes,
		    email_delegatee_id = EXCLUDED.email_delegatee_id,
		    submitted_at = EXCLUDED.submitted_at`
	_, err := s.Pool.Exec(ctx, query, prep.RequestID, prep.InventoryNotes, prep.EmailDelegateeID, prep.SubmittedAt)
	if err != nil {
		return fmt.Errorf("save preparation: %w", err)
	}
	return nil
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeavePreparation

Tambahkan entitas domain LeavePreparation dan error validasi terkait

Definisikan tipe struct `LeavePreparation` yang memuat field `RequestID`, `InventoryNotes` (*string), `EmailDelegateeID` (*string), dan `SubmittedAt`. Tambahkan konstanta BPMN trace element `TraceReturnInventory = "LV-027"` dan `TraceForwardEmail = "LV-028"`. Tambahkan error domain `ErrPrepEmpty`, `ErrPrepInventoryTooLong`, `ErrPrepSelfDelegate`, dan `ErrPrepNotAllowed`. Buat fungsi validasi `NewPreparation(req LeaveRequest, actor Employee, inventoryNotes *string, delegateeID *string, now time.Time) (LeavePreparation, error)` yang memastikan: status cuti adalah APPROVED, lama cuti >= 5 hari, pemohon adalah actor sendiri, minimal salah satu dari inventoryNotes atau delegateeID diisi (NOTE-GW-LV-PERSIAPAN-SPLIT), panjang inventoryNotes <= 200 karakter (NOTE-LV-027), dan delegateeID bukan ID milik pemohon sendiri (NOTE-LV-028).

- Domain mengembalikan ErrPrepEmpty jika inventoryNotes dan delegateeID kosong
- Domain mengembalikan ErrPrepSelfDelegate jika delegateeID sama dengan actor.ID
- Domain mengembalikan ErrPrepInventoryTooLong jika inventoryNotes melebihi 200 karakter
- Domain mengembalikan ErrPrepNotAllowed jika req.Days < 5 atau status bukan APPROVED

```go
const (
	TraceReturnInventory = "LV-027"
	TraceForwardEmail     = "LV-028"
)

var (
	ErrPrepEmpty            = errors.New("minimal satu persiapan harus diisi")
	ErrPrepInventoryTooLong  = errors.New("catatan inventaris maksimal 200 karakter")
	ErrPrepSelfDelegate     = errors.New("email tidak boleh dialihkan ke diri sendiri")
	ErrPrepNotAllowed       = errors.New("persiapan cuti tidak berlaku untuk pengajuan ini")
)

type LeavePreparation struct {
	RequestID        string
	InventoryNotes   *string
	EmailDelegateeID *string
	SubmittedAt      time.Time
}

func NewPreparation(req LeaveRequest, actor Employee, inventoryNotes *string, delegateeID *string, now time.Time) (LeavePreparation, error) {
	if req.EmployeeID != actor.ID || req.Status != StatusApproved || req.Days < 5 {
		return LeavePreparation{}, ErrPrepNotAllowed
	}
	if (inventoryNotes == nil || strings.TrimSpace(*inventoryNotes) == "") && (delegateeID == nil || strings.TrimSpace(*delegateeID) == "") {
		return LeavePreparation{}, ErrPrepEmpty
	}
	if inventoryNotes != nil && len([]rune(strings.TrimSpace(*inventoryNotes))) > 200 {
		return LeavePreparation{}, ErrPrepInventoryTooLong
	}
	if delegateeID != nil && strings.TrimSpace(*delegateeID) == actor.ID {
		return LeavePreparation{}, ErrPrepSelfDelegate
	}
	return LeavePreparation{RequestID: req.ID, InventoryNotes: inventoryNotes, EmailDelegateeID: delegateeID, SubmittedAt: now}, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Prepare

Tambahkan method Prepare pada Service application

Definisikan `PrepareInput` dengan field `InventoryNotes *string` dan `EmailDelegateeID *string`. Tambahkan method `Prepare(ctx context.Context, actorID, requestID string, in PrepareInput) (domain.LeavePreparation, error)` pada `Service`. Method ini memverifikasi aktor, mengambil data cuti dari `Store.FindByID(ctx, requestID)`, memanggil `domain.NewPreparation(...)`, dan memanggil `Store.SavePreparation(ctx, prep)` yang telah disediakan oleh layer DB.

- Method Service.Prepare menolak pengajuan persiapan jika aktor tidak ditemukan atau tidak memiliki akses
- Method Service.Prepare berhasil menyimpan persiapan cuti via Store.SavePreparation saat data valid
- Method Service.Prepare mengembalikan error domain saat aturan NewPreparation dilanggar

```go
type PrepareInput struct {
	InventoryNotes   *string `json:"inventory_notes"`
	EmailDelegateeID *string `json:"email_delegatee_id"`
}

func (s Service) Prepare(ctx context.Context, actorID, requestID string, in PrepareInput) (domain.LeavePreparation, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeavePreparation{}, err
	}
	req, err := s.Store.FindByID(ctx, requestID)
	if err != nil {
		return domain.LeavePreparation{}, err
	}
	prep, err := domain.NewPreparation(req, actor, in.InventoryNotes, in.EmailDelegateeID, s.Now())
	if err != nil {
		return domain.LeavePreparation{}, err
	}
	if err := s.Store.SavePreparation(ctx, prep); err != nil {
		return domain.LeavePreparation{}, err
	}
	return prep, nil
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · prepare

Daftarkan endpoint HTTP POST /api/v1/leave-requests/{id}/prepare

Tambahkan pendaftaran rute `POST /api/v1/leave-requests/{id}/prepare` pada `Handler.Register` yang memetakan ke fungsi handler baru `prepare`. Fungsi `prepare` mengekstrak `id` dari path parameter `r.PathValue("id")`, men-decode payload `application.PrepareInput`, memanggil `h.Service.Prepare(r.Context(), actor(r), id, in)`, menangani error domain dengan memetakan `domain.ErrPrep*` ke HTTP 400 Bad Request / 403 Forbidden, dan mengembalikan HTTP 200 OK beserta data persiapan jika sukses.

- Request POST /api/v1/leave-requests/{id}/prepare dengan body valid mengembalikan HTTP 200 OK dengan format {"data": ...}
- Request dengan header X-Actor-Id yang bukan pemohon cuti menghasilkan respons error 403 Forbidden
- Payload yang tidak valid (misal inventaris > 200 karakter atau kedua field kosong) menghasilkan respons HTTP 400 Bad Request

```go
// Pada Register(mux *http.ServeMux):
// mux.HandleFunc("POST /api/v1/leave-requests/{id}/prepare", h.prepare) // LV-027 & LV-028

func (h Handler) prepare(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.PrepareInput
	if !decode(w, r, &in) {
		return
	}
	prep, err := h.Service.Prepare(r.Context(), actor(r), id, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": prep})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · prepareLeaveRequest

Tambahkan method API frontend prepareLeaveRequest

Definisikan interface `LeavePreparationInput` dengan field `inventory_notes?: string` dan `email_delegatee_id?: string`. Definisikan interface `LeavePreparation` yang memuat `request_id`, `inventory_notes`, `email_delegatee_id`, dan `submitted_at`. Tambahkan fungsi `prepareLeaveRequest(actorId: string, id: string, input: LeavePreparationInput): Promise<LeavePreparation>` yang mengirimkan `POST /leave-requests/${id}/prepare` melalui fungsi helper `api`.

- Fungsi prepareLeaveRequest memanggil endpoint POST /leave-requests/${id}/prepare dengan header actorId dan payload JSON yang sesuai
- Mengembalikan Promise dengan tipe data LeavePreparation

```typescript
export interface LeavePreparationInput {
  inventory_notes?: string;
  email_delegatee_id?: string;
}

export interface LeavePreparation {
  request_id: string;
  inventory_notes: string | null;
  email_delegatee_id: string | null;
  submitted_at: string;
}

/** LV-027 & LV-028 Persiapan keberangkatan cuti */
export function prepareLeaveRequest(
  actorId: string,
  id: string,
  input: LeavePreparationInput
): Promise<LeavePreparation> {
  return api<LeavePreparation>(`/leave-requests/${id}/prepare`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] CREATE frontend/features/leave/leave-preparation-panel.tsx · LeavePreparationPanel

Buat komponen form persiapan keberangkatan cuti (LV-027 dan LV-028)

Buat komponen `LeavePreparationPanel` yang menerima `actorId: string`, `requests: LeaveRequest[]`, `employees: Employee[]`, dan callback `onPrepared: () => void`. Komponen menyaring pengajuan cuti milik aktor (`r.employeeId === actorId`), berstatus `APPROVED`, dan berdurasi cuti 5 hari atau lebih (`r.days >= 5`). Untuk setiap pengajuan yang memenuhi syarat, sediakan form persiapan: input checkbox untuk memilih persiapan (kembalikan barang inventaris LV-027 dan/atau alihkan surel kantor LV-028), textarea inventaris (maks 200 karakter, NOTE-LV-027), dan dropdown karyawan lain selain aktor sendiri (NOTE-LV-028). Form memvalidasi bahwa minimal satu persiapan dipilih (NOTE-GW-LV-PERSIAPAN-SPLIT), lalu mengirimkan input via `prepareLeaveRequest` dari `@/lib/api`.

- Komponen tidak muncul jika pemohon tidak memiliki pengajuan berstatus APPROVED dengan days >= 5.
- Menampilkan daftar karyawan selain actorId pada opsi alih surel.
- Validasi form menolak submit jika tidak ada opsi persiapan yang dipilih atau jika inventaris melebihi 200 karakter.
- Memanggil prepareLeaveRequest dan onPrepared ketika pengiriman data berhasil.

```tsx
import { useState, type FormEvent } from "react";
import { type Employee, type LeaveRequest, prepareLeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface LeavePreparationPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onPrepared: () => void;
}

export function LeavePreparationPanel({ actorId, requests, employees, onPrepared }: LeavePreparationPanelProps) {
  const needsPrep = requests.filter((r) => r.employeeId === actorId && r.status === "APPROVED" && r.days >= 5);
  if (needsPrep.length === 0) return null;

  return (
    <section className="leave-card" aria-labelledby="leave-prep-title">
      <h2 id="leave-prep-title">Persiapan cuti panjang</h2>
      <ul className="leave-review">
        {needsPrep.map((req) => (
          <PreparationItem key={req.id} actorId={actorId} request={req} employees={employees} onPrepared={onPrepared} />
        ))}
      </ul>
    </section>
  );
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan LeavePreparationPanel ke dalam LeaveWorkspace

Impor `LeavePreparationPanel` dan tampilkan di grid `LeaveWorkspace` ketika aktor yang sedang aktif bukan manajer atau memiliki pengajuan cuti. Operasikan `actorId`, `requests`, `employees`, dan fungsi callback reload `reload` ke dalam komponen tersebut.

- LeavePreparationPanel dirender pada layar pengajuan cuti.
- Setelah pemohon mengirim persiapan, daftar pengajuan dimuat ulang dengan callback reload.

```tsx
import { LeavePreparationPanel } from "./leave-preparation-panel";

// Di dalam return LeaveWorkspace, pada kolom utama atau samping:
<div className="leave-grid__col">
  <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
  <LeavePreparationPanel actorId={actorId} requests={requests} employees={employees} onPrepared={reload} />
</div>
```

## S10 [style] MODIFY frontend/features/leave/leave.css · .leave-prep

Tambahkan aturan CSS styling untuk kartu dan form persiapan cuti

Tambahkan selector class CSS `.leave-prep`, `.leave-prep__section`, `.leave-prep__checkboxes`, dan `.leave-prep__note` untuk tata letak checkbox persiapan, textarea inventaris dengan batasan karakter, dan seleksi pengalihan surel selaras dengan elemen form yang ada.

- Input checkbox dan input kontrol persiapan tampil rapi dan tidak tumpang tindih.
- Mengikuti variabel tema CSS yang telah ditentukan di globals.css.

```css
.leave-prep {
  display: grid;
  gap: 12px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--color-line);
}

.leave-prep__checkboxes {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.leave-prep__checkboxes label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 500;
  cursor: pointer;
}

.leave-prep__field {
  display: grid;
  gap: 6px;
}
```

## S11 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui in-memory test Store untuk mendukung persiapan cuti

Tambahkan map `Preparations map[string]domain.LeavePreparation` pada struct `Store` dan inisialisasikan di fungsi `NewStore()`. Tambahkan method `SavePreparation(ctx context.Context, prep domain.LeavePreparation) error` serta method pencarian jika diperlukan untuk mendukung pengujian usecase dan handler HTTP tanpa ketergantungan PostgreSQL.

- Store mock mengimplementasikan interface penyimpanan data persiapan cuti
- `NewStore()` menginisialisasi map `Preparations` kosong
- `SavePreparation` menyimpan entitas ke dalam map `Preparations`

```go
// backend/internal/leave/leavetest/store.go

type Store struct {
	People           map[string]domain.Employee
	Saved            map[string]domain.LeaveRequest
	Preparations     map[string]domain.LeavePreparation
	Log              []Event
	FailWithConflict bool
}

func (s *Store) SavePreparation(_ context.Context, prep domain.LeavePreparation) error {
	if s.Preparations == nil {
		s.Preparations = make(map[string]domain.LeavePreparation)
	}
	s.Preparations[prep.RequestID] = prep
	return nil
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestNewPreparation

Tambahkan unit test domain untuk validasi LeavePreparation

Tambahkan fungsi test `TestNewPreparation` pada `leave_request_test.go`. Uji aturan BPMN untuk persiapan cuti: (1) sukses jika pengajuan cuti >= 5 hari dan aktor adalah pemohon, (2) gagal dengan `ErrPrepNotAllowed` jika cuti < 5 hari, belum disetujui, atau aktor bukan pemohon, (3) gagal dengan `ErrPrepEmpty` jika kedua pilihan kosong (NOTE-GW-LV-PERSIAPAN-SPLIT), (4) gagal dengan `ErrPrepInventoryTooLong` jika catatan inventaris > 200 karakter (NOTE-LV-027), dan (5) gagal dengan `ErrPrepSelfDelegate` jika surel dialihkan ke pemohon sendiri (NOTE-LV-028).

- `NewPreparation` mengembalikan error saat cuti < 5 hari
- `NewPreparation` mengembalikan error `ErrPrepEmpty` saat inventaris dan delegasi kosong
- `NewPreparation` mengembalikan error `ErrPrepInventoryTooLong` saat panjang karakter > 200
- `NewPreparation` mengembalikan error `ErrPrepSelfDelegate` saat delegasi surel diarahkan ke aktor sendiri

```go
func TestNewPreparation(t *testing.T) {
	req := LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: StatusApproved, Days: 5}
	inv := "Laptop Lenovo"
	del := "e-dimas"
	prep, err := NewPreparation(req, rina, &inv, &del, now)
	if err != nil || prep.RequestID != "r1" {
		t.Fatalf("unexpected: %v, %+v", err, prep)
	}

	longInv := strings.Repeat("a", 201)
	if _, err := NewPreparation(req, rina, &longInv, nil, now); !errors.Is(err, ErrPrepInventoryTooLong) {
		t.Fatalf("want ErrPrepInventoryTooLong, got %v", err)
	}

	self := "e-rina"
	if _, err := NewPreparation(req, rina, nil, &self, now); !errors.Is(err, ErrPrepSelfDelegate) {
		t.Fatalf("want ErrPrepSelfDelegate, got %v", err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestPrepareLeaveRequest

Tambahkan unit test application service untuk Prepare

Tambahkan unit test `TestPrepareLeaveRequest` pada `service_test.go`. Uji bahwa method `Service.Prepare` berhasil memproses persiapan cuti panjang yang telah disetujui, serta menolak permintaan jika data permohonan tidak ditemukan atau tidak memenuhi kriteria domain.

- `Service.Prepare` mengembalikan struct `domain.LeavePreparation` yang valid
- Data persiapan tersimpan di dalam Store mock
- `Service.Prepare` menghasilkan error jika aktor bukan pemohon atau status cuti bukan disetujui

```go
func TestPrepareLeaveRequest(t *testing.T) {
	store := leavetest.NewStore()
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-rina", Days: 5, Status: domain.StatusApproved,
	}
	svc := service(store)
	inv := "Laptop dan charger"
	got, err := svc.Prepare(context.Background(), "e-rina", "r1", PrepareInput{InventoryNotes: &inv})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if *got.InventoryNotes != inv || store.Preparations["r1"].RequestID != "r1" {
		t.Fatalf("preparation not saved properly: %+v", store.Preparations["r1"])
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestPrepareEndpoint

Tambahkan HTTP handler test untuk POST /api/v1/leave-requests/{id}/prepare

Tambahkan fungsi test `TestPrepareEndpoint` pada `handler_test.go`. Uji endpoint `POST /api/v1/leave-requests/{id}/prepare` dengan payload JSON yang memuat `inventory_notes` dan/atau `email_delegatee_id`. Pastikan endpoint mengembalikan HTTP 200 OK saat input valid, dan HTTP 400 saat input melanggar aturan bisnis (misal panjang inventaris > 200 atau delegasi ke diri sendiri).

- Request POST yang valid mengembalikan HTTP 200 dan data persiapan dalam respons
- Request POST dengan delegasi ke diri sendiri mengembalikan HTTP 400

```go
func TestPrepareEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-rina", Days: 6, Status: domain.StatusApproved,
	}
	h := server(store)

	bodyJSON := `{"inventory_notes":"Monitor dan keyboard","email_delegatee_id":"e-dimas"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests/r1/prepare", "e-rina", bodyJSON)
	if code != http.StatusOK {
		t.Fatalf("prepare status: want 200, got %d %v", code, body)
	}

	badJSON := `{"email_delegatee_id":"e-rina"}`
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/r1/prepare", "e-rina", badJSON)
	if code != http.StatusBadRequest {
		t.Fatalf("self-delegate: want 400, got %d", code)
	}
}
```

## S15 [test] CREATE frontend/features/leave/leave-preparation-panel.test.tsx

Buat unit test komponen LeavePreparationPanel

Buat file test `leave-preparation-panel.test.tsx` untuk menguji komponen `LeavePreparationPanel`. Uji skenario berikut: (1) panel tidak menampilkan apapun jika tidak ada cuti disetujui berdurasi >= 5 hari milik pemohon, (2) panel menampilkan form jika ada pengajuan cuti >= 5 hari yang disetujui, (3) tombol submit dicegah/menampilkan alert jika tidak ada opsi persiapan yang dipilih (NOTE-GW-LV-PERSIAPAN-SPLIT), (4) pemohon dapat memilih kembalikan inventaris (LV-027) dan mengisi teks, (5) pemohon dapat memilih pengalihan surel (LV-028) dan memilih rekan kerja selain dirinya (NOTE-LV-028), (6) memanggil `prepareLeaveRequest` dengan payload yang benar dan mengeksekusi callback `onPrepared`.

- Test memastikan form hanya muncul untuk permohonan berstatus APPROVED dengan durasi >= 5 hari
- Test memastikan opsi karyawan di dropdown delegasi surel mengecualikan aktor yang sedang aktif
- Test memverifikasi pemanggilan fungsi `prepareLeaveRequest` saat form disubmit

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeavePreparationPanel } from "./leave-preparation-panel";

const mockEmployees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

const approvedLongLeave: api.LeaveRequest = {
  id: "r-long",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-20T00:00:00Z",
  endDate: "2026-11-26T00:00:00Z",
  days: 7,
  reason: "Cuti panjang",
  status: "APPROVED",
  createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("LeavePreparationPanel", () => {
  it("renders preparation form for approved leaves of 5+ days", () => {
    render(
      <LeavePreparationPanel
        actorId="e-rina"
        requests={[approvedLongLeave]}
        employees={mockEmployees}
        onPrepared={vi.fn()}
      />
    );
    expect(screen.getByText("Persiapan cuti panjang")).toBeInTheDocument();
  });
});
```

## Risiko

- BPMN tidak mendefinisikan secara eksplisit apakah status cuti berubah (misal status baru seperti 'PENDING_PREPARATION') saat menunggu penyelesaian persiapan inventaris/surel, atau tetap 'APPROVED' sementara persiapan berjalan sebelum pengajuan selesai di LV-007.
- Apakah pengembalian barang inventaris (LV-027) dan pengalihan surel kantor (LV-028) harus dapat diserahkan secara terpisah (dua panggilan endpoint terpisah) atau sekaligus dalam satu formulir persiapan keberangkatan?
- Apakah status pengajuan cuti perlu beralih ke status spesifik (misal PREPARATION_PENDING) atau tetap APPROVED saat persiapan belum dilakukan?
- BPMN tidak mendefinisikan apakah persiapan cuti wajib diselesaikan sebelum tanggal mulai cuti atau apakah cuti dapat tetap berjalan tanpa pengisian persiapan jika karyawan lalai.
- BPMN tidak mendefinisikan secara spesifik apakah persiapan cuti panjang (LV-027 dan LV-028) harus dilakukan satu kali sekaligus dalam form gabungan atau dapat disubmit terpisah dalam dua aksi terpisah.
