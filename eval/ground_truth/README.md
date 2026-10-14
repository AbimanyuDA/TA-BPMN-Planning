# Ground truth

`simple-erp-p2p.json`: which code implements each task of Simple-ERP's procure-to-pay process
(`docs/bpmn/l2-procure-to-pay.bpmn`), for experiment E2. It is in the planner's mapping export
format, so it can be imported on the Baseline mapping page, checked there, and exported again.

How it was made: from the API and use case columns of Simple-ERP's `docs/PROCESS-MAPPING.md`,
with names corrected to the code (the matrix names use cases that the code calls differently,
for example `CreatePurchaseRequest` is `Service.CreateRequest`), found by reading the handlers,
application services and stores, not from anything the planner produced. Per task and layer:

- api: the route and, as an equally correct answer, its handler function;
- usecase: the application service method;
- db: the store method that writes the task's data (the one that writes its audit entry).

UI, style, state and test are left out: the matrix describes screens in words that do not name
components, so a ground truth there would be the author's guess.
