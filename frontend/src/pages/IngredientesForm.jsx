import { useState, useEffect } from 'react'
import { useNavigate, useParams, Link } from 'react-router-dom'
import { ingredientesAPI } from '../api'
import { PREP_STATES, equivalente } from '../components/Peso'

const UNITS = ['kg', 'g', 'L', 'ml', 'unidade', 'pacote']

const EMPTY = {
  name: '', unit: 'kg', unit_cost: '', min_stock: '',
  purchase_unit: '', purchase_quantity: '', purchase_cost: '',
  yield_percentage: '100',
  prep_state: '',
  processing_cost_per_unit: '',
  processing_cost_per_batch: '',
  processing_batch_size: '',
}

function calcYieldTotal(stages, yieldPct) {
  if (stages.length > 0) {
    return stages.reduce((acc, s) => acc * (parseFloat(s.yield_percentage) || 100) / 100, 1) * 100
  }
  return parseFloat(yieldPct) || 100
}

function yieldColor(pct) {
  if (pct > 100) return '#7c3aed'
  if (pct >= 90) return '#1a7f46'
  if (pct >= 50) return 'var(--orange)'
  return '#c0392b'
}

export default function IngredientesForm() {
  const { id }    = useParams()
  const navigate  = useNavigate()
  const isEdit    = Boolean(id)

  const [form, setForm]         = useState(EMPTY)
  const [stages, setStages]     = useState([])
  const [newStage, setNewStage] = useState({ name: '', yield_percentage: '' })
  const [weigh, setWeigh]       = useState({ before: '', after: '' })
  const [loading, setLoading]   = useState(isEdit)
  const [saving, setSaving]     = useState(false)
  const [error, setError]       = useState('')

  useEffect(() => {
    if (!isEdit) return
    ingredientesAPI.buscar(id)
      .then(({ data }) => {
        setForm({
          name:              data.name,
          unit:              data.unit,
          unit_cost:         String(data.unit_cost),
          min_stock:         String(data.min_stock),
          purchase_unit:     data.purchase_unit     || '',
          purchase_quantity: data.purchase_quantity != null ? String(data.purchase_quantity) : '',
          purchase_cost:     data.purchase_cost     != null ? String(data.purchase_cost)     : '',
          yield_percentage:  String(data.yield_percentage ?? 100),
          prep_state:        data.prep_state || '',
          processing_cost_per_unit:  data.processing_cost_per_unit  != null ? String(data.processing_cost_per_unit)  : '',
          processing_cost_per_batch: data.processing_cost_per_batch != null ? String(data.processing_cost_per_batch) : '',
          processing_batch_size:     data.processing_batch_size     != null ? String(data.processing_batch_size)     : '',
        })
        setStages(data.reduction_stages || [])
      })
      .catch(() => setError('Erro ao carregar ingrediente.'))
      .finally(() => setLoading(false))
  }, [id])

  useEffect(() => {
    const qty  = parseFloat(form.purchase_quantity)
    const cost = parseFloat(form.purchase_cost)
    if (!isNaN(qty) && qty > 0 && !isNaN(cost) && cost >= 0) {
      setForm(prev => ({ ...prev, unit_cost: (cost / qty).toFixed(6).replace(/\.?0+$/, '') }))
    }
  }, [form.purchase_quantity, form.purchase_cost])

  const handle = (e) => setForm(prev => ({ ...prev, [e.target.name]: e.target.value }))

  function addStage() {
    const name = newStage.name.trim()
    const yPct = parseFloat(newStage.yield_percentage)
    if (!name || isNaN(yPct) || yPct <= 0) return
    setStages(prev => [...prev, { name, yield_percentage: yPct }])
    setNewStage({ name: '', yield_percentage: '' })
  }

  function removeStage(idx) {
    setStages(prev => prev.filter((_, i) => i !== idx))
  }

  // rendimento medido: peso depois do preparo sobre o peso antes
  const weighed = Number(weigh.before) > 0 && Number(weigh.after) > 0
    ? Math.round(Number(weigh.after) / Number(weigh.before) * 10000) / 100
    : null

  function useWeighed() {
    if (!weighed) return
    if (stages.length > 0) {
      setStages(prev => [...prev, { name: newStage.name.trim() || 'Pesagem', yield_percentage: weighed }])
      setNewStage({ name: '', yield_percentage: '' })
    } else {
      setForm(prev => ({ ...prev, yield_percentage: String(weighed) }))
    }
    setWeigh({ before: '', after: '' })
  }

  const yieldTotal = calcYieldTotal(stages, form.yield_percentage)
  const processingExtra = (() => {
    const perUnit = parseFloat(form.processing_cost_per_unit)
    if (!isNaN(perUnit) && perUnit > 0) return perUnit
    const perBatch = parseFloat(form.processing_cost_per_batch)
    const batchSize = parseFloat(form.processing_batch_size)
    if (!isNaN(perBatch) && perBatch > 0 && !isNaN(batchSize) && batchSize > 0) return perBatch / batchSize
    return 0
  })()
  const realUnitCost =
    form.unit_cost !== '' && yieldTotal > 0
      ? (parseFloat(form.unit_cost) + processingExtra) / (yieldTotal / 100)
      : null

  async function submit(e) {
    e.preventDefault()
    setError('')

    if (!form.name.trim())                              return setError('Nome é obrigatório.')
    if (form.unit_cost === '' || isNaN(form.unit_cost)) return setError('Custo unitário inválido.')
    if (Number(form.unit_cost) < 0)                     return setError('Custo não pode ser negativo.')
    if (form.min_stock === '' || isNaN(form.min_stock)) return setError('Estoque mínimo inválido.')

    const yPct = parseFloat(form.yield_percentage)
    if (isNaN(yPct) || yPct <= 0) return setError('Aproveitamento deve ser maior que 0.')

    const hasPurchase = form.purchase_quantity || form.purchase_cost || form.purchase_unit
    if (hasPurchase && (!form.purchase_unit.trim() || !form.purchase_quantity || !form.purchase_cost)) {
      return setError('Preencha todos os campos de compra (unidade, quantidade e custo).')
    }

    const payload = {
      name:              form.name.trim(),
      unit:              form.unit,
      unit_cost:         Number(form.unit_cost),
      min_stock:         Number(form.min_stock),
      purchase_unit:     form.purchase_unit.trim()  || null,
      purchase_quantity: form.purchase_quantity      ? Number(form.purchase_quantity) : null,
      purchase_cost:     form.purchase_cost          ? Number(form.purchase_cost)     : null,
      yield_percentage:  yPct,
      prep_state:        form.prep_state || null,
      reduction_stages:  stages.length > 0 ? stages : null,
      processing_cost_per_unit:  form.processing_cost_per_unit  ? Number(form.processing_cost_per_unit)  : null,
      processing_cost_per_batch: form.processing_cost_per_batch ? Number(form.processing_cost_per_batch) : null,
      processing_batch_size:     form.processing_batch_size     ? Number(form.processing_batch_size)     : null,
    }

    try {
      setSaving(true)
      if (isEdit) await ingredientesAPI.atualizar(id, payload)
      else        await ingredientesAPI.criar(payload)
      navigate('/ingredientes')
    } catch (err) {
      setError(err.response?.data?.detail || 'Erro ao salvar ingrediente.')
    } finally {
      setSaving(false)
    }
  }

  if (loading) return <div className="loading">Carregando…</div>

  const hasPurchase = form.purchase_unit || form.purchase_quantity || form.purchase_cost

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">{isEdit ? 'Editar Ingrediente' : 'Novo Ingrediente'}</h1>
          <p className="page-subtitle">
            {isEdit ? 'Atualize as informações do ingrediente' : 'Preencha os dados do novo ingrediente'}
          </p>
        </div>
        <Link to="/ingredientes" className="btn btn-ghost">← Voltar</Link>
      </div>

      <div className="form-card">
        {error && <div className="alert alert-error">{error}</div>}

        <form onSubmit={submit}>
          {/* ── Informações básicas ─────────────────────── */}
          <p className="section-title">Informações Básicas</p>
          <div className="form-grid" style={{ marginBottom: '1.5rem' }}>
            <div className="form-group full">
              <label htmlFor="name">Nome do Ingrediente *</label>
              <input
                id="name"
                name="name"
                value={form.name}
                onChange={handle}
                placeholder="Ex: Farinha de trigo"
                autoFocus
                className={form.name.trim() ? 'valid' : ''}
              />
            </div>

            <div className="form-group">
              <label htmlFor="unit">Unidade de Trabalho *</label>
              <select id="unit" name="unit" value={form.unit} onChange={handle}>
                {UNITS.map(u => <option key={u} value={u}>{u}</option>)}
              </select>
            </div>

            <div className="form-group">
              <label htmlFor="min_stock">Estoque Mínimo ({form.unit})</label>
              <input
                id="min_stock"
                name="min_stock"
                type="number"
                step="0.001"
                min="0"
                value={form.min_stock}
                onChange={handle}
                placeholder="0"
              />
            </div>
          </div>

          {/* ── Unidade de compra ───────────────────────── */}
          <p className="section-title">Unidade de Compra</p>
          <div className="form-grid" style={{ marginBottom: '0.5rem' }}>
            <div className="form-group">
              <label htmlFor="purchase_unit">Unidade de Compra</label>
              <input
                id="purchase_unit"
                name="purchase_unit"
                value={form.purchase_unit}
                onChange={handle}
                placeholder="Ex: pacote, caixa, kg"
              />
            </div>

            <div className="form-group">
              <label htmlFor="purchase_quantity">Quantidade em {form.unit} por unidade</label>
              <input
                id="purchase_quantity"
                name="purchase_quantity"
                type="number"
                step="0.001"
                min="0.001"
                value={form.purchase_quantity}
                onChange={handle}
                placeholder={`Ex: 500 (${form.unit})`}
              />
            </div>

            <div className="form-group">
              <label htmlFor="purchase_cost">Custo da Unidade de Compra (R$)</label>
              <input
                id="purchase_cost"
                name="purchase_cost"
                type="number"
                step="0.01"
                min="0"
                value={form.purchase_cost}
                onChange={handle}
                placeholder="Ex: 28,00"
              />
            </div>

            <div className="form-group">
              <label htmlFor="unit_cost">
                Custo por {form.unit} (R$) *
                {hasPurchase && (
                  <span style={{ color: 'var(--orange)', fontSize: '.73rem', marginLeft: '.4rem', fontWeight: 700 }}>
                    auto-calculado
                  </span>
                )}
              </label>
              <input
                id="unit_cost"
                name="unit_cost"
                type="number"
                step="0.000001"
                min="0"
                value={form.unit_cost}
                onChange={handle}
                placeholder="0,00"
                className={form.unit_cost && !isNaN(form.unit_cost) ? 'valid' : ''}
              />
            </div>
          </div>

          {hasPurchase && form.purchase_unit && form.purchase_quantity && form.purchase_cost && (
            <div style={{
              background: 'var(--green-pale)',
              border: '1px solid #b5ddc8',
              borderRadius: 'var(--radius-sm)',
              padding: '.6rem 1rem',
              fontSize: '.82rem',
              color: 'var(--green-mid)',
              fontWeight: 600,
              marginBottom: '1.5rem',
            }}>
              💡 1 {form.purchase_unit} = {form.purchase_quantity} {form.unit} →{' '}
              R$ {Number(form.unit_cost || 0).toFixed(4)} / {form.unit}
            </div>
          )}

          {/* ── Custos de processamento ─────────────────── */}
          <p className="section-title">Custos de Processamento</p>
          <div className="form-grid" style={{ marginBottom: '1.5rem' }}>
            <div className="form-group">
              <label htmlFor="processing_cost_per_unit">
                Custo adicional por {form.unit} (R$)
                <span style={{ color: 'var(--muted)', fontSize: '.7rem', marginLeft: '.4rem', fontWeight: 500 }}>opcional</span>
              </label>
              <input
                id="processing_cost_per_unit"
                name="processing_cost_per_unit"
                type="number"
                step="0.01"
                min="0"
                value={form.processing_cost_per_unit}
                onChange={handle}
                placeholder={`Ex: 2,00 (limpeza por ${form.unit})`}
              />
            </div>

            <div className="form-group">
              <label htmlFor="processing_cost_per_batch">
                Custo adicional por lote/peça (R$)
                <span style={{ color: 'var(--muted)', fontSize: '.7rem', marginLeft: '.4rem', fontWeight: 500 }}>opcional</span>
              </label>
              <input
                id="processing_cost_per_batch"
                name="processing_cost_per_batch"
                type="number"
                step="0.01"
                min="0"
                value={form.processing_cost_per_batch}
                onChange={handle}
                placeholder="Ex: 10,00 por peça"
              />
            </div>

            {form.processing_cost_per_batch && (
              <div className="form-group">
                <label htmlFor="processing_batch_size">
                  Tamanho do lote ({form.unit} por peça)
                </label>
                <input
                  id="processing_batch_size"
                  name="processing_batch_size"
                  type="number"
                  step="0.001"
                  min="0.001"
                  value={form.processing_batch_size}
                  onChange={handle}
                  placeholder={`Ex: 2000 ${form.unit} por peça`}
                />
              </div>
            )}
          </div>

          {/* ── Fator de aproveitamento/rendimento ──────── */}
          <p className="section-title">Fator de Aproveitamento / Rendimento</p>
          <div className="form-grid" style={{ marginBottom: '1rem' }}>
            <div className="form-group">
              <label htmlFor="yield_percentage">
                Aproveitamento simples (%)
                {stages.length > 0 && (
                  <span style={{ color: 'var(--muted)', fontSize: '.72rem', marginLeft: '.4rem' }}>
                    ignorado — usando etapas
                  </span>
                )}
              </label>
              <input
                id="yield_percentage"
                name="yield_percentage"
                type="number"
                step="any"
                min="0.1"
                value={form.yield_percentage}
                onChange={handle}
                placeholder="Ex: 90 (perde 10%) ou 228 (rende 128% a mais)"
                disabled={stages.length > 0}
              />
            </div>

            <div className="form-group" style={{ display: 'flex', alignItems: 'flex-end' }}>
              <div style={{
                background: '#F7F9FC',
                border: '1.5px solid var(--border)',
                borderRadius: 'var(--radius-sm)',
                padding: '.7rem 1rem',
                width: '100%',
              }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '.4rem' }}>
                  <span style={{ fontSize: '.75rem', color: 'var(--muted)', fontWeight: 600 }}>Aproveitamento total</span>
                  <span style={{ fontWeight: 800, fontSize: '1.1rem', color: yieldColor(yieldTotal) }}>
                    {yieldTotal.toFixed(1)}%
                  </span>
                </div>
                <div style={{ background: '#E2E8F0', borderRadius: 99, height: 6, overflow: 'hidden' }}>
                  <div style={{
                    height: '100%',
                    borderRadius: 99,
                    width: `${Math.min(yieldTotal, 100)}%`,
                    background: yieldColor(yieldTotal),
                    transition: 'width .3s ease',
                  }} />
                </div>
                {realUnitCost != null && (
                  <>
                    {processingExtra > 0 && (
                      <span style={{ fontSize: '.75rem', color: 'var(--muted)', display: 'block', marginTop: '.3rem', fontWeight: 600 }}>
                        + R$ {processingExtra.toFixed(4)}/{form.unit} processamento
                      </span>
                    )}
                    <span style={{ fontSize: '.8rem', color: 'var(--orange)', display: 'block', marginTop: '.2rem', fontWeight: 700 }}>
                      Custo real: R$ {realUnitCost.toFixed(4)} / {form.unit}
                    </span>
                  </>
                )}
              </div>
            </div>
          </div>

          {stages.length > 0 && (
            <div style={{ marginBottom: '1rem', display: 'flex', flexDirection: 'column', gap: '.4rem' }}>
              {stages.map((s, i) => (
                <div key={i} style={{ display: 'flex', gap: '.6rem', alignItems: 'center' }}>
                  {i > 0 && <span style={{ color: 'var(--muted)', fontSize: '.85rem' }}>→</span>}
                  {i === 0 && <span style={{ minWidth: '1rem' }} />}
                  <span style={{ fontWeight: 700, fontSize: '.88rem' }}>{s.name}</span>
                  <span className="badge badge-unit">{s.yield_percentage}%</span>
                  <button type="button" className="btn btn-sm btn-danger btn-icon-only" onClick={() => removeStage(i)}>✕</button>
                </div>
              ))}
            </div>
          )}

          <div className="add-row" style={{ marginBottom: '1.5rem' }}>
            <div className="form-group" style={{ margin: 0, flex: 2 }}>
              <input
                value={newStage.name}
                onChange={e => setNewStage(p => ({ ...p, name: e.target.value }))}
                placeholder={stages.length === 0 ? 'Nome da etapa (ex: bruto → limpo)' : 'Próxima etapa (ex: limpo → grelhado)'}
              />
            </div>
            <div className="form-group" style={{ margin: 0, flex: 1 }}>
              <input
                type="number"
                step="any"
                min="0.1"
                value={newStage.yield_percentage}
                onChange={e => setNewStage(p => ({ ...p, yield_percentage: e.target.value }))}
                placeholder="% (ex: 90 ou 228)"
                onKeyDown={e => e.key === 'Enter' && (e.preventDefault(), addStage())}
              />
            </div>
            <button type="button" className="btn btn-secondary" onClick={addStage}>
              + Etapa
            </button>
          </div>

          <div className="add-box" style={{ marginBottom: '1.5rem' }}>
            <p className="add-box-label">⚖️ Calcular o rendimento pesando</p>
            <div className="add-row">
              {[['before', 'antes do preparo'], ['after', 'depois do preparo']].map(([key, label]) => (
                <div key={key} className="form-group" style={{ margin: 0 }}>
                  <input
                    type="number"
                    step="any"
                    min="0"
                    value={weigh[key]}
                    onChange={e => setWeigh(p => ({ ...p, [key]: e.target.value }))}
                    onKeyDown={e => e.key === 'Enter' && (e.preventDefault(), useWeighed())}
                    placeholder={`Peso ${label}`}
                  />
                </div>
              ))}
              <button type="button" className="btn btn-secondary" onClick={useWeighed} disabled={!weighed}>
                {weighed ? `Usar ${weighed}%` : 'Usar'}
              </button>
            </div>
            <p style={{ fontSize: '.8rem', color: 'var(--muted)', margin: '.5rem 0 0' }}>
              Use a mesma medida nos dois campos. Ex.: 1000 antes e 2280 depois = 228%.
              {stages.length > 0 && ' Como há etapas, o resultado entra como uma etapa nova.'}
            </p>
          </div>

          <div className="form-group" style={{ maxWidth: '420px', marginBottom: '1.5rem' }}>
            <label htmlFor="prep_state">Na ficha técnica, este ingrediente é pesado</label>
            <select id="prep_state" name="prep_state" value={form.prep_state} onChange={handle}>
              <option value="">Não informado</option>
              {PREP_STATES.map(s => <option key={s} value={s}>{s}</option>)}
            </select>
            {equivalente(100, yieldTotal, form.prep_state, form.unit) && (
              <span style={{ fontSize: '.8rem', color: 'var(--muted)' }}>
                Numa ficha, 100 {form.unit}{form.prep_state ? ` ${form.prep_state}` : ''} {equivalente(100, yieldTotal, form.prep_state, form.unit)}
              </span>
            )}
          </div>

          <div className="form-actions">
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? '⏳ Salvando…' : isEdit ? '✓ Salvar Alterações' : '✓ Cadastrar Ingrediente'}
            </button>
            <Link to="/ingredientes" className="btn btn-ghost">Cancelar</Link>
          </div>
        </form>
      </div>
    </div>
  )
}
