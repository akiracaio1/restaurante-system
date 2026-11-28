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
