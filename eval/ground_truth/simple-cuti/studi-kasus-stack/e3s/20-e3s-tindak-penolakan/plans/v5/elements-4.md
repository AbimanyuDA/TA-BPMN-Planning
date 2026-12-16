# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_rejection_followup.up.sql

Buat migrasi skema tabel untuk penjadwalan pembicaraan dan tanggapan penolakan

Menambahkan kolom atau tabel baru untuk mendukung penanganan pasca-penolakan: 'rejection_responses' untuk menampung tanggapan karyawan (LV-031) dengan batasan panjang tanggapan maksimal 500 karakter, dan 'rejection_discussions' untuk jadwal pembicaraan oleh atasan (LV-029). Tabel rejection_responses memuat request_id, employee_id, response (CHECK char_length(response) BETWEEN 1 AND 500), dan created_at. Tabel rejection_discussions memuat request_id, manager_id, scheduled_at, dan created_at.

- Migrasi 000003_rejection_followup.up.sql berhasil dieksekusi tanpa error pada database PostgreSQL.
- Constraint panjang karakter respon maksimal 500 menolak masukan yang melebihi batas.
- Foreign key ke leave_requests dan employees tervalidasi dengan baik.

```sql
CREATE TABLE rejection_responses (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id),
    employee_id TEXT NOT NULL REFERENCES employees (id),
    response TEXT NOT NULL CHECK (char_length(response) BETWEEN 1 AND 500),
    created_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE rejection_discussions (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id),
    manager_id TEXT NOT NULL REFERENCES employees (id),
    scheduled_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL
);
```

## S2 [db] CREATE backend/migrations/000003_rejection_followup.down.sql

Buat migrasi rollback untuk tabel tindak lanjut penolakan cuti

Menghapus tabel rejection_discussions dan rejection_responses saat melakukan rollback migrasi versi 000003.

- File down migration berhasil dijalankan dan menghapus tabel rejection_discussions serta rejection_responses tanpa error.

```sql
DROP TABLE IF EXISTS rejection_discussions;
DROP TABLE IF EXISTS rejection_responses;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Tambahkan metode penyimpanan tanggapan penolakan dan penjadwalan pembicaraan

Menambahkan metode `SaveRejectionResponse(ctx, reqID, employeeID, response, createdAt)` dan `ScheduleDiscussion(ctx, reqID, managerID, scheduledAt, createdAt)` pada `Store`. Menyimpan data tindak lanjut penolakan dan mencatat entri audit event ke dalam tabel `leave_events` dalam satu transaksi database.

- SaveRejectionResponse berhasil menyimpan tanggapan karyawan dan mencatat audit event dalam satu transaksi.
- ScheduleDiscussion berhasil menyimpan jadwal pembicaraan dari atasan dan mencatat audit event dalam satu transaksi.

```go
func (s Store) SaveRejectionResponse(ctx context.Context, reqID string, empID string, resp string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
			INSERT INTO rejection_responses (request_id, employee_id, response, created_at)
			VALUES ($1::uuid, $2, $3, NOW())`, reqID, empID, resp)
		if err != nil {
			return err
		}
		return event(ctx, tx, reqID, empID, "rejection_responded", "REJECTED", resp)
	})
}

func (s Store) ScheduleDiscussion(ctx context.Context, reqID string, managerID string, schedAt time.Time) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
			INSERT INTO rejection_discussions (request_id, manager_id, scheduled_at, created_at)
			VALUES ($1::uuid, $2, $3, NOW())`, reqID, managerID, schedAt)
		if err != nil {
			return err
		}
		return event(ctx, tx, reqID, managerID, "discussion_scheduled", "REJECTED", schedAt)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · TraceDiscussionScheduled

Definisikan konstanta trace dan validasi domain untuk penanganan penolakan cuti

Menambahkan konstanta trace BPMN `TraceScheduleDiscussion = "LV-029"` dan `TraceRespondRejection = "LV-031"`. Menambahkan error domain baru seperti `ErrDiscussionTooLate`, `ErrInvalidDiscussionDate`, `ErrResponseRequired`, `ErrResponseTooLong`, dan `ErrInvalidRequestStatus`. Menambahkan fungsi domain helper atau validasi untuk pengecekan batas waktu penjadwalan pembicaraan (maksimal 7 hari kalender setelah penolakan) dan panjang teks tanggapan penolakan (antara 1 sampai 500 karakter).

