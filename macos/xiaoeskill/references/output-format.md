# Output format

The renderer creates a course folder inside the operator-selected Obsidian
vault. The reader-facing note is ordered as:

1. outline preview,
2. detailed notes,
3. durable value and personal learning/reflection,
4. structure,
5. time/topic index,
6. raw machine transcript.

Preserve the raw transcript separately and include source hashes in the job
manifest and state. Use `information missing` for fields that were not
observed. Do not add personal claims when the operator has not supplied the
relevant context; label inference as inference.

If a mirror vault is configured, run `runtime/validate_vault_mirror.py` and do
not mark the job `COMPLETE` until hash parity is verified.
