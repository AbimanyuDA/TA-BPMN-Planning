# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_extended_leave_flow.up.sql

Tambah peran hrd dan kolom pengganti/verifikasi di database

Buat migrasi SQL baru untuk mendukung peran 'hrd' pada tabel employees, menambah kolom substitute_id (merujuk ke employees) dan hrd_verified_at pada tabel leave_requests, serta memperbarui CHECK constraint status jika diperlukan.

- Migrasi 000003_extended_leave_flow.up.sql berhasil dieksekusi tanpa error.
- Role 'hrd' dapat dimasukkan ke tabel employees.
- Kolom substitute_id menolak ID karyawan yang sama dengan pemohon (employee_id).

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_verified_at TIMESTAMPTZ,
    ADD CONSTRAINT check_substitute_not_requester CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_extended_leave_flow.down.sql

Rollback skema verifikasi HRD dan pengganti tugas

Buat migrasi down untuk mencabut kolom substitute_id, hrd_verified_at, serta mengembalikan constraint role employees.

- Migrasi down berhasil dijalankan dan skema kembali ke status sebelum migrasi 000003.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS check_substitute_not_requester;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS hrd_verified_at;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS substitute_id;

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui query selectRequest dan pemindaian data di Store

Perbarui konstanta selectRequest agar memuat substitute_id dan hrd_verified_at, lalu sesuaikan fungsi pemindaian baris query untuk mengisi field baru tersebut.

- selectRequest memuat kolom substitute_id dan hrd_verified_at.
- Store dapat membaca data pengajuan cuti beserta pengganti tugas dan waktu verifikasi HRD tanpa scanning error.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.substitute_id, ''), r.hrd_verified_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · Role

Perbarui peran, trace, field entitas, dan validasi domain untuk alur cuti panjang

Tambahkan konstanta RoleHRD ('hrd'), TraceVerify ('LV-015'), dan TraceAssignSubstitute ('LV-016'). Tambahkan field SubstituteID string dan HRDVerifiedAt *time.Time pada struct LeaveRequest. Buat fungsi domain AssignSubstitute(actor Employee, substitute Employee) error untuk memastikan hanya atasan (manager) yang dapat menunjuk pengganti dan id pengganti tidak sama dengan pemohon. Buat fungsi domain VerifyHRD(actor Employee, now time.Time) error yang memastikan hanya user berpesan RoleHRD yang dapat melakukan verifikasi.

- RoleHRD terdefinisi sebagai 'hrd'
- TraceVerify dan TraceAssignSubstitute terdefinisi berturut-turut sebagai 'LV-015' dan 'LV-016'
- AssignSubstitute menolak jika aktor bukan manager atau jika pengganti adalah pemohon
- VerifyHRD menolak jika aktor bukan hrd

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit           = "LV-001"
	TraceApprove          = "LV-003"
	TraceReject           = "LV-004"
	TraceVerify           = "LV-015"
	TraceAssignSubstitute = "LV-016"
)

var (
	ErrSelfSubstitute = errors.New("pengganti tidak boleh pemohon sendiri")
	ErrNotSubmittable = errors.New("permintaan tidak dalam status diajukan")
)

func (r *LeaveRequest) AssignSubstitute(actor Employee, sub Employee) error {
	if actor.Role != RoleManager {
		return ErrForbidden
	}
	if sub.ID == r.EmployeeID {
		return ErrSelfSubstitute
	}
	r.SubstituteID = sub.ID
	return nil
}

