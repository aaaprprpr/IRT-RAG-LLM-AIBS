import { useState, useEffect, useRef } from 'react'
import {
  Button,
  Checkbox,
  Input,
  Select,
  Form,
  Modal,
  App,
  Alert,
  Pagination,
  Tabs,
  Tooltip,
  Popconfirm,
  Empty,
  InputNumber,
  Radio,
  Switch,
  Slider,
  Collapse,
} from 'antd'
import {
  Search,
  Plus,
  Upload,
  ArrowUpDown,
  ArrowDown,
  ArrowUp,
  Trash2,
  SquarePen,
  ArrowRight,
  Download,
  SlidersHorizontal,
  FlaskConical,
  FileUp,
  X,
  Info,
  FilePenLine,
} from 'lucide-react'
import {
  Detail,
  Item,
  Meta,
  Nav,
  api,
  fmt,
  modes,
  ops,
  types,
  origins,
  simple,
  pct,
  useData,
  Back,
  Pending,
  Statement,
  Materials,
} from './common'
import CodeCheck from './CodeCheck'
import Grading from './Grading'

type Props = { meta: Meta; nav: Nav; refresh: () => void; version: number }
const options = (x: string[]) => x.map((value) => ({ value, label: value }))
const entries = (x: Record<string, string>) =>
  Object.entries(x).map(([value, label]) => ({ value, label }))
const categories = {
  '': '全部题目',
  school: '学校题库',
  teacher: '手动录入',
  generated: '增强题目',
}
function goBack(nav: Nav) {
  nav(sessionStorage.getItem('returnToLibrary') || 'library')
}

function Importer({
  type,
  onClose,
  nav,
  refresh,
  initial,
}: {
  type: string
  onClose: () => void
  nav: Nav
  refresh: () => void
  initial?: Item
}) {
  const [form] = Form.useForm()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [file, setFile] = useState<File>()
  const { message } = App.useApp()
  const single = type === 'single'
  async function submit() {
    if (busy) return
    try {
      setError('')
      if (!single && !file) throw Error('请选择文件')
      if (file && file.size > 12_000_000) throw Error('文件过大，请分成 12 MB 以内的文件')
      const text = single
        ? JSON.stringify({ ...initial, ...(await form.validateFields()) })
        : await file!.text()
      setBusy(true)
      const res = await api<{ ids: string[]; imported: number }>(
        initial ? 'items/' + initial.id + '?revision=' + (initial.revision || 0) : 'items',
        { text },
        initial ? 'PUT' : 'POST',
      )
      message.success(initial ? '修改已保存' : '已入库 ' + res.imported + ' 道题并更新索引')
      refresh()
      onClose()
      nav(single ? 'item/' + res.ids[0] : 'library?source=teacher')
    } catch (e) {
      if (e instanceof Error) setError(e.message)
    } finally {
      setBusy(false)
    }
  }
  const template = 'id,title,statement,skills,solution,pitfall,constraints,submits,passes,kind\n'
  return (
    <Modal
      title={initial ? '编辑题目' : single ? '录入题目' : '导入题库'}
      width={single ? 620 : 530}
      open
      mask={{ closable: !busy }}
      onCancel={() => !busy && onClose()}
      onOk={submit}
      okText={busy ? '更新索引中…' : initial ? '保存修改' : single ? '保存到题库' : '导入题库'}
      confirmLoading={busy}
      cancelButtonProps={{ disabled: busy }}
      closable={!busy}
    >
      {single ? (
        <Form
          form={form}
          layout="vertical"
          className="import-form"
          initialValues={
            initial ? { ...initial, skills: initial.skills.join('，') } : { kind: 'program' }
          }
        >
          {initial?.gradable && (
            <Alert
              type="warning"
              showIcon
              title="保存修改后，原评测数据会移除，请按新题面重新配置。"
            />
          )}
          <div className="import-row">
            <Form.Item name="title" label="题目名称" rules={[{ required: true, whitespace: true }]}>
              <Input maxLength={180} placeholder="输入题目名称" />
            </Form.Item>
            <Form.Item name="kind" label="题型">
              <Select options={entries(types)} />
            </Form.Item>
          </div>
          <Form.Item
            name="statement"
            label="题目正文"
            rules={[{ required: true, whitespace: true }]}
          >
            <Input.TextArea
              rows={7}
              placeholder="填写题目描述、输入输出和样例，支持 Markdown 和 LaTeX"
            />
          </Form.Item>
          <Form.Item name="skills" label="知识点">
            <Input placeholder="用逗号分隔，如 动态规划 DP，背包 DP" />
          </Form.Item>
          <Collapse
            ghost
            items={[
              {
                key: 'more',
                label: '补充解法、易错点与数值约束',
                children: (
                  <>
                    {Object.entries({
                      solution: '参考解法',
                      pitfall: '典型易错点',
                      constraints: '数值约束',
                    }).map(([k, v]) => (
                      <Form.Item key={k} name={k} label={v}>
                        <Input.TextArea rows={2} />
                      </Form.Item>
                    ))}
                  </>
                ),
              },
            ]}
          />
        </Form>
      ) : (
        <div className="upload-field">
          <p>
            支持 UTF-8 编码的 CSV 或 JSON 数组，每批最多 1,000 题。题目名称 title 与题面 statement
            必填。指定唯一 id 后可以按题号导入学生作答。
          </p>
          <a
            className="inline"
            download="题库模板.csv"
            href={'data:text/csv;charset=utf-8,' + encodeURIComponent('\uFEFF' + template)}
          >
            <Download size={15} />
            下载 CSV 模板
          </a>
          <label>
            <FileUp size={24} />
            <strong>{file?.name || '选择题库文件'}</strong>
            <input type="file" accept=".csv,.json" onChange={(e) => setFile(e.target.files?.[0])} />
          </label>
        </div>
      )}
      {error && <Alert title={error} showIcon type="error" />}
    </Modal>
  )
}

