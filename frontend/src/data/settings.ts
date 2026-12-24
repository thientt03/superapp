import { RepoError, withRules, type Entity, type Repository } from './repository'
import { createRepo } from './rest'
import { branchBase, departmentBase, positionBase, type Branch, type Department, type Position } from './org'
import { employeeRepo, formulaRepo } from './hr'

export type { Branch, Department, Position } from './org'

export interface Company extends Entity { name: string; tax_code: string; legal_rep: string; phone: string; address: string }

const company: Company[] = [
  { id: '1', code: 'CTY-0001', name: 'CÔNG TY CỔ PHẦN TẬP ĐOÀN NGAYDEM ENTERPRISE VIỆT NAM', tax_code: '0315892341', legal_rep: 'Trần Hoàng Minh', phone: '028 3822 9999', address: 'Tòa nhà NgayDem Tower, Số 38 Đ. Lê Duẩn, Phường Bến Nghé, Quận 1, TP. Hồ Chí Minh' },
]

const codeChanged = <T extends Entity>(cur: T, patch: Partial<T>) => patch.code !== undefined && patch.code !== cur.code
const inUseCode = () => new RepoError('Không thể đổi mã đang được sử dụng')
const codes = (s: string) => s.split(',').filter(Boolean)

// Chi nhánh: không xoá/đổi mã khi còn phòng ban
export const branchRepo: Repository<Branch> = {
  ...branchBase,
  async update(id, patch) {
    const cur = await branchBase.get(id)
    if (codeChanged(cur, patch) && (await departmentBase.list({ filters: { branch: cur.code } })).length) throw inUseCode()
    return branchBase.update(id, patch)
  },
  async remove(id) {
    const cur = await branchBase.get(id)
    const n = (await departmentBase.list({ filters: { branch: cur.code } })).length
    if (n) throw new RepoError(`Chi nhánh đang có ${n} phòng ban`)
    return branchBase.remove(id)
  },
}

// Phòng ban cha phải tồn tại, không phải chính nó hay con cháu của nó
async function checkParent(r: Department, id?: string) {
  if (!r.parent) return
  const all = await departmentBase.list()
  let p = all.find((d) => d.code === r.parent)
  for (let i = 0; p && i <= all.length; i++) {
    if (p.id === id) throw new RepoError('Phòng ban cha không hợp lệ')
    p = all.find((d) => d.code === p!.parent)
  }
  if (!all.some((d) => d.code === r.parent)) throw new RepoError('Phòng ban cha không hợp lệ')
}
// Mã được nối bằng dấu phẩy trong công thức lương nên chỉ nhận ký tự an toàn
// strict (update): mã rỗng cũng bị từ chối; create để rỗng thì tự sinh
function cleanCode<T extends { code?: string }>(r: T, strict = false): T {
  if (r.code === undefined || (!r.code && !strict)) return r
  const code = r.code.trim()
  if (!/^[A-Za-z0-9_-]+$/.test(code)) throw new RepoError('Mã phòng ban không hợp lệ')
  return { ...r, code }
}
export const departmentRepo: Repository<Department> = {
  ...departmentBase,
  async create(input) {
    await checkParent(input as Department)
    return departmentBase.create(cleanCode(input))
  },
  async update(id, patch) {
    const cur = await departmentBase.get(id)
    patch = cleanCode(patch, true)
    await checkParent({ ...cur, ...patch }, id)
    if (codeChanged(cur, patch)) {
      const used =
        (await employeeRepo.list({ filters: { department: cur.code } })).length ||
        (await positionBase.list({ filters: { department: cur.code } })).length ||
        (await departmentBase.list({ filters: { parent: cur.code } })).length ||
        (await formulaRepo.list()).some((f) => codes(f.departments).includes(cur.code))
      if (used) throw inUseCode()
    }
    return departmentBase.update(id, patch)
  },
  async remove(id) {
    const cur = await departmentBase.get(id)
    const emp = (await employeeRepo.list({ filters: { department: cur.code } })).length
    if (emp) throw new RepoError(`Phòng ban đang có ${emp} nhân viên`)
    const pos = (await positionBase.list({ filters: { department: cur.code } })).length
    if (pos) throw new RepoError(`Phòng ban đang có ${pos} vị trí công việc`)
    const kids = (await departmentBase.list({ filters: { parent: cur.code } })).length
    if (kids) throw new RepoError(`Phòng ban đang có ${kids} phòng ban con`)
    const fx = (await formulaRepo.list()).filter((f) => codes(f.departments).includes(cur.code)).length
    if (fx) throw new RepoError(`Phòng ban đang dùng trong ${fx} công thức lương`)
    return departmentBase.remove(id)
  },
}

// Vị trí: không xoá/đổi mã khi đang gán cho nhân viên
export const positionRepo: Repository<Position> = {
  ...positionBase,
  async update(id, patch) {
    const cur = await positionBase.get(id)
    if (codeChanged(cur, patch) && (await employeeRepo.list({ filters: { position: cur.code } })).length) throw inUseCode()
    if (patch.department !== undefined && patch.department !== cur.department) {
      const n = (await employeeRepo.list({ filters: { position: cur.code } })).length
      if (n) throw new RepoError(`Vị trí đang có ${n} nhân viên, không thể đổi phòng ban`)
    }
    return positionBase.update(id, patch)
  },
  async remove(id) {
    const cur = await positionBase.get(id)
    const n = (await employeeRepo.list({ filters: { position: cur.code } })).length
    if (n) throw new RepoError(`Vị trí đang được gán cho ${n} nhân viên`)
    return positionBase.remove(id)
  },
}

// Một bản ghi duy nhất: mã số thuế 10 hoặc 13 chữ số
export const companyRepo = withRules(createRepo('settings.company', company, { codePrefix: 'CTY', searchFields: ['name'] }), (r) => {
  if (!r.name.trim()) throw new RepoError('Tên doanh nghiệp là bắt buộc')
  if (!/^\d{10}(-?\d{3})?$/.test(r.tax_code.trim())) throw new RepoError('Mã số thuế phải gồm 10 hoặc 13 chữ số')
})
