# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_extended_leave_flow.up.sql

Migrasi skema database untuk mendukung alur cuti panjang dan verifikasi

Menambahkan peran 'hrd' ke dalam constraint check tabel employees. Menambahkan kolom verifikasi HRD (hrd_verified_at, hrd_verifier_id), penunjukan pengganti tugas (replacement_id), status pemberitahuan rekan (team_notified), dan status penitipan pekerjaan (work_handed_over) pada tabel leave_requests. Menambahkan constraint bahwa replacement_id tidak boleh sama dengan employee_id, serta memperbarui constraint status leave_requests jika diperlukan.

- Migrasi 000003_extended_leave_flow.up.sql berhasil dijalankan pada PostgreSQL.
- Role 'hrd' dapat disimpan pada tabel employees.
- Kolom replacement_id menolak nilai yang sama dengan employee_id pemohon cuti.
- Kolom hrd_verifier_id, hrd_verified_at, team_notified, dan work_handed_over tersedia di tabel leave_requests.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN replacement_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_verifier_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_verified_at TIMESTAMPTZ,
    ADD COLUMN team_notified BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN work_handed_over BOOLEAN NOT NULL DEFAULT FALSE,
    ADD CONSTRAINT check_replacement_not_self CHECK (replacement_id IS NULL OR replacement_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_extended_leave_flow.down.sql

Rollback migrasi skema perpanjangan alur cuti

Menghapus kolom tambahan (replacement_id, hrd_verifier_id, hrd_verified_at, team_notified, work_handed_over) dari leave_requests dan mengembalikan check constraint role pada tabel employees.

- Migrasi 000003_extended_leave_flow.down.sql berhasil dijalankan dan membatalkan perubahan migrasi 000003 up secara bersih.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_replacement_not_self,
    DROP COLUMN IF EXISTS work_handed_over,
    DROP COLUMN IF EXISTS team_notified,
    DROP COLUMN IF EXISTS hrd_verified_at,
    DROP COLUMN IF EXISTS hrd_verifier_id,
    DROP COLUMN IF EXISTS replacement_id;

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri SQL dan fungsi adapter PostgreSQL untuk kolom baru alur cuti

Perbarui konstanta selectRequest dan fungsi pemindaian baris (scan) di Store agar memuat replacement_id, hrd_verifier_id, hrd_verified_at, team_notified, dan work_handed_over. Tambahkan metode pembaruan (misal: UpdateHRDVerification, AssignReplacement, UpdateHandoff) untuk memfasilitasi langkah LV-015, LV-016, LV-017, dan LV-018 dengan tetap mencatat audit leave_events.

- Fungsi pembacaan entitas leave_requests berhasil memetakan kolom baru tanpa error pemindaian database.
- Metode pembaruan pengganti tugas, verifikasi HRD, dan penitipan pekerjaan mengeksekusi update dan menyimpan catatan di tabel leave_events dalam satu transaksi.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.replacement_id, ''), COALESCE(r.hrd_verifier_id, ''), r.hrd_verified_at,
       r.team_notified, r.work_handed_over
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) UpdateReplacement(ctx context.Context, id string, actorID string, replacementID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		ct, err := tx.Exec(ctx, `UPDATE leave_requests SET replacement_id = $2 WHERE id = $1`, id, replacementID)
		if err != nil || ct.RowsAffected() == 0 { return fmt.Errorf("update replacement: %w", err) }
		return event(ctx, tx, id, actorID, trace, "REPLACEMENT_ASSIGNED", nil)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model domain LeaveRequest dan konstanta alur cuti baru

Tambahkan peran 'RoleHRD = "hrd"' pada tipe Role. Tambahkan konstanta trace elemen BPMN baru: TraceHRDVerify = "LV-015", TraceAssignReplacement = "LV-016", TraceNotifyTeam = "LV-017", dan TraceHandoverWork = "LV-018". Perluas struct LeaveRequest dengan field ReplacementID (string), HRDVerifierID (string), HRDVerifiedAt (*time.Time), TeamNotified (bool), dan WorkHandedOver (bool). Tambahkan error sentinel baru domain: ErrReplacementIsSelf, ErrNotHRD, ErrNotManager. Tambahkan metode verifikasi atau helper pada domain jika diperlukan.

- RoleHRD didefinisikan sebagai 'hrd'
- Konstanta trace LV-015, LV-016, LV-017, LV-018 tersedia di package domain
- Struct LeaveRequest memuat field baru: ReplacementID, HRDVerifierID, HRDVerifiedAt, TeamNotified, WorkHandedOver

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
	TraceHRDVerify         = "LV-015"
	TraceAssignReplacement = "LV-016"
	TraceNotifyTeam        = "LV-017"
	TraceHandoverWork      = "LV-018"
)

