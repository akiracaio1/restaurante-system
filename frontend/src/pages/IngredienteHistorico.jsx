import { useState, useEffect, useCallback } from 'react'
import { useParams, Link } from 'react-router-dom'
import { comprasAPI, ingredientesAPI } from '../api'
import { fmtQty, fmtMoney, fmtDate, costView, fmtUnitCost } from '../utils/format'
import CompraDetalheModal from '../components/CompraDetalheModal'

const supplierKey = (h) => (h.supplier_id != null ? `id:${h.supplier_id}` : `name:${h.supplier || ''}`)
const dayMs = (iso) => Date.parse(`${iso}T00:00:00`)

function pctText(pct) {
  if (Math.abs(pct) < 0.5) return { text: 'igual', color: 'var(--muted)' }
  return pct > 0
    ? { text: `▲ ${pct.toFixed(1).replace('.', ',')}%`, color: '#c0392b' }
    : { text: `▼ ${Math.abs(pct).toFixed(1).replace('.', ',')}%`, color: '#27ae60' }
}

function CostChart({ data, unit, onPick }) {
  const [hover, setHover] = useState(null)
  if (data.length === 0) return null

  const W = 640, H = 250, padL = 60, padR = 28, padT = 22, padB = 36
  const view = (p) => costView(p.unit_cost, unit).value
  const vs = data.map(view)
  let lo = Math.min(...vs), hi = Math.max(...vs)
  const pad = (hi - lo) * 0.12 || Math.abs(hi) * 0.1 || 1
  lo = Math.max(0, lo - pad); hi = hi + pad
  const gridN = 4
  const ticks = Array.from({ length: gridN + 1 }, (_, i) => lo + ((hi - lo) * i) / gridN)
  // menos casas possível sem repetir rótulos (0,03 · 0,02 · 0,02 ficava ilegível)
  const dec = [2, 3, 4, 5].find(d => new Set(ticks.map(v => v.toFixed(d))).size === ticks.length) ?? 5

  const ts = data.map(p => dayMs(p.purchase_date))
  const t0 = Math.min(...ts), t1 = Math.max(...ts)
  const toX = (t) => (t1 === t0 ? (padL + W - padR) / 2 : padL + ((t - t0) / (t1 - t0)) * (W - padL - padR))
  const toY = (v) => padT + (1 - (v - lo) / (hi - lo)) * (H - padT - padB)

  const pts = data.map((p, i) => ({ p, x: toX(ts[i]), y: toY(vs[i]) }))
  const path = pts.map((q, i) => `${i === 0 ? 'M' : 'L'} ${q.x},${q.y}`).join(' ')

  // rótulos de data: um por ponto, pulando os que ficariam por cima do anterior
  const labels = []
  let lastX = -Infinity
  for (const q of pts) {
    if (q.x - lastX >= 66) { labels.push(q); lastX = q.x }
  }
  // a compra mais recente sempre tem rótulo (tira o anterior se estiver colado)
  const newest = pts[pts.length - 1]
  if (labels[labels.length - 1] !== newest) {
    while (labels.length && newest.x - labels[labels.length - 1].x < 66) labels.pop()
    labels.push(newest)
  }

  const h = hover != null ? pts[hover] : null
  const align = h ? (h.x / W > 0.72 ? '-100%' : h.x / W < 0.28 ? '0%' : '-50%') : '-50%'

  return (
    <div style={{ position: 'relative' }}>
      <svg viewBox={`0 0 ${W} ${H}`} style={{ width: '100%', display: 'block' }}>
        {ticks.map((v, i) => {
          const y = toY(v)
          return (
            <g key={i}>
              <line x1={padL} y1={y} x2={W - padR} y2={y} stroke="var(--border)" strokeWidth="1" />
              <text x={padL - 8} y={y + 4} textAnchor="end" fontSize="11" fill="var(--muted)">
                {v.toFixed(dec).replace('.', ',')}
              </text>
            </g>
          )
        })}

        {labels.map((q, i) => (
          <text key={i} x={q.x} y={H - 12} textAnchor="middle" fontSize="10.5" fill="var(--muted)">
            {fmtDate(q.p.purchase_date).slice(0, 5)}
          </text>
        ))}

        <path d={path} fill="none" stroke="var(--orange)" strokeWidth="2.5" strokeLinejoin="round" strokeLinecap="round" />
        {pts.map((q, i) => {
          const last = i === pts.length - 1
          return (
            <g key={q.p.id} style={{ cursor: 'pointer' }}
               onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} onClick={() => onPick(q.p)}>
              <circle cx={q.x} cy={q.y} r="13" fill="transparent" />
              <circle cx={q.x} cy={q.y} r={hover === i ? 7 : last ? 6 : 4.5} fill={last ? '#fff' : 'var(--orange)'}
                      stroke="var(--orange)" strokeWidth={last ? 3 : 0} />
            </g>
          )
        })}
      </svg>

      {h && (
        <div style={{
          position: 'absolute', left: `${(h.x / W) * 100}%`, top: `${(h.y / H) * 100}%`,
          transform: `translate(${align}, calc(-100% - 14px))`, pointerEvents: 'none',
          background: '#1f2d27', color: '#fff', borderRadius: '8px', padding: '.5rem .7rem',
          fontSize: '.78rem', lineHeight: 1.45, whiteSpace: 'nowrap', boxShadow: '0 4px 14px rgba(0,0,0,.25)', zIndex: 5,
        }}>
          <div style={{ fontWeight: 700 }}>{fmtDate(h.p.purchase_date)} · {h.p.supplier || 'Sem fornecedor'}</div>
          <div style={{ fontSize: '.95rem', fontWeight: 700, color: '#ffb27a' }}>{fmtUnitCost(h.p.unit_cost, unit, { suffix: true })}</div>
          <div style={{ opacity: .85 }}>{fmtQty(h.p.quantity)} {h.p.unit} · {fmtMoney(h.p.total_price)}</div>
          <div style={{ opacity: .6, fontSize: '.7rem' }}>clique para abrir a compra</div>
        </div>
      )}
    </div>
  )
}

