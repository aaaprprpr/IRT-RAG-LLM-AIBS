/// <reference types="vite/client" />
import { useEffect, useRef } from 'react'
import { editor, languages, MarkerSeverity } from 'monaco-editor/esm/vs/editor/editor.api.js'
import EditorWorker from 'monaco-editor/esm/vs/editor/editor.worker.js?worker'
import 'monaco-editor/esm/vs/base/browser/ui/codicons/codicon/codicon.css'
import 'monaco-editor/esm/vs/editor/browser/coreCommands.js'
import 'monaco-editor/esm/vs/editor/contrib/bracketMatching/browser/bracketMatching.js'
import 'monaco-editor/esm/vs/editor/contrib/clipboard/browser/clipboard.js'
import 'monaco-editor/esm/vs/editor/contrib/comment/browser/comment.js'
import 'monaco-editor/esm/vs/editor/contrib/contextmenu/browser/contextmenu.js'
import 'monaco-editor/esm/vs/editor/contrib/find/browser/findController.js'
import 'monaco-editor/esm/vs/editor/contrib/hover/browser/hoverContribution.js'
import 'monaco-editor/esm/vs/editor/contrib/indentation/browser/indentation.js'
import 'monaco-editor/esm/vs/editor/contrib/linesOperations/browser/linesOperations.js'
import 'monaco-editor/esm/vs/editor/contrib/multicursor/browser/multicursor.js'
import 'monaco-editor/esm/vs/editor/contrib/placeholderText/browser/placeholderText.contribution.js'
import 'monaco-editor/esm/vs/editor/contrib/snippet/browser/snippetController2.js'
import 'monaco-editor/esm/vs/editor/contrib/suggest/browser/suggestController.js'
import 'monaco-editor/esm/vs/editor/contrib/tokenization/browser/tokenization.js'
import 'monaco-editor/esm/vs/editor/contrib/wordOperations/browser/wordOperations.js'
import 'monaco-editor/esm/vs/basic-languages/python/python.contribution.js'
import 'monaco-editor/esm/vs/basic-languages/java/java.contribution.js'
import 'monaco-editor/esm/vs/basic-languages/cpp/cpp.contribution.js'

self.MonacoEnvironment = { getWorker: () => new EditorWorker() }

const builtins = (
  'abs all any bin bool chr dict divmod enumerate filter float format frozenset input int ' +
  'isinstance iter len list map max min next ord pow print range reversed round set sorted ' +
  'str sum tuple zip'
).split(' ')
const keywords = (
  'and as assert async await break class continue def del elif else except False finally ' +
  'for from global if import in is lambda None nonlocal not or pass raise return True try while with yield'
).split(' ')

const completions = languages.registerCompletionItemProvider('python', {
  provideCompletionItems(model, position) {
    const word = model.getWordUntilPosition(position)
    if (model.getLineContent(position.lineNumber)[word.startColumn - 2] === '.') return
    const range = {
      startLineNumber: position.lineNumber,
      startColumn: word.startColumn,
      endLineNumber: position.lineNumber,
      endColumn: word.endColumn,
    }
    return {
      suggestions: [
        ...builtins.map((label) => ({
          label,
          range,
          kind: languages.CompletionItemKind.Function,
          insertText: label + '($0)',
          insertTextRules: languages.CompletionItemInsertTextRule.InsertAsSnippet,
        })),
        ...keywords.map((label) => ({
          label,
          range,
          kind: languages.CompletionItemKind.Keyword,
          insertText: label,
        })),
      ],
    }
  },
})
if (import.meta.hot) import.meta.hot.dispose(() => completions.dispose())

// javac and GCC report file:line[:column]. Python uses a traceback location.
function locateError(model: editor.ITextModel, output: string): editor.IMarkerData | undefined {
  for (const line of output.split('\n')) {
    const match =
      line.match(/\.(?:java|cpp|cc|cxx|c):(\d+)(?::(\d+))?:\s*(.*)/i) ||
      line.match(/File "[^"]+", line (\d+)/)
    if (!match || /^(?:warning|note):/i.test(match[3])) continue
    const row = Number(match[1])
    if (row < 1 || row > model.getLineCount()) continue
    const end = model.getLineMaxColumn(row)
    const start = Number(match[2]) || model.getLineFirstNonWhitespaceColumn(row) || 1
    return {
      severity: MarkerSeverity.Error,
      message: match[3] || output.trim().split('\n').pop() || '编译错误',
      startLineNumber: row,
      endLineNumber: row,
      startColumn: Math.min(start, end),
      endColumn: match[2] ? Math.min(start + 1, end) : end,
    }
  }
}

type Props = {
  language: string
  label: string
  value: string
  onChange: (text: string) => void
  readOnly: boolean
  diagnostics?: string
}

export default function CodeEditor({
  language,
  label,
  value,
  onChange,
  readOnly,
  diagnostics,
}: Props) {
  const root = useRef<HTMLDivElement>(null)
  const instance = useRef<editor.IStandaloneCodeEditor | null>(null)
  const current = useRef({ value, onChange, readOnly })
  current.current = { value, onChange, readOnly }
  useEffect(() => {
    const view = editor.create(root.current!, {
      value: current.current.value,
      readOnly: current.current.readOnly,
      language,
      ariaLabel: label + ' 代码',
      placeholder: '在这里编写 ' + label + ' 代码',
      automaticLayout: true,
      minimap: { enabled: false },
      stickyScroll: { enabled: false },
      fontFamily: 'Consolas, "SFMono-Regular", monospace',
      fontSize: 15,
      lineHeight: 23,
      lineNumbersMinChars: 3,
      lineDecorationsWidth: 12,
      padding: { top: 14, bottom: 12 },
      scrollbar: { verticalScrollbarSize: 9, horizontalScrollbarSize: 9 },
      scrollBeyondLastLine: false,
      tabSize: 4,
      insertSpaces: true,
      detectIndentation: false,
      folding: false,
      renderLineHighlight: 'gutter',
      overviewRulerLanes: 0,
      overviewRulerBorder: false,
      wordBasedSuggestions: 'currentDocument',
      acceptSuggestionOnEnter: 'off',
    })
    instance.current = view
    const change = view.onDidChangeModelContent(() => {
      const text = view.getValue()
      if (text !== current.current.value) current.current.onChange(text)
    })
    return () => {
      change.dispose()
      view.dispose()
      instance.current = null
    }
  }, [language, label])
  useEffect(() => {
    const view = instance.current
    if (view && value !== view.getValue()) {
      view.setValue(value)
      view.setScrollTop(0)
      view.focus()
    }
  }, [value])
  useEffect(() => instance.current?.updateOptions({ readOnly }), [readOnly])
  useEffect(() => {
    const view = instance.current
    const model = view?.getModel()
    if (!view || !model) return
    const marker = diagnostics && locateError(model, diagnostics)
    editor.setModelMarkers(model, 'judge', marker ? [marker] : [])
    if (marker) {
      view.setPosition({ lineNumber: marker.startLineNumber, column: marker.startColumn })
      view.revealLineInCenterIfOutsideViewport(marker.startLineNumber)
    }
  }, [language, diagnostics])
  return <div className="oj-editor" ref={root} />
}
