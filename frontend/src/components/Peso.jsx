// Peso como se usa na ficha: quantidade + estado ("115 g cozido") e, quando o peso
// muda no preparo, o equivalente antes dele ("≈ 50 g cru").

export const PREP_STATES = ['cru', 'cozido', 'grelhado', 'assado', 'frito', 'hidratado', 'limpo', 'descascado']

const ANTES = {
  cru: 'bruto', cozido: 'cru', grelhado: 'cru', assado: 'cru', frito: 'cru',
  hidratado: 'seco', limpo: 'bruto', descascado: 'bruto',
}

export function fmtQty(v) {
  const n = Number(v)
  return Number.isInteger(n) ? String(n) : n.toFixed(3).replace(/0+$/, '').replace(/\.$/, '')
}

// "Arroz" + cozido -> "Arroz cozido"; "Salmão Grelhado" já diz o estado e não repete.
export function comEstado(name, state) {
  if (!state || String(name).toLowerCase().includes(state)) return name
  return `${name} ${state}`
}

// Aproveitamento total (%) de um ingrediente vindo de /ingredientes (mesma regra do servidor).
export function yieldTotalOf(ing) {
  if (!ing) return 100
  const stages = ing.reduction_stages || []
  if (stages.length > 0) {
    return stages.reduce((acc, s) => acc * (parseFloat(s.yield_percentage) || 100) / 100, 1) * 100
  }
  return ing.yield_percentage ?? 100
}

// null quando o preparo não muda o peso: não há o que converter.
export function equivalente(qty, yieldTotal, state, unit) {
  const n = Number(qty)
  const y = Number(yieldTotal)
  if (!(n > 0) || !(y > 0) || Math.abs(y - 100) < 0.5) return null
  const raw = n / (y / 100)
  const shown = raw >= 100 ? String(Math.round(raw)) : fmtQty(raw.toFixed(raw >= 10 ? 1 : 2))
  return `≈ ${shown} ${unit} ${ANTES[state] || 'como comprado'}`
}

export default function Peso({ qty, unit, state, yieldTotal }) {
  const antes = equivalente(qty, yieldTotal, state, unit)
  return (
    <>
      {fmtQty(qty)} {unit}{state ? ` ${state}` : ''}
      {antes && (
        <span style={{ display: 'block', color: 'var(--muted)', fontWeight: 500, fontSize: '.8rem', whiteSpace: 'nowrap' }}>
          {antes}
        </span>
      )}
    </>
  )
}
