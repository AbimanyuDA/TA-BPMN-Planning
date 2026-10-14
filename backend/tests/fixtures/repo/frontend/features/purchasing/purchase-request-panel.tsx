import { useState, type FormEvent } from "react";
import { api } from "@/lib/api";

export function PurchaseRequestPanel() {
  const [id, setId] = useState("");
  const [purpose, setPurpose] = useState("");

  function create(event: FormEvent) {
    event.preventDefault();
    return api("/purchase-requests", { method: "POST", body: JSON.stringify({ purpose }) });
  }

  function submit() {
    return api(`/purchase-requests/${id}/submit`, { method: "POST" });
  }

  return (
    <form className="operation-card" onSubmit={create}>
      <strong>Purchase request</strong>
      <input value={purpose} onChange={(event) => setPurpose(event.target.value)} />
      <input value={id} onChange={(event) => setId(event.target.value)} />
      <span className="row-actions">
        <button className="button">Create</button>
        <button type="button" onClick={() => submit()}>Submit</button>
      </span>
    </form>
  );
}
