# Peta task → kode, Simple Cuti

Kunci jawaban untuk proses L2 `CUTI-L2-PERMINTAAN` (`Simple-Cuti/docs/bpmn/pengajuan-cuti/level-2/l2-permintaan-cuti.bpmn`).
Isinya sama dengan `mapping.json`; tabel ini versi yang enak dibaca. Path lengkap ada di JSON.

Route ditulis seperti yang dicatat indexer: tanpa awalan `/api/v1`, parameter menjadi `{}`.

## LV-001 Ajukan permintaan cuti (callActivity → CUTI-L3-AJUKAN, Karyawan)

| Layer | Kode | Catatan |
|---|---|---|
| ui | `leave-request-form.tsx::LeaveRequestForm`<br>`api.ts::submitLeaveRequest` | client call the form makes |
| style | `leave.css` | leave-form, leave-form__dates, leave-button, leave-error |
| api | `POST /leave-requests`<br>`handler.go::submit` | handler of the route |
| usecase | `service.go::Submit`<br>`leave_request.go::NewRequest` | input rules of LV-001 |
| db | `store.go::Create`<br>tabel `leave_requests`<br>tabel `leave_events` | writes the request and its LV-001 event |
| state | `leave_request.go::NewRequest` | a new request starts as SUBMITTED |
| test | `leave_request_test.go::TestNewRequestCountsDaysInclusive`<br>`leave_request_test.go::TestNewRequestRejectsBadInput`<br>`leave_request_test.go::TestOnlyEmployeesSubmit`<br>`service_test.go::TestSubmitStoresTheRequestWithItsTrace`<br>`service_test.go::TestSubmitRejectsBadDates`<br>`handler_test.go::TestSubmitThenApprove`<br>`leave-request-form.test.tsx` |  |

## LV-002 Tinjau permintaan cuti (userTask, Atasan)

| Layer | Kode | Catatan |
|---|---|---|
| ui | `leave-review-panel.tsx::LeaveReviewPanel`<br>`leave-review-panel.tsx::ReviewItem`<br>`api.ts::approveLeaveRequest`<br>`api.ts::rejectLeaveRequest` |  |
| style | `leave.css` | leave-review*, leave-button--quiet |
| api | `POST /leave-requests/{}/approve`<br>`POST /leave-requests/{}/reject`<br>`handler.go::review` | shared by both routes |
| usecase | `service.go::Review`<br>`leave_request.go::Decide` | who may decide, and when |
| db | `store.go::Request` | reads the request under review; the write belongs to LV-003/LV-004 |
| state | `leave_request.go::Decide` | only a SUBMITTED request can be decided |
| test | `leave_request_test.go::TestDecideGuards`<br>`service_test.go::TestReviewRecordsTheBranchTask`<br>`handler_test.go::TestErrorsMapToStatusAndCode`<br>`handler_test.go::TestDecidingTwiceIsAConflict`<br>`leave-review-panel.test.tsx` |  |

## LV-003 Catat cuti disetujui (callActivity → CUTI-L3-SETUJUI, Sistem)

| Layer | Kode | Catatan |
|---|---|---|
| ui | tidak berlaku | serviceTask run by the backend after LV-002; its result shows only as a status in LeaveList |
| style | tidak berlaku | serviceTask run by the backend after LV-002; its result shows only as a status in LeaveList |
| api | `POST /leave-requests/{}/approve`<br>`handler.go::approve` | handler of the route |
| usecase | `leave_request.go::Decide`<br>`leave_request.go::Trace` | approve branch; maps approve to LV-003 |
| db | `store.go::SaveDecision`<br>tabel `leave_requests`<br>tabel `leave_events` | guarded UPDATE plus the LV-003 event |
| state | `leave_request.go::Decide` | SUBMITTED -> APPROVED |
| test | `leave_request_test.go::TestApproveRecordsTheDecision`<br>`store_test.go::TestCreateDecideAndTrace`<br>`handler_test.go::TestSubmitThenApprove` |  |

## LV-004 Catat penolakan cuti (callActivity → CUTI-L3-TOLAK, Sistem)

| Layer | Kode | Catatan |
|---|---|---|
| ui | tidak berlaku | serviceTask run by the backend after LV-002; its result shows only as a status in LeaveList |
| style | tidak berlaku | serviceTask run by the backend after LV-002; its result shows only as a status in LeaveList |
| api | `POST /leave-requests/{}/reject`<br>`handler.go::reject` | handler of the route |
| usecase | `leave_request.go::Decide`<br>`leave_request.go::Trace` | reject branch, note required; maps reject to LV-004 |
| db | `store.go::SaveDecision`<br>tabel `leave_requests`<br>tabel `leave_events` | guarded UPDATE plus the LV-004 event |
| state | `leave_request.go::Decide` | SUBMITTED -> REJECTED |
| test | `leave_request_test.go::TestRejectNeedsANote`<br>`handler_test.go::TestRejectWithoutANoteIsRefused`<br>`service_test.go::TestReviewRecordsTheBranchTask` |  |

## LV-007 Lihat keputusan cuti (userTask, Karyawan)

| Layer | Kode | Catatan |
|---|---|---|
| ui | `leave-list.tsx::LeaveList`<br>`leave-workspace.tsx::LeaveWorkspace`<br>`api.ts::listLeaveRequests` | loads the list for the actor |
| style | `leave.css` | leave-table, leave-status--* |
| api | `GET /leave-requests`<br>`handler.go::list` | handler of the route |
| usecase | `service.go::List` | employees see their own, managers everyone's |
| db | `store.go::Requests`<br>tabel `leave_requests` |  |
| state | tidak berlaku | only reads the status; nothing changes it here |
| test | `service_test.go::TestEmployeesSeeOnlyTheirOwnRequests`<br>`handler_test.go::TestListAndEmployees` |  |