var (
	ErrReplacementIsSelf = errors.New("replacement cannot be the requester")
	ErrNotHRD            = errors.New("actor is not hrd")
	ErrNotManager        = errors.New("actor is not manager")
)

type LeaveRequest struct {
	ID             string
	EmployeeID     string
	EmployeeName   string
	StartDate      time.Time
	EndDate        time.Time
	Days           int
	Reason         string
	Status         Status
	ReviewerID     string
	ReviewNote     string
	CreatedAt      time.Time
	DecidedAt      *time.Time
	ReplacementID  string
	HRDVerifierID  string
	HRDVerifiedAt  *time.Time
	TeamNotified   bool
	WorkHandedOver bool
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan method use case untuk LV-015, LV-016, LV-017, dan LV-018 pada Service

Perbarui interface Store di application/service.go agar mendefinisikan metode UpdateHRDVerification, AssignReplacement, NotifyTeam, dan HandoverWork. Tambahkan method pada struct Service: VerifyHRD(ctx, actorID, requestID), AssignReplacement(ctx, actorID, requestID, replacementID), NotifyTeam(ctx, actorID, requestID), dan HandoverWork(ctx, actorID, requestID). Pastikan validasi peran: VerifyHRD hanya boleh dilakukan oleh peran HRD; AssignReplacement hanya boleh dilakukan oleh Manager dan replacementID tidak boleh sama dengan EmployeeID dari cuti tersebut; NotifyTeam dan HandoverWork dilakukan oleh pemohon (EmployeeID).

- VerifyHRD menolak pengguna yang bukan role hrd dengan error ErrNotHRD
- AssignReplacement menolak replacementID yang bernilai sama dengan request.EmployeeID dengan error ErrReplacementIsSelf
- AssignReplacement hanya dapat dilakukan oleh role manager
- Setiap use case memanggil Store dengan trace task BPMN yang bersangkutan

```go
func (s Service) VerifyHRD(ctx context.Context, actorID string, reqID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleHRD { return domain.ErrNotHRD }
	return s.Store.UpdateHRDVerification(ctx, reqID, actorID, s.Now(), domain.TraceHRDVerify)
}

func (s Service) AssignReplacement(ctx context.Context, actorID string, reqID string, replacementID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleManager { return domain.ErrNotManager }
	req, err := s.Store.FindByID(ctx, reqID)
	if err != nil { return err }
	if req.EmployeeID == replacementID {
		return domain.ErrReplacementIsSelf
	}
	return s.Store.AssignReplacement(ctx, reqID, actorID, replacementID, domain.TraceAssignReplacement)
}

func (s Service) NotifyTeam(ctx context.Context, actorID string, reqID string) error {
	return s.Store.NotifyTeam(ctx, reqID, actorID, domain.TraceNotifyTeam)
}

func (s Service) HandoverWork(ctx context.Context, actorID string, reqID string) error {
	return s.Store.HandoverWork(ctx, reqID, actorID, domain.TraceHandoverWork)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan rute HTTP baru untuk langkah LV-015 hingga LV-018 dan pemetaan error

Perbarui Register(mux *http.ServeMux) untuk mendaftarkan endpoint baru:
- POST /api/v1/leave-requests/{id}/verify-hrd (LV-015)
- POST /api/v1/leave-requests/{id}/assign-replacement (LV-016)
- POST /api/v1/leave-requests/{id}/notify-team (LV-017)
- POST /api/v1/leave-requests/{id}/handover (LV-018)
Tambahkan fungsi handler untuk masing-masing rute yang membaca identitas pengguna dari actor(r), membaca body jika diperlukan (misalnya replacement_id untuk assign-replacement), memanggil Service, dan memetakan respon JSON. Tambahkan entri error mapping baru pada slice 'failures' untuk ErrReplacementIsSelf (400 Bad Request), ErrNotHRD (403 Forbidden), dan ErrNotManager (403 Forbidden).

- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd mengembalikan status 200 jika berhasil atau 403 jika aktor bukan HRD
- Endpoint POST /api/v1/leave-requests/{id}/assign-replacement membaca replacement_id dan mengembalikan 400 jika pengganti adalah pemohon
- Endpoint POST /api/v1/leave-requests/{id}/notify-team dan /handover merespon dengan benar
- Daftar mapping error menangani ErrReplacementIsSelf, ErrNotHRD, dan ErrNotManager secara konsisten dengan RFC7807/problem JSON

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)         // LV-015
mux.HandleFunc("POST /api/v1/leave-requests/{id}/assign-replacement", h.assignReplacement) // LV-016
mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)       // LV-017
mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)             // LV-018

type assignReplacementInput struct {
	ReplacementID string `json:"replacement_id"`
}

func (h Handler) assignReplacement(w http.ResponseWriter, r *http.Request) {
	var in assignReplacementInput
	if !decode(w, r, &in) {
		return
	}
	err := h.Service.AssignReplacement(r.Context(), actor(r), r.PathValue("id"), in.ReplacementID)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": "ok"})
}
```

## S7 [api] MODIFY frontend/lib/api.ts

Perbarui klien API frontend untuk mendukung operasi alur baru

Tambahkan tipe properti baru pada interface LeaveRequest di klien frontend (replacement_id, hrd_verifier_id, hrd_verified_at, team_notified, work_handed_over). Tambahkan fungsi klien API baru: verifyLeaveHRD(id: string), assignReplacement(id: string, replacementId: string), notifyTeam(id: string), dan handoverWork(id: string) yang melakukan request HTTP POST ke endpoint terkait dengan header X-Actor-Id.

- Fungsi verifyLeaveHRD, assignReplacement, notifyTeam, dan handoverWork tersedia dan mengeksekusi request POST ke endpoint yang sesuai dengan header actor
- Tipe data LeaveRequest menyertakan field replacement_id, hrd_verifier_id, hrd_verified_at, team_notified, dan work_handed_over

```typescript
export async function verifyLeaveHRD(id: string, actorId: string): Promise<void> {
  await post(`/api/v1/leave-requests/${id}/verify-hrd`, {}, actorId);
}

export async function assignReplacement(id: string, replacementId: string, actorId: string): Promise<void> {
  await post(`/api/v1/leave-requests/${id}/assign-replacement`, { replacement_id: replacementId }, actorId);
}

export async function notifyTeam(id: string, actorId: string): Promise<void> {
  await post(`/api/v1/leave-requests/${id}/notify-team`, {}, actorId);
}

export async function handoverWork(id: string, actorId: string): Promise<void> {
  await post(`/api/v1/leave-requests/${id}/handover`, {}, actorId);
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css · .leave-review__actions

Tambahkan gaya styling untuk verifikasi HRD, penunjukan pengganti, dan tugas persiapan rekan

Tambahkan aturan CSS baru pada leave.css untuk mendukung tampilan form penunjukan pengganti (select dropdown pengganti pada kartu review atasan), tombol aksi verifikasi HRD (LV-015), dan panel checklist tindak lanjut pemohon untuk cuti singkat/panjang (LV-017 kabari rekan satu tim dan LV-018 titipkan pekerjaan ke rekan).

- Gaya .leave-checklist dan .leave-badge tersedia untuk merender task LV-015, LV-016, LV-017, dan LV-018
- Tampilan form input pengganti tugas rapi dan konsisten dengan komponen form review lainnya

```css
.leave-checklist {
  display: grid;
  gap: 8px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px dashed var(--color-line);
}
.leave-checklist__item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 0.875rem;
}
.leave-badge {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 4px;
  font-size: 0.75rem;
  background: var(--color-page);
  color: var(--color-ink-muted);
}
.leave-badge--done {
  background: var(--color-approved-bg);
  color: var(--color-approved);
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Perbarui panel review atasan dan HRD untuk verifikasi LV-015 dan penunjukan pengganti LV-016

Perbarui LeaveReviewPanel untuk menerima daftar karyawan (employees) dan peran actor (isHRD, isManager). Jika pengguna berperan 'hrd', tampilkan antrean cuti panjang (>5 hari) yang belum diverifikasi HRD dan sediakan tombol Verifikasi oleh HRD (LV-015) yang memanggil verifyLeaveHRD. Jika pengguna berperan 'manager', tampilkan form pemilihan pengganti tugas (LV-016) yang memanggil assignReplacement, dengan validasi pengganti bukan pemohon sendiri.

- Pengguna dengan peran HRD dapat melihat permohonan cuti >5 hari dan menekan tombol verifikasi HRD (LV-015)
- Atasan/Manager dapat memilih rekan pengganti (bukan pemohon) dan menyimpannya (LV-016)
- Error ditampilkan bila penunjukan pengganti gagal atau aktor tidak memiliki hak akses

```tsx
interface ReviewPanelProps {
  actorId: string;
  actorRole?: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onDecided: (req: LeaveRequest) => void;
  onReload: () => void;
}

export function LeaveReviewPanel({ actorId, actorRole, requests, employees, onDecided, onReload }: ReviewPanelProps) {
  const eligibleReplacements = employees.filter((e) => e.id !== actorId);
  // Render review item dengan verifikasi HRD jika actorRole === 'hrd' atau pemilihan pengganti jika actorRole === 'manager'
  return (
    <section className="leave-card">
      <h2>{actorRole === "hrd" ? "Verifikasi Cuti HRD" : "Menunggu keputusan Anda"}</h2>
      {/* mapping list permintaan cuti */}
    </section>
  );
}
```

## S10 [ui] CREATE frontend/features/leave/leave-handoff-panel.tsx · LeaveHandoffPanel

Buat komponen panel persiapan pemohon untuk kabari tim dan titip pekerjaan

Buat komponen LeaveHandoffPanel khusus untuk pemohon cuti. Panel ini menampilkan daftar pengajuan cuti milik pemohon yang aktif, serta menyediakan tombol aksi untuk menandai bahwa ia telah mengabari rekan satu tim (LV-017 via notifyTeam) dan menitipkan pekerjaan ke rekan (LV-018 via handoverWork) sesuai inclusive gateway.

- Komponen menampilkan status team_notified dan work_handed_over untuk setiap permohonan cuti milik pemohon
- Menekan tombol 'Kabari rekan' memicu pemanggilan notifyTeam dan memperbarui tampilan
- Menekan tombol 'Titipkan pekerjaan' memicu pemanggilan handoverWork dan memperbarui tampilan

```tsx
import { useState } from "react";
import { notifyTeam, handoverWork, type LeaveRequest } from "@/lib/api";

export function LeaveHandoffPanel({ actorId, requests, onUpdated }: { actorId: string; requests: LeaveRequest[]; onUpdated: () => void }) {
  const myActive = requests.filter((r) => r.employeeId === actorId && r.status !== "REJECTED");
  if (myActive.length === 0) return null;

  return (
    <section className="leave-card" aria-labelledby="handoff-title">
      <h2 id="handoff-title">Tindak Lanjut Tugas Rekan</h2>
      {myActive.map((req) => (
        <div key={req.id} className="leave-checklist">
          <p className="leave-muted">Cuti {req.days} hari ({req.startDate})</p>
          <div className="leave-checklist__item">
            <span>Kabari rekan satu tim (LV-017)</span>
            {req.team_notified ? <span className="leave-badge leave-badge--done">Sudah</span> : (
              <button type="button" onClick={async () => { await notifyTeam(req.id, actorId); onUpdated(); }}>Tandai</button>
            )}
          </div>
          <div className="leave-checklist__item">
            <span>Titipkan pekerjaan ke rekan (LV-018)</span>
            {req.work_handed_over ? <span className="leave-badge leave-badge--done">Sudah</span> : (
              <button type="button" onClick={async () => { await handoverWork(req.id, actorId); onUpdated(); }}>Tandai</button>
            )}
          </div>
        </div>
      ))}
    </section>
  );
}
```

## S11 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi pengganti dan verifikasi HRD pada tabel daftar cuti

Perbarui tabel LeaveList untuk menambahkan kolom atau baris detail yang menunjukkan apakah cuti telah diverifikasi HRD (hrd_verified_at), nama atau status pengganti (replacement_id), serta status tindak lanjut rekan (team_notified, work_handed_over).

- Kolom pengganti menampilkan ID/nama pengganti atau strip jika belum ada
- Kolom verifikasi HRD menampilkan keterangan terverifikasi jika hrd_verified_at terisi pada cuti >5 hari
- Tabel tetap rapi dan tidak merusak tampilan pengajuan cuti yang sudah ada

```tsx
              <table className="leave-table">
                <thead>
                  <tr>
                    {showEmployee && <th scope="col">Karyawan</th>}
                    <th scope="col">Tanggal</th>
                    <th scope="col">Hari</th>
                    <th scope="col">Pengganti</th>
                    <th scope="col">Verifikasi HRD</th>
                    <th scope="col">Status</th>
                    <th scope="col">Catatan</th>
                  </tr>
                </thead>
                <tbody>
                  {requests.map((r) => (
                    <tr key={r.id}>
                      {showEmployee && <td>{r.employeeName}</td>}
                      <td>{formatRange(r.startDate, r.endDate)}</td>
                      <td>{r.days}</td>
                      <td>{r.replacement_id || "—"}</td>
                      <td>{r.hrd_verified_at ? "Terverifikasi" : (r.days > 5 ? "Menunggu" : "—")}</td>
                      <td>
                        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
                      </td>
                      <td className="leave-muted">{r.reviewNote || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
```

## S12 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan peran HRD dan panel alur cuti baru ke dalam LeaveWorkspace

Perbarui LeaveWorkspace untuk mengenali peran HRD ('hrd') selain 'manager' dan 'employee' pada pemilih aktor. Tampilkan LeaveReviewPanel sesuai peran (manager atau hrd), serta pasang LeaveHandoffPanel untuk pengguna pemohon.

- Pengguna dapat berpindah ke aktor berstatus HRD melalui dropdown pemilih peran
- Panel verifikasi HRD atau review manajer muncul secara bersyarat sesuai peran aktor aktif
- LeaveHandoffPanel ditampilkan untuk menindaklanjuti LV-017 dan LV-018

```tsx
      const actor = employees.find((e) => e.id === actorId);
      const manager = actor?.role === "manager";
      const hrd = actor?.role === "hrd";

      return (
        <main className="leave-page">
          {/* header actor switcher */}
          <div className="leave-grid">
            <div>
              <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
              <LeaveHandoffPanel actorId={actorId} requests={requests} onUpdated={reload} />
            </div>
            <div>
              {(manager || hrd) && (
                <LeaveReviewPanel
                  actorId={actorId}
                  actorRole={actor?.role}
                  requests={requests}
                  employees={employees}
                  onDecided={reload}
                  onReload={reload}
                />
              )}
              <LeaveList title="Semua permintaan" requests={requests} showEmployee={manager || hrd} />
            </div>
          </div>
        </main>
      );
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perluas test double Store dengan aktor HRD dan method implementasi alur baru

Tambahkan pengguna HRD ('e-siti', Role: RoleHRD) ke dalam NewStore(). Implementasikan method baru pada Store sesuai interface yang dibutuhkan service: UpdateHRDVerification(ctx, reqID, actorID, at, trace), AssignReplacement(ctx, reqID, actorID, replacementID, trace), NotifyTeam(ctx, reqID, actorID, trace), dan HandoverWork(ctx, reqID, actorID, trace), sekaligus mencatat Event ke slice Log.

- Store di leavetest mengimplementasikan interface Store yang didefinisikan pada application/service.go
- NewStore menyediakan karyawan dengan peran RoleHRD
- Pemanggilan method baru mengupdate status pada map Saved dan mencatat log trace

```go
func (s *Store) UpdateHRDVerification(_ context.Context, id, actorID string, at time.Time, trace string) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	r.HRDVerifierID = actorID
	r.HRDVerifiedAt = &at
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}

