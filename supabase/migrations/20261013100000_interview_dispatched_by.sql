-- Who sent the call. `{practitioner}` in a studio-authored introduction is this
-- account's display name, so it has to be recorded on the interview: ownership
-- of a patient (`clinical.patients.clinician_email`) is deliberately not claimed
-- by dispatching to one of the shared roster, and says nothing about who sent
-- this particular call.
--
-- Null for every interview that existed before this, and for the demo path;
-- both fall back to the clinician the protocol's author named.
alter table clinical.interviews
    add column dispatched_by text references config.accounts (email);