export function Library({ meta, nav, query, version, refresh }: Props & { query: string }) {
  const p = new URLSearchParams(query)
  const get = (k: string) => p.get(k) || ''
  const page = Number(get('page')) || 1
  const [text, setText] = useState(get('q'))
  const [dialog, show] = useState('')
  const [advanced, toggle] = useState(!!get('cluster') || !!get('difficulty'))
  const current = get('source')
  const [size, setSize] = useState(() =>
    window.innerHeight < 840 ? 8 : window.innerHeight < 995 ? 10 : 12,
  )
  function change(values: Record<string, string>) {
    const next = new URLSearchParams(location.hash.split('?')[1] || '')
    next.delete('page')
    for (const [k, v] of Object.entries(values)) v ? next.set(k, v) : next.delete(k)
    nav('library' + (next.size ? '?' + next : ''))
  }
  useEffect(() => {
    sessionStorage.setItem('returnToLibrary', 'library' + (query ? '?' + query : ''))
    setText(get('q'))
  }, [query])
  useEffect(() => {
    if (text === get('q')) return
    const timer = setTimeout(() => change({ q: text }), 330)
    return () => clearTimeout(timer)
  }, [text, query])
  const params = new URLSearchParams(query)
  params.set('offset', String((page - 1) * size))
  params.set('limit', String(size))
  const { data, error } = useData<{ rows: Item[]; total: number }>('items?' + params, version)
  const previous = useRef(data)
  if (data) previous.current = data
  const list = data || previous.current
  const count = Object.values(meta.counts).reduce((x, y) => x + y, 0)
  const tabs = Object.entries(categories).map(([key, name]) => ({
    key: key || 'all',
    label: (
      <>
        {name}{' '}
        <span className="tab-count">{(key ? meta.counts[key] || 0 : count).toLocaleString()}</span>
      </>
    ),
  }))
  function sort(k: string, label: string) {
    const value = get('order')
    const Icon = value === k ? ArrowUp : value === '-' + k ? ArrowDown : ArrowUpDown
    return (
      <button
        className="sorter"
        onClick={() => change({ order: value === k ? '-' + k : value === '-' + k ? '' : k })}
      >
        {label}
        <Icon size={13} />
      </button>
    )
  }
  const isFiltered = !!(
    get('q') ||
    get('skill') ||
    get('difficulty') ||
    get('cluster') ||
    get('order') ||
    get('gradable')
  )
  return (
    <>
      <header className="page-head">
        <h1>算法题库</h1>
        <div className="actions">
          <Button icon={<Upload size={16} />} onClick={() => show('batch')}>
            导入题库
          </Button>
          <Button type="primary" icon={<Plus size={17} />} onClick={() => show('single')}>
            录入题目
          </Button>
        </div>
      </header>
      <Tabs
        className="bank-tabs"
        activeKey={current || 'all'}
        items={tabs}
        onChange={(k) => change({ source: k === 'all' ? '' : k })}
      />
      <div className="filters">
        <Input
          className="search"
          prefix={<Search size={17} />}
          allowClear
          value={text}
          onChange={(e) => setText(e.target.value)}
          onPressEnter={() => change({ q: text })}
          placeholder="搜索题号、标题或题面内容"
        />
        <Select
          allowClear
          showSearch
          placeholder="全部知识点"
          value={get('skill') || undefined}
          onChange={(v) => change({ skill: v })}
          className="by-skill"
          options={meta.tree.map((t) => ({
            label: t.name,
            options: options(t.children.map((x) => x.name)),
          }))}
        />
        <Button
          type={advanced ? 'primary' : 'default'}
          ghost={advanced}
          icon={<SlidersHorizontal size={15} />}
          onClick={() => toggle(!advanced)}
        >
          筛选{get('cluster') || get('difficulty') ? ' · 已选' : ''}
        </Button>
        <Checkbox
          checked={get('gradable') === 'true'}
          onChange={(e) => change({ gradable: e.target.checked ? 'true' : '' })}
        >
          仅看可判题
        </Checkbox>
        {isFiltered && (
          <Button
            size="small"
            type="link"
            onClick={() => {
              setText('')
              change({ q: '', order: '', difficulty: '', cluster: '', skill: '', gradable: '' })
            }}
          >
            重置
          </Button>
        )}
      </div>
      {advanced && (
        <div className="filters more">
          <Select
            allowClear
            placeholder="原始难度标签"
            style={{ width: 170 }}
            value={get('difficulty') || undefined}
            options={options(meta.difficulties)}
            onChange={(v) => change({ difficulty: v })}
          />
          <Select
            allowClear
            showSearch
            placeholder="题目聚类"
            style={{ width: 240 }}
            value={get('cluster') || undefined}
            options={options(meta.clusters)}
            onChange={(v) => change({ cluster: v })}
          />
          <Button
            type="text"
            icon={<X size={16} />}
            onClick={() => toggle(false)}
            aria-label="收起筛选"
          />
        </div>
      )}
      {error || !list ? (
        <Pending error={error} />
      ) : (
        <>
          <div className="table-wrap">
            <table className={'bank-table' + (!data ? ' waiting' : '')}>
              <thead>
                <tr>
                  <th className="id-cell">题号</th>
                  <th>题目名称</th>
                  <th className="skills-cell">知识点</th>
                  <th className="b-cell">
                    <Tooltip title="b 越大，题目越难。横线中心为 0，端点为 ±3。">
                      {sort('b', '难度 b')}
                    </Tooltip>
                  </th>
                  <th className="a-cell">{sort('a', '区分度 a')}</th>
                  <th className="action-cell">操作</th>
                </tr>
              </thead>
              <tbody>
                {list.rows.map((q) => (
                  <tr key={q.id} onClick={() => nav('item/' + q.id)}>
                    <td className="id-cell mono" title={q.id}>
                      {q.id}
                    </td>
                    <td>
                      <button className="title-cell" title={q.title}>
                        {simple(q.title)}
                      </button>
                      {q.incomplete && <small>题面缺失</small>}
                    </td>
                    <td className="skills-cell">
                      <div className="inline-skills" title={q.skills.join('、')}>
                        {q.skills.slice(0, 2).join(' · ') || '—'}
                        {q.skills.length > 2 && <small>+{q.skills.length - 2}</small>}
                      </div>
                    </td>
                    <td>
                      <Tooltip title={origins[q.irt.origin] + ' · ' + q.irt.n + ' 条作答'}>
                        <span className="diff-cell">
                          <b>{fmt(q.irt.b)}</b>
                          <i>
                            <u
                              style={{
                                left: Math.min(100, Math.max(0, ((q.irt.b + 3) * 100) / 6)) + '%',
                              }}
                            />
                          </i>
                        </span>
                      </Tooltip>
                    </td>
                    <td className="a-cell numerical">{fmt(q.irt.a)}</td>
                    <td className="action-cell">
                      <button
                        className={'link solve-link' + (q.gradable ? '' : ' practice')}
                        disabled={q.incomplete}
                        title={q.gradable ? '支持正式提交和判题' : '可练习，暂未设置正式评测'}
                        onClick={(e) => {
                          e.stopPropagation()
                          nav('solve/' + q.id)
                        }}
                      >
                        {q.gradable ? '作答' : '练习'}
                      </button>
                      <button
                        className="link inline enhance-link"
                        disabled={q.incomplete}
                        onClick={(e) => {
                          e.stopPropagation()
                          nav('setup/' + q.id)
                        }}
                      >
                        增强
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!list.rows.length && (
            <Empty description={isFiltered ? '没有符合条件的题目' : '这里还没有题目'} />
          )}
          <div className="pager">
            <span>共 {list.total.toLocaleString()} 题</span>
            <Pagination
              size="small"
              current={page}
              total={list.total}
              pageSize={size}
              pageSizeOptions={[8, 10, 12, 25, 50, 100]}
              showSizeChanger
              showLessItems
              onChange={(n, s) => {
                setSize(s)
                change({ page: s === size ? String(n) : '1' })
              }}
            />
          </div>
        </>
      )}
      {dialog && <Importer type={dialog} onClose={() => show('')} nav={nav} refresh={refresh} />}
    </>
  )
}

function Facts({ item: q }: { item: Item }) {
  return (
    <div className="facts">
      <div>
        <label>难度 b</label>
        <strong>{fmt(q.irt.b)}</strong>
      </div>
      <div>
        <label>区分度 a</label>
        <strong>{fmt(q.irt.a)}</strong>
      </div>
      <div>
        <label>参数来源</label>
        <strong>{origins[q.irt.origin]}</strong>
      </div>
      {q.submits > 0 && (
        <div>
          <label>历史通过率</label>
          <strong>{pct(q.passes / q.submits)}</strong>
        </div>
      )}
    </div>
  )
}

export function ItemView({
  id,
  nav,
  refresh,
  version,
  grading,
}: Props & { id: string; grading?: boolean }) {
  const { data, error } = useData<Detail>('items/' + id, version)
  const [editing, edit] = useState(false)
  const { message } = App.useApp()
  const [busy, setBusy] = useState(false)
  if (!data) return <Pending error={error} />
  const { item: q, similar, related, evidence } = data
  async function remove() {
    setBusy(true)
    try {
      await api('items/' + id, undefined, 'DELETE')
      message.success('已移出题库')
      refresh()
      goBack(nav)
    } catch (e) {
      message.error((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  const tabs = [
    { key: 'detail', label: '题目正文', children: <Statement text={q.statement} /> },
    { key: 'evidence', label: '四路检索', children: <Materials evidence={evidence} /> },
    ...(!q.incomplete
      ? [{ key: 'grading', label: '评测管理', children: <Grading item={q} refresh={refresh} /> }]
      : []),
    ...(q.solution || q.pitfall || q.tests
      ? [
          {
            key: 'explain',
            label: '解法与易错点',
            children: (
              <>
                {q.solution && (
                  <>
                    <h3>解法</h3>
                    <Statement text={q.solution} />
                  </>
                )}
                {q.pitfall && (
                  <>
                    <h3>易错点</h3>
                    <Statement text={q.pitfall} />
                  </>
                )}
                {q.tests && q.kind === 'calculation' && <p>参考答案　{q.tests[0].output}</p>}
              </>
            ),
          },
        ]
      : []),
    ...(q.tests && q.code
      ? [{ key: 'judge', label: '代码测试', children: <CodeCheck code={q.code} tests={q.tests} /> }]
      : []),
  ]
  return (
    <>
      <Back onClick={() => goBack(nav)}>返回题库</Back>
      <div className="page-head item-head">
        <h1>
          <small>{q.id}</small>
          {q.title}
        </h1>
        <div className="actions">
          {q.source === 'teacher' && q.irt.origin !== 'observed' && (
            <Button onClick={() => edit(true)} icon={<FilePenLine size={16} />}>
              编辑
            </Button>
          )}
          {q.source !== 'school' && q.irt.origin !== 'observed' && (
            <Popconfirm
              title="确定从本地题库删除这道题？"
              description="增强的历史记录仍会保留。"
              onConfirm={remove}
            >
              <Button danger icon={<Trash2 size={16} />} loading={busy} aria-label="删除题目" />
            </Popconfirm>
          )}
          <Button
            disabled={q.incomplete}
            onClick={() => nav('setup/' + id + '/compare')}
            icon={<FlaskConical size={16} />}
          >
            对比实验
          </Button>
          <Button disabled={q.incomplete} onClick={() => nav('setup/' + id)}>
            增强题目
            <ArrowRight size={16} />
          </Button>
          <Button
            type="primary"
            disabled={q.incomplete}
            onClick={() => nav('solve/' + id)}
            icon={<SquarePen size={16} />}
          >
            开始作答
          </Button>
        </div>
      </div>
      {editing && (
        <Importer
          type="single"
          onClose={() => edit(false)}
          initial={q}
          nav={nav}
          refresh={refresh}
        />
      )}
      {q.incomplete && (
        <Alert type="warning" title="学校题面缺少有效描述，请改选其他题目。" showIcon />
      )}
      <Facts item={q} />
      <div className="split">
        <section>
          <Tabs items={tabs} defaultActiveKey={grading && !q.incomplete ? 'grading' : 'detail'} />
        </section>
        <aside className="context">
          <h3>题目属性</h3>
          <p>知识点{q.skill_source === 'keywords' ? '（推断）' : ''}</p>
          <div>
            {q.skills.length
              ? q.skills.map((k) => (
                  <button
                    className="text-skill"
                    key={k}
                    onClick={() => nav('library?skill=' + encodeURIComponent(k))}
                  >
                    {k}
                  </button>
                ))
              : '暂无标签'}
          </div>
          <p>所属聚类</p>
          <button
            className="link"
            onClick={() => nav('library?cluster=' + encodeURIComponent(q.cluster))}
          >
            {q.cluster}
          </button>
          <p>难度标签</p>
          {q.difficulty}
          {q.run_id && (
            <p>
              <a href={'#run/' + q.run_id}>查看生成记录</a>
            </p>
          )}
          <h3>相似题目</h3>
          {similar.map((a) => (
            <button className="rel" key={a.id} onClick={() => nav('item/' + a.id)}>
              <span title={a.title}>{simple(a.title)}</span>
              <small>{pct(a.score)}</small>
            </button>
          ))}
          {related.length > 0 && (
            <>
              <h3>知识点关联</h3>
              {related.map((a) => (
                <Tooltip
                  title={'与 ' + a.via + ' 共同标注 ' + a.count + ' 题，余弦相似度 ' + a.score}
                  key={a.name}
                >
                  <button
                    className="rel"
                    onClick={() => nav('library?skill=' + encodeURIComponent(a.name))}
                  >
                    <span>{a.name}</span>
                    <small>共现 {a.count} 题</small>
                  </button>
                </Tooltip>
              ))}
            </>
          )}
        </aside>
      </div>
    </>
  )
}

export function Setup({ id, compare, meta, nav }: Props & { id: string; compare: boolean }) {
  const [kind, type] = useState('program')
  const [mode, setMode] = useState('multi')
  const [rounds, max] = useState(3)
  const [samples, times] = useState(2)
  const [target, aim] = useState<number | null>(null)
  const [tol, changeTol] = useState(0.35)
  const [manual, toggle] = useState(false)
  const [diff, set] = useState<Record<string, number>>({})
  const [busy, run] = useState(false)
  const [fail, err] = useState('')
  const { data, error } = useData<Detail>('items/' + id + '?mode=' + (compare ? 'multi' : mode))
  const q = data?.item
  const base = q?.irt.b || 0
  const goal = target ?? Number((base + 0.65).toFixed(2))
  const { data: auto } = useData<Record<string, number>>(
    'recommend?gap=' + Math.max(0.01, goal - base).toFixed(3),
  )
  const current = manual ? diff : auto
  if (!data || !q) return <Pending error={error} />
  async function launch() {
    run(true)
    err('')
    try {
      const r = await api<{ id: string }>('runs', {
        item_id: id,
        target: goal,
        kind,
        mode,
        compare,
        rounds,
        samples,
        tolerance: tol,
        diff: manual ? diff : null,
      })
      nav('run/' + r.id + '/' + (compare ? 'compare' : 'history'))
    } catch (e) {
      err((e as Error).message)
    } finally {
      run(false)
    }
  }
  const unavailable = [!meta.model.available && '题目生成', !meta.judge.available && '代码测试']
    .filter(Boolean)
    .join('和')
  const valid =
    goal > base && current && Object.values(current).some(Boolean) && !q.incomplete && !unavailable
  return (
    <>
      <Back onClick={() => nav('item/' + id)}>查看母题</Back>
      <div className="page-head">
        <h1>{compare ? '新建对比实验' : '增强题目'}</h1>
      </div>
      <div className="setup-layout">
        <section className="paper">
          <div className="paper-info">
            <span className="mono">{q.id}</span>
            <h2>{q.title}</h2>
          </div>
          <Facts item={q} />
          <Tabs
            items={[
              { key: 'p', label: '母题', children: <Statement text={q.statement} /> },
              {
                key: 'm',
                label: compare ? '多路检索预览' : '检索材料',
                children: <Materials evidence={data.evidence} />,
              },
            ]}
          />
        </section>
        <section className="params">
          <h2>生成设置</h2>
          <div className="field">
            <label>输出题型</label>
            <Radio.Group
              value={kind}
              onChange={(e) => type(e.target.value)}
              options={entries(types)}
            />
          </div>
          <div className="field">
            <label>目标难度 b</label>
            <div className="inline">
              <InputNumber
                aria-label="目标难度"
                size="middle"
                min={-9}
                max={12}
                step={0.1}
                value={goal}
                onChange={(v) => aim(v)}
              />
              <span className="hint">母题 {fmt(base)}</span>
            </div>
          </div>
          {goal <= base && <p className="error">目标应高于母题难度</p>}
          <div className="operator-head">
            <b>Diff 算子</b>
            <span className="inline">
              手动选择{' '}
              <Switch
                size="small"
                checked={manual}
                onChange={(v) => {
                  toggle(v)
                  if (v) set(auto || {})
                }}
              />
            </span>
          </div>
          <div className="operator-grid">
            {Object.entries(ops).map(([k, label]) => (
              <div className="op" key={k}>
                <label>{label}</label>
                <Slider
                  aria-label={label}
                  min={0}
                  max={3}
                  step={1}
                  dots
                  value={current?.[k] || 0}
                  disabled={!manual}
                  onChange={(v) => set({ ...diff, [k]: v })}
                />
                <span>{current?.[k] || 0}</span>
              </div>
            ))}
          </div>
          <div className="hint">
            {manual
              ? '只在选中的算子中调整强度，0 表示关闭。'
              : '按目标差值推荐，未达标时自动调整。'}
          </div>
          {compare ? (
            <p className="callout">
              保持母题、初始算子和采样参数一致，分别运行无 RAG、朴素 RAG 与多路 RAG。
            </p>
          ) : (
            <div className="field">
              <label>检索策略</label>
              <Select
                value={mode}
                style={{ minWidth: 136 }}
                options={entries(modes)}
                onChange={setMode}
              />
            </div>
          )}
          <div className="field">
            <label>最多轮次</label>
            <InputNumber
              aria-label="最多轮次"
              min={1}
              max={5}
              precision={0}
              value={rounds}
              onChange={(v) => max(v ?? 3)}
            />
          </div>
          <Collapse
            ghost
            items={[
              {
                key: 'advanced',
                label: '评测与复现参数',
                children: (
                  <>
                    <div className="field">
                      <label>每轮独立作答次数</label>
                      <InputNumber
                        min={1}
                        max={8}
                        precision={0}
                        value={samples}
                        onChange={(v) => times(v || 1)}
                      />
                    </div>
                    <div className="field">
                      <label>目标容差 ±</label>
                      <InputNumber
                        min={0.01}
                        max={2}
                        step={0.05}
                        value={tol}
                        onChange={(v) => changeTol(v || 0.35)}
                      />
                    </div>
                  </>
                ),
              },
            ]}
          />
          <div className="hint sharing-notice">
            <Info size={15} />
            <span>题面{compare || mode !== 'none' ? '和检索片段' : ''}将发送至 DeepSeek。</span>
          </div>
          {(unavailable || fail) && (
            <Alert
              type="error"
              title={unavailable ? `${unavailable}暂不可用，请稍后重试。` : fail}
            />
          )}
          <Button
            type="primary"
            block
            size="large"
            loading={busy}
            disabled={!valid}
            onClick={launch}
          >
            {compare ? '开始三组实验' : '开始增强'}
            <ArrowRight size={17} />
          </Button>
        </section>
      </div>
    </>
  )
}
