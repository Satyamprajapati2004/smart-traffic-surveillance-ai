"""DEV TOOL (not shipped): imports traffic/models.py against a recording stub of django.db.models and emits
migrations/0001_initial.py + a Markdown schema. Because the same models.py drives both, they cannot drift apart
unless the stub mis-records a field (run `python manage.py makemigrations --check` on your machine to confirm)."""
import sys, types, importlib.util, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent

class Raw:  # prints as given
    def __init__(self, s): self.s = s
    def __repr__(self): return self.s

class Auth(str):
    pass

AUTH = Auth("auth.User")

def srepr(v):
    if isinstance(v, Raw): return v.s
    if isinstance(v, Auth): return "settings.AUTH_USER_MODEL"
    if isinstance(v, type): return v.__name__
    if callable(v) and getattr(v, "__module__", "") == "django.utils.timezone": return "django.utils.timezone.now"
    if isinstance(v, Spec): return v.src()
    if isinstance(v, (list, tuple)):
        inner = ", ".join(srepr(x) for x in v)
        return ("[" + inner + "]") if isinstance(v, list) else ("(" + inner + ("," if len(v) == 1 else "") + ")")
    if isinstance(v, dict): return "{" + ", ".join(f"{srepr(k)}: {srepr(x)}" for k, x in v.items()) + "}"
    return repr(v)

class Spec:
    path = ""
    def __init__(self, *a, **k): self.a, self.k = a, k
    def src(self):
        parts = [srepr(x) for x in self.a] + [f"{k}={srepr(v)}" for k, v in self.k.items()]
        return f"{self.path}({', '.join(parts)})"

class Field(Spec):
    path = "models.Field"
    kind = "Field"
    creation_counter = 0
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        Field.creation_counter += 1
        self.order = Field.creation_counter
    def mig_src(self, model_names):
        k = dict(self.k)
        a = list(self.a)
        if "on_delete" in k:
            k["on_delete"] = Raw("django.db.models.deletion." + k["on_delete"].name)
        tgt = (a[0] if a else None)
        if isinstance(self, (ForeignKey, OneToOneField)):
            if isinstance(tgt, Auth): a = [Raw("settings.AUTH_USER_MODEL")]
            elif isinstance(tgt, type): a = [Raw(repr("traffic." + tgt.__name__.lower()))]
            else: a = [Raw(repr("traffic." + str(tgt).lower()))]
            # Django puts to= as keyword
            kk = {"to": a[0]}; kk.update({x: y for x, y in k.items()}); k = kk; a = []
            # order: keep on_delete etc after to
        parts = [srepr(x) for x in a] + [f"{x}={srepr(y)}" for x, y in k.items()]
        return f"{self.path}({', '.join(parts)})"

def mk(name, base=Field):
    return type(name, (base,), {"path": f"models.{name}", "kind": name})

CharField, TextField, IntegerField, PositiveIntegerField, PositiveSmallIntegerField, FloatField, BooleanField, DateTimeField, JSONField, FileField, ImageField = (
    mk(n) for n in "CharField TextField IntegerField PositiveIntegerField PositiveSmallIntegerField FloatField BooleanField DateTimeField JSONField FileField ImageField".split())
ForeignKey, OneToOneField = mk("ForeignKey"), mk("OneToOneField")

class Index(Spec): path = "models.Index"
class UniqueConstraint(Spec): path = "models.UniqueConstraint"

class OnDelete:
    def __init__(self, name): self.name = name
    def __repr__(self): return f"django.db.models.deletion.{self.name}"
CASCADE, SET_NULL, PROTECT = OnDelete("CASCADE"), OnDelete("SET_NULL"), OnDelete("PROTECT")

class ModelMeta(type):
    def __new__(mcs, name, bases, ns):
        cls = super().__new__(mcs, name, bases, ns)
        if bases:
            fields = sorted(((k, v) for k, v in ns.items() if isinstance(v, Field)), key=lambda kv: kv[1].order)
            cls._fields = fields
            cls._meta_opts = {k: v for k, v in vars(ns.get("Meta", type("M", (), {}))).items() if not k.startswith("_")}
            MODELS.append(cls)
        return cls

MODELS = []
class Model(metaclass=ModelMeta): pass

