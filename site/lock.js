// 비밀번호로 잠긴 데이터를 푼다. 잠그는 쪽은 pipeline/crypto.py다.

const bytes = (text) => Uint8Array.from(atob(text), (c) => c.charCodeAt(0));

export async function deriveKey(password, box) {
  const text = new TextEncoder().encode(password.normalize("NFKC").trim());
  const base = await crypto.subtle.importKey("raw", text, "PBKDF2", false, ["deriveKey"]);
  return crypto.subtle.deriveKey(
    { name: "PBKDF2", hash: "SHA-256", salt: bytes(box.salt), iterations: box.iterations },
    base, { name: "AES-GCM", length: 256 }, false, ["decrypt"]);
}

/** 열쇠가 맞지 않으면 null. */
export async function open(box, key) {
  let packed;
  try {
    packed = await crypto.subtle.decrypt({ name: "AES-GCM", iv: bytes(box.iv) }, key, bytes(box.data));
  } catch {
    return null;
  }
  const stream = new Blob([packed]).stream().pipeThrough(new DecompressionStream("gzip"));
  return new Response(stream).json();
}

// 이 기기에 기억할 때는 비밀번호가 아니라 꺼내 볼 수 없는 형태의 열쇠만 저장한다.
function store(mode, work) {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open("brief", 1);
    req.onupgradeneeded = () => req.result.createObjectStore("keys");
    req.onerror = () => reject(req.error);
    req.onsuccess = () => {
      const tx = req.result.transaction("keys", mode);
      const ask = work(tx.objectStore("keys"));
      tx.oncomplete = () => { req.result.close(); resolve(ask.result); };
      tx.onerror = () => reject(tx.error);
    };
  });
}

export const savedKey = () => store("readonly", (s) => s.get("key")).catch(() => undefined);
export const saveKey = (key) => store("readwrite", (s) => s.put(key, "key")).catch(() => undefined);
export const forgetKey = () => store("readwrite", (s) => s.delete("key")).catch(() => undefined);