func (r *LeaveRequest) VerifyHRD(actor Employee, now time.Time) error {
	if actor.Role != RoleHRD {
		return ErrForbidden
	}
	r.HRDVerifiedAt = &now
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan method Verify dan AssignSubstitute pada use case Service

Tambahkan method Verify(ctx context.Context, actorID string, requestID string) (domain.LeaveRequest, error) dan AssignSubstitute(ctx context.Context, actorID string, requestID string, substituteID string) (domain.LeaveRequest, error). Verifikasi keberadaan aktor dan izin domain, perbarui data pada Store sekaligus catat trace event terkait (TraceVerify / TraceAssignSubstitute).

- Service.Verify mengupdate status verifikasi dan mencatat event dengan TraceVerify
- Service.AssignSubstitute memastikan pengganti valid dan mencatat event dengan TraceAssignSubstitute
- Aktor yang tidak memiliki hak akses ditolak dengan error domain.ErrForbidden

```go
type AssignSubstituteInput struct {
	SubstituteID string `json:"substitute_id"`
}

func (s Service) Verify(ctx context.Context, actorID, reqID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Get(ctx, reqID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := req.VerifyHRD(actor, s.Now()); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Update(ctx, req, domain.TraceVerify)
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, reqID, subID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	sub, err := s.Store.GetEmployee(ctx, subID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Get(ctx, reqID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := req.AssignSubstitute(actor, sub); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Update(ctx, req, domain.TraceAssignSubstitute)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint verifikasi HRD dan penunjukan pengganti tugas di HTTP Handler

Daftarkan route 'POST /api/v1/leave-requests/{id}/verify' (LV-015) dan 'POST /api/v1/leave-requests/{id}/substitute' (LV-016) di method Register. Implementasikan method handler verify dan assignSubstitute untuk mengekstrak actor header, decode request body bila diperlukan, memanggil Service, serta merespon dengan format JSON standar atau error melalui fail().

- Endpoint POST /api/v1/leave-requests/{id}/verify tersedia dan mengembalikan 200 OK dengan data permintaan yang telah diverifikasi
- Endpoint POST /api/v1/leave-requests/{id}/substitute menerima payload substitute_id dan mengembalikan 200 OK
- Kegagalan otorisasi atau validasi ditangani melalui fungsi fail() dan mengembalikan respons problem JSON

```go
func (h Handler) Register(mux *http.ServeMux) {
	// route lama tetap ada...
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify", h.verify)         // LV-015
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.substitute) // LV-016
}

func (h Handler) verify(w http.ResponseWriter, r *http.Request) {
	reqID := r.PathValue("id")
	res, err := h.Service.Verify(r.Context(), actor(r), reqID)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) substitute(w http.ResponseWriter, r *http.Request) {
	reqID := r.PathValue("id")
	var in application.AssignSubstituteInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.AssignSubstitute(r.Context(), actor(r), reqID, in.SubstituteID)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S7 [ui] MODIFY frontend/lib/api.ts · verifyLeaveRequest

Tambahkan method API verifyLeaveRequest dan assignSubstitute

Perbarui frontend/lib/api.ts dengan menambahkan tipe Role ('hrd'), tipe LeaveRequest (menambahkan substituteId?: string dan hrdVerifiedAt?: string), serta fungsi klien verifyLeaveRequest(actorId: string, id: string): Promise<LeaveRequest> dan assignSubstitute(actorId: string, id: string, substituteId: string): Promise<LeaveRequest> memanggil endpoint POST /api/v1/leave-requests/{id}/verify dan POST /api/v1/leave-requests/{id}/substitute.

- verifyLeaveRequest mengirim POST ke /api/v1/leave-requests/{id}/verify dengan header X-Actor-ID actorId.
- assignSubstitute mengirim POST ke /api/v1/leave-requests/{id}/substitute dengan payload JSON { substitute_id: substituteId }.

```ts
export function verifyLeaveRequest(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/verify`, actorId, {
    method: "POST",
    body: "{}",
  });
}

