<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount, watch } from "vue";
import * as monaco from "monaco-editor/esm/vs/editor/editor.api";
import "monaco-editor/esm/vs/basic-languages/python/python.contribution";
import "monaco-editor/esm/vs/basic-languages/typescript/typescript.contribution";
import "monaco-editor/esm/vs/basic-languages/javascript/javascript.contribution";
import "monaco-editor/esm/vs/basic-languages/markdown/markdown.contribution";
import "monaco-editor/esm/vs/basic-languages/html/html.contribution";
import "monaco-editor/esm/vs/basic-languages/css/css.contribution";
import EditorWorker from "monaco-editor/esm/vs/editor/editor.worker?worker";

monaco.editor.defineTheme("codelab-light", {
  base: "vs",
  inherit: true,
  rules: [
    { token: "", foreground: "203454" },
    { token: "comment", foreground: "617492" },
    { token: "keyword", foreground: "3048BF" },
    { token: "string", foreground: "087568" },
    { token: "number", foreground: "A35609" },
    { token: "type", foreground: "6040BA" },
    { token: "function", foreground: "6040BA" },
    { token: "identifier", foreground: "35426D" },
    { token: "delimiter", foreground: "516586" },
    { token: "tag", foreground: "2856CB" },
    { token: "attribute.name", foreground: "7140A9" },
    { token: "attribute.value", foreground: "087568" },
  ],
  colors: {
    "editor.background": "#FCFDFF",
    "editor.foreground": "#203454",
    "editorCursor.foreground": "#2856E8",
    "editor.lineHighlightBackground": "#F0F5FF",
    "editor.lineHighlightBorder": "#00000000",
    "editorLineNumber.foreground": "#7384A1",
    "editorLineNumber.activeForeground": "#254EC6",
    "editorIndentGuide.background1": "#E4EBF6",
    "editorIndentGuide.activeBackground1": "#B5C8F8",
    "editor.selectionBackground": "#CFDFFF",
    "editor.inactiveSelectionBackground": "#E1EBFF",
    "editor.selectionHighlightBackground": "#16C4AA26",
    "editorBracketMatch.background": "#16C4AA22",
    "editorBracketMatch.border": "#42B9AA",
    "editor.findMatchBackground": "#FFD79B",
    "editor.findMatchHighlightBackground": "#FFE2A870",
  },
});

const props = defineProps<{
  modelValue: string;
  readOnly?: boolean;
  fileName: string;
}>();
const emit = defineEmits<{ "update:modelValue": [value: string] }>();
const host = ref<HTMLDivElement>();
let editor: monaco.editor.IStandaloneCodeEditor;
const models = new Map<string, monaco.editor.ITextModel>();
const views = new Map<string, monaco.editor.ICodeEditorViewState>();
let currentFile = "";
let switching = false;
function language(path: string) {
  const extension = (path.split(".").pop() || "").toLowerCase();
  return (
    (
      {
        py: "python",
        ts: "typescript",
        js: "javascript",
        md: "markdown",
        vue: "html",
        html: "html",
        css: "css",
        json: "json",
      } as Record<string, string>
    )[extension] || "plaintext"
  );
}
function updateModel(fileName: string, value: string) {
  if (!editor) return;
  if (currentFile !== fileName) {
    switching = true;
    let model = models.get(fileName);
    if (!model) {
      model = monaco.editor.createModel(value, language(fileName));
      models.set(fileName, model);
    }
    const view = editor.saveViewState();
    if (view) views.set(currentFile, view);
    editor.setModel(model);
    editor.restoreViewState(views.get(fileName) ?? null);
    currentFile = fileName;
    switching = false;
  }
  if (editor.getValue() !== value) {
    editor.pushUndoStop();
    editor.executeEdits("apply-suggestion", [
      { range: editor.getModel()!.getFullModelRange(), text: value },
    ]);
    editor.pushUndoStop();
  }
}
(self as unknown as { MonacoEnvironment: unknown }).MonacoEnvironment = {
  getWorker: () => new EditorWorker(),
};
onMounted(() => {
  editor = monaco.editor.create(host.value!, {
    model: null,
    theme: "codelab-light",
    fontSize: 13,
    fontFamily: "Menlo, Consolas, monospace",
    lineHeight: 21,
    minimap: { enabled: false },
    automaticLayout: true,
    scrollBeyondLastLine: false,
    padding: { top: 12, bottom: 12 },
    lineNumbersMinChars: 3,
    tabSize: 4,
    readOnly: props.readOnly,
    wordWrap: "on",
    renderLineHighlight: "all",
    overviewRulerLanes: 0,
  });
  updateModel(props.fileName, props.modelValue);
  editor.onDidChangeModelContent(() => {
    if (!switching) emit("update:modelValue", editor.getValue());
  });
});
watch(
  () => [props.fileName, props.modelValue],
  ([fileName, value]) => updateModel(fileName!, value!),
);
watch(
  () => props.readOnly,
  (v) => editor?.updateOptions({ readOnly: v }),
);
onBeforeUnmount(() => {
  editor?.dispose();
  models.forEach((model) => model.dispose());
});
</script>
<template>
  <div ref="host" class="monaco-host" aria-label="项目文件编辑器" />
</template>