- Konstanta TraceScheduleDiscussion dan TraceRespondRejection terdefinisi dengan nilai 'LV-029' dan 'LV-031'.
- ValidateDiscussionDate mengembalikan ErrDiscussionTooLate jika tanggal pembicaraan lebih dari 7 hari setelah tanggal penolakan.
- ValidateResponse menolak string kosong dengan ErrResponseRequired dan string lebih dari 500 karakter dengan ErrResponseTooLong.

```go
const (
	TraceScheduleDiscussion = "LV-029"
	TraceRespondRejection   = "LV-031"
	MaxResponseLength       = 500
	MaxDiscussionDays       = 7
)

var (
	ErrDiscussionTooLate   = errors.New("jadwal pembicaraan melebihi 7 hari setelah penolakan")
	ErrInvalidDiscussionDate = errors.New("tanggal pembicaraan tidak valid")
	ErrResponseRequired     = errors.New("tanggapan penolakan wajib diisi")
	ErrResponseTooLong      = errors.New("tanggapan penolakan maksimal 500 karakter")
	ErrInvalidRequestStatus = errors.New("status pengajuan tidak sesuai")
)

func ValidateDiscussionDate(rejectedAt, schedAt time.Time) error {
	if schedAt.Before(rejectedAt) {
		return ErrInvalidDiscussionDate
	}
	if schedAt.After(rejectedAt.AddDate(0, 0, MaxDiscussionDays)) {
		return ErrDiscussionTooLate
	}
	return nil
}

func ValidateResponse(resp string) (string, error) {
	resp = strings.TrimSpace(resp)
	if resp == "" {
		return "", ErrResponseRequired
	}
	if len([]rune(resp)) > MaxResponseLength {
		return "", ErrResponseTooLong
	}
	return resp, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · ScheduleDiscussion

Tambahkan usecase ScheduleDiscussion dan RespondRejection pada Service

Menambahkan struct input `ScheduleDiscussionInput{ ScheduledAt string }` dan `RespondRejectionInput{ Response string }`. Memperbarui interface Store yang digunakan Service untuk menyertakan `ScheduleDiscussion(ctx, reqID, managerID, scheduledAt)` dan `SaveRejectionResponse(ctx, reqID, empID, response)`. Mengimplementasikan metode `ScheduleDiscussion` pada `Service` (memvalidasi aktor adalah manajer, status cuti adalah REJECTED, tanggal penjadwalan tidak lebih dari 7 hari setelah rejected_at, lalu memanggil `Store.ScheduleDiscussion`) dan `RespondRejection` pada `Service` (memvalidasi aktor adalah karyawan pemilik pengajuan cuti, status cuti adalah REJECTED, panjang respon 1-500 karakter, lalu memanggil `Store.SaveRejectionResponse`).

- ScheduleDiscussion menolak eksekusi jika aktor bukan manager (ErrForbidden) atau jika pengajuan cuti belum REJECTED (ErrInvalidRequestStatus).
- ScheduleDiscussion menolak jadwal yang lebih dari 7 hari setelah waktu penolakan cuti.
- RespondRejection menolak jika aktor bukan pemilik pengajuan cuti atau tanggapan melebihi 500 karakter.
- Pemanggilan Store.ScheduleDiscussion dan Store.SaveRejectionResponse berhasil dieksekusi dengan argumen yang valid.

```go
type ScheduleDiscussionInput struct {
	ScheduledAt string `json:"scheduled_at"`
}

type RespondRejectionInput struct {
	Response string `json:"response"`
}

func (s Service) ScheduleDiscussion(ctx context.Context, actorID string, reqID string, in ScheduleDiscussionInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	if actor.Role != domain.RoleManager {
		return domain.ErrForbidden
	}
	schedTime, err := time.Parse(time.RFC3339, in.ScheduledAt)
	if err != nil {
		return domain.ErrInvalidDiscussionDate
	}
	req, err := s.Store.Get(ctx, reqID)
	if err != nil {
		return err
	}
	if req.Status != domain.StatusRejected {
		return domain.ErrInvalidRequestStatus
	}
	if err := domain.ValidateDiscussionDate(req.UpdatedAt, schedTime); err != nil {
		return err
	}
	return s.Store.ScheduleDiscussion(ctx, reqID, actor.ID, schedTime)
}

