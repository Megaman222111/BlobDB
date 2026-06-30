from hashlib import sha3_256

class Blob:
    def __init__(self, item_name, bytes):
        self.item_name = item_name
        self.bytes = bytes
        self.length = len(bytes)
        comb = (str(item_name)+str(bytes)).encode("utf-8")
        self.id = sha3_256(comb)
    
    def __get_item_name__(self):
        return self.item_name

    def __get_bytes__(self):
        return self.bytes
    
    def __get_id__(self):
        return self.id
    
    def __get_len__(self):
        return self.length
    
    def __refresh__(self):
        self.item_name
        self.length = len(self.bytes)
        comb = (str(self.item_name)+str(self.bytes)).encode("utf-8")
        self.id = sha3_256(comb)
    
    def __update__item_name__(self, item_name):
        self.item_name = item_name
        self.__refresh__()
    
    def __update_bytes__(self, bytes):
        self.data = bytes
        self.__refresh__()

class BlobDB:
    def __init__(self, file_store="data.blob", ledger_store="address.lgr"):
        self.filestore = file_store
        self.ledger_store = ledger_store
        self.cache = {}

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

        return offset, blob.__get_id__(), blob.__get_item_name__()

    def __read_blob_data__(self, offset, length):
        self.data.seek(offset)
        return self.data.read(length)

    def __append_entry__(self, op, name, offset, length, id):
        self.ledger.write(f"{op} {name} {offset} {length} {id}\n")
        self.ledger.flush()

    def __load_index__(self):
        ledger = open(self.ledger_store, 'r')

        for line in ledger:
            op, name, offset, length, id = line.split()

            if op == "put":
                self.cache[name] = (int(offset), int(length), id)

            elif op == "delete":
                self.cache.pop(name, None)

        ledger.close()

    def __put__(self, name, data):
        blob = Blob(name, data)

        offset, id, item_name = self.__write_blob__(blob)

        length = blob.__get_len__()

        self.__append_entry__("put", name, offset, length, id.hexdigest())

        self.cache[name] = (offset, length, id.hexdigest())

    def __get__(self, name):
        if name not in self.cache:
            return None
        
        offset, length, id = self.cache[name]

        return self.__read_blob_data__(offset, length)

    def __delete__(self, name):
        if name not in self.cache:
            return None
        
        self.__append_entry__("delete", name, 0, 0, "-")
        
        self.cache.pop(name, None)