func (s *Store) AssignReplacement(_ context.Context, id, actorID, replacementID string, trace string) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	r.ReplacementID = replacementID
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}

func (s *Store) NotifyTeam(_ context.Context, id, actorID string, trace string) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	r.TeamNotified = true
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}

func (s *Store) HandoverWork(_ context.Context, id, actorID string, trace string) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	r.WorkHandedOver = true
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestExtendedLeaveFlow

Tambahkan unit test untuk VerifyHRD, AssignReplacement, NotifyTeam, dan HandoverWork

Tulis pengujian unit pada Service untuk menguji validasi hak akses dan aturan alur: VerifyHRD gagal jika actor bukan HRD (ErrNotHRD) dan berhasil mencatat TraceHRDVerify; AssignReplacement gagal jika actor bukan Manager (ErrNotManager), gagal jika pengganti adalah pemohon sendiri (ErrReplacementIsSelf), dan berhasil mencatat TraceAssignReplacement jika valid; NotifyTeam dan HandoverWork berhasil dan mencatat TraceNotifyTeam dan TraceHandoverWork.

- VerifyHRD ditolak dengan ErrNotHRD jika aktor bukan HRD
- AssignReplacement ditolak dengan ErrReplacementIsSelf jika replacement_id sama dengan pemohon
- Trace trace yang tepat (LV-015, LV-016, LV-017, LV-018) tercatat pada store

