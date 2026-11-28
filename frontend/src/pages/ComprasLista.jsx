import { useState, useEffect, useMemo } from 'react'
import { Link } from 'react-router-dom'
import { comprasAPI } from '../api'
import { fmtQty, fmtMoney as fmt, fmtDate } from '../utils/format'

// custo unitário: até 4 casas, sem zeros sobrando, no mínimo 2 (0,0448 · 3,99 · 0,95)
const fmtCost = (v) => {
  const s = Number(v).toFixed(4).replace(/0{1,2}$/, '')
  return `R$ ${s.replace('.', ',')}`
}

function variation(item) {
  const prev = item.previous_unit_cost
  if (!prev || prev <= 0) return null
  const pct = (item.unit_cost / prev - 1) * 100
  if (Math.abs(pct) < 0.5) return { text: '=', color: 'var(--muted)' }
  return pct > 0
    ? { text: `▲ ${pct.toFixed(0)}%`, color: '#c0392b' }
    : { text: `▼ ${Math.abs(pct).toFixed(0)}%`, color: '#27ae60' }
}

export default function ComprasLista() {
  const [items, setItems]     = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError]     = useState('')
  const [success, setSuccess] = useState('')
  const [search, setSearch]   = useState('')
  const [detail, setDetail]   = useState(null) // compra aberta no detalhe

  useEffect(() => {
    if (!detail) return
    const onKey = (e) => { if (e.key === 'Escape') setDetail(null) }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [detail])

  async function load() {
    try {
      setLoading(true)
      const { data } = await comprasAPI.listar()
      setItems(data)
    } catch {
      setError('Erro ao carregar compras.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [])

  async function handleDelete(id) {
    if (!window.confirm('Excluir esta nota de compra? Essa ação não reverte custos nem estoque.')) return
    try {
      await comprasAPI.excluir(id)
      setItems(prev => prev.filter(i => i.id !== id))
      setSuccess('Compra excluída.')
      setTimeout(() => setSuccess(''), 3500)
    } catch (err) {
      setError(err.response?.data?.detail || 'Erro ao excluir compra.')
      setTimeout(() => setError(''), 4000)
    }
  }

  const filtered = useMemo(() =>
    items.filter(i =>
      !search || (i.supplier || '').toLowerCase().includes(search.toLowerCase())
    ),
    [items, search]
  )

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">🛒 Compras</h1>
          <p className="page-subtitle">
            {items.length} nota{items.length !== 1 ? 's' : ''} de compra registrada{items.length !== 1 ? 's' : ''}
          </p>
        </div>
        <div style={{ display: 'flex', gap: '.6rem' }}>
          <Link to="/fornecedores" className="btn btn-outline">🚚 Fornecedores</Link>
          <Link to="/compras/nova" className="btn btn-primary">+ Nova Compra</Link>
        </div>
      </div>

      {error   && <div className="alert alert-error">{error}</div>}
      {success && <div className="alert alert-success">{success}</div>}

      {detail && (
        <div
          onClick={() => setDetail(null)}
          style={{
            position: 'fixed', inset: 0, background: 'rgba(0,0,0,.45)', overflow: 'auto',
            display: 'flex', alignItems: 'flex-start', justifyContent: 'center', zIndex: 1000,
          }}
        >
          <div className="form-card" style={{ maxWidth: '760px', width: '100%', margin: '2rem 1rem' }} onClick={e => e.stopPropagation()}>
            <h2 style={{ marginBottom: '.25rem', fontSize: '1.15rem' }}>🧾 Compra de {fmtDate(detail.date)}</h2>
            <p style={{ margin: '0 0 1rem', fontSize: '.88rem', color: 'var(--muted)' }}>
              {[detail.supplier, detail.document && `Nota ${detail.document}`, detail.location].filter(Boolean).join(' · ') || 'Sem fornecedor informado'}
            </p>

            <div className="card" style={{ padding: 0, overflow: 'auto', marginBottom: '1rem' }}>
              <table className="ing-table" style={{ margin: 0 }}>
                <thead>
                  <tr>
                    <th>Item</th>
                    <th>Quantidade</th>
                    <th>Valor</th>
                    <th>Custo por unidade</th>
                    <th>Variação</th>
                  </tr>
                </thead>
                <tbody>
                  {detail.items.map(it => {
                    const v = variation(it)
                    return (
                      <tr key={it.id}>
                        <td style={{ fontWeight: 600 }}>
                          {it.ingredient_name}
                          {it.notes && (
                            <div style={{ fontWeight: 400, fontSize: '.74rem', color: 'var(--muted)' }}>{it.notes}</div>
                          )}
                        </td>
                        <td style={{ whiteSpace: 'nowrap' }}>{fmtQty(it.quantity)} {it.unit}</td>
                        <td style={{ whiteSpace: 'nowrap' }}>
                          {fmt(it.total_price)}
                          {it.allocated_extra > 0 && (
                            <div style={{ fontSize: '.72rem', color: 'var(--muted)' }}>+ {fmt(it.allocated_extra)} rateio</div>
                          )}
                        </td>
                        <td style={{ whiteSpace: 'nowrap' }}>
                          {fmtCost(it.unit_cost)}
                          {it.previous_unit_cost > 0 && (
                            <div style={{ fontSize: '.72rem', color: 'var(--muted)' }}>antes {fmtCost(it.previous_unit_cost)}</div>
                          )}
                        </td>
                        <td style={{ fontWeight: 700, whiteSpace: 'nowrap', color: v?.color }}>{v ? v.text : '—'}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '.3rem', alignItems: 'flex-end', marginBottom: '1rem' }}>
              <span style={{ color: 'var(--muted)' }}>Subtotal: <strong style={{ color: 'inherit' }}>{fmt(detail.subtotal)}</strong></span>
              {detail.freight > 0 && <span style={{ color: 'var(--muted)' }}>Frete: <strong style={{ color: 'inherit' }}>{fmt(detail.freight)}</strong></span>}
              {detail.tax > 0 && <span style={{ color: 'var(--muted)' }}>Impostos: <strong style={{ color: 'inherit' }}>{fmt(detail.tax)}</strong></span>}
              <span style={{ fontSize: '1.1rem' }}>Total: <strong style={{ color: 'var(--orange)' }}>{fmt(detail.total)}</strong></span>
            </div>

            {detail.notes && (
              <p style={{ margin: '0 0 1rem', fontSize: '.84rem', color: 'var(--muted)' }}>
                <strong>Obs.:</strong> {detail.notes}
              </p>
            )}

            <div className="form-actions">
              <button type="button" className="btn btn-ghost" onClick={() => setDetail(null)}>Fechar</button>
            </div>
          </div>
        </div>
      )}

      {!loading && items.length > 0 && (
        <div className="toolbar">
          <div className="search-wrapper">
            <span className="search-icon">🔍</span>
            <input
              className="search-input"
              type="search"
              placeholder="Buscar por fornecedor..."
              value={search}
              onChange={e => setSearch(e.target.value)}
            />
          </div>
          {search && (
            <span style={{ fontSize: '.84rem', color: 'var(--muted)', whiteSpace: 'nowrap' }}>
              {filtered.length} resultado{filtered.length !== 1 ? 's' : ''}
            </span>
          )}
        </div>
      )}

      {loading ? (
        <div className="loading">Carregando compras…</div>
      ) : items.length === 0 ? (
        <div className="card">
          <div className="empty-state">
            <span className="empty-icon">🛍️</span>
            <p className="empty-text">Nenhuma compra registrada</p>
            <p className="empty-sub">
              <Link to="/compras/nova" style={{ color: 'var(--orange)', fontWeight: 700 }}>
                Registre sua primeira compra
              </Link>
            </p>
          </div>
        </div>
      ) : filtered.length === 0 ? (
        <div className="card">
          <div className="empty-state">
            <span className="empty-icon">🔍</span>
            <p className="empty-text">Nenhum resultado para "{search}"</p>
            <p className="empty-sub">Tente outro fornecedor.</p>
          </div>
        </div>
      ) : (
        <div className="cards-grid">
          {filtered.map(item => (
            <div
              key={item.id}
              className="ing-card"
              title="Clique para ver os detalhes da compra"
              style={{ cursor: 'pointer' }}
              onClick={e => { if (!e.target.closest('a, button')) setDetail(item) }}
            >
              <div className="ing-card-header">
                <span className="ing-card-name">{fmtDate(item.date)}</span>
                {item.supplier && <span className="badge badge-unit">{item.supplier}</span>}
              </div>
              <div className="ing-card-body">
                <div className="ing-card-row">
                  <span className="ing-card-label">Itens</span>
                  <span className="ing-card-value">
                    {item.items.length} item{item.items.length !== 1 ? 's' : ''}
                  </span>
                </div>
                <div className="ing-card-row">
                  <span className="ing-card-label">Total gasto</span>
                  <span className="ing-card-value highlight">{fmt(item.total)}</span>
                </div>
                {item.notes && (
                  <div className="ing-card-row" style={{ marginTop: '.4rem' }}>
                    <span className="ing-card-label">Obs.</span>
                    <span className="ing-card-value" style={{ color: 'var(--muted)', fontSize: '.82rem' }}>
                      {item.notes}
                    </span>
                  </div>
                )}
              </div>
              <div className="ing-card-actions">
                <button className="btn btn-sm btn-danger" onClick={() => handleDelete(item.id)}>
                  Excluir
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