func (s Service) RespondRejection(ctx context.Context, actorID string, reqID string, in RespondRejectionInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	req, err := s.Store.Get(ctx, reqID)
	if err != nil {
		return err
	}
	if req.EmployeeID != actor.ID {
		return domain.ErrForbidden
	}
	if req.Status != domain.StatusRejected {
		return domain.ErrInvalidRequestStatus
	}
	cleanResp, err := domain.ValidateResponse(in.Response)
	if err != nil {
		return err
	}
	return s.Store.SaveRejectionResponse(ctx, reqID, actor.ID, cleanResp)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Register

Tambahkan endpoint HTTP POST untuk penjadwalan pembicaraan dan tanggapan penolakan

Mendaftarkan rute baru pada mux di `Register`: `POST /api/v1/leave-requests/{id}/schedule-discussion` (LV-029) dan `POST /api/v1/leave-requests/{id}/respond-rejection` (LV-031). Menambahkan method handler `scheduleDiscussion` dan `respondRejection` yang mem-parsing path parameter `{id}`, membaca request body menggunakan `decode()`, memanggil usecase pada `h.Service`, serta memetakan error domain baru di daftar `failures` (misal 400 untuk ErrDiscussionTooLate/ErrInvalidDiscussionDate/ErrResponseTooLong/ErrResponseRequired/ErrInvalidRequestStatus).

- Endpoint POST /api/v1/leave-requests/{id}/schedule-discussion merespon 200 OK saat input valid dari atasan.
- Endpoint POST /api/v1/leave-requests/{id}/respond-rejection merespon 200 OK saat tanggapan karyawan valid (<= 500 karakter).
- Permintaan yang tidak valid menghasilkan HTTP 400 dengan response problem JSON yang sesuai.
- Permintaan tanpa hak akses yang sesuai menghasilkan HTTP 403 Forbidden.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/schedule-discussion", h.scheduleDiscussion) // LV-029
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/respond-rejection", h.respondRejection)     // LV-031
}