```go
func TestVerifyHRD(t *testing.T) {
	store := leavetest.NewStore()
	s := service(store)
	req, _ := s.Submit(context.Background(), "e-rina", input)

	if err := s.VerifyHRD(context.Background(), "e-rina", req.ID); !errors.Is(err, domain.ErrNotHRD) {
		t.Fatalf("want ErrNotHRD, got %v", err)
	}
	if err := s.VerifyHRD(context.Background(), "e-siti", req.ID); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceHRDVerify {
		t.Fatalf("want %s, got %+v", domain.TraceHRDVerify, store.Log)
	}
}

func TestAssignReplacement(t *testing.T) {
	store := leavetest.NewStore()
	s := service(store)
	req, _ := s.Submit(context.Background(), "e-rina", input)

	if err := s.AssignReplacement(context.Background(), "e-budi", req.ID, "e-rina"); !errors.Is(err, domain.ErrReplacementIsSelf) {
		t.Fatalf("want ErrReplacementIsSelf, got %v", err)
	}
	if err := s.AssignReplacement(context.Background(), "e-budi", req.ID, "e-dimas"); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestExtendedLeaveEndpoints

Tambahkan integrasi HTTP handler test untuk endpoint alur cuti baru

Tambahkan pengujian HTTP request handler untuk rute POST /api/v1/leave-requests/{id}/verify-hrd, POST /api/v1/leave-requests/{id}/assign-replacement, POST /api/v1/leave-requests/{id}/notify-team, dan POST /api/v1/leave-requests/{id}/handover. Uji status kode HTTP sukses (200 OK) dan kode penolakan seperti 403 Forbidden ketika peran tidak sesuai, serta 400 Bad Request ketika pengganti adalah diri sendiri.

- POST ke /verify-hrd mengembalikan 200 untuk peran HRD dan 403 untuk non-HRD
- POST ke /assign-replacement mengembalikan 400 jika pengganti adalah pemohon
- POST ke /notify-team dan /handover berhasil mengembalikan 200 OK

```go
func TestExtendedLeaveEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-replacement", "e-budi", `{"replacement_id":"e-rina"}`)
	if code != http.StatusBadRequest {
		t.Fatalf("want 400, got %d", code)
	}

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-siti", `{}`)
	if code != http.StatusOK {
		t.Fatalf("verify-hrd want 200, got %d", code)
	}
}
```

## S16 [test] MODIFY frontend/lib/api.test.ts · api tests

Tambahkan unit test untuk fungsi klien API verifikasi, penunjukan pengganti, dan handoff

Tulis pengujian di api.test.ts untuk fungsi verifyLeaveHRD, assignReplacement, notifyTeam, dan handoverWork guna memastikan metode HTTP POST, endpoint URL yang benar, pengiriman payload (misalnya replacement_id), dan header X-Actor-Id dikirim dengan tepat.

- Fungsi verifyLeaveHRD memanggil endpoint POST /api/v1/leave-requests/:id/verify-hrd dengan header X-Actor-Id
- Fungsi assignReplacement menyertakan body JSON { replacement_id } dan header X-Actor-Id
- Fungsi notifyTeam dan handoverWork memanggil endpoint masing-masing dengan header X-Actor-Id

```ts
it("calls assignReplacement with payload and header", async () => {
  const fetchMock = reply(200, { data: "ok" });
  await assignReplacement("r1", "e-dimas", "e-budi");
  expect(fetchMock).toHaveBeenCalledWith(
    "/api/v1/leave-requests/r1/assign-replacement",
    expect.objectContaining({
      method: "POST",
      body: JSON.stringify({ replacement_id: "e-dimas" }),
      headers: expect.objectContaining({ "X-Actor-Id": "e-budi" }),
    })
  );
});
```

## S17 [test] CREATE frontend/features/leave/leave-handoff-panel.test.tsx · LeaveHandoffPanel

Buat unit test untuk komponen LeaveHandoffPanel pemohon

Tulis test untuk komponen LeaveHandoffPanel: verifikasi bahwa panel menampilkan daftar checklist pengabaran tim (LV-017) dan penyerahan tugas (LV-018) untuk cuti milik pemohon, memanggil notifyTeam saat tombol kabari diklik, memanggil handoverWork saat tombol titip tugas diklik, serta menampilkan lencana 'Sudah' jika status bernilai true.

- Tombol 'Tandai' untuk notifikasi rekan memanggil api.notifyTeam dengan id dan actorId
- Tombol 'Tandai' untuk titip tugas memanggil api.handoverWork dengan id dan actorId
- Badge 'Sudah' tampil ketika status team_notified atau work_handed_over bernilai true

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoffPanel } from "./leave-handoff-panel";

describe("LeaveHandoffPanel", () => {
  it("calls notifyTeam and handoverWork when action buttons are clicked", async () => {
    const notifySpy = vi.spyOn(api, "notifyTeam").mockResolvedValue();
    const onUpdated = vi.fn();
    const req = { id: "r1", employeeId: "e-rina", days: 3, startDate: "2026-11-17", team_notified: false, work_handed_over: false } as any;

    render(<LeaveHandoffPanel actorId="e-rina" requests={[req]} onUpdated={onUpdated} />);
    const buttons = screen.getAllByRole("button", { name: "Tandai" });
    await userEvent.click(buttons[0]);

    expect(notifySpy).toHaveBeenCalledWith("r1", "e-rina");
    expect(onUpdated).toHaveBeenCalled();
  });
});
```

