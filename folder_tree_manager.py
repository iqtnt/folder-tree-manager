import os
import re
import sys
import json
import shutil
import webbrowser
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

PORT = 8765
IGNORE_DIRS = {".git", "__pycache__", "node_modules", ".pio", ".vscode"}


def normalize_wsl_path(raw_path: str) -> str:
    p = raw_path.strip().strip('"').strip("'")
    m = re.match(r"^([a-zA-Z]):[\\/](.*)$", p)
    if m and os.path.exists("/mnt"):
        drive = m.group(1).lower()
        rest = m.group(2).replace("\\", "/")
        return f"/mnt/{drive}/{rest}"
    return p


def resolve_target_folder():
    cli_arg = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("TARGET_FOLDER", "")
    if not cli_arg:
        cli_arg = input("أدخل مسار الفولدر الذي تريد فتحه: ")
    if not cli_arg.strip():
        raise ValueError("لم يتم إدخال مسار الفولدر.")

    normalized = normalize_wsl_path(cli_arg)
    abs_folder = os.path.abspath(normalized)

    if not os.path.exists(abs_folder):
        os.makedirs(abs_folder, exist_ok=True)
    elif not os.path.isdir(abs_folder):
        raise ValueError("المسار المحدد هو ملف وليس فولدر. يرجى إدخال مسار فولدر.")
    return abs_folder


BASE_DIR = resolve_target_folder()
NOTES_FILE = os.path.join(BASE_DIR, ".folder_tree_notes.json")


