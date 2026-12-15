export interface LocalDraft {
  key: string; content: string; baseContent: string; baseVersion: number; requestId?: string
}
export function draftKey(user: number, publication: number, node: string, file: string) {
  return JSON.stringify([user, publication, node, file])
}
function database(): Promise<IDBDatabase> {
  return new Promise((resolve,reject) => {
    const req = indexedDB.open('bmhs-online-drafts',1)
    req.onupgradeneeded = () => req.result.createObjectStore('drafts',{keyPath:'key'})
    req.onsuccess = () => resolve(req.result)
    req.onerror = () => reject(req.error)
  })
}
async function transact<T>(mode: IDBTransactionMode, operation: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await database()
  return new Promise((resolve,reject) => {
    const tx = db.transaction('drafts',mode)
    const req = operation(tx.objectStore('drafts'))
    tx.oncomplete = () => { db.close(); resolve(req.result) }
    tx.onerror = () => { db.close(); reject(tx.error) }
    tx.onabort = () => { db.close(); reject(tx.error) }
  })
}
export const localDraft = {
  get: (key:string) => transact<LocalDraft | undefined>('readonly',s => s.get(key)),
  put: (draft:LocalDraft) => transact<IDBValidKey>('readwrite',s => s.put(draft)),
  remove: (key:string) => transact<undefined>('readwrite',s => s.delete(key)),
}

