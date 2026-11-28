// Quantidade: mostra casas decimais só quando o valor realmente tem (até 3). 8000 -> "8000", 1,5 -> "1,5", 0,125 -> "0,125".
export const fmtQty = (v) => {
  const n = Number(v)
  if (!Number.isFinite(n)) return '0'
  return n.toFixed(3).replace(/\.?0+$/, '').replace('.', ',')
}

export const fmtMoney = (v) => `R$ ${Number(v).toFixed(2).replace('.', ',')}`

export function fmtDate(d) {
  if (!d) return ''
  const [y, m, day] = d.split('-')
  return `${day}/${m}/${y}`
}

// O sistema guarda o custo por g e por ml (valores de centavos, difíceis de ler).
// Para exibir: g -> R$/kg, ml -> R$/L; as demais unidades ficam como estão.
export function costView(cost, unit) {
  const u = String(unit || '').trim().toLowerCase()
  if (u === 'g') return { value: Number(cost) * 1000, unit: 'kg', converted: true }
  if (u === 'ml') return { value: Number(cost) * 1000, unit: 'L', converted: true }
  return { value: Number(cost), unit: unit || '', converted: false }
}

// "R$ 18,40" (convertido, 2 casas) ou "R$ 0,1799" (unidade avulsa: de 2 a 4 casas, sem zeros sobrando).
export function fmtUnitCost(cost, unit, { suffix = false } = {}) {
  const v = costView(cost, unit)
  const num = v.converted
    ? v.value.toFixed(2)
    : v.value.toFixed(4).replace(/0{1,2}$/, '')
  const tail = suffix && v.unit ? `/${v.unit}` : ''
  return `R$ ${num.replace('.', ',')}${tail}`
}
