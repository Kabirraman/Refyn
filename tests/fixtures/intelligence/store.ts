import type { Key } from "keys";
interface RecordKey { key: Key }
class Store { read(key: Key) { return key; } }
function run(v: Key) { return v; }
