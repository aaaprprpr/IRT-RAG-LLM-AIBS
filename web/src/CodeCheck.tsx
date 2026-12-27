import { useEffect, useRef, useState } from 'react'
import { App, Button, Input, Tooltip } from 'antd'
import { Check, CircleCheck, CircleX, Code2, Play, Plus, RotateCcw, Trash2, X } from 'lucide-react'
import './codecheck.css'

type Sample = { input: string; output: string }
type CaseResult = {
  ok: boolean
  input: string
  expected: string
  actual: string
  error: string
  ms: number
  verdict?: string
}
export type JudgeReport = {
  passed: number
  total: number
  available?: boolean
  results: CaseResult[]
}
type Props = { code: string; tests: Sample[]; initial?: JudgeReport | null }
const blank = (): Sample => ({ input: '', output: '' })
const labels: Record<string, string> = {
  WA: '答案错误',
  TLE: '运行超时',
  MLE: '内存超限',
  RE: '运行错误',
  OLE: '输出超限',
  SKIP: '未执行',
  SYSTEM_ERROR: '环境不可用',
}

export default function CodeCheck({ code, tests, initial }: Props) {
  // A different problem starts a fresh session. Refreshes of the same data retain edits.
  return <TestPanel key={JSON.stringify([code, tests])} code={code} tests={tests} initial={initial} />
}

