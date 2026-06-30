# BlobDB

BlobDB is a unorganized new database that I am working on to be able to store unstructured information that does not rely on conventional DB structures such as row-based or column-based tables.

Instead, data is stored in "blobs", which are just immutable chunks of bytes. Every blob is identified by the hash of its own content (its `id`), not by a name. This is called content-addressing, and it gives me two things for free: **dedup** (storing the same bytes twice keeps only one copy, since they hash to the same id) and **integrity** (you can always re-hash a blob and check it still matches its id).

Blobs map to a central **ledger**, which is an append-only log that records where every blob lives in the data file and what name points to what. The ledger is the source of truth. Nothing is ever overwritten, only appended, so the database survives crashes and restarts by replaying the log. On startup the ledger is replayed into an in-memory index for fast O(1) lookups.

## How it's stored

There are two files:

- `data.blob`: the raw bytes of every blob, appended one after another.
- `address.lgr`: the append-only ledger. Two kinds of line:
  - `put <id> <offset> <length>` says a blob exists at this spot in `data.blob`.
  - `ref <name> <id>` is a human-readable name pointing at a blob id.

In memory I keep two maps, both rebuilt from the ledger on startup:

- `cache: id -> (offset, length)` tells you where to find a blob's bytes.
- `refs: name -> id` is the named entry points into the data.

## Blobs are stackable (trees)

A blob can reference other blobs, which is how BlobDB gets structure without tables. A **tree** is just a normal blob whose content is a list of references, one per line:

```
<kind> <name> <child_id>
```

where `kind` is either `blob` (a leaf, the actual data) or `tree` (a branch, another tree to descend into). Because a tree is stored as a blob like everything else, it gets its own content id, and changing any child changes every parent id up to the root. This makes it a Merkle structure, where one root id pins the exact state of the whole thing.

Names live on the references, not on the blobs. So the same blob can appear under different names in different trees, stored only once.

## Refs

Content ids are unreadable hashes that change whenever content changes, so **refs** give a stable, human name to the current top of a structure. To "update" something you don't overwrite anything. You build a new blob/tree (new id) and re-point the ref. The old content stays immutable until it's garbage collected (a blob is garbage once nothing reachable from a ref points to it).

![BlobDB structure: a ref points to a root tree, which references data blobs and a subtree; updating moves the ref to a new root while old content stays immutable](structure.svg)

## Interface

There are two ways to talk to the database, both on the `BlobDB` class in `main.py`.

The **simple interface** is the everyday one: plain CRUD by a human `name`. It hides the content-addressing entirely, so you never see a hash id, you just create/read/update/delete bytes under a name. Under the hood each name is a ref pointing at the id of the blob holding your data, so `create` stores a blob and points the name at it, `update` stores a new blob and re-points the name, and `delete` drops the name. Open a database, call these, and `close()` when done:

```python
db = BlobDB()
db.create("greeting", b"hello")
db.update("greeting", b"hello world")
print(db.read("greeting"))   # b'hello world'
db.delete("greeting")
db.close()
```

The **lower-level interface** is the content-addressed core the simple methods are built on. Use it when you want to work with ids directly, build nested **trees**, or manage **refs** yourself. Method names use the project's `__name__` convention to mark them as internals.

### Simple interface (CRUD by name)

- `create(name, data) -> id | None` stores `data` (bytes) under `name` and returns the new blob's `id`. Returns `None` if `name` already exists, since it won't overwrite. Use `update` for that.
- `read(name) -> bytes | None` returns the bytes stored under `name`, or `None` if the name doesn't exist.
- `update(name, data) -> id | None` replaces the data under an existing `name` with new bytes and returns the new `id`. Returns `None` if `name` doesn't exist, so use `create` first.
- `delete(name) -> name | None` removes `name` (writes an `unref` to the ledger). Returns the name, or `None` if it didn't exist. The underlying blob stays until garbage collection.
- `list_names() -> list[str]` returns all names currently defined.
- `close()` flushes and releases the open file handles. Call this when finished.

### Lower-level interface (content-addressed)

- `__put_blob__(data) -> id` stores raw bytes and returns the content `id`. Deduplicates automatically: storing identical bytes returns the existing id without writing again.
- `__get_blob__(id) -> bytes | None` reads a blob's bytes back by `id`, or `None` if no such id is stored.
- `__put_tree__(entries) -> id` stores a list of `(kind, name, child_id)` references as a tree blob and returns its id. `kind` is `"blob"` or `"tree"`.
- `__get_tree__(id) -> entries | None` reads a tree blob back into its list of `(kind, name, child_id)` tuples, or `None` if missing.
- `__set_ref__(name, id)` points a human `name` at a blob `id` (durably, via the ledger). Call again to re-point.
- `__get_ref__(name) -> id | None` looks up the id a `name` currently points at, or `None`.
- `__close__()` flushes and releases the file handles (the simple `close()` calls this).

## Status

Working: a simple name-based CRUD interface, content-addressed blobs, stackable trees, refs, dedup, durable append-only ledger with replay-on-startup, persistent file handles.

Planned: integrity verification on read, an on-disk index (sorted fixed-width `id -> location` plus binary search, since ids are fixed-width), reachability-based garbage collection / compaction, and batched fsync for higher write throughput.
