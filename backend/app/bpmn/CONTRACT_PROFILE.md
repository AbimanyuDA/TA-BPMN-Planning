# TA-BPMN pilot interchange

The existing process registration and draft APIs accept self-contained BPMN XML with
one process-level extension. The ordinary XML persistence path preserves it:

```xml
<bpmn:extensionElements>
  <ta:semanticContract xmlns:ta="urn:ta:bpmn:profile:0.1">JSON envelope</ta:semanticContract>
</bpmn:extensionElements>
```

The envelope uses `profile: "TA-BPMN-0.1"`, nonempty `modelId`, `processId`, and
`actions`. Each action requires `elementId`, `actionId`, `roles` (strings),
`inputs`, `outputs`, `transaction`, `ui` (JSON objects), `preconditions`,
`postconditions`, `errors` (lists of JSON objects), `effects` and
`acceptanceCriteria` (lists of strings). Unknown envelope/action fields fail
validation. `implementationTrace` and `provenance` are optional JSON objects,
preserved in the source XML but excluded from business diff and agent context.

The local thesis profile requires exactly one end event per process/subprocess,
one incoming flow at that end, and explicit gateway merges before ordinary nodes
with several incoming flows. Unreachable/dangling paths and conditional join
outputs are rejected, including gateways whose direction is unspecified.
None intermediate throw events preserve distinct business outcomes before the
shared finish. This is a local modeling constraint, not a claim that all BPMN
models universally require a single end event.

Every split additionally owns a unique same-type join in its scope. Blocks must
be nested single-entry/single-exit regions; partial merges, shared joins, mixed
gateways, mismatched XOR/AND pairs, raw graph cycles and unsupported gateway/event
types fail closed. XOR splits require a default and conditions on other branches.
The checker explores all token interleavings under atomic tasks, nondeterministic
XOR conditions and AND synchronization, with a hard state bound; exhaustion is
inconclusive and rejected. It does not execute business predicates or task code.

`gateway_policy.py` is synchronized with the Simple-ERP documentation validator.
Its structural inspector can check standard-loop subprocess bodies independently,
assuming eventual loop exit. The current TA parser/planner profile still rejects
unmodeled loop metadata through its unsupported-structure warnings; full loop
semantics must be preserved through parsing/diff/planning before these lifecycle
models become eligible for automatic changes. The PR pilot has no loops.

The Python parser also accepts `parse_bpmn(xml_bytes, semantic_contract=envelope)`
for companion sidecars. Direct sidecar parsing does not persist a sidecar; callers
using existing APIs must embed the envelope in XML. Conflicting supplied and embedded
envelopes fail. This avoids a database migration or silently dropping sidecar content.

Bindings require an existing process and task, unique element IDs and unique action
IDs in each envelope. Unrecognized declared profiles/namespaces, misplaced or multiple
extensions, unsupported parsed structure, and dangling flow references fail closed.
Contract-bound tasks use stable BPMN IDs rather than automatic name matching after
replacement. Explicit user-confirmed matching remains an override.

Each bound task carries the typed business contract into its activity graph and
mapper prompt/search context. A metadata-only change emits
`SEMANTIC_CONTRACT_CHANGED` with complete `from`/`to` objects; planner prompts already
include those details. Layout and trace-only changes emit no semantic change.

This pilot validates envelope types, bindings and the existing parser's warnings.
It does not validate JSON Schema semantics, execute predicates, resolve arbitrary
references inside nested JSON objects, prove state-machine consistency, validate the
full OMG XSD, or establish implementation coverage. Legacy BPMNs retain their
existing permissive parsing behavior.

Graph persistence note: Neo4j Activity nodes are a structural projection and do not
store contract JSON. `ProcessService.graph` rebuilds the graph from persisted version
XML on every read, for both baseline and draft; mapper contexts use this path.
Contract retrieval therefore depends on the embedded XML, rather than Activity-node
properties.