# --- build fake django package
def mod(name, **attrs):
    m = types.ModuleType(name); m.__dict__.update(attrs); sys.modules[name] = m; return m

dj = mod("django"); db = mod("django.db"); dbm = mod("django.db.models",
    Model=Model, CharField=CharField, TextField=TextField, IntegerField=IntegerField,
    PositiveIntegerField=PositiveIntegerField, PositiveSmallIntegerField=PositiveSmallIntegerField,
    FloatField=FloatField, BooleanField=BooleanField, DateTimeField=DateTimeField, JSONField=JSONField,
    FileField=FileField, ImageField=ImageField, ForeignKey=ForeignKey, OneToOneField=OneToOneField, Index=Index,
    UniqueConstraint=UniqueConstraint, CASCADE=CASCADE, SET_NULL=SET_NULL, PROTECT=PROTECT)
db.models = dbm; dj.db = db
def now(): pass
now.__module__ = "django.utils.timezone"
utils = mod("django.utils"); tz = mod("django.utils.timezone", now=now); utils.timezone = tz; dj.utils = utils
conf = mod("django.conf", settings=types.SimpleNamespace(AUTH_USER_MODEL=AUTH)); dj.conf = conf

spec = importlib.util.spec_from_file_location("traffic_models_stub", ROOT / "traffic/models.py")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

names = [c.__name__ for c in MODELS]
out = ['from django.conf import settings', 'from django.db import migrations, models', 'import django.db.models.deletion',
       'import django.utils.timezone', '', '', 'class Migration(migrations.Migration):', '', '    initial = True', '',
       '    dependencies = [', '        migrations.swappable_dependency(settings.AUTH_USER_MODEL),', '    ]', '', '    operations = [']
for c in MODELS:
    out.append('        migrations.CreateModel(')
    out.append(f"            name='{c.__name__}',")
    out.append('            fields=[')
    out.append("                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),")
    for n, f in c._fields:
        out.append(f"                ('{n}', {f.mig_src(names)}),")
    out.append('            ],')
    opts = c._meta_opts
    if opts:
        out.append('            options={')
        for k, v in opts.items():
            out.append(f"                '{k}': {srepr(v)},")
        out.append('            },')
    out.append('        ),')
out.append('    ]')
(ROOT / "traffic/migrations/0001_initial.py").write_text("\n".join(out) + "\n")

# schema markdown
md = ["# Database schema", "", "Generated from `traffic/models.py` (tool-generated; do not edit by hand).", ""]
for c in MODELS:
    md += [f"## `{c.__name__}`", "", "| Field | Type | Options |", "|---|---|---|", "| `id` | BigAutoField | primary key |"]
    for n, f in c._fields:
        k = dict(f.k); tgt = ""
        if isinstance(f, (ForeignKey, OneToOneField)):
            t = f.a[0]; tgt = "→ " + ("User" if isinstance(t, Auth) else (t.__name__ if isinstance(t, type) else str(t)))
        opts = []
        for kk, vv in k.items():
            if kk in ("choices",): opts.append("choices: " + ", ".join(x[0] for x in vv))
            elif kk == "on_delete": opts.append("on_delete=" + vv.name)
            elif kk == "default": opts.append("default=" + ("now" if callable(vv) and getattr(vv,'__module__','')=='django.utils.timezone' else (vv.__name__ if isinstance(vv,type) else repr(vv))))
            elif kk in ("help_text",): continue
            else: opts.append(f"{kk}={vv!r}")
        md.append(f"| `{n}` | {f.kind} {tgt} | {'; '.join(opts)} |")
    o = c._meta_opts
    extra = []
    if "ordering" in o: extra.append("ordering: " + ", ".join(o["ordering"]))
    for ix in o.get("indexes", []): extra.append(f"index `{ix.k['name']}` on ({', '.join(ix.k['fields'])})")
    for cs in o.get("constraints", []): extra.append(f"unique `{cs.k['name']}` on ({', '.join(cs.k['fields'])})")
    if extra: md += ["", "**Meta:** " + "; ".join(extra)]
    md.append("")
pathlib.Path(ROOT / "docs/DATABASE_SCHEMA_TABLES.md").write_text("\n".join(md))
print("models:", names)