export function assignSubstitute(actorId: string, id: string, substituteId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/substitute`, actorId, {
    method: "POST",
    body: JSON.stringify({ substitute_id: substituteId }),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Tambahkan opsi penunjukan pengganti bagi atasan dan panel verifikasi HRD

Perbarui LeaveReviewPanel untuk mengakomodasi penunjukan pengganti tugas (LV-016) untuk cuti > 5 hari saat ditinjau oleh atasan, dan verifikasi cuti panjang oleh HRD (LV-015). Izinkan HRD melihat daftar permintaan yang membutuhkan verifikasi (days > 5 dan belum hrdVerifiedAt) serta tombol Verifikasi.

- Pengguna dengan role 'hrd' melihat daftar permintaan cuti > 5 hari yang belum diverifikasi dan dapat menekan tombol Verifikasi.
- Atasan melihat opsi memilih rekan kerja sebagai pengganti (LV-016) untuk cuti > 5 hari sebelum menyetujui atau menolak.

```tsx
export function LeaveReviewPanel({ actorId, actorRole, requests, employees, onDecided }: LeaveReviewPanelProps) {
  if (actorRole === "hrd") {
    const needVerify = requests.filter((r) => r.days > 5 && !r.hrdVerifiedAt && r.status === "SUBMITTED");
    return (
      <section className="leave-card" aria-labelledby="hrd-verify-title">
        <h2 id="hrd-verify-title">Verifikasi Cuti HRD</h2>
        {needVerify.length === 0 ? (
          <p className="leave-muted">Tidak ada pengajuan yang memerlukan verifikasi.</p>
        ) : (
          <ul className="leave-review">
            {needVerify.map((req) => (
              <HRDVerifyItem key={req.id} actorId={actorId} request={req} onDecided={onDecided} />
            ))}
          </ul>
        )}
      </section>
    );
  }
  // review oleh atasan tetap berjalan dengan opsi penunjukan pengganti jika req.days > 5
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambahkan checklist konfirmasi tim untuk cuti singkat 5 hari atau kurang

Perbarui LeaveRequestForm untuk menampilkan checklist tugas LV-017 ('Kabari rekan satu tim') dan LV-018 ('Titipkan pekerjaan ke rekan') ketika durasi cuti yang dipilih <= 5 hari sebagai panduan/konfirmasi pemohon saat mengajukan permohonan cuti singkat.

- Form menampilkan checklist persiapan cuti tim apabila durasi cuti 5 hari atau kurang.
- Pemohon dapat mencentang konfirmasi sebelum mengajukan cuti singkat.

```tsx
const isShortLeave = startDate && endDate && Math.ceil((new Date(endDate).getTime() - new Date(startDate).getTime()) / (1000 * 60 * 60 * 24) + 1) <= 5;

{isShortLeave && (
  <div className="leave-checklist">
    <p className="leave-muted">Langkah persiapan cuti singkat:</p>
    <label className="leave-checkbox">
      <input type="checkbox" required />
      Kabari rekan satu tim (LV-017)
    </label>
    <label className="leave-checkbox">
      <input type="checkbox" required />
      Titipkan pekerjaan ke rekan (LV-018)
    </label>
  </div>
)}
```

## S10 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Perbarui LeaveWorkspace untuk mendukung peran HRD dan passing list pegawai

Perbarui LeaveWorkspace untuk mengidentifikasi apakah aktor aktif adalah HRD atau Atasan (Manager), dan teruskan daftar pegawai (employees) serta role aktor ke LeaveReviewPanel.

- Saat berpindah akun ke pengguna HRD, antarmuka verifikasi HRD ditampilkan.
- Daftar pegawai tersedia bagi panel penunjukan pengganti tugas.

```tsx
const actor = employees.find((e) => e.id === actorId);
const manager = actor?.role === "manager";
const isHRD = actor?.role === "hrd";

// Pada render:
{(manager || isHRD) && (
  <LeaveReviewPanel
    actorId={actorId}
    actorRole={actor?.role}
    requests={requests}
    employees={employees}
    onDecided={reload}
  />
)}
```

## S11 [style] MODIFY frontend/features/leave/leave.css · .leave-checklist

Tambahkan styling untuk checklist persiapan cuti singkat dan panel HRD

Tambahkan class CSS `.leave-checklist`, `.leave-checkbox`, dan `.leave-review__actions` di `frontend/features/leave/leave.css` untuk tata letak checklist LV-017/LV-018 serta tombol aksi verifikasi HRD dan penunjukan pengganti.

- Checklist tampil rapi dengan background var(--color-page) dan padding yang proporsional.
- Tombol verifikasi dan form pengganti tertata rapi di panel peninjauan.

```css
.leave-checklist {
  display: grid;
  gap: 8px;
  margin-top: 12px;
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
}

.leave-checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  cursor: pointer;
}

.leave-review__actions {
  display: flex;
  gap: 12px;
  margin-top: 8px;
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestAssignSubstituteAndVerifyHRD

Uji aturan penunjukan pengganti tugas dan verifikasi HRD pada domain

Tambahkan pengujian unit di `leave_request_test.go` untuk method `AssignSubstitute` dan `VerifyHRD`. Uji bahwa: (1) Hanya aktor dengan role manager yang dapat menunjuk pengganti tugas (LV-016), aktor lain menghasilkan ErrForbidden; (2) Pengganti tugas tidak boleh pemohon sendiri (ErrSelfSubstitute); (3) Penunjukan valid menyimpan SubstituteID; (4) Hanya aktor berpesan HRD (RoleHRD) yang dapat melakukan verifikasi (LV-015), aktor selain HRD menghasilkan ErrForbidden; (5) Verifikasi valid mengisi field HRDVerifiedAt.

- `go test ./backend/internal/leave/domain/...` berjalan sukses tanpa error.
- `AssignSubstitute` menolak pemohon sendiri dengan `ErrSelfSubstitute` dan aktor non-manager dengan `ErrForbidden`.
- `VerifyHRD` menolak aktor non-HRD dengan `ErrForbidden` dan berhasil mencatat `HRDVerifiedAt` untuk peran HRD.

```go
func TestAssignSubstitute(t *testing.T) {
	hrd := Employee{ID: "e-siti", Role: RoleHRD}
	req, _ := NewRequest(rina, day(1), day(7), "Liburan", now)

	if err := req.AssignSubstitute(rina, dimas); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden for non-manager, got %v", err)
	}
	if err := req.AssignSubstitute(budi, rina); !errors.Is(err, ErrSelfSubstitute) {
		t.Fatalf("want ErrSelfSubstitute, got %v", err)
	}
	if err := req.AssignSubstitute(budi, dimas); err != nil || req.SubstituteID != dimas.ID {
		t.Fatalf("unexpected assign substitute result: %v, %+v", err, req)
	}
}

func TestVerifyHRD(t *testing.T) {
	hrd := Employee{ID: "e-siti", Role: RoleHRD}
	req, _ := NewRequest(rina, day(1), day(7), "Liburan", now)

	if err := req.VerifyHRD(budi, now); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden for non-hrd, got %v", err)
	}
	if err := req.VerifyHRD(hrd, now); err != nil || req.HRDVerifiedAt == nil {
		t.Fatalf("unexpected verify HRD result: %v, %+v", err, req)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui mock in-memory store untuk mendukung peran HRD dan method Update

Perbarui `leavetest.NewStore` dengan menambahkan karyawan berpesan `RoleHRD` (misalnya `e-siti` dengan nama Siti). Tambahkan method `Update(ctx context.Context, r domain.LeaveRequest, trace string) (domain.LeaveRequest, error)` dan `GetEmployee(ctx context.Context, id string) (domain.Employee, error)` atau alias ke `Employee` dan `Get(ctx context.Context, id string) (domain.LeaveRequest, error)` ke struct mock `Store` agar kompatibel dengan pemanggilan pada application Service.

- Mock `Store` memiliki `e-siti` dengan role `domain.RoleHRD`.
- Mock method `Update`, `Get`, dan `GetEmployee` dapat dipanggil dan menyimpan trace event pada `store.Log`.

```go
func NewStore() *Store {
	return &Store{
		People: map[string]domain.Employee{
			"e-rina":  {ID: "e-rina", Name: "Rina", Role: domain.RoleEmployee},
			"e-dimas": {ID: "e-dimas", Name: "Dimas", Role: domain.RoleEmployee},
			"e-budi":  {ID: "e-budi", Name: "Budi", Role: domain.RoleManager},
			"e-siti":  {ID: "e-siti", Name: "Siti", Role: domain.RoleHRD},
		},
		Saved: map[string]domain.LeaveRequest{},
	}
}

func (s *Store) Get(ctx context.Context, id string) (domain.LeaveRequest, error) {
	return s.Request(ctx, id)
}

func (s *Store) GetEmployee(ctx context.Context, id string) (domain.Employee, error) {
	return s.Employee(ctx, id)
}

func (s *Store) Update(_ context.Context, r domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	if s.FailWithConflict {
		return domain.LeaveRequest{}, domain.ErrConflict
	}
	s.Saved[r.ID] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return r, nil
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestVerifyAndAssignSubstitute

Uji usecase Service Verify dan AssignSubstitute beserta trace auditnya

Tambahkan pengujian unit di `service_test.go` untuk menguji method `Verify` dan `AssignSubstitute`. Pastikan service memverifikasi izin peran pengguna, menyimpan data penunjukan pengganti atau waktu verifikasi HRD pada store, dan mencatat event trace masing-masing (`domain.TraceVerify` / 'LV-015' dan `domain.TraceAssignSubstitute` / 'LV-016').

- `go test ./backend/internal/leave/application/...` berjalan sukses.
- `store.Log` memuat trace event `LV-016` saat pengganti ditunjuk dan `LV-015` saat HRD memverifikasi.

```go
func TestVerifyAndAssignSubstitute(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	ctx := context.Background()

	req, err := svc.Submit(ctx, "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-24", Reason: "Cuti panjang"})
	if err != nil {
		t.Fatalf("submit: %v", err)
	}

	// LV-016: Atasan menunjuk Dimas sebagai pengganti
	assigned, err := svc.AssignSubstitute(ctx, "e-budi", req.ID, "e-dimas")
	if err != nil || assigned.SubstituteID != "e-dimas" {
		t.Fatalf("assign substitute: %v, %+v", err, assigned)
	}

	// LV-015: HRD memverifikasi permohonan
	verified, err := svc.Verify(ctx, "e-siti", req.ID)
	if err != nil || verified.HRDVerifiedAt == nil {
		t.Fatalf("verify: %v, %+v", err, verified)
	}

	if len(store.Log) != 3 || store.Log[1].Trace != domain.TraceAssignSubstitute || store.Log[2].Trace != domain.TraceVerify {
		t.Fatalf("unexpected trace log: %+v", store.Log)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestVerifyAndSubstituteEndpoints

Uji endpoint HTTP verifikasi HRD dan penunjukan pengganti tugas

Tambahkan pengujian unit di `handler_test.go` untuk endpoint `POST /api/v1/leave-requests/{id}/verify` dan `POST /api/v1/leave-requests/{id}/substitute`. Uji skenario sukses: aktor HRD (`e-siti`) berhasil memverifikasi pengajuan dengan status HTTP 200, dan atasan (`e-budi`) berhasil menunjuk pengganti (`e-dimas`) dengan status HTTP 200. Uji juga skenario gagal ketika pemohon menunjuk dirinya sendiri atau aktor yang tidak berhak mengakses endpoint.

- `go test ./backend/internal/leave/adapter/http/...` lulus tanpa kegagalan.
- Endpoint POST `/api/v1/leave-requests/{id}/substitute` mengembalikan status 200 dan data substitute_id yang diperbarui.
- Endpoint POST `/api/v1/leave-requests/{id}/verify` mengembalikan status 200 dan field hrd_verified_at yang telah terisi.

```go
func TestVerifyAndSubstituteEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Substitute
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substitute_id":"e-dimas"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["substitute_id"] != "e-dimas" {
		t.Fatalf("substitute: %d %v", code, body)
	}

	// Verify
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify", "e-siti", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["hrd_verified_at"] == nil {
		t.Fatalf("verify: %d %v", code, body)
	}
}
```

## S16 [test] MODIFY frontend/lib/api.test.ts · api tests

Uji fungsi API klien verifyLeaveRequest dan assignSubstitute

Tambahkan unit test di `frontend/lib/api.test.ts` untuk memverifikasi fungsi `verifyLeaveRequest` dan `assignSubstitute`. Pastikan URL endpoint, HTTP method POST, header `X-Actor-Id`, dan request body yang dikirimkan sesuai dengan kontrak.

- `npm test` atau `vitest frontend/lib/api.test.ts` berjalan sukses.
- `verifyLeaveRequest` memanggil `/api/v1/leave-requests/:id/verify` dengan method POST.
- `assignSubstitute` memanggil `/api/v1/leave-requests/:id/substitute` dengan body JSON berisi substitute_id.

```ts
  it("calls verify endpoint with actor header", async () => {
    const fetchMock = reply(200, { data: { id: "r1", hrdVerifiedAt: "2026-11-10T10:00:00Z" } });
    const res = await api.verifyLeaveRequest("e-siti", "r1");

    expect(res).toEqual({ id: "r1", hrdVerifiedAt: "2026-11-10T10:00:00Z" });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/leave-requests/r1/verify");
    expect(init.method).toBe("POST");
    expect(init.headers["X-Actor-Id"]).toBe("e-siti");
  });

  it("calls substitute endpoint with substitute_id payload", async () => {
    const fetchMock = reply(200, { data: { id: "r1", substituteId: "e-dimas" } });
    const res = await api.assignSubstitute("e-budi", "r1", "e-dimas");

    expect(res).toEqual({ id: "r1", substituteId: "e-dimas" });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/leave-requests/r1/substitute");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({ substitute_id: "e-dimas" });
  });
```

## S17 [test] MODIFY frontend/features/leave/leave-request-form.test.tsx · LeaveRequestForm tests

Uji penampilan checklist persiapan tugas untuk cuti singkat <= 5 hari

Tambahkan pengujian di `leave-request-form.test.tsx` untuk memastikan checklist persiapan cuti singkat (LV-017: 'Kabari rekan satu tim' dan LV-018: 'Titipkan pekerjaan ke rekan') ditampilkan ketika durasi pengajuan cuti <= 5 hari, dan tidak ditampilkan bila pengajuan cuti lebih dari 5 hari.

- Teks 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' muncul di layar ketika rentang tanggal <= 5 hari.
- Checklist tidak muncul ketika rentang tanggal > 5 hari.
- Semua pengujian Vitest pada `leave-request-form.test.tsx` lulus.

```tsx
  it("shows preparation checklist when leave is 5 days or fewer", async () => {
    render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
    await user.type(screen.getByLabelText("Selesai"), "2026-11-19");

    expect(screen.getByText(/Kabari rekan satu tim/i)).toBeInTheDocument();
    expect(screen.getByText(/Titipkan pekerjaan ke rekan/i)).toBeInTheDocument();
  });

  it("hides preparation checklist when leave is more than 5 days", async () => {
    render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
    await user.type(screen.getByLabelText("Selesai"), "2026-11-25");

    expect(screen.queryByText(/Kabari rekan satu tim/i)).not.toBeInTheDocument();
  });
```

## S18 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel tests

Uji panel verifikasi HRD pada LeaveReviewPanel

Tambahkan pengujian di `leave-review-panel.test.tsx` untuk skenario aktor dengan `actorRole="hrd"`. Pastikan komponen menampilkan judul 'Verifikasi Cuti HRD' serta memfilter hanya permintaan cuti yang memerlukan verifikasi (durasi > 5 hari, berstatus SUBMITTED, dan belum diverifikasi). Uji tombol verifikasi memanggil `verifyLeaveRequest` dan callback `onDecided`.

- Aktor dengan `actorRole="hrd"` melihat daftar pengajuan cuti panjang yang belum diverifikasi.
- Mengklik tombol 'Verifikasi' memanggil fungsi `verifyLeaveRequest` dengan ID aktor dan ID permohonan yang tepat.
- `leave-review-panel.test.tsx` lulus pengujian.

```tsx
  it("renders HRD verification panel for HRD role and triggers verify", async () => {
    const longLeaveReq: api.LeaveRequest = {
      ...base,
      id: "r-long",
      days: 7,
      status: "SUBMITTED",
    };
    const verifyMock = vi.spyOn(api, "verifyLeaveRequest").mockResolvedValue({ ...longLeaveReq, hrdVerifiedAt: "2026-11-10T10:00:00Z" });
    const onDecided = vi.fn();

    render(
      <LeaveReviewPanel
        actorId="e-siti"
        actorRole="hrd"
        requests={[longLeaveReq]}
        employees={[]}
        onDecided={onDecided}
      />
    );

    expect(screen.getByRole("heading", { name: "Verifikasi Cuti HRD" })).toBeInTheDocument();
    const verifyBtn = screen.getByRole("button", { name: "Verifikasi" });
    await userEvent.click(verifyBtn);

    expect(verifyMock).toHaveBeenCalledWith("e-siti", "r-long");
    expect(onDecided).toHaveBeenCalled();
  });
```

## Risiko

- BPMN tidak mendefinisikan perubahan nilai status pengajuan cuti (seperti VERIFIED_BY_HRD atau PENDING_SUBSTITUTE) saat melalui jalur paralel atau inklusif.
- BPMN menyebutkan tugas 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018), namun tidak menspesifikasikan data atau entitas persisten apa yang harus dicatat pada database untuk kedua aktivitas tersebut.
- BPMN memiliki tugas LV-017 (Kabari rekan satu tim) dan LV-018 (Titipkan pekerjaan ke rekan) di lane Karyawan tanpa penjelasan apakah perlu disimpan sebagai task completion / confirmation di sistem atau hanya aktivitas luar sistem.
- BPMN mendefinisikan gateway eksklusif GW-LV-LAMA 'Lebih dari 5 hari?' namun tidak merinci apakah verifikasi HRD dan penunjukan pengganti memblokir persetujuan akhir (approve) manajer jika cuti > 5 hari.
- Apakah tugas LV-017 dan LV-018 memerlukan penyimpanan status ke database secara persisten atau cukup sebagai checklist interaktif di sisi UI saat pengajuan formulir?
- Apakah verifikasi HRD (LV-015) harus dilakukan sebelum atau sesudah manajer menyetujui cuti lebih dari 5 hari?
- BPMN tidak mendefinisikan urutan eksekusi antara 'Verifikasi oleh HRD' (LV-015) dan 'Tunjuk pengganti tugas' (LV-016) karena menggunakan Parallel Gateway split/join; kedua aksi diimplementasikan sebagai endpoint terpisah tanpa prasyarat dependensi urutan.
- BPMN tidak mendeskripsikan secara eksplisit apakah penunjukan pengganti tugas (LV-016) wajib dilakukan sebelum permohonan disetujui (LV-003) oleh atasan atau apakah persetujuan tetap dapat dilakukan secara independen.
