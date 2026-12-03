# DevAssist 2.0

FAISS replaced with TurboVec IdMapIndex.

- 384-dimensional embeddings
- 4-bit quantization
- Global Top-3 retrieval for normal questions; adaptive retrieval for complex
  document queries and independent retrieval for selected comparisons
- Duplicate and overlapping excerpt merging with a fair per-document context budget
- Backend document IDs retained by chat attachments and checked against workspace ownership
- Optional exact filename filter in AI settings; duplicate filenames are grouped
- Account-scoped document retrieval
- Incremental document insertion
- Individual document deletion
- Optional SQLite persistence

Existing FAISS snapshots are not imported.
Re-upload documents into the new application.

Restore your local environment configuration before startup.
Integration testing is required.
