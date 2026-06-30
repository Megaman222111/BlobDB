# BlobDB

BlobDB is a unorganized new database that I am working on to be able to store unstructured information that does not rely on conventional DB structures such as row-based or column-based tables.

Instead, data is stored in "blobs", which are just immutable chunks of bytes. Every blob is identified by the hash of its own content (its `id`), not by a name. This is called content-addressing, and it gives me two things for free: **dedup** (storing the same bytes twice keeps only one copy, since they hash to the same id) and **integrity** (you can always re-hash a blob and check it still matches its id).

Blobs map to a central **ledger**, which is an append-only log that records where every blob lives in the data file and what name points to what. The ledger is the source of truth — nothing is ever overwritten, only appended — so the database survives crashes and restarts by replaying the log. On startup the ledger is replayed into an in-memory index for fast O(1) lookups.

## How it's stored

There are two files:

- `data.blob` — the raw bytes of every blob, appended one after another.
- `address.lgr` — the append-only ledger. Two kinds of line:
  - `put <id> <offset> <length>` — a blob exists at this spot in `data.blob`.
  - `ref <name> <id>` — a human-readable name pointing at a blob id.

In memory I keep two maps, both rebuilt from the ledger on startup:

- `cache: id -> (offset, length)` — where to find a blob's bytes.
- `refs: name -> id` — named entry points into the data.

## Blobs are stackable (trees)

A blob can reference other blobs, which is how BlobDB gets structure without tables. A **tree** is just a normal blob whose content is a list of references, one per line:

```
<kind> <name> <child_id>
```

where `kind` is either `blob` (a leaf — actual data) or `tree` (a branch — another tree to descend into). Because a tree is stored as a blob like everything else, it gets its own content id, and changing any child changes every parent id up to the root (a Merkle structure — one root id pins the exact state of the whole thing).

Names live on the references, not on the blobs. So the same blob can appear under different names in different trees, stored only once.

## Refs

Content ids are unreadable hashes that change whenever content changes, so **refs** give a stable, human name to the current top of a structure. To "update" something you don't overwrite anything — you build a new blob/tree (new id) and re-point the ref. The old content stays immutable until it's garbage collected (a blob is garbage once nothing reachable from a ref points to it).

![BlobDB structure: a ref points to a root tree, which references data blobs and a subtree; updating moves the ref to a new root while old content stays immutable](structure.svg)

## API (in `main.py`)

- `__put_blob__(data) -> id` — store bytes, return the content id (dedups automatically).
- `__get_blob__(id) -> bytes` — read a blob back by id.
- `__put_tree__(entries) -> id` — store a list of `(kind, name, child_id)` references as a tree.
- `__get_tree__(id) -> entries` — read a tree's references back.
- `__set_ref__(name, id)` / `__get_ref__(name)` — name a root and look it up.
- `__close__()` — flush and release the file handles.

## Status

Working: content-addressed blobs, stackable trees, refs, dedup, durable append-only ledger with replay-on-startup, persistent file handles.

Planned: integrity verification on read, an on-disk index (sorted fixed-width `id -> location` + binary search, since ids are fixed-width), reachability-based garbage collection / compaction, and batched fsync for higher write throughput.