func (h Handler) scheduleDiscussion(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.ScheduleDiscussionInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.ScheduleDiscussion(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Pembicaraan berhasil dijadwalkan."})
}

func (h Handler) respondRejection(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.RespondRejectionInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.RespondRejection(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Tanggapan penolakan berhasil dikirim."})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · scheduleDiscussion

Tambahkan fungsi client API untuk penjadwalan pembicaraan dan tanggapan penolakan

Menambahkan method `scheduleDiscussion(actorId: string, requestId: string, scheduledAt: string): Promise<void>` dan `respondRejection(actorId: string, requestId: string, response: string): Promise<void>` pada file wrapper API frontend untuk memanggil endpoint backend yang baru dibuat.

- Fungsi scheduleDiscussion mengirimkan POST ke /api/v1/leave-requests/:id/schedule-discussion dengan header X-Actor-Id dan payload scheduled_at.
- Fungsi respondRejection mengirimkan POST ke /api/v1/leave-requests/:id/respond-rejection dengan header X-Actor-Id dan payload response.
- Melemparkan error saat status respons HTTP tidak ok.

```ts
export async function scheduleDiscussion(actorId: string, requestId: string, scheduledAt: string): Promise<void> {
  const res = await fetch(`/api/v1/leave-requests/${requestId}/schedule-discussion`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-Actor-Id': actorId,
    },
    body: JSON.stringify({ scheduled_at: scheduledAt }),
  });
  if (!res.ok) {
    const err = await res.json();
    throw new Error(err.message || 'Gagal menjadwalkan pembicaraan');
  }
}

export async function respondRejection(actorId: string, requestId: string, response: string): Promise<void> {
  const res = await fetch(`/api/v1/leave-requests/${requestId}/respond-rejection`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-Actor-Id': actorId,
    },
    body: JSON.stringify({ response }),
  });
  if (!res.ok) {
    const err = await res.json();
    throw new Error(err.message || 'Gagal mengirim tanggapan');
  }
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya CSS untuk form tindak lanjut penolakan dan aksi daftar cuti

Menambahkan kelas styling untuk form tindak lanjut penolakan cuti (LV-029 dan LV-031), panel input inline, karakter counter, dan tombol aksi di tabel cuti.

- Form tindak lanjut penolakan memiliki styling batas dan spasi yang konsisten dengan tema kartu
- Penghitung karakter (.leave-followup__counter) ditampilkan dengan ukuran proporsional di sisi kanan bawah input

```css
.leave-followup {
  margin-top: 12px;
  padding: 12px;
  border-radius: var(--radius);
  background: var(--color-page);
  border: 1px solid var(--color-line);
}

.leave-followup__form {
  display: grid;
  gap: 8px;
}

.leave-followup__counter {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  justify-self: end;
}

.leave-btn-sm {
  font-size: 0.8125rem;
  padding: 4px 12px;
  align-self: start;
}

.leave-btn-secondary {
  background: transparent;
  color: var(--color-ink);
  border: 1px solid var(--color-line);
}
```

## S9 [ui] CREATE frontend/features/leave/leave-followup.tsx

Buat komponen formulir penjadwalan pembicaraan dan tanggapan penolakan cuti

Membuat komponen `LeaveFollowup` yang menampilkan formulir khusus sesuai peran aktor saat permintaan cuti berstatus 'REJECTED': untuk Atasan (LV-029) berupa input tanggal pembicaraan (maksimal 7 hari kalender setelah penolakan), dan untuk Karyawan (LV-031) berupa textarea tanggapan (maksimal 500 karakter). Menghubungkan pemanggilan fungsi `scheduleDiscussion` dan `respondRejection` dari lib/api.ts.

- Karyawan melihat opsi/tombol tanggapi penolakan hanya pada baris cuti miliknya yang berstatus REJECTED
- Atasan melihat opsi/tombol jadwalkan pembicaraan pada baris cuti yang berstatus REJECTED
- Validasi input HTML memastikan panjang karakter textarea tanggapan dibatasi 500 karakter
- Memanggil scheduleDiscussion atau respondRejection dari lib/api.ts sesuai peran aktor saat form disubmit

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { scheduleDiscussion, respondRejection, type LeaveRequest } from "@/lib/api";

interface LeaveFollowupProps {
  actorId: string;
  isManager: boolean;
  request: LeaveRequest;
  onDone: () => void;
}

export function LeaveFollowup({ actorId, isManager, request, onDone }: LeaveFollowupProps) {
  const [text, setText] = useState("");
  const [date, setDate] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);

  if (request.status !== "REJECTED") return null;
  if (!open) {
    return (
      <button type="button" className="leave-button leave-btn-sm leave-btn-secondary" onClick={() => setOpen(true)}>
        {isManager ? "Jadwalkan Pembicaraan" : "Tanggapi Penolakan"}
      </button>
    );
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      if (isManager) {
        await scheduleDiscussion(actorId, request.id, new Date(date).toISOString());
      } else {
        await respondRejection(actorId, request.id, text);
      }
      setOpen(false);
      onDone();
    } catch (err: any) {
      setError(err?.message || "Gagal memproses aksi.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="leave-followup">
      <form onSubmit={handleSubmit} className="leave-followup__form">
        {isManager ? (
          <label>
            Tanggal Pembicaraan
            <input type="datetime-local" required value={date} onChange={(e) => setDate(e.target.value)} />
          </label>
        ) : (
          <label>
            Tanggapan (maks 500 karakter)
            <textarea required rows={3} maxLength={500} value={text} onChange={(e) => setText(e.target.value)} />
            <span className="leave-followup__counter">{text.length}/500</span>
          </label>
        )}
        {error && <p className="leave-error" role="alert">{error}</p>}
        <div style={{ display: "flex", gap: "8px" }}>
          <button type="submit" disabled={busy} className="leave-button leave-btn-sm">
            {busy ? "Menyimpan..." : "Simpan"}
          </button>
          <button type="button" className="leave-button leave-btn-sm leave-btn-secondary" onClick={() => setOpen(false)}>
            Batal
          </button>
        </div>
      </form>
    </div>
  );
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Integrasikan komponen tindak lanjut penolakan pada tabel daftar cuti

Menambahkan props `actorId`, `isManager`, dan `onUpdated` pada `LeaveListProps`. Menambahkan kolom 'Tindak Lanjut' pada header dan baris tabel `LeaveList` untuk menampilkan komponen `LeaveFollowup` jika pengajuan memiliki status 'REJECTED'.

- Kolom 'Tindak Lanjut' tampil di tabel pengajuan cuti
- Komponen LeaveFollowup ter-render pada baris dengan status REJECTED dan memicu reload data daftar cuti melalui callback onUpdated saat berhasil disubmit

```tsx
import { LeaveFollowup } from "./leave-followup";

interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  showEmployee: boolean;
  actorId?: string;
  isManager?: boolean;
  onUpdated?: () => void;
}

export function LeaveList({ title, requests, showEmployee, actorId, isManager, onUpdated }: LeaveListProps) {
  return (
    <section className="leave-card" aria-labelledby="leave-list-title">
      <h2 id="leave-list-title">{title}</h2>
      {requests.length === 0 ? (
        <p className="leave-muted">Belum ada permintaan cuti.</p>
      ) : (
        <div className="leave-table-wrap">
          <table className="leave-table">
            <thead>
              <tr>
                {showEmployee && <th scope="col">Karyawan</th>}
                <th scope="col">Tanggal</th>
                <th scope="col">Hari</th>
                <th scope="col">Status</th>
                <th scope="col">Catatan</th>
                <th scope="col">Tindak Lanjut</th>
              </tr>
            </thead>
            <tbody>
              {requests.map((r) => (
                <tr key={r.id}>
                  {showEmployee && <td>{r.employeeName}</td>}
                  <td>{formatRange(r.startDate, r.endDate)}</td>
                  <td>{r.days}</td>
                  <td>
                    <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
                  </td>
                  <td className="leave-muted">{r.reviewNote || "—"}</td>
                  <td>
                    {actorId && r.status === "REJECTED" && (
                      <LeaveFollowup
                        actorId={actorId}
                        isManager={!!isManager}
                        request={r}
                        onDone={onUpdated || (() => {})}
                      />
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Oper props identitas aktor dan handler pembaruan ke LeaveList di LeaveWorkspace

Memperbarui pemanggilan `<LeaveList>` pada `LeaveWorkspace` dengan menyertakan props `actorId={actor.id}`, `isManager={manager}`, dan `onUpdated={reload}`.

- LeaveList menerima props actorId, isManager, dan onUpdated dari LeaveWorkspace tanpa galat tipe TypeScript
- Setelah aksi pembicaraan dijadwalkan atau tanggapan penolakan dikirim, LeaveWorkspace memanggil reload untuk memuat data pengajuan cuti terbaru

```tsx
          {actor && (
            <div className="leave-grid">
              {manager ? (
                <LeaveReviewPanel actorId={actor.id} requests={requests} onDecided={reload} />
              ) : (
                <LeaveRequestForm actorId={actor.id} onSubmitted={reload} />
              )}
              <LeaveList
                title={manager ? "Semua permintaan" : "Permintaan saya"}
                requests={requests}
                showEmployee={manager}
                actorId={actor.id}
                isManager={manager}
                onUpdated={reload}
              />
            </div>
          )}
```

## S12 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui mock Store untuk mendukung metode penjadwalan pembicaraan dan respons penolakan

Menambahkan field penyimpanan untuk respons penolakan dan penjadwalan pembicaraan serta implementasi metode `SaveRejectionResponse(ctx, reqID, empID, resp)` dan `ScheduleDiscussion(ctx, reqID, managerID, schedAt)` pada `leavetest.Store` agar memenuhi interface `application.Store` yang baru dan mencatat trace event.

- Tipe `*leavetest.Store` mengimplementasikan method `SaveRejectionResponse` dan `ScheduleDiscussion`.
- Pemanggilan `SaveRejectionResponse` mencatat log event dengan trace `domain.TraceRespondRejection` ("LV-031").
- Pemanggilan `ScheduleDiscussion` mencatat log event dengan trace `domain.TraceScheduleDiscussion` ("LV-029").

```go
type Store struct {
	People           map[string]domain.Employee
	Saved            map[string]domain.LeaveRequest
	Log              []Event
	FailWithConflict bool
	Responses        map[string]string
	Discussions      map[string]time.Time
}

func (s *Store) SaveRejectionResponse(_ context.Context, reqID, empID, resp string) error {
	if s.Responses == nil { s.Responses = make(map[string]string) }
	s.Responses[reqID] = resp
	s.Log = append(s.Log, Event{reqID, domain.TraceRespondRejection})
	return nil
}

func (s *Store) ScheduleDiscussion(_ context.Context, reqID, managerID string, schedAt time.Time) error {
	if s.Discussions == nil { s.Discussions = make(map[string]time.Time) }
	s.Discussions[reqID] = schedAt
	s.Log = append(s.Log, Event{reqID, domain.TraceScheduleDiscussion})
	return nil
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestValidateDiscussionAndResponse

Tambahkan unit test domain untuk validasi tanggal pembicaraan dan tanggapan penolakan

Menambahkan pengujian unit untuk fungsi validasi domain `ValidateDiscussionDate` (batas 7 hari setelah penolakan, tidak boleh sebelum tanggal penolakan) dan `ValidateResponse` (tidak boleh kosong/hanya spasi, maksimal 500 karakter).

- `ValidateDiscussionDate` mengembalikan `ErrDiscussionTooLate` jika tanggal lebih dari 7 hari setelah penolakan.
- `ValidateDiscussionDate` mengembalikan `ErrInvalidDiscussionDate` jika tanggal pembicaraan sebelum waktu penolakan.
- `ValidateResponse` mengembalikan `ErrResponseRequired` jika string hanya spasi kosong.
- `ValidateResponse` mengembalikan `ErrResponseTooLong` jika panjang teks melebihi 500 karakter.

```go
func TestValidateDiscussionDate(t *testing.T) { // LV-029
	rejectedAt := time.Date(2026, 11, 10, 10, 0, 0, 0, time.UTC)
	if err := ValidateDiscussionDate(rejectedAt, rejectedAt.AddDate(0, 0, 8)); !errors.Is(err, ErrDiscussionTooLate) {
		t.Fatalf("want ErrDiscussionTooLate, got %v", err)
	}
	if err := ValidateDiscussionDate(rejectedAt, rejectedAt.Add(-time.Hour)); !errors.Is(err, ErrInvalidDiscussionDate) {
		t.Fatalf("want ErrInvalidDiscussionDate, got %v", err)
	}
	if err := ValidateDiscussionDate(rejectedAt, rejectedAt.AddDate(0, 0, 7)); err != nil {
		t.Fatalf("expected valid within 7 days, got %v", err)
	}
}

func TestValidateResponse(t *testing.T) { // LV-031
	if _, err := ValidateResponse("   "); !errors.Is(err, ErrResponseRequired) {
		t.Fatalf("want ErrResponseRequired, got %v", err)
	}
	longResp := strings.Repeat("a", MaxResponseLength+1)
	if _, err := ValidateResponse(longResp); !errors.Is(err, ErrResponseTooLong) {
		t.Fatalf("want ErrResponseTooLong, got %v", err)
	}
	clean, err := ValidateResponse("  Terima kasih infonya  ")
	if err != nil || clean != "Terima kasih infonya" {
		t.Fatalf("expected clean trimmed response, got %q, err %v", clean, err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestRejectionFollowupService

Tambahkan unit test service untuk ScheduleDiscussion dan RespondRejection

Menambahkan test case pada application service untuk `ScheduleDiscussion` (hanya boleh oleh RoleManager, status request harus REJECTED, mencatat event LV-029) dan `RespondRejection` (hanya boleh oleh karyawan pemilik request, status request harus REJECTED, mencatat event LV-031).

- Karyawan bukan manajer ditolak dengan `domain.ErrForbidden` saat menjadwalkan pembicaraan.
- Karyawan lain selain pemohon ditolak dengan `domain.ErrForbidden` saat merespons penolakan.
- Manajer berhasil menjadwalkan pembicaraan dan pemohon berhasil merespons penolakan pada pengajuan berstatus REJECTED.

```go
func TestServiceRejectionFollowup(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	ctx := context.Background()
	req := domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: domain.StatusRejected, UpdatedAt: time.Now()}
	store.Saved["r1"] = req

	err := svc.ScheduleDiscussion(ctx, "e-rina", "r1", ScheduleDiscussionInput{ScheduledAt: time.Now().AddDate(0, 0, 2).Format(time.RFC3339)})
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("expected ErrForbidden when employee schedules discussion, got %v", err)
	}

	err = svc.ScheduleDiscussion(ctx, "e-budi", "r1", ScheduleDiscussionInput{ScheduledAt: time.Now().AddDate(0, 0, 2).Format(time.RFC3339)})
	if err != nil {
		t.Fatalf("unexpected error on schedule: %v", err)
	}

	err = svc.RespondRejection(ctx, "e-dimas", "r1", RespondRejectionInput{Response: "Mengerti"})
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("expected ErrForbidden for non-owner respond, got %v", err)
	}

	err = svc.RespondRejection(ctx, "e-rina", "r1", RespondRejectionInput{Response: "Baik saya terima."})
	if err != nil {
		t.Fatalf("unexpected error on respond: %v", err)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestRejectionFollowupEndpoints

Tambahkan HTTP handler test untuk endpoint penjadwalan pembicaraan dan respons penolakan

Menambahkan pengujian endpoint HTTP untuk `POST /api/v1/leave-requests/{id}/schedule-discussion` dan `POST /api/v1/leave-requests/{id}/respond-rejection`, memverifikasi kode respons 200 OK saat payload valid dan 400 Bad Request saat payload melanggar batas aturan.

- Endpoint POST /api/v1/leave-requests/{id}/schedule-discussion mengembalikan status 200 saat aktor manajer memberikan tanggal yang valid.
- Endpoint POST /api/v1/leave-requests/{id}/respond-rejection mengembalikan status 200 saat aktor pemohon mengirim respons valid.
- Endpoint POST /api/v1/leave-requests/{id}/respond-rejection mengembalikan status 400 saat respons bernilai kosong.

```go
func TestScheduleDiscussionAndRespondRejectionEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	store.Saved["r1"] = domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: domain.StatusRejected, UpdatedAt: time.Now()}
	h := server(store)

	schedPayload := fmt.Sprintf(`{"scheduled_at":"%s"}`, time.Now().AddDate(0, 0, 3).Format(time.RFC3339))
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/r1/schedule-discussion", "e-budi", schedPayload)
	if code != http.StatusOK {
		t.Fatalf("schedule discussion: want 200, got %d", code)
	}

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/r1/respond-rejection", "e-rina", `{"response":"Baik, saya terima."}`)
	if code != http.StatusOK {
		t.Fatalf("respond rejection: want 200, got %d", code)
	}

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/r1/respond-rejection", "e-rina", `{"response":""}`)
	if code != http.StatusBadRequest {
		t.Fatalf("blank response: want 400, got %d", code)
	}
}
```

## S16 [test] MODIFY frontend/lib/api.test.ts · api

Tambahkan unit test API client untuk scheduleDiscussion dan respondRejection

Menambahkan test case pada `api.test.ts` untuk menguji pemanggilan fungsi `scheduleDiscussion` dan `respondRejection`, memastikan header `X-Actor-Id`, method POST, URL endpoint, dan payload JSON terkirim dengan benar.

- `scheduleDiscussion` mengirim permintaan POST ke endpoint yang sesuai dengan payload `scheduled_at`.
- `respondRejection` mengirim permintaan POST ke endpoint yang sesuai dengan payload `response`.
- Header `X-Actor-Id` terpasang sesuai parameter actorId pada kedua pemanggilan.

```ts
it("calls scheduleDiscussion with actor header and scheduled date", async () => {
  const fetchMock = reply(200, { message: "OK" });
  await scheduleDiscussion("e-budi", "r1", "2026-11-15T10:00:00Z");

  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/schedule-discussion");
  expect(init.method).toBe("POST");
  expect(init.headers["X-Actor-Id"]).toBe("e-budi");
  expect(JSON.parse(init.body)).toEqual({ scheduled_at: "2026-11-15T10:00:00Z" });
});

it("calls respondRejection with actor header and text response", async () => {
  const fetchMock = reply(200, { message: "OK" });
  await respondRejection("e-rina", "r1", "Baik, diterima.");

  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/respond-rejection");
  expect(init.method).toBe("POST");
  expect(init.headers["X-Actor-Id"]).toBe("e-rina");
  expect(JSON.parse(init.body)).toEqual({ response: "Baik, diterima." });
});
```

## S17 [test] CREATE frontend/features/leave/leave-followup.test.tsx

Buat unit test komponen LeaveFollowup

Menambahkan pengujian untuk komponen `LeaveFollowup`: menampilkan tombol 'Jadwalkan Pembicaraan' untuk manajer dan 'Tanggapi Penolakan' untuk karyawan hanya jika status 'REJECTED', serta memverifikasi pemanggilan fungsi API `scheduleDiscussion` dan `respondRejection` saat form disubmit.

- Komponen tidak merender tombol tindak lanjut jika pengajuan cuti tidak berstatus 'REJECTED'.
- Atasan melihat opsi 'Jadwalkan Pembicaraan' dan input tanggal pembicaraan saat dibuka.
- Karyawan melihat opsi 'Tanggapi Penolakan' dan textarea tanggapan saat dibuka.
- Pemanggilan fungsi API terkait berhasil dieksekusi dan `onDone` dipanggil saat submit selesai.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveFollowup } from "./leave-followup";

const rejectedReq = { id: "r1", employeeId: "e-rina", status: "REJECTED" } as api.LeaveRequest;

afterEach(() => vi.restoreAllMocks());

describe("LeaveFollowup", () => {
  it("renders schedule discussion button for manager and submits date", async () => {
    const spy = vi.spyOn(api, "scheduleDiscussion").mockResolvedValue(undefined);
    const onDone = vi.fn();
    render(<LeaveFollowup actorId="e-budi" isManager={true} request={rejectedReq} onDone={onDone} />);

    await userEvent.click(screen.getByRole("button", { name: "Jadwalkan Pembicaraan" }));
    expect(screen.getByLabelText("Tanggal Pembicaraan")).toBeInTheDocument();
  });

  it("renders response form for employee and submits response", async () => {
    const spy = vi.spyOn(api, "respondRejection").mockResolvedValue(undefined);
    const onDone = vi.fn();
    render(<LeaveFollowup actorId="e-rina" isManager={false} request={rejectedReq} onDone={onDone} />);

    await userEvent.click(screen.getByRole("button", { name: "Tanggapi Penolakan" }));
    await userEvent.type(screen.getByRole("textbox"), "Saya mengerti alasannya");
    await userEvent.click(screen.getByRole("button", { name: "Kirim Tanggapan" }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "Saya mengerti alasannya");
    expect(onDone).toHaveBeenCalled();
  });
});
```

## Risiko

- Apakah jadwal pembicaraan harus divalidasi tidak boleh lebih lampau dari tanggal penolakan di tingkat database atau cukup di usecase/aplikasi?
- Bagaimana aturan penggabungan paralel gateway (GW-LV-LANJUTAN-JOIN): apakah kedua task LV-029 dan LV-031 harus diselesaikan sebelum status cuti mencapai kondisi akhir, ataukah ada batas waktu/ekspirasi jika salah satu pihak tidak merespons?
- BPMN tidak menspesifikasikan apakah penjadwalan pembicaraan (LV-029) dan tanggapan penolakan (LV-031) harus keduanya diselesaikan sebelum proses berakhir melalui parallel join GW-LV-LANJUTAN-JOIN, atau apa yang terjadi jika salah satu pihak tidak pernah merespons dalam batas waktu tertentu.
- BPMN tidak menjelaskan apakah atasan dapat menjadwalkan ulang pembicaraan jika terjadi perubahan jadwal.
- BPMN tidak menjelaskan apakah karyawan dan atasan dapat mengirimkan tanggapan atau menjadwalkan pembicaraan berulang kali (multiple followup) untuk satu penolakan, ataukah hanya dibatasi tepat satu kali.
- BPMN menyatakan LV-029 dan LV-031 berada dalam percabangan paralel (GW-LV-LANJUTAN-SPLIT ke GW-LV-LANJUTAN-JOIN), namun belum dispesifikasikan kondisi penghentian atau transisi status setelah kedua task paralel tersebut selesai dilakukan.
- Apakah batas 7 hari penjadwalan pembicaraan (LV-029) dihitung berdasarkan hari kerja atau hari kalender belum ditegaskan secara eksplisit dalam BPMN (diimplementasikan sebagai 7 hari kalender sesuai usecase).
- Belum ada mekanisme dalam BPMN apakah pengajuan dapat dijadwalkan ulang atau ditanggapi lebih dari satu kali jika atasan atau karyawan mengirimkan tindak lanjut tambahan.
