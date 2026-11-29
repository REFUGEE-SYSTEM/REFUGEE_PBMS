# PBMS Cycle Tabs & Status Demo Script

1. Open a Disbursement Cycle summary (e.g. `Refugee Cash Program` -> `Disbursement Cycle 3`, 450 UGX / 14 beneficiaries / 9 entitled):
   - Verify **Bank Details** and **Disbursement List** tabs appear after **Disbursement Batches**.
   - Verify **Refresh** button in the header and **As of HH:MM:SS** in the Workflow block.
   - Verify **Disbursement List** shows Functional ID, Name, Entitlement, Status, Reason/Note, Last Update, status counts, status filter, and name/ID search (no bank account numbers).
2. Open an in-kind (`COMMODITY`) cycle (e.g. `Disability Program`):
   - Verify **Bank Details** shows `Not applicable (in-kind programme)`.
   - Verify **Disbursement List** shows units (e.g. `units`).
3. Open an Enrolment Cycle or a cycle with `PENDING` / `pending` status:
   - Verify Workflow Status displays `Approval pending`, and pending/processing statuses display `Processing` / `Processing (NN%)`.