def load_notes():
    if os.path.exists(NOTES_FILE):
        try:
            with open(NOTES_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def save_notes(notes):
    with open(NOTES_FILE, "w", encoding="utf-8") as f:
        json.dump(notes, f, ensure_ascii=False, indent=2)


def is_safe_path(target_path):
    abs_target = os.path.abspath(target_path)
    return abs_target == BASE_DIR or abs_target.startswith(BASE_DIR + os.sep)


def build_tree(current_path, notes):
    rel_path = os.path.relpath(current_path, BASE_DIR)
    if rel_path == ".":
        rel_path = ""
    rel_norm = rel_path.replace("\\", "/")

    name = os.path.basename(current_path) if rel_norm else os.path.basename(BASE_DIR)
    is_dir = os.path.isdir(current_path)

    node = {
        "name": name,
        "path": rel_norm,
        "is_dir": is_dir,
        "note": notes.get(rel_norm, ""),
        "children": []
    }

    if is_dir:
        try:
            entries = os.listdir(current_path)
            entries.sort(key=lambda x: (not os.path.isdir(os.path.join(current_path, x)), x.lower()))
            for entry in entries:
                if entry == ".folder_tree_notes.json" or entry in IGNORE_DIRS:
                    continue
                child_full = os.path.join(current_path, entry)
                node["children"].append(build_tree(child_full, notes))
        except PermissionError:
            pass

    return node


HTML_UI = """<!DOCTYPE html>
<html lang="ar" dir="ltr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Folder Tree Manager</title>
<style>
  :root {
    --bg-main: #0f0f0f;
    --bg-panel: #161616;
    --bg-hover: #222222;
    --bg-active: #2a241b;
    --border: #2c2c2c;
    --text-main: #e4e4e4;
    --text-dim: #777777;
    --accent: #e09f3e;
    --accent-hover: #f3b352;
    --danger: #d9534f;
    --tree-line: #555555;
    --font-mono: 'Consolas', 'Courier New', monospace;
    --font-ar: 'Segoe UI', Tahoma, sans-serif;
  }

  * { box-sizing: border-box; margin: 0; padding: 0; }

  body {
    background-color: var(--bg-main);
    color: var(--text-main);
    font-family: var(--font-mono);
    height: 100vh;
    display: flex;
    flex-direction: column;
    overflow: hidden;
  }

  header {
    background-color: var(--bg-panel);
    border-bottom: 1px solid var(--border);
    padding: 10px 20px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
  }

  .brand {
    font-weight: bold;
    color: var(--accent);
    font-size: 15px;
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .brand span.path-badge {
    background: #222;
    color: #aaa;
    padding: 3px 8px;
    border-radius: 4px;
    font-size: 12px;
    font-weight: normal;
  }

  .toolbar {
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
  }

  button {
    background-color: #242424;
    color: var(--text-main);
    border: 1px solid var(--border);
    padding: 6px 12px;
    border-radius: 4px;
    cursor: pointer;
    font-family: var(--font-ar);
    font-size: 13px;
    transition: 0.15s;
  }

  button:hover { background-color: #303030; border-color: #444; }
  button.primary { background-color: var(--accent); color: #111; font-weight: bold; border: none; }
  button.primary:hover { background-color: var(--accent-hover); }
  button.danger:hover { background-color: var(--danger); color: #fff; border-color: var(--danger); }

  .workspace {
    display: flex;
    flex: 1;
    overflow: hidden;
  }

  .tree-pane {
    width: 58%;
    min-width: 350px;
    overflow: auto;
    padding: 20px;
    border-right: 1px solid var(--border);
    user-select: none;
  }

  .tree-row {
    display: flex;
    align-items: center;
    padding: 3px 8px;
    border-radius: 4px;
    cursor: pointer;
    white-space: pre;
    font-size: 14px;
    line-height: 1.6;
  }

  .tree-row:hover { background-color: var(--bg-hover); }
  .tree-row.selected { background-color: var(--bg-active); outline: 1px solid #4a3b22; }

  .tree-prefix { color: var(--tree-line); }
  .node-name.dir { color: #f0f0f0; font-weight: bold; }
  .node-name.file { color: #cccccc; }

  .fold-toggle {
    color: var(--accent);
    margin-right: 6px;
    font-weight: bold;
    cursor: pointer;
  }

  .node-note-wrapper {
    display: inline-flex;
    align-items: center;
    margin-left: 16px;
    color: #9e9e9e;
    font-family: var(--font-ar);
    font-size: 13px;
  }

  .arrow-symbol {
    color: #666;
    font-family: var(--font-mono);
    margin-right: 10px;
  }

  .row-actions {
    margin-left: auto;
    display: none;
    gap: 4px;
  }

  .tree-row:hover .row-actions { display: flex; }

  .mini-btn {
    padding: 1px 6px;
    font-size: 11px;
    background: #1a1a1a;
    border: 1px solid #383838;
    color: #ccc;
  }
  .mini-btn:hover { border-color: var(--accent); color: var(--accent); }
  .mini-btn.open-ed:hover { border-color: var(--accent); background: #2a241b; color: var(--accent-hover); }
  .mini-btn.del:hover { border-color: var(--danger); color: var(--danger); }

  .editor-pane {
    flex: 1;
    display: flex;
    flex-direction: column;
    background-color: var(--bg-main);
  }

  .editor-header {
    background-color: var(--bg-panel);
    padding: 10px 16px;
    border-bottom: 1px solid var(--border);
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
  }

  .editor-title {
    font-size: 13px;
    color: var(--accent);
  }

  .editor-actions {
    display: flex;
    gap: 8px;
  }

  textarea#codeEditor {
    flex: 1;
    background-color: #121212;
    color: #e8e8e8;
    border: none;
    padding: 16px;
    font-family: var(--font-mono);
    font-size: 14px;
    line-height: 1.5;
    resize: none;
    outline: none;
    tab-size: 4;
  }

  .empty-state {
    flex: 1;
    display: flex;
    align-items: center;
    justify-content: center;
    color: var(--text-dim);
    font-family: var(--font-ar);
    font-size: 14px;
    text-align: center;
    padding: 20px;
  }

  .modal-backdrop {
    position: fixed;
    inset: 0;
    background: rgba(0, 0, 0, 0.7);
    display: none;
    align-items: center;
    justify-content: center;
    z-index: 100;
  }

  .modal {
    background: var(--bg-panel);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 20px;
    width: 400px;
    max-width: 90%;
    font-family: var(--font-ar);
    direction: rtl;
  }

  .modal h3 { margin-bottom: 12px; color: var(--accent); font-size: 16px; }
  .modal input {
    width: 100%;
    background: #0f0f0f;
    border: 1px solid var(--border);
    color: #fff;
    padding: 8px 10px;
    border-radius: 4px;
    margin-bottom: 14px;
    font-family: inherit;
    font-size: 14px;
  }
  .modal input:focus { border-color: var(--accent); outline: none; }
  .modal-btns { display: flex; justify-content: flex-end; gap: 8px; }

  #toast {
    position: fixed;
    bottom: 20px;
    right: 20px;
    background: var(--accent);
    color: #111;
    padding: 8px 16px;
    border-radius: 4px;
    font-family: var(--font-ar);
    font-weight: bold;
    font-size: 13px;
    display: none;
    z-index: 200;
  }
</style>
</head>
<body>

<header>
  <div class="brand">
    <span>FOLDER TREE MANAGER</span>
    <span class="path-badge" id="rootPathLabel">...</span>
  </div>
  <div class="toolbar">
    <button onclick="openCreateModal(true)">+ فولدر</button>
    <button onclick="openCreateModal(false)">+ ملف</button>
    <button onclick="expandAllBranches()">فتح الكل</button>
    <button onclick="collapseAllBranches()">إغلاق الكل</button>
    <button onclick="exportAsciiTree()">نسخ الشجرة</button>
    <button onclick="loadTree()">تحديث</button>
  </div>
</header>

<div class="workspace">
  <div class="tree-pane" id="treeContainer"></div>

  <div class="editor-pane">
    <div class="editor-header" id="editorHeader" style="display:none;">
      <span class="editor-title" id="currentFileLabel">file.txt</span>
      <div class="editor-actions">
        <button class="primary" onclick="saveCurrentFile()">حفظ الملف</button>
        <button onclick="closeEditor()">إغلاق المحرر</button>
      </div>
    </div>
    <div class="empty-state" id="emptyState">
      قف على أي ملف واضغط "فتح المحرر" لعرضه وتعديل محتواه هنا.
    </div>
    <textarea id="codeEditor" style="display:none;" spellcheck="false"></textarea>
  </div>
</div>

<div class="modal-backdrop" id="modalBackdrop">
  <div class="modal">
    <h3 id="modalTitle">عنوان</h3>
    <p id="modalSub" style="font-size:12px; color:#999; margin-bottom:8px; direction:ltr; text-align:left;"></p>
    <input type="text" id="modalInput" placeholder="" />
    <div class="modal-btns">
      <button onclick="closeModal()">إلغاء</button>
      <button class="primary" id="modalConfirmBtn">تأكيد</button>
    </div>
  </div>
</div>

<div id="toast">تم الحفظ</div>

<script>
  let treeData = null;
  let selectedPath = "";
  let selectedIsDir = true;
  let openFilePath = null;
  let collapsedPaths = new Set();

  function showToast(msg) {
    const t = document.getElementById("toast");
    t.textContent = msg;
    t.style.display = "block";
    setTimeout(() => { t.style.display = "none"; }, 2200);
  }

  async function api(endpoint, method = "GET", body = null) {
    const opts = { method, headers: { "Content-Type": "application/json" } };
    if (body) opts.body = JSON.stringify(body);
    const res = await fetch(endpoint, opts);
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "حدث خطأ");
    return data;
  }

  async function loadTree() {
    try {
      const data = await api("/api/tree");
      treeData = data.tree;
      document.getElementById("rootPathLabel").textContent = data.root;
      renderTree();
    } catch (e) {
      alert(e.message);
    }
  }

  function collectAllDirs(node, out = []) {
    if (!node) return out;
    if (node.is_dir && node.path !== "") {
      out.push(node.path);
    }
    for (const ch of (node.children || [])) {
      collectAllDirs(ch, out);
    }
    return out;
  }

  function toggleDir(path) {
    if (!path) return;
    if (collapsedPaths.has(path)) {
      collapsedPaths.delete(path);
    } else {
      collapsedPaths.add(path);
    }
    renderTree();
  }

  function expandAllBranches() {
    collapsedPaths.clear();
    renderTree();
    showToast("تم فتح كل الشجرات");
  }

  function collapseAllBranches() {
    if (!treeData) return;
    const allDirs = collectAllDirs(treeData);
    collapsedPaths = new Set(allDirs);
    renderTree();
    showToast("تم إغلاق كل الشجرات");
  }

  function renderTree() {
    const container = document.getElementById("treeContainer");
    container.innerHTML = "";
    if (!treeData) return;

    function renderNode(node, prefix, isLast, isRoot) {
      const row = document.createElement("div");
      row.className = "tree-row" + (selectedPath === node.path ? " selected" : "");

      const branch = isRoot ? "" : (isLast ? "└── " : "├── ");
      const isCollapsed = node.is_dir && !isRoot && collapsedPaths.has(node.path);
      const hasChildren = node.is_dir && node.children && node.children.length > 0;
      const foldMarker = hasChildren && !isRoot ? (isCollapsed ? "[+]" : "[-]") : "";
      const displayName = node.is_dir ? node.name + "/" : node.name;

      const leftSpan = document.createElement("span");
      const toggleHtml = foldMarker
        ? `<span class="fold-toggle" data-fold="${escapeAttr(node.path)}">${foldMarker}</span> `
        : "";
      leftSpan.innerHTML = `<span class="tree-prefix">${prefix}${branch}</span>${toggleHtml}<span class="node-name ${node.is_dir ? 'dir' : 'file'}">${escapeHtml(displayName)}</span>`;
      row.appendChild(leftSpan);

      const foldBtn = leftSpan.querySelector(".fold-toggle");
      if (foldBtn) {
        foldBtn.onclick = (e) => {
          e.stopPropagation();
          toggleDir(node.path);
        };
      }

      if (node.note) {
        const noteSpan = document.createElement("span");
        noteSpan.className = "node-note-wrapper";
        noteSpan.innerHTML = `<span class="arrow-symbol">&lt;--</span><span>${escapeHtml(node.note)}</span>`;
        row.appendChild(noteSpan);
      }

      const actions = document.createElement("div");
      actions.className = "row-actions";
      actions.onclick = (e) => e.stopPropagation();

      if (node.is_dir) {
        actions.innerHTML += `<button class="mini-btn" onclick="selectAndCreate('${node.path}', true)">+فولدر</button>`;
        actions.innerHTML += `<button class="mini-btn" onclick="selectAndCreate('${node.path}', false)">+ملف</button>`;
      } else {
        actions.innerHTML += `<button class="mini-btn open-ed" onclick="openFile('${node.path}')">فتح المحرر</button>`;
      }

      actions.innerHTML += `<button class="mini-btn" onclick="openNoteModal('${node.path}', '${escapeAttr(node.note)}')">وصف</button>`;
      if (!isRoot) {
        actions.innerHTML += `<button class="mini-btn" onclick="openRenameModal('${node.path}', '${escapeAttr(node.name)}')">تسمية</button>`;
        actions.innerHTML += `<button class="mini-btn del" onclick="deleteItem('${node.path}')">حذف</button>`;
      }

      row.appendChild(actions);

      row.onclick = () => {
        selectedPath = node.path;
        selectedIsDir = node.is_dir;
        renderTree();
      };

      container.appendChild(row);

      if (node.is_dir && !isCollapsed) {
        const nextPrefix = isRoot ? "" : prefix + (isLast ? "    " : "│   ");
        node.children.forEach((child, idx) => {
          renderNode(child, nextPrefix, idx === node.children.length - 1, false);
        });
      }
    }

    renderNode(treeData, "", true, true);
  }

  async function openFile(path) {
    try {
      const data = await api("/api/file?path=" + encodeURIComponent(path));
      openFilePath = path;
      document.getElementById("emptyState").style.display = "none";
      document.getElementById("editorHeader").style.display = "flex";
      document.getElementById("currentFileLabel").textContent = path;
      const editor = document.getElementById("codeEditor");
      editor.style.display = "block";
      editor.value = data.content;
      editor.focus();
    } catch (e) {
      alert("لا يمكن فتح هذا الملف: " + e.message);
    }
  }

  function closeEditor() {
    openFilePath = null;
    document.getElementById("codeEditor").style.display = "none";
    document.getElementById("editorHeader").style.display = "none";
    document.getElementById("emptyState").style.display = "flex";
  }

  async function saveCurrentFile() {
    if (!openFilePath) return;
    const content = document.getElementById("codeEditor").value;
    try {
      await api("/api/file", "POST", { path: openFilePath, content });
      showToast("تم حفظ الملف بنجاح");
    } catch (e) {
      alert(e.message);
    }
  }

  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
      if (openFilePath) {
        e.preventDefault();
        saveCurrentFile();
      }
    }
  });

  function showModal(title, sub, defaultVal, placeholder, onConfirm) {
    document.getElementById("modalTitle").textContent = title;
    document.getElementById("modalSub").textContent = sub;
    const inp = document.getElementById("modalInput");
    inp.value = defaultVal;
    inp.placeholder = placeholder;
    document.getElementById("modalBackdrop").style.display = "flex";
    inp.focus();

    const btn = document.getElementById("modalConfirmBtn");
    btn.onclick = async () => {
      await onConfirm(inp.value.trim());
      closeModal();
    };
    inp.onkeydown = (e) => {
      if (e.key === "Enter") btn.click();
      if (e.key === "Escape") closeModal();
    };
  }

  function closeModal() {
    document.getElementById("modalBackdrop").style.display = "none";
  }

  function getTargetParentDir() {
    if (!selectedPath) return "";
    if (selectedIsDir) return selectedPath;
    const parts = selectedPath.split("/");
    parts.pop();
    return parts.join("/");
  }

  function selectAndCreate(dirPath, isDir) {
    selectedPath = dirPath;
    selectedIsDir = true;
    openCreateModal(isDir);
  }

  function openCreateModal(isDir) {
    const parent = getTargetParentDir();
    showModal(
      isDir ? "إنشاء فولدر جديد" : "إنشاء ملف جديد",
      "المسار: /" + parent,
      "",
      isDir ? "اسم الفولدر..." : "اسم الملف...",
      async (name) => {
        if (!name) return;
        const fullPath = parent ? parent + "/" + name : name;
        try {
          await api("/api/create", "POST", { path: fullPath, is_dir: isDir });
          await loadTree();
          showToast(isDir ? "تم إنشاء الفولدر" : "تم إنشاء الملف");
        } catch (e) {
          alert(e.message);
        }
      }
    );
  }

  function openRenameModal(path, currentName) {
    showModal("تغيير الاسم", path, currentName, "الاسم الجديد...", async (newName) => {
      if (!newName || newName === currentName) return;
      try {
        await api("/api/rename", "POST", { old_path: path, new_name: newName });
        if (openFilePath === path) closeEditor();
        await loadTree();
        showToast("تم تغيير الاسم");
      } catch (e) {
        alert(e.message);
      }
    });
  }

  function openNoteModal(path, currentNote) {
    showModal("تعديل الوصف", path || "الفولدر الرئيسي", currentNote, "اكتب الوصف هنا...", async (note) => {
      try {
        await api("/api/note", "POST", { path, note });
        await loadTree();
        showToast("تم تحديث الوصف");
      } catch (e) {
        alert(e.message);
      }
    });
  }

  async function deleteItem(path) {
    if (!confirm("هل أنت متأكد من حذف: " + path + " ؟")) return;
    try {
      await api("/api/delete", "POST", { path });
      if (openFilePath === path || (openFilePath && openFilePath.startsWith(path + "/"))) {
        closeEditor();
      }
      if (selectedPath === path) selectedPath = "";
      await loadTree();
      showToast("تم الحذف");
    } catch (e) {
      alert(e.message);
    }
  }

  function exportAsciiTree() {
    if (!treeData) return;
    let lines = [];
    function traverse(node, prefix, isLast, isRoot) {
      const branch = isRoot ? "" : (isLast ? "└── " : "├── ");
      const name = node.is_dir ? node.name + "/" : node.name;
      const left = prefix + branch + name;
      if (node.note) {
        const pad = Math.max(2, 42 - left.length);
        lines.push(left + " ".repeat(pad) + "<--  " + node.note);
      } else {
        lines.push(left);
      }
      if (node.is_dir) {
        const nextPrefix = isRoot ? "" : prefix + (isLast ? "    " : "│   ");
        node.children.forEach((c, i) => traverse(c, nextPrefix, i === node.children.length - 1, false));
      }
    }
    traverse(treeData, "", true, true);
    navigator.clipboard.writeText(lines.join("\\n")).then(() => showToast("تم نسخ الشجرة"));
  }

  function escapeHtml(str) {
    return str.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }
  function escapeAttr(str) {
    return (str || "").replace(/'/g, "\\'").replace(/"/g, "&quot;");
  }

  loadTree();
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def send_json(self, data, status=200):
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def read_json(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw) if raw else {}

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/":
            html = HTML_UI.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
        elif parsed.path == "/api/tree":
            notes = load_notes()
            tree = build_tree(BASE_DIR, notes)
            self.send_json({"root": BASE_DIR, "tree": tree})
        elif parsed.path == "/api/file":
            qs = parse_qs(parsed.query)
            rel_path = qs.get("path", [""])[0]
            target = os.path.join(BASE_DIR, rel_path)
            if not is_safe_path(target) or not os.path.isfile(target):
                return self.send_json({"error": "الملف غير موجود"}, 400)
            try:
                with open(target, "r", encoding="utf-8") as f:
                    content = f.read()
                self.send_json({"content": content})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        parsed = urlparse(self.path)
        data = self.read_json()

        try:
            if parsed.path == "/api/file":
                rel_path = data.get("path", "")
                content = data.get("content", "")
                target = os.path.join(BASE_DIR, rel_path)
                if not is_safe_path(target) or not os.path.isfile(target):
                    return self.send_json({"error": "الملف غير موجود"}, 400)
                with open(target, "w", encoding="utf-8") as f:
                    f.write(content)
                self.send_json({"ok": True})

            elif parsed.path == "/api/create":
                rel_path = data.get("path", "")
                is_dir = data.get("is_dir", False)
                target = os.path.join(BASE_DIR, rel_path)
                if not is_safe_path(target) or os.path.exists(target):
                    return self.send_json({"error": "العنصر موجود مسبقاً أو المسار غير صالح"}, 400)
                if is_dir:
                    os.makedirs(target, exist_ok=True)
                else:
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                    with open(target, "w", encoding="utf-8") as f:
                        f.write("")
                self.send_json({"ok": True})

            elif parsed.path == "/api/rename":
                old_rel = data.get("old_path", "")
                new_name = data.get("new_name", "").strip()
                old_target = os.path.join(BASE_DIR, old_rel)
                new_target = os.path.join(os.path.dirname(old_target), new_name)
                if not is_safe_path(old_target) or not is_safe_path(new_target) or not os.path.exists(old_target):
                    return self.send_json({"error": "مسار غير صالح"}, 400)
                if os.path.exists(new_target):
                    return self.send_json({"error": "يوجد عنصر بنفس الاسم"}, 400)
                os.rename(old_target, new_target)

                notes = load_notes()
                new_rel = os.path.relpath(new_target, BASE_DIR).replace("\\", "/")
                updated = {}
                for k, v in notes.items():
                    if k == old_rel:
                        updated[new_rel] = v
                    elif k.startswith(old_rel + "/"):
                        updated[new_rel + k[len(old_rel):]] = v
                    else:
                        updated[k] = v
                save_notes(updated)
                self.send_json({"ok": True})

            elif parsed.path == "/api/delete":
                rel_path = data.get("path", "")
                target = os.path.join(BASE_DIR, rel_path)
                if not is_safe_path(target) or target == BASE_DIR or not os.path.exists(target):
                    return self.send_json({"error": "لا يمكن حذف هذا العنصر"}, 400)
                if os.path.isdir(target):
                    shutil.rmtree(target)
                else:
                    os.remove(target)

                notes = load_notes()
                notes = {k: v for k, v in notes.items() if k != rel_path and not k.startswith(rel_path + "/")}
                save_notes(notes)
                self.send_json({"ok": True})

            elif parsed.path == "/api/note":
                rel_path = data.get("path", "")
                note = data.get("note", "").strip()
                notes = load_notes()
                if note:
                    notes[rel_path] = note
                else:
                    notes.pop(rel_path, None)
                save_notes(notes)
                self.send_json({"ok": True})

            else:
                self.send_response(404)
                self.end_headers()
        except Exception as e:
            self.send_json({"error": str(e)}, 500)


if __name__ == "__main__":
    print(f"[*] Opened Folder: {BASE_DIR}")
    print(f"[*] Open in browser: http://127.0.0.1:{PORT}")
    server = HTTPServer(("127.0.0.1", PORT), Handler)
    try:
        webbrowser.open(f"http://127.0.0.1:{PORT}")
    except Exception:
        pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[*] Stopped.")
