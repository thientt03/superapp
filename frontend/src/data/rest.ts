import { ApiError, records } from '../api'
import { normalize } from '../format'
import { createMemoryRepo, RepoError, type Entity, type ListQuery, type Repository } from './repository'

/** Bọc API thật thành Repository cho CrudPage: lỗi API thành RepoError (CrudPage hiện thông báo), lọc/tìm ở client. */
export function restRepo<T extends Entity>(o: {
  list: () => Promise<T[]>
  create: (input: Omit<T, 'id' | 'code'> & { code?: string }) => Promise<T>
  update: (id: string, patch: Partial<Omit<T, 'id'>>) => Promise<T>
  remove: (id: string) => Promise<unknown>
  search: (keyof T)[]
  /** Thiếu quyền xem thì trả danh sách rỗng (vd tổng quan gộp số liệu nhiều phân hệ) thay vì lỗi. */
  emptyIfForbidden?: boolean
}): Repository<T> {
  const wrap = async <R>(fn: () => Promise<R>): Promise<R> => {
    try {
      return await fn()
    } catch (e) {
      if (e instanceof ApiError) throw new RepoError(e.detail)
      throw e
    }
  }
  const all = async () => {
    try {
      return await o.list()
    } catch (e) {
      if (o.emptyIfForbidden && e instanceof ApiError && e.status === 403) return []
      if (e instanceof ApiError) throw new RepoError(e.detail)
      throw e
    }
  }
  const get = async (id: string) => {
    const r = (await all()).find((x) => x.id === id)
    if (!r) throw new RepoError('Không tìm thấy bản ghi')
    return r
  }
  return {
    async list(q: ListQuery = {}) {
      const s = normalize((q.search ?? '').trim())
      const filters = Object.entries(q.filters ?? {}).filter(([, v]) => v)
      return (await all()).filter(
        (r) =>
          filters.every(([k, v]) => String(r[k as keyof T]) === v) &&
          (!s || o.search.some((f) => normalize(String(r[f] ?? '')).includes(s))),
      )
    },
    get,
    create: (input) => wrap(() => o.create(input)),
    update: (id, patch) => wrap(() => o.update(id, patch)),
    async remove(id) {
      await wrap(() => o.remove(id))
    },
  }
}

/** Repo của một bộ sưu tập trên server (/api/records). Chạy test (vitest) thì dùng repo bộ nhớ với seed. */
export function createRepo<T extends Entity>(collection: string, seed: T[], opts: { codePrefix: string; searchFields: (keyof T)[] }): Repository<T> {
  if (import.meta.env.MODE === 'test') return createMemoryRepo(seed, opts)
  return restRepo<T>({
    list: () => records.list<T>(collection),
    create: (b) => records.create<T>(collection, b),
    update: (id, b) => records.update<T>(collection, id, b),
    remove: (id) => records.remove(collection, id),
    search: opts.searchFields,
    emptyIfForbidden: true,
  })
}
