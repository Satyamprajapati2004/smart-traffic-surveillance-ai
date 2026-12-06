"""Static checks that need NO Django installation: compile all Python, verify URL names/args used in templates,
tag balance, custom-filter loads, and that every URL route points at an existing view function.
Run:  python tools/static_checks.py"""
import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
errors, notes = [], []

# 1. compile everything
for p in ROOT.rglob("*.py"):
    if any(x in p.parts for x in ("venv", ".venv", "__pycache__", "node_modules")):
        continue
    try:
        compile(p.read_text(encoding="utf-8"), str(p), "exec")
    except SyntaxError as exc:
        errors.append(f"SyntaxError {p.relative_to(ROOT)}:{exc.lineno}: {exc.msg}")

# 2. routes
urls_src = (ROOT / "traffic/urls.py").read_text(encoding="utf-8")
routes = {}  # name -> number of path params
for m in re.finditer(r'path\("([^"]*)",\s*([\w\.]+)\s*,\s*name="(\w+)"\)', urls_src):
    pattern, target, name = m.groups()
    routes[name] = len(re.findall(r"<[^>]+>", pattern))
    mod, _, func = target.rpartition(".")
    f = ROOT / "traffic/views" / f"{mod}.py"
    if not f.exists():
        errors.append(f"urls: view module {mod} missing for route {name}")
        continue
    tree = ast.parse(f.read_text(encoding="utf-8"))
    funcs = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    if func not in funcs:
        errors.append(f"urls: {target} not defined (route '{name}')")
    else:
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == func)
        params = [a.arg for a in node.args.args][1:]
        for placeholder in re.findall(r"<(?:\w+:)?(\w+)>", pattern):
            if placeholder not in params:
                errors.append(f"urls: route '{name}' passes '{placeholder}' but {target} has params {params}")
routes.update({"login": 0, "logout": 0, "admin:index": 0})
notes.append(f"{len(routes)} URL names known")

# 3. templates
tpl_dir = ROOT / "templates"
open_close = {"if": "endif", "for": "endfor", "block": "endblock", "with": "endwith"}
filters_custom = {"get_item", "pct", "badge"}
tags_custom = {"url_replace"}
n_tpl = 0
for t in tpl_dir.rglob("*.html"):
    n_tpl += 1
    src = t.read_text(encoding="utf-8")
    rel = t.relative_to(ROOT)
    stack = []
    for m in re.finditer(r"{%\s*(\w+)([^%]*)%}", src):
        tag, rest = m.group(1), m.group(2)
        if tag in open_close:
            stack.append(tag)
        elif tag in open_close.values():
            if not stack or open_close[stack[-1]] != tag:
                errors.append(f"{rel}: unbalanced {{% {tag} %}} (stack {stack})")
            else:
                stack.pop()
        elif tag == "url":
            nm = re.match(r"\s*['\"]([\w:]+)['\"]\s*(.*)", rest)
            if not nm:
                continue
            name, args = nm.group(1), nm.group(2).strip()
            if name not in routes:
                errors.append(f"{rel}: unknown url name '{name}'")
            else:
                argc = len([a for a in re.split(r"\s+", args.split(" as ")[0]) if a]) if args else 0
                if argc != routes[name]:
                    errors.append(f"{rel}: url '{name}' given {argc} args, route takes {routes[name]}")
    if stack:
        errors.append(f"{rel}: unclosed tags {stack}")
    loads = " ".join(re.findall(r"{%\s*load\s+([^%]+)%}", src))
    uses = {f for f in filters_custom if re.search(r"\|\s*" + f + r"\b", src)} | {tg for tg in tags_custom if "{% " + tg in src}
    if uses and "traffic_extras" not in loads:
        errors.append(f"{rel}: uses {sorted(uses)} but does not {{% load traffic_extras %}}")
    if "{% extends" in src and not src.lstrip().startswith("{% extends"):
        errors.append(f"{rel}: {{% extends %}} must be the first tag")
    if "{% csrf_token %}" not in src and re.search(r'<form[^>]*method="post"', src):
        errors.append(f"{rel}: POST form without csrf_token")
    for form in re.findall(r"<form[^>]*method=\"post\".*?</form>", src, flags=re.S):
        if "csrf_token" not in form:
            errors.append(f"{rel}: a POST form lacks {{% csrf_token %}}")
notes.append(f"{n_tpl} templates checked")

print("\n".join("  - " + n for n in notes))
if errors:
    print(f"\n{len(errors)} PROBLEM(S):")
    print("\n".join("  * " + e for e in errors))
    sys.exit(1)
print("static checks: OK")
