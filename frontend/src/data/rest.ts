import { ApiError } from '../api'
import { normalize } from '../format'
import { RepoError, type Entity, type ListQuery, type Repository } from './repository'

/** Bọc API thật thành Repository cho CrudPage: lỗi API thành RepoError (CrudPage hiện thông báo), lọc/tìm ở client. */
export function restRepo<T extends Entity>(o: {
  list: () => Promise<T[]>
  create: (input: Omit<T, 'id' | 'code'> & { code?: string }) => Promise<T>
  update: (id: string, patch: Partial<Omit<T, 'id'>>) => Promise<T>
  remove: (id: string) => Promise<unknown>
  search: (keyof T)[]
}): Repository<T> {
  const wrap = async <R>(fn: () => Promise<R>): Promise<R> => {
    try {
      return await fn()
    } catch (e) {
      if (e instanceof ApiError) throw new RepoError(e.detail)
      throw e
    }
  }
  const all = () => wrap(o.list)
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