## Risiko

- BPMN tidak mendefinisikan perubahan status eksplisit pada tabel leave_requests saat verifikasi HRD atau penunjukan pengganti selesai dilakukan sebelum persetujuan manajer.
- BPMN tidak menjelaskan apakah tugas LV-017 (Kabari rekan satu tim) dan LV-018 (Titipkan pekerjaan ke rekan) bersifat wajib atau opsional (karena gateway inclusive GW-LV-SINGKAT-SPLIT), sehingga perlu konfirmasi batasan validasi di tingkat usecase/database.
- BPMN mendefinisikan gateway percabangan 'Lebih dari 5 hari?' (GW-LV-LAMA) dan gateway paralel/inklusif, namun belum menspesifikasikan secara eksplisit apakah persetujuan akhir (LV-003) diblokir jika salah satu cabang (misal: verifikasi HRD / serah terima tugas) belum selesai.
- BPMN tidak membatasi apakah LV-017 (Kabari tim) dan LV-018 (Titipkan pekerjaan) wajib dijalankan keduanya atau bersifat opsional sesuai semantics inclusive gateway GW-LV-SINGKAT-SPLIT.
- BPMN tidak menjelaskan apakah tugas LV-017 dan LV-018 bersifat wajib sebelum cuti dapat disetujui atau hanya langkah persiapan opsional pasca pengajuan.
- BPMN tidak mendefinisikan apakah penunjukan pengganti tugas (LV-016) harus dibatasi pada rekan di divisi/tim yang sama atau karyawan mana pun asal bukan pemohon.
- BPMN tidak menspesifikasikan apakah penunjukan pengganti tugas (LV-016) dan verifikasi HRD (LV-015) wajib diselesaikan sebelum atasan menyetujui (LV-003) atau dapat dilakukan secara paralel setelah pengajuan.
