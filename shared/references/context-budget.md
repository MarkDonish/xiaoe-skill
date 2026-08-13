# Context budget

Keep large course data out of the agent conversation. Return state, counts,
hashes, durations, and artifact paths rather than browser snapshots, media,
full transcripts, or verbose ASR logs.

- Read one bounded visible browser extraction.
- Process one replay before a column.
- Chunk verified ASR before any synthesis.
- Generate summaries from bounded chunks, not the full transcript in context.
- Keep the raw transcript immutable and local.
- Reuse one artifact manifest and one state receipt for resume decisions.
