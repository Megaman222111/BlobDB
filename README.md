<p align="center">
  <img src="logo.svg" alt="BlobDB logo" width="560">
</p>

# BlobDB

BlobDB is a unorganized new database that I am working on to be able to store unstructured information that does not rely on conventional DB structures such as row-based or column-based tables.

The basic idea is that data gets stored in "blobs", which are really just chunks of bytes that never change once they're written. Instead of giving a blob a name, I identify it by the hash of its own content, which I call its id. This is called content addressing, and it's nice because it gets me a couple of things for free. If you store the same bytes twice they hash to the same id, so they only get stored once (that's dedup), and you can always re-hash a blob and check it still matches its id to know nobody messed with it (that's integrity).

Every blob maps back to a central ledger, which is basically an append only log that keeps track of where each blob lives in the data file and which name points to what. The ledger is the source of truth. I never overwrite anything in it, I only add to the end, so if the program crashes or restarts I can just replay the log and rebuild everything. When the db starts up it reads through the ledger once and builds an in memory index so lookups stay fast.

## Why I think this is useful

I think this kind of thing gets really useful with AI coming out. Because every blob is its own little structure that doesn't really have to touch any of the others, you can have a bunch of custom database structures sitting right next to each other, and an AI can read and interpret them without everything having to follow one strict schema.

Where I think this actually matters is customization. Stuff like web apps and social media could be different for every single user instead of everyone being stuck with the same fixed layout. For example one user's page might have the basic stuff like name and gender, but it could also hold stuff like their astrology sign, etc etc, without anyone needing to go build a whole new social media app for it. The AI can parse this info securely and redo it however it needs to for each user.

## How it's stored

There are two files behind it.

- `data.blob` is just the raw bytes of every blob, appended one after the other.
- `address.lgr` is the append only ledger. It has two kinds of line in it:
  - `put <id> <offset> <length>` means a blob exists at that spot in `data.blob`.
  - `ref <name> <id>` is a human readable name pointing at a blob id.

And in memory I keep two maps, both rebuilt from the ledger when the db starts:

- `cache: id -> (offset, length)` so I know where a blob's bytes actually are.
- `refs: name -> id` which is the named entry points into the data.

## Blobs are stackable (trees)

A blob can point at other blobs, and that's how BlobDB gets structure without using tables. A tree is just a normal blob whose content is a list of references, one per line:

```
<kind> <name> <child_id>
```

`kind` is either `blob` (a leaf, so the actual data) or `tree` (a branch, so another tree you go down into). Since a tree is stored as a blob like everything else, it gets its own content id too, and if you change any child it changes every parent id all the way up to the root. That makes it a Merkle structure, which is a fancy way of saying one root id basically pins the exact state of the whole thing.

The names live on the references, not on the blobs themselves. So the same blob can show up under different names in different trees and still only get stored once.

## Refs

Content ids are ugly hashes that change every time the content changes, so refs are how I give a stable human name to the current top of a structure. When you want to "update" something you don't actually overwrite anything. You build a new blob or tree (which gets a new id) and just re-point the ref at it. The old content sticks around, immutable, until it gets garbage collected, which happens once nothing reachable from a ref points at it anymore.

![BlobDB structure: a ref points to a root tree, the tree references data blobs and a subtree, and updating just moves the ref to a new root while the old content stays immutable](structure.svg)

## Interface

There are two ways to talk to the db, both on the `BlobDB` class in `main.py`.

The simple interface is the one I'd use day to day. It's just plain CRUD by a name, and it hides all the content addressing so you never have to deal with a hash id yourself. You just create, read, update and delete bytes under a name. Behind the scenes each name is a ref pointing at the id of the blob that holds your data, so create stores a blob and points the name at it, update stores a new blob and moves the name over, and delete drops the name. You open a db, call these, and close it when you're done:

```python
db = BlobDB()
db.create("greeting", b"hello")
db.update("greeting", b"hello world")
print(db.read("greeting"))   # b'hello world'
db.delete("greeting")
db.close()
```

