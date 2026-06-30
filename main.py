from hashlib import sha3_256

class Blob:
    def __init__(self, bytes):
        self.bytes = bytes
        self.length = len(bytes)
        self.id = sha3_256(bytes).hexdigest()

    def __get_bytes__(self):
        return self.bytes

    def __get_id__(self):
        return self.id

    def __get_len__(self):
        return self.length

class BlobDB:
    def __init__(self, file_store="data.blob", ledger_store="address.lgr"):
        self.filestore = file_store
        self.ledger_store = ledger_store
        self.cache = {}
        self.refs = {}

        open(self.filestore, 'ab').close()
        open(self.ledger_store, 'a').close()

        self.data = open(self.filestore, 'r+b')
        self.ledger = open(self.ledger_store, 'a')

        self.__load_index__()

    def __close__(self):
        self.data.close()
        self.ledger.close()

    def __write_blob__(self, blob):
        self.data.seek(0, 2)
        offset = self.data.tell()
        self.data.write(blob.__get_bytes__())
        self.data.flush()

        return offset, blob.__get_len__()

    def __read_blob_data__(self, offset, length):
        self.data.seek(offset)
        return self.data.read(length)

    def __append_entry__(self, *fields):
        self.ledger.write(" ".join(str(f) for f in fields) + "\n")
        self.ledger.flush()

    def __load_index__(self):
        ledger = open(self.ledger_store, 'r')

        for line in ledger:
            parts = line.split()

            if parts[0] == "put":
                id, offset, length = parts[1], parts[2], parts[3]
                self.cache[id] = (int(offset), int(length))

            elif parts[0] == "ref":
                name, id = parts[1], parts[2]
                self.refs[name] = id

            elif parts[0] == "unref":
                self.refs.pop(parts[1], None)

        ledger.close()

    def __put_blob__(self, data):
        blob = Blob(data)
        id = blob.__get_id__()

        if id in self.cache:
            return id

        offset, length = self.__write_blob__(blob)
        self.__append_entry__("put", id, offset, length)
        self.cache[id] = (offset, length)

        return id

    def __get_blob__(self, id):
        if id not in self.cache:
            return None

        offset, length = self.cache[id]
        return self.__read_blob_data__(offset, length)

    def __put_tree__(self, entries):
        lines = [f"{kind} {name} {child_id}" for (kind, name, child_id) in entries]
        data = "\n".join(lines).encode("utf-8")

        return self.__put_blob__(data)

    def __get_tree__(self, id):
        data = self.__get_blob__(id)
        if data is None:
            return None

        entries = []
        for line in data.decode("utf-8").splitlines():
            kind, name, child_id = line.split()
            entries.append((kind, name, child_id))

        return entries

    def __set_ref__(self, name, id):
        self.__append_entry__("ref", name, id)
        self.refs[name] = id

    def __get_ref__(self, name):
        return self.refs.get(name)

    def create(self, name, data):
        if self.__get_ref__(name) is not None:
            return None

        id = self.__put_blob__(data)
        self.__set_ref__(name, id)

        return id

    def read(self, name):
        id = self.__get_ref__(name)
        if id is None:
            return None

        return self.__get_blob__(id)

    def update(self, name, data):
        if self.__get_ref__(name) is None:
            return None

        id = self.__put_blob__(data)
        self.__set_ref__(name, id)

        return id

    def delete(self, name):
        if self.__get_ref__(name) is None:
            return None

        self.__append_entry__("unref", name)
        self.refs.pop(name, None)

        return name

    def list_names(self):
        return list(self.refs.keys())

    def close(self):
        self.__close__()