function TestPanel({ code, tests, initial }: Props) {
  const { message } = App.useApp()
  const [source, setSource] = useState(code)
  const [cases, setCases] = useState(() => (tests.length ? tests : [blank()]))
  const [active, setActive] = useState(0)
  const [busy, setBusy] = useState(false)
  const [report, setReport] = useState<JudgeReport | null>()
  const request = useRef<AbortController | null>(null)
  const gutter = useRef<HTMLDivElement>(null)
  const editor = useRef<HTMLTextAreaElement>(null)
  const strip = useRef<HTMLDivElement>(null)
  const changed =
    code !== source ||
    cases.length !== tests.length ||
    cases.some((test, i) => test.input !== tests[i].input || test.output !== tests[i].output)
  const result = report === undefined ? initial : report
  const row = result?.results[active]
  const ok = result && result.passed === result.total && result.available !== false
  const lineCount = source.split('\n').length

  useEffect(() => () => request.current?.abort(), [])
  useEffect(() => {
    const el = strip.current
    const selected = el?.children[active] as HTMLElement | undefined
    if (!el || !selected) return
    if (selected.offsetLeft < el.scrollLeft) el.scrollLeft = selected.offsetLeft
    else if (selected.offsetLeft + selected.offsetWidth > el.scrollLeft + el.clientWidth) {
      el.scrollLeft = selected.offsetLeft + selected.offsetWidth - el.clientWidth
    }
  }, [active, cases.length, result])

  function reset() {
    setSource(code)
    setCases(tests.length ? tests : [blank()])
    setActive(0)
    setReport(undefined)
    editor.current?.scrollTo(0, 0)
  }

  function edit(field: keyof Sample, value: string) {
    setCases(cases.map((c, i) => (i === active ? { ...c, [field]: value } : c)))
    setReport(null)
  }

  async function run() {
    if (request.current || !source.trim()) return
    const controller = new AbortController()
    request.current = controller
    setBusy(true)
    setReport(null)
    try {
      const response = await fetch('/api/judge', {
        method: 'POST',
        signal: controller.signal,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ code: source, tests: cases }),
      })
      const data = await response.json()
      if (!response.ok || !Array.isArray(data?.results) || data.results.length !== cases.length) {
        throw new Error(typeof data?.detail === 'string' ? data.detail : '未收到完整的判题结果')
      }
      if (controller.signal.aborted) return
      const next = data as JudgeReport
      setReport(next)
      const failure = next.results.findIndex((r) => !r.ok)
      if (failure !== -1) setActive(failure)
      if (next.available === false) message.error('判题环境不可用，请检查本地服务')
    } catch (error) {
      if (!controller.signal.aborted) {
        message.error(
          error instanceof TypeError
            ? '无法连接判题服务'
            : error instanceof Error
              ? error.message
              : '试跑失败',
        )
      }
    } finally {
      request.current = null
      if (!controller.signal.aborted) setBusy(false)
    }
  }

  return (
    <section
      className="codecheck"
      aria-label="Python 代码试跑"
      aria-busy={busy}
      onKeyDown={(e) => {
        if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && !e.nativeEvent.isComposing) {
          e.preventDefault()
          void run()
        }
      }}
    >
      <div className="cc-toolbar">
        <span className="cc-lang">
          <Code2 size={16} />
          Python 3.12
        </span>
        <span role="status" className={'cc-summary ' + (result ? (ok ? 'cc-pass' : 'cc-fail') : '')}>
          {busy ? (
            '正在运行…'
          ) : result ? (
            <>
              {ok ? <CircleCheck size={15} /> : <CircleX size={15} />}
              {result.available === false
                ? '环境不可用'
                : '通过 ' + result.passed + ' / ' + result.total}
            </>
          ) : changed ? (
            '已修改，待试跑'
          ) : (
            '待试跑'
          )}
        </span>
        <div className="cc-actions">
          <Tooltip title="还原初始代码和样例">
            <Button
              type="text"
              aria-label="还原代码和样例"
              icon={<RotateCcw size={15} />}
              onClick={reset}
              disabled={busy || (!changed && report === undefined)}
            />
          </Tooltip>
          <Tooltip title="Ctrl / ⌘ + Enter">
            <Button
              type="primary"
              icon={<Play size={14} />}
              loading={busy}
              disabled={!source.trim()}
              onClick={run}
            >
              运行全部
            </Button>
          </Tooltip>
        </div>
      </div>
      <div className="cc-columns">
        <div className="cc-editor" dir="ltr">
          <div className="cc-gutter" aria-hidden="true" ref={gutter}>
            {Array.from({ length: lineCount }, (_, i) => i + 1).join('\n')}
          </div>
          <textarea
            ref={editor}
            aria-label="Python 源码"
            spellCheck={false}
            readOnly={busy}
            autoCapitalize="off"
            autoCorrect="off"
            autoComplete="off"
            wrap="off"
            value={source}
            placeholder="# 在这里输入 Python 代码"
            onScroll={(e) => {
              if (gutter.current) gutter.current.scrollTop = e.currentTarget.scrollTop
            }}
            onChange={(e) => {
              setSource(e.target.value)
              setReport(null)
            }}
          />
        </div>
        <div className="cc-samples">
          <div className="cc-chooser">
            <span>样例</span>
            <div className="cc-scroll" ref={strip} role="group" aria-label="选择样例">
              {cases.map((_, i) => {
                const r = result?.results[i]
                const state = r ? (r.ok ? '通过' : '未通过') : '未运行'
                return (
                  <button
                    type="button"
                    key={i}
                    aria-label={'样例 ' + (i + 1) + '，' + state}
                    aria-pressed={i === active}
                    onClick={() => setActive(i)}
                  >
                    {i + 1}
                    {r &&
                      (r.ok ? (
                        <Check className="cc-pass" size={13} />
                      ) : (
                        <X className="cc-fail" size={13} />
                      ))}
                  </button>
                )
              })}
            </div>
            <Tooltip title={cases.length >= 32 ? '最多 32 个样例' : '添加样例'}>
              <Button
                type="text"
                size="small"
                aria-label="添加样例"
                icon={<Plus size={15} />}
                disabled={busy || cases.length >= 32}
                onClick={() => {
                  setActive(cases.length)
                  setCases([...cases, blank()])
                  setReport(null)
                }}
              />
            </Tooltip>
            <Tooltip title="删除当前样例">
              <Button
                type="text"
                size="small"
                aria-label="删除当前样例"
                icon={<Trash2 size={14} />}
                disabled={busy || cases.length === 1}
                onClick={() => {
                  setCases(cases.filter((_, i) => i !== active))
                  setActive(Math.min(active, cases.length - 2))
                  setReport(null)
                }}
              />
            </Tooltip>
          </div>
          <div className="cc-fields">
            <label>
              标准输入
              <Input.TextArea
                rows={3}
                readOnly={busy}
                value={cases[active].input}
                spellCheck={false}
                onChange={(e) => edit('input', e.target.value)}
                placeholder="无输入时留空"
              />
            </label>
            <label>
              预期输出
              <Input.TextArea
                rows={2}
                readOnly={busy}
                value={cases[active].output}
                spellCheck={false}
                onChange={(e) => edit('output', e.target.value)}
              />
            </label>
            <div className="cc-output">
              <div className="cc-caption">
                实际输出
                {row && (
                  <>
                    <span className={row.ok ? 'cc-pass' : 'cc-fail'}>
                      {row.ok ? '通过' : labels[row.verdict || ''] || '未通过'}
                    </span>
                    <span className="cc-timing">{row.ms} ms</span>
                  </>
                )}
              </div>
              {row ? (
                <>
                  {row.error && <pre className="cc-error">{row.error}</pre>}
                  {(row.actual || !row.error) && <pre>{row.actual || '（空输出）'}</pre>}
                </>
              ) : (
                <div className="cc-hint">{busy ? '等待执行结果…' : '运行后查看当前样例的输出'}</div>
              )}
            </div>
          </div>
        </div>
      </div>
      <div className="cc-footnote">试跑仅在当前页生效，按空白分隔后逐项比对输出。</div>
    </section>
  )
}