The lower level interface is the content addressed core that the simple methods are built on top of. You'd reach for this when you want to deal with ids directly, build nested trees, or handle refs yourself. These method names use the `__name__` style to flag that they're internals.

### Simple interface (CRUD by name)

- `create(name, data) -> id | None` stores `data` (bytes) under `name` and gives back the new blob's `id`. It returns `None` if `name` already exists, since it won't overwrite. Use `update` for that.
- `read(name) -> bytes | None` gives back the bytes stored under `name`, or `None` if the name isn't there.
- `update(name, data) -> id | None` swaps the data under an existing `name` for new bytes and gives back the new `id`. It returns `None` if `name` doesn't exist yet, so use `create` first.
- `delete(name) -> name | None` removes `name` (it writes an `unref` to the ledger). It gives back the name, or `None` if it wasn't there. The actual blob stays around until garbage collection.
- `list_names() -> list[str]` gives back all the names currently defined.
- `close()` flushes and releases the open file handles. Call this when you're finished.

### Lower level interface (content addressed)

- `__put_blob__(data) -> id` stores raw bytes and gives back the content `id`. It dedups on its own, so storing identical bytes just returns the existing id without writing again.
- `__get_blob__(id) -> bytes | None` reads a blob's bytes back by `id`, or `None` if that id isn't stored.
- `__put_tree__(entries) -> id` stores a list of `(kind, name, child_id)` references as a tree blob and gives back its id. `kind` is `"blob"` or `"tree"`.
- `__get_tree__(id) -> entries | None` reads a tree blob back into its list of `(kind, name, child_id)` tuples, or `None` if it's missing.
- `__set_ref__(name, id)` points a human `name` at a blob `id`, durably through the ledger. Call it again to re-point.
- `__get_ref__(name) -> id | None` looks up the id a `name` currently points at, or `None`.
- `__close__()` flushes and releases the file handles (the simple `close()` just calls this).

## Example

here's a quick run through with the simple interface. you open a db, throw some stuff in, change it, delete one, and close it when you're done.

```python
from main import BlobDB

# this opens the db and makes the two files if they aren't there yet
db = BlobDB()

# store some bytes under a name
db.create("name", b"megh")
db.create("project", b"blobdb")

# read it back
print(db.read("name"))      # b'megh'

# update just writes a new blob and re-points the name at it
db.update("name", b"megh mistry")
print(db.read("name"))      # b'megh mistry'

# drop one
db.delete("project")

# see what's left
print(db.list_names())      # ['name']

# close it so everything flushes to disk
db.close()
```

after running that, here's what the two files end up looking like.

`address.lgr`, the ledger (ids shortened here so the lines fit):

```
put 7936fc... 0 4
ref name 7936fc...
put 20a3e3... 4 6
ref project 20a3e3...
put 3dce1d... 10 11
ref name 3dce1d...
unref project
```

you can read the whole history right off that. "name" got put and then re-pointed to a newer blob when i updated it, and "project" got put and then unref'd when i deleted it.

`data.blob`, just the raw bytes with no separators:

```
meghblobdbmegh mistry
```

that's "megh" then "blobdb" then "megh mistry" all jammed together. the only thing that knows where each one starts and stops is the offset and length sitting in the ledger.

## Status

Working right now: a simple name based CRUD interface, content addressed blobs, stackable trees, refs, dedup, the durable append only ledger that replays on startup, and persistent file handles.

Still planned: integrity checking on read, an on disk index (sorted fixed width `id -> location` plus binary search, which works out nicely since ids are all the same length), reachability based garbage collection and compaction, and batched fsync so writes can go faster under load.

## Author

Made by Megh Mistry.

## License

BlobDB is licensed under the Apache License 2.0. See the LICENSE file in the repo for the full terms.

## A note on this readme

The code for BlobDB is almost entirely written solely by me. It started as a project I randomly got the idea for one night and just ran with it. I did use Claude to help me write and clean up parts of this readme, but the actual implementation is my own work.