function StatCard({ label, value, line1, line2, line2Color }) {
  return (
    <div className="card" style={{ padding: '.85rem 1rem' }}>
      <div style={{ fontSize: '.72rem', fontWeight: 700, letterSpacing: '.04em', textTransform: 'uppercase', color: 'var(--muted)' }}>{label}</div>
      <div style={{ fontSize: '1.35rem', fontWeight: 800, margin: '.15rem 0' }}>{value}</div>
      {line1 && <div style={{ fontSize: '.78rem', color: 'var(--muted)' }}>{line1}</div>}
      {line2 && <div style={{ fontSize: '.8rem', fontWeight: 700, color: line2Color }}>{line2}</div>}
    </div>
  )
}

export default function IngredienteHistorico() {
  const { id } = useParams()
  const [history, setHistory]       = useState([])
  const [ingredient, setIngredient] = useState(null)
  const [loading, setLoading]       = useState(true)
  const [error, setError]           = useState('')
  const [supplierFilter, setSupplierFilter] = useState('todos')
  const [open, setOpen]             = useState(null) // { loading, compra, error, destaqueId }

  useEffect(() => {
    async function load() {
      try {
        const [{ data: hist }, { data: ing }] = await Promise.all([
          comprasAPI.historico(id),
          ingredientesAPI.buscar(id),
        ])
        setHistory(hist)
        setIngredient(ing)
      } catch {
        setError('Erro ao carregar histórico.')
      } finally {
        setLoading(false)
      }
    }
    load()
  }, [id])

  const closeCompra = useCallback(() => setOpen(null), [])

  async function openCompra(item) {
    setOpen({ loading: true, compra: null, error: '', destaqueId: item.ingredient_id })
    try {
      const { data } = await comprasAPI.buscar(item.purchase_id)
      setOpen({ loading: false, compra: data, error: '', destaqueId: item.ingredient_id })
    } catch (err) {
      setOpen({ loading: false, compra: null, error: err.response?.data?.detail || 'Erro ao carregar a compra.', destaqueId: null })
    }
  }

  if (loading) return <div className="loading">Carregando histórico…</div>

  const unit = ingredient?.unit
  const supplierOptions = []
  const seen = new Set()
  for (const h of history) {
    const key = supplierKey(h)
    if (!h.supplier || seen.has(key)) continue
    seen.add(key)
    supplierOptions.push({ key, label: h.supplier })
  }
  const filteredHistory = supplierFilter === 'todos' ? history : history.filter(h => supplierKey(h) === supplierFilter)

  // resumo (acompanha o filtro de fornecedor)
  const n = filteredHistory.length
  const costs = filteredHistory.map(h => h.unit_cost)
  const last = n ? filteredHistory[n - 1] : null
  const prev = n > 1 ? filteredHistory[n - 2] : null
  const avg = n ? costs.reduce((a, b) => a + b, 0) / n : 0
  const minItem = n ? filteredHistory.reduce((m, h) => (h.unit_cost <= m.unit_cost ? h : m)) : null
  const maxItem = n ? filteredHistory.reduce((m, h) => (h.unit_cost >= m.unit_cost ? h : m)) : null
  const vsAvg = last && n > 1 && avg > 0 ? pctText((last.unit_cost / avg - 1) * 100) : null
  const vsPrev = last && prev && prev.unit_cost > 0 ? pctText((last.unit_cost / prev.unit_cost - 1) * 100) : null
  const money = (c) => fmtUnitCost(c, unit, { suffix: true })
  const where = (h) => `${fmtDate(h.purchase_date)}${h.supplier ? ` · ${h.supplier}` : ''}`

  return (
    <div>
      {open && (
        <CompraDetalheModal
          compra={open.compra} loading={open.loading} error={open.error}
          destaqueId={open.destaqueId} onClose={closeCompra}
        />
      )}

      <div className="page-header">
        <div>
          <h1 className="page-title">📈 Histórico — {ingredient?.name || 'Ingrediente'}</h1>
          <p className="page-subtitle">
            {history.length} compra{history.length !== 1 ? 's' : ''} registrada{history.length !== 1 ? 's' : ''}
          </p>
        </div>
        <Link to="/ingredientes" className="btn btn-ghost">← Voltar</Link>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      {history.length === 0 ? (
        <div className="card">
          <div className="empty-state">
            <span className="empty-icon">📊</span>
            <p className="empty-text">Nenhuma compra registrada para este ingrediente</p>
            <p className="empty-sub">
              <Link to="/compras/nova" style={{ color: 'var(--orange)', fontWeight: 700 }}>
                Registre uma compra
              </Link>
            </p>
          </div>
        </div>
      ) : (
        <>
          {supplierOptions.length > 1 && (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '.5rem', marginBottom: '1rem' }}>
              <button
                type="button"
                className={`btn btn-sm ${supplierFilter === 'todos' ? 'btn-primary' : 'btn-outline'}`}
                onClick={() => setSupplierFilter('todos')}
              >
                Todos ({history.length})
              </button>
              {supplierOptions.map(opt => (
                <button
                  key={opt.key}
                  type="button"
                  className={`btn btn-sm ${supplierFilter === opt.key ? 'btn-primary' : 'btn-outline'}`}
                  onClick={() => setSupplierFilter(opt.key)}
                >
                  {opt.label} ({history.filter(h => supplierKey(h) === opt.key).length})
                </button>
              ))}
            </div>
          )}

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: '.8rem', marginBottom: '1rem' }}>
            <StatCard
              label="Último custo" value={money(last.unit_cost)} line1={where(last)}
              line2={vsAvg ? (vsAvg.text === 'igual' ? 'na média das compras' : `${vsAvg.text} vs. a média`) : undefined}
              line2Color={vsAvg?.color}
            />
            <StatCard
              label="Média das compras" value={money(avg)}
              line1={`${n} compra${n !== 1 ? 's' : ''}`}
              line2={vsPrev ? `última vs. anterior: ${vsPrev.text}` : undefined} line2Color={vsPrev?.color}
            />
            <StatCard label="Menor preço" value={money(minItem.unit_cost)} line1={where(minItem)} />
            <StatCard label="Maior preço" value={money(maxItem.unit_cost)} line1={where(maxItem)} />
          </div>

          <div className="card" style={{ marginBottom: '1.5rem' }}>
            <p className="section-title">
              Evolução do Custo Unitário{costView(1, unit).unit ? ` (R$/${costView(1, unit).unit})` : ''}
            </p>
            <CostChart data={filteredHistory} unit={unit} onPick={openCompra} />
          </div>

          <div className="card" style={{ padding: 0, overflow: 'auto' }}>
            <table className="ing-table" style={{ margin: 0 }}>
              <thead>
                <tr>
                  <th>Data</th>
                  <th>Fornecedor</th>
                  <th>Local</th>
                  <th>Qtd</th>
                  <th>Total Pago</th>
                  <th>Custo Unit.</th>
                  <th>Variação</th>
                </tr>
              </thead>
              <tbody>
                {filteredHistory.map((item, i) => {
                  const before = i > 0 ? filteredHistory[i - 1].unit_cost : null
                  const v = before ? pctText((item.unit_cost / before - 1) * 100) : null
                  return (
                    <tr key={item.id} style={{ cursor: 'pointer' }} title="Clique para ver a compra"
                        onClick={() => openCompra(item)}>
                      <td>{fmtDate(item.purchase_date)}</td>
                      <td>{item.supplier || '—'}</td>
                      <td>{item.location || '—'}</td>
                      <td>{fmtQty(item.quantity)} {item.unit}</td>
                      <td>{fmtMoney(item.total_price)}</td>
                      <td style={{ fontWeight: 700 }}>{money(item.unit_cost)}</td>
                      <td>
                        {v === null ? (
                          <span style={{ color: 'var(--muted)' }}>—</span>
                        ) : (
                          <span style={{ color: v.color, fontWeight: 600 }}>
                            {v.text === 'igual' ? '=' : v.text}
                          </span>
                        )}
                      </td>
                    </tr>
                  )
                }).reverse()}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  )
}
