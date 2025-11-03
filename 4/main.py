import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import json, csv, time, itertools, math, os, datetime, io, random
from dataclasses import dataclass
from typing import List, Dict, Tuple, Optional

# ------------------ Утиліти ------------------
def now_tag(): return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

# Автобаза за замовчуванням
DEFAULT_CARS = [
    "Toyota","Honda","Hyundai","Kia","Ford","Volkswagen","BMW","Mercedes-Benz",
    "Audi","Skoda"
]

# ------------------ Дані експерта ------------------
@dataclass
class ExpertData:
    name: str
    order: List[str]
    def to_ranks(self) -> Dict[str, int]:
        return {nm: i+1 for i, nm in enumerate(self.order)}
    def to_json(self): return {"name": self.name, "order": self.order}

# ------------------ Модель ------------------
class Lr3Model:
    def __init__(self):
        self.base_items: List[str] = list(DEFAULT_CARS)
        self.experts: Dict[str, ExpertData] = {}

    # ---- CRUD ----
    def add_item(self, name: str) -> bool:
        name = name.strip()
        if not name or name in self.base_items: return False
        self.base_items.append(name)
        for e in self.experts.values(): e.order.append(name)
        return True

    def remove_item(self, name: str) -> bool:
        if name not in self.base_items: return False
        self.base_items.remove(name)
        for e in self.experts.values():
            if name in e.order: e.order.remove(name)
        return True

    def add_expert(self, name: str) -> bool:
        name = name.strip()
        if not name or name in self.experts: return False
        self.experts[name] = ExpertData(name=name, order=list(self.base_items))
        return True

    def add_expert_with_order(self, name: str, order: List[str]) -> str:
        base = name.strip() or "Експерт"
        new_name = base; k = 2
        while new_name in self.experts:
            new_name = f"{base} ({k})"; k += 1
        seen = set()
        order_clean = [x for x in order if x in self.base_items and not (x in seen or seen.add(x))]
        for nm in self.base_items:
            if nm not in seen: order_clean.append(nm)
        self.experts[new_name] = ExpertData(new_name, order_clean)
        return new_name

    def remove_expert(self, name: str) -> bool:
        if name not in self.experts: return False
        del self.experts[name]; return True

    def move_item_for_expert(self, expert: str, old_i: int, new_i: int):
        e = self.experts[expert]; item = e.order.pop(old_i); e.order.insert(new_i, item)

    # ---- I/O (сесія) ----
    def to_json(self) -> dict:
        return {
            "schema": "lr3-session-v1",
            "saved_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "base_items": self.base_items,
            "experts": {k: v.to_json() for k, v in self.experts.items()},
        }

    @staticmethod
    def from_json(d: dict) -> "Lr3Model":
        m = Lr3Model()
        if "base_items" in d and isinstance(d["base_items"], list) and d["base_items"]:
            m.base_items = list(d["base_items"])

        experts_raw: List[Tuple[str, List[str]]] = []
        if "experts" in d:
            ex = d["experts"]
            if isinstance(ex, dict):
                for k, v in ex.items():
                    if isinstance(v, dict) and "order" in v:
                        nm = v.get("name", k); order = list(v["order"])
                    elif isinstance(v, list):
                        nm = k; order = list(v)
                    else: continue
                    experts_raw.append((nm, order))
            elif isinstance(ex, list):
                for item in ex:
                    if isinstance(item, dict) and "name" in item and "order" in item:
                        experts_raw.append((str(item["name"]), list(item["order"])))


        base_set = set(m.base_items)
        for nm, order in experts_raw:
            ord_clean = [x for x in order if x in base_set]
            tail = [x for x in m.base_items if x not in ord_clean]
            m.experts[nm] = ExpertData(nm, ord_clean + tail)
        return m

# ------------------ Математика ------------------
class RankingMath:
    @staticmethod
    def order_to_pairwise_vector(order: List[str], universe: List[str]) -> List[int]:
        pos = {nm: i for i, nm in enumerate(order)}
        n = len(universe); vec = []
        for i in range(n):
            for j in range(i+1, n):
                a, b = universe[i], universe[j]
                vec.append(1 if pos[a] < pos[b] else 0)
        return vec

    @staticmethod
    def rank_mismatch_distance(order_a: List[str], order_b: List[str]) -> int:
        ra = {nm: i for i, nm in enumerate(order_a, start=1)}
        rb = {nm: i for i, nm in enumerate(order_b, start=1)}
        return sum(abs(ra[nm] - rb[nm]) for nm in ra)

    @staticmethod
    def hamming_distance(order_a: List[str], order_b: List[str], universe: List[str]) -> int:
        va = RankingMath.order_to_pairwise_vector(order_a, universe)
        vb = RankingMath.order_to_pairwise_vector(order_b, universe)
        return sum(1 for x, y in zip(va, vb) if x != y)

    @staticmethod
    def borda_compromise(expert_orders: List[List[str]], universe: List[str]) -> List[str]:
        score = {nm: 0 for nm in universe}
        for ord_ in expert_orders:
            r = {nm: i+1 for i, nm in enumerate(ord_)}
            for nm in universe: score[nm] += r[nm]
        return sorted(universe, key=lambda nm: (score[nm], nm))

class Objective:
    @staticmethod
    def total(candidate: List[str], experts: List[List[str]], U: List[str], metric: str) -> int:
        if metric == "rank":
            return sum(RankingMath.rank_mismatch_distance(candidate, e) for e in experts)
        return sum(RankingMath.hamming_distance(candidate, e, U) for e in experts)

    @staticmethod
    def worst(candidate: List[str], experts: List[List[str]], U: List[str], metric: str) -> int:
        if metric == "rank":
            return max(RankingMath.rank_mismatch_distance(candidate, e) for e in experts)
        return max(RankingMath.hamming_distance(candidate, e, U) for e in experts)

class CompromiseFinder:
    def __init__(self, universe: List[str], expert_orders: List[List[str]]):
        self.U = list(universe); self.E = [list(o) for o in expert_orders]

    def exhaustive(self, criterion: str, metric: str):
        n = len(self.U); best_val = math.inf; best = None; evals = 0; t0 = time.time()
        obj = Objective.total if criterion=="add" else Objective.worst
        for cand in itertools.permutations(self.U, n):
            cand = list(cand); v = obj(cand, self.E, self.U, metric); evals += 1
            if v < best_val: best_val, best = v, cand
        return best, best_val, evals, time.time()-t0, (criterion, metric, "exhaustive")

    def heuristic(self, criterion: str, metric: str, restarts: int = 6, seed: int = 42):
        obj = Objective.total if criterion=="add" else Objective.worst
        best_val = math.inf; best = None; evals = 0; t0 = time.time()
        base = RankingMath.borda_compromise(self.E, self.U)
        rnd = random.Random(seed)
        seeds = [base[:]]
        for _ in range(max(0, restarts-1)):
            s = base[:]; rnd.shuffle(s); seeds.append(s)
        for s in seeds:
            current = s[:]; cur_val = obj(current, self.E, self.U, metric); evals += 1
            improved = True
            while improved:
                improved = False
                for i in range(len(current)-1):
                    cand = current[:]; cand[i], cand[i+1] = cand[i+1], cand[i]
                    v = obj(cand, self.E, self.U, metric); evals += 1
                    if v < cur_val:
                        current, cur_val = cand, v; improved = True; break
            if cur_val < best_val: best_val, best = cur_val, current
        return best, best_val, evals, time.time()-t0, (criterion, metric, "heuristic")

# ------------------ GUI ------------------
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("ЛР3/ЛР4 — Компромісне ранжування та компетентність")
        self.geometry("1280x780"); self.minsize(1100, 640)
        self.model = Lr3Model()
        self._drag_index: Optional[int] = None
        # зберігаємо отримані компроміси тут:
        # keys: 'rank_add','rank_min','hamming_add','hamming_min'
        self.compromise_orders: Dict[str, List[str]] = {}
        self._build_ui()
        self._refresh_all()

    # ---------- UI ----------
    def _build_ui(self):
        # Меню
        m = tk.Menu(self)
        fm = tk.Menu(m, tearoff=0)
        fm.add_command(label="Новий проєкт", command=self.on_new)
        fm.add_command(label="Відкрити JSON…", command=self.on_open_json)
        fm.add_command(label="Зберегти як JSON…", command=self.on_save_json)
        fm.add_separator()
        fm.add_command(label="Експорт протоколу та матриці…", command=self.on_export)
        fm.add_separator()
        fm.add_command(label="Вихід", command=self.destroy)
        m.add_cascade(label="Файл", menu=fm)
        self.config(menu=m)

        top = ttk.Frame(self); top.pack(fill=tk.X, padx=8, pady=8)

        # Ліва панель — база/поточний експерт
        left = ttk.LabelFrame(top, text="Початкова множина / Порядок поточного експерта")
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0,8))

        r0 = ttk.Frame(left); r0.pack(fill=tk.X, padx=8, pady=4)
        ttk.Label(r0, text="Нова назва:").pack(side=tk.LEFT)
        self.ent_item = ttk.Entry(r0); self.ent_item.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6)
        ttk.Button(r0, text="Додати", command=self.on_add_item).pack(side=tk.LEFT)
        ttk.Button(r0, text="Видалити обране", command=self.on_remove_item).pack(side=tk.LEFT, padx=6)

        r1 = ttk.Frame(left); r1.pack(fill=tk.X, padx=8, pady=(4,0))
        ttk.Label(r1, text="Поточний експерт:").pack(side=tk.LEFT)
        self.cb_expert = ttk.Combobox(r1, state="readonly", width=28)
        self.cb_expert.pack(side=tk.LEFT, padx=6)
        self.cb_expert.bind("<<ComboboxSelected>>", lambda _e: self._refresh_items())
        ttk.Button(r1, text="Зберегти порядок експерта", command=self.on_save_current_expert).pack(side=tk.LEFT)

        self.lb = tk.Listbox(left, height=18, activestyle="dotbox", selectmode=tk.SINGLE, exportselection=False)
        self.lb.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        self.lb.bind("<Button-1>", self.on_lb_click)
        self.lb.bind("<B1-Motion>", self.on_lb_drag)
        self.lb.bind("<ButtonRelease-1>", self.on_lb_drop)

        # Права панель — експерти/імпорт
        right = ttk.LabelFrame(top, text="Експерти та імпорт")
        right.pack(side=tk.RIGHT, fill=tk.Y)

        r2 = ttk.Frame(right); r2.pack(fill=tk.X, padx=8, pady=4)
        ttk.Label(r2, text="Ім’я експерта:").pack(side=tk.LEFT)
        self.ent_expert = ttk.Entry(r2, width=24); self.ent_expert.pack(side=tk.LEFT, padx=6)
        ttk.Button(r2, text="Додати", command=self.on_add_expert).pack(side=tk.LEFT)
        ttk.Button(r2, text="Видалити", command=self.on_remove_expert).pack(side=tk.LEFT, padx=6)

        r3 = ttk.LabelFrame(right, text="Імпорт")
        r3.pack(fill=tk.X, padx=8, pady=8)
        ttk.Button(r3, text="Імпорт з CSV…", command=self.on_import_from_csv).pack(fill=tk.X, padx=6, pady=4)
        ttk.Button(r3, text="Імпорт експертів з JSON…", command=self.on_import_from_json).pack(fill=tk.X, padx=6, pady=4)
        ttk.Label(r3, text="CSV: табл. рангів (name + числові колонки) або простий список.\nКолонки id/№/# ігноруються.").pack(anchor="w", padx=6, pady=(0,6))

        # Нижній блок — обчислення + таблиця + протокол
        mid = ttk.Frame(self); mid.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0,8))

        left2 = ttk.LabelFrame(mid, text="Компромісне ранжування")
        left2.pack(side=tk.LEFT, fill=tk.Y, padx=(0,8))

        rr1 = ttk.Frame(left2); rr1.pack(fill=tk.X, padx=8, pady=4)
        ttk.Label(rr1, text="Метрика:").pack(side=tk.LEFT)
        self.var_metric = tk.StringVar(value="hamming")
        ttk.Radiobutton(rr1, text="Хемінга", variable=self.var_metric, value="hamming").pack(side=tk.LEFT, padx=4)
        ttk.Radiobutton(rr1, text="Неспівпадання рангів", variable=self.var_metric, value="rank").pack(side=tk.LEFT, padx=4)

        rr2 = ttk.Frame(left2); rr2.pack(fill=tk.X, padx=8, pady=4)
        ttk.Label(rr2, text="Критерій:").pack(side=tk.LEFT)
        self.var_crit = tk.StringVar(value="add")
        ttk.Radiobutton(rr2, text="Адитивний (∑)", variable=self.var_crit, value="add").pack(side=tk.LEFT, padx=4)
        ttk.Radiobutton(rr2, text="Мінімакс (min max)", variable=self.var_crit, value="min").pack(side=tk.LEFT, padx=4)

        rr3 = ttk.Frame(left2); rr3.pack(fill=tk.X, padx=8, pady=4)
        ttk.Label(rr3, text="Режим:").pack(side=tk.LEFT)
        self.var_mode = tk.StringVar(value="heur")
        ttk.Radiobutton(rr3, text="Евристика", variable=self.var_mode, value="heur").pack(side=tk.LEFT, padx=4)
        ttk.Radiobutton(rr3, text="Повний перебір", variable=self.var_mode, value="exh").pack(side=tk.LEFT, padx=4)

        ttk.Button(left2, text="Обчислити (обрані налаштування)", command=self.on_compute).pack(fill=tk.X, padx=8, pady=(8,4))
        ttk.Button(left2, text="ЛР4: Компетентність…", command=self.on_lr4_dialog).pack(fill=tk.X, padx=8, pady=(4,8))
        ttk.Label(left2, text="Порада: повний перебір доцільний при n≤12.").pack(anchor="w", padx=8)

        right2 = ttk.LabelFrame(mid, text="Матриця ранжувань (попередній перегляд)")
        right2.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

        self.tree = ttk.Treeview(right2, show="headings"); self.tree.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        self._columns = []

        logf = ttk.LabelFrame(self, text="Протокол")
        logf.pack(fill=tk.BOTH, expand=False, padx=8, pady=(0,8))
        self.txt = tk.Text(logf, height=10); self.txt.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

    # ---------- Helpers ----------
    def _log(self, s: str): self.txt.insert(tk.END, s + "\n"); self.txt.see(tk.END)

    def _refresh_all(self):
        self._refresh_experts(); self._refresh_items(); self._rebuild_table()

    def _refresh_items(self):
        self.lb.delete(0, tk.END)
        cur = self.cb_expert.get()
        if cur and cur in self.model.experts:
            for nm in self.model.experts[cur].order: self.lb.insert(tk.END, nm)
        else:
            for nm in self.model.base_items: self.lb.insert(tk.END, nm)

    def _refresh_experts(self):
        names = list(self.model.experts.keys())
        self.cb_expert["values"] = names
        if names and (not self.cb_expert.get() or self.cb_expert.get() not in names):
            self.cb_expert.current(0)

    def _rebuild_table(self):
        cols = ["id", "name"] + list(self.model.experts.keys()) + ["Компр. hamming", "Компр. rank_mismatch"]
        self._columns = cols
        self.tree.config(columns=cols)
        for c in cols:
            self.tree.heading(c, text=c)
            self.tree.column(c, width=120 if c not in ("id","name") else (60 if c=="id" else 240), anchor="center")
        self.tree.delete(*self.tree.get_children())
        ranks_by = {en: self.model.experts[en].to_ranks() for en in self.model.experts}
        for i, nm in enumerate(self.model.base_items, start=1):
            row = [i, nm]
            for en in self.model.experts:
                row.append(ranks_by[en][nm] if nm in ranks_by[en] else "")
            row += ["", ""]
            self.tree.insert("", "end", values=row)

    def _update_comp_columns(self, ham: Optional[Dict[str,int]], rm: Optional[Dict[str,int]]):
        for iid in self.tree.get_children():
            vals = list(self.tree.item(iid, "values"))
            name = vals[1]
            if ham: vals[-2] = ham[name]
            if rm:  vals[-1] = rm[name]
            self.tree.item(iid, values=vals)

    # ---------- File I/O ----------
    def on_new(self):
        if not messagebox.askyesno("Новий проєкт", "Очистити все? Поточні зміни буде втрачено."): return
        self.model = Lr3Model()
        self.compromise_orders.clear()
        self._refresh_all()
        self.txt.delete("1.0", tk.END)

    def on_open_json(self):
        path = filedialog.askopenfilename(title="Відкрити JSON з експертами",
                                          filetypes=[("JSON","*.json"),("Усі файли","*.*")])
        if not path: return
        try:
            with open(path, "r", encoding="utf-8") as f: d = json.load(f)
            self.model = Lr3Model.from_json(d)
            self._refresh_all()
            self._log(f"— Імпортовано JSON: {os.path.basename(path)} | об’єктів={len(self.model.base_items)}, експертів={len(self.model.experts)}")
        except Exception as e:
            messagebox.showerror("Помилка", f"Не вдалося прочитати файл:\n{e}")

    def on_save_json(self):
        path = filedialog.asksaveasfilename(title="Зберегти проєкт як JSON", defaultextension=".json",
                                            filetypes=[("JSON","*.json"),("Усі файли","*.*")])
        if not path: return
        try:
            with open(path, "w", encoding="utf-8") as f: json.dump(self.model.to_json(), f, ensure_ascii=False, indent=2)
            self._log(f"— Збережено: {path}")
        except Exception as e:
            messagebox.showerror("Помилка", f"Не вдалося зберегти файл:\n{e}")

    def on_export(self):
        if not self.model.base_items:
            messagebox.showinfo("Інфо", "Немає даних для експорту.")
            return
        out_dir = filedialog.askdirectory(title="Папка для експорту")
        if not out_dir: return
        target = os.path.join(out_dir, f"LR3_results_{now_tag()}"); os.makedirs(target, exist_ok=True)
        # Протокол
        with open(os.path.join(target, "protocol.txt"), "w", encoding="utf-8") as f:
            f.write(self.txt.get("1.0", tk.END))
        # Таблиця ранжувань
        with open(os.path.join(target, "matrix_ranks_and_compromise.csv"), "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";"); w.writerow(self._columns)
            for iid in self.tree.get_children(): w.writerow(list(self.tree.item(iid, "values")))
        # Компроміси (якщо вже є)
        for key, order in self.compromise_orders.items():
            with open(os.path.join(target, f"final_{key}.csv"), "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f, delimiter=";"); w.writerow(["pos","name"])
                for i, nm in enumerate(order, start=1): w.writerow([i, nm])
        messagebox.showinfo("Готово", f"Експортовано у:\n{target}")

    # ---------- Drag&Drop ----------
    def on_lb_click(self, event):
        self.lb.focus_set(); i = self.lb.nearest(event.y)
        if 0 <= i < self.lb.size():
            self._drag_index = i; self.lb.selection_clear(0, tk.END); self.lb.selection_set(i); self.lb.activate(i)

    def on_lb_drag(self, event):
        cur = self.cb_expert.get()
        if not cur or cur not in self.model.experts: return
        i = self._drag_index
        if i is None: return
        j = self.lb.nearest(event.y); j = max(0, min(j, self.lb.size()-1))
        if j == i: return
        item = self.lb.get(i); self.lb.delete(i); ins = j if j < i else j-1; self.lb.insert(ins, item)
        self.lb.selection_clear(0, tk.END); self.lb.selection_set(ins); self.lb.activate(ins)
        self.model.move_item_for_expert(cur, i, ins); self._drag_index = ins
        self._rebuild_table()

    def on_lb_drop(self, _): self._drag_index = None

    # ---------- Кнопки CRUD ----------
    def on_add_item(self):
        nm = self.ent_item.get().strip()
        if not nm: return
        if not self.model.add_item(nm): messagebox.showwarning("Увага", "Порожнє або дубльоване ім’я."); return
        self.ent_item.delete(0, tk.END); self._refresh_all()

    def on_remove_item(self):
        sel = self.lb.curselection()
        if not sel: messagebox.showinfo("Інфо", "Познач елемент у списку."); return
        nm = self.lb.get(sel[0])
        if not messagebox.askyesno("Підтвердити", f"Видалити «{nm}» з бази (у всіх експертів)?"): return
        self.model.remove_item(nm); self._refresh_all()

    def on_add_expert(self):
        name = self.ent_expert.get().strip()
        if not name: return
        if not self.model.add_expert(name): messagebox.showwarning("Увага", "Порожнє або дубльоване ім’я експерта."); return
        self.ent_expert.delete(0, tk.END); self._refresh_all()

    def on_remove_expert(self):
        name = self.cb_expert.get()
        if not name: messagebox.showinfo("Інфо","Немає обраного експерта."); return
        if not messagebox.askyesno("Підтвердити", f"Видалити експерта «{name}»?"): return
        self.model.remove_expert(name); self._refresh_all()

    def on_save_current_expert(self):
        messagebox.showinfo("Готово", "Порядок поточного експерта збережено в пам’яті проєкту.")

    # ---------- Імпорт із CSV ----------
    def _read_csv_rank_or_order(self, path: str) -> Dict[str, List[str]]:
        """
        Читає CSV у двох режимах:
        1) Таблиця рангів:  [id?] [name] [Expert1] [Expert2] ...
           - name: назва об’єкта
           - експерт-колонки містять ранги (цілі числа). Колонки id/№/# ігноруються.
           -> Повертає порядок (зростання рангів) для кожного експерта.
        2) Простий список назв (одна колонка або [№,name]): -> один експерт з цим порядком.
        Результат: {expert_name: [ordered names]}
        """
        encodings = ["utf-8-sig", "utf-8", "cp1251"]
        delims = [";", ",", "\t"]
        text = None
        for enc in encodings:
            try:
                with open(path, "r", encoding=enc) as f:
                    text = f.read()
                break
            except:
                continue
        if text is None:
            raise RuntimeError("Не вдалося прочитати файл CSV.")

        rows = []
        for delim in delims:
            try:
                rdr = csv.reader(io.StringIO(text), delimiter=delim)
                rows = [r for r in rdr if any(c.strip() for c in r)]
                if rows: break
            except:
                continue
        if not rows:
            raise RuntimeError("Не вдалося розпізнати формат CSV.")

        header = [c.strip() for c in rows[0]]
        lower = [h.lower() for h in header]
        has_header = any(h in ("id","name","#","№") for h in lower)
        data_rows = rows[1:] if has_header else rows

        # визначення колонки name
        if has_header and "name" in lower:
            name_col = lower.index("name")
        else:
            def is_int(s): s = s.strip(); return s.isdigit() or (s and s.lstrip("+-").isdigit())
            if data_rows and len(data_rows[0]) >= 2 and is_int(data_rows[0][0]):
                name_col = 1
            else:
                name_col = 0

        # чисті рядки (name + повний рядок)
        clean_rows: List[Tuple[str, List[str]]] = []
        for r in data_rows:
            if name_col >= len(r): continue
            nm = r[name_col].strip()
            if not nm: continue
            clean_rows.append((nm, r))

        # визначаємо числові колонки (ранги), ігноруючи службові
        skip_labels = {"id", "№", "#", "no", "index", "idx"}
        numeric_cols = []
        if has_header:
            for idx, h in enumerate(header):
                if idx == name_col: continue
                lab = lower[idx]
                if lab in skip_labels:  # <-- ігнор id-подібних колонок
                    continue
                vals = []
                ints = 0
                for _nm, r in clean_rows:
                    if idx < len(r):
                        v = r[idx].strip()
                        if v != "":
                            vals.append(v)
                            if v.lstrip("+-").isdigit():
                                ints += 1
                if vals and ints >= max(1, int(0.6 * len(vals))):
                    numeric_cols.append(idx)

        result: Dict[str, List[str]] = {}
        if numeric_cols:
            # Для кожної числової колонки відсортовуємо за рангом (зрост.)
            for idx in numeric_cols:
                ex_name = (header[idx] or os.path.splitext(os.path.basename(path))[0]).strip()
                items: List[Tuple[int, int, str]] = []
                for pos, (nm, r) in enumerate(clean_rows):
                    if idx < len(r):
                        v = r[idx].strip()
                        if v.lstrip("+-").isdigit():
                            items.append((int(v), pos, nm))
                items.sort(key=lambda t: (t[0], t[1], t[2]))
                result[ex_name] = [nm for _rk, _pos, nm in items]
        else:
            # Проста послідовність — як порядок одного експерта
            ex_name = os.path.splitext(os.path.basename(path))[0]
            seen, order = set(), []
            for nm, _ in clean_rows:
                if nm not in seen:
                    seen.add(nm); order.append(nm)
            result[ex_name] = order

        return result

    def on_import_from_csv(self):
        path = filedialog.askopenfilename(
            title="Імпорт з CSV (список або таблиця рангів)",
            filetypes=[("CSV","*.csv"),("Усі файли","*.*")]
        )
        if not path: return
        try:
            experts_orders = self._read_csv_rank_or_order(path)
        except Exception as e:
            messagebox.showerror("Помилка", str(e)); return

        base = set(self.model.base_items)
        added = []
        for ename, order_raw in experts_orders.items():
            order = [nm for nm in order_raw if nm in base]
            if not order: continue
            new_name = self.model.add_expert_with_order(ename, order)
            added.append(new_name)

        if not added:
            messagebox.showwarning("Імпорт", "Не знайдено жодного експерта з валідними назвами (перетин з базою порожній).")
            return
        self._refresh_all()
        messagebox.showinfo("Готово", "Імпортовано експертів: " + ", ".join(added))

    def on_import_from_json(self):
        path = filedialog.askopenfilename(title="Імпорт з JSON",
                                          filetypes=[("JSON","*.json"),("Усі файли","*.*")])
        if not path: return
        try:
            with open(path, "r", encoding="utf-8") as f: d = json.load(f)
        except Exception as e:
            messagebox.showerror("Помилка", f"Не вдалося прочитати файл:\n{e}"); return

        foreign = Lr3Model.from_json(d)
        base_here = set(self.model.base_items)
        inter = base_here & set(foreign.base_items)
        if not inter:
            messagebox.showwarning("Імпорт неможливий", "Немає спільних назв між вашою базою та файлом.")
            return

        added = []
        for ename, e in foreign.experts.items():
            order = [nm for nm in e.order if nm in base_here]
            new_name = self.model.add_expert_with_order(ename, order)
            added.append(new_name)
        self._refresh_all()
        self._log(f"— Імпортовано з JSON: {os.path.basename(path)} | експертів додано: {', '.join(added)}")

    # ---------- Обчислення одного компромісу (панель ЛР3) ----------
    def on_compute(self):
        if not self.model.experts:
            messagebox.showinfo("Інфо", "Додай хоча б одного експерта."); return
        U = self.model.base_items
        E = [self.model.experts[nm].order for nm in self.model.experts]
        finder = CompromiseFinder(U, E)
        metric = self.var_metric.get()
        crit = self.var_crit.get()
        mode = self.var_mode.get()

        if mode == "exh" and len(U) > 12:
            self._log(f"n={len(U)} занадто велике для повного перебору (>12). Перемикаю на евристику.")
            mode = "heur"

        self._log(f"[{datetime.datetime.now().strftime('%H:%M:%S')}] Пуск: метрика={metric}, критерій={'адитивний' if crit=='add' else 'мінімакс'}, режим={'перебір' if mode=='exh' else 'евристика'}")

        if mode == "exh":
            cand, val, evals, dt, meta = finder.exhaustive(crit, metric)
        else:
            cand, val, evals, dt, meta = finder.heuristic(crit, metric, restarts=6)

        comp_ranks = {nm: i+1 for i, nm in enumerate(cand)}
        if metric == "hamming":
            key = "hamming_"+("add" if crit=="add" else "min")
            self.compromise_orders[key] = cand
            self._update_comp_columns(comp_ranks, None)
        else:
            key = "rank_"+("add" if crit=="add" else "min")
            self.compromise_orders[key] = cand
            self._update_comp_columns(None, comp_ranks)

        kind = f"{'адитивний' if crit=='add' else 'мінімакс'} / {metric} / {meta[2]}"
        self._log(f"  Готово: {kind}. Цільова функція={val}, оцінок={evals}, час={dt:.3f} с.")
        out = "\n".join([f"{i+1:2d}. {nm}" for i, nm in enumerate(cand)])
        messagebox.showinfo("Компромісне ранжування", f"{kind}\n\n{out}")

    # ---------- ЛР4: Компетентність ----------
    def _ensure_all_4_compromises(self, mode_for_missing="heur"):
        """Дораховує відсутні компроміси (rank_add, rank_min, hamming_add, hamming_min)"""
        if not self.model.experts:
            raise RuntimeError("Немає експертів.")
        U = self.model.base_items
        E = [self.model.experts[nm].order for nm in self.model.experts]
        finder = CompromiseFinder(U, E)
        want = [("rank","add"), ("rank","min"), ("hamming","add"), ("hamming","min")]
        for metric, crit in want:
            key = f"{metric}_{crit}"
            if key in self.compromise_orders:
                continue
            # перебір лише якщо n<=12; інакше евристика
            use_mode = "exh" if (mode_for_missing=="exh" and len(U)<=12) else "heur"
            if use_mode=="exh":
                cand, *_ = finder.exhaustive(crit, metric)
            else:
                cand, *_ = finder.heuristic(crit, metric, restarts=6)
            self.compromise_orders[key] = cand

    def _distance(self, A: List[str], B: List[str], metric: str, U: List[str]) -> int:
        if metric == "rank":
            return RankingMath.rank_mismatch_distance(A, B)
        return RankingMath.hamming_distance(A, B, U)

    def _build_distance_matrix(self) -> Tuple[List[str], List[str], List[List[int]]]:
        """
        rows: експерти, cols: [K_rank_add, K_rank_min, K_hamming_add, K_hamming_min]
        values: відповідні відстані (rank-метрика для rank-компромісів; hamming-метрика для hamming-компромісів)
        """
        self._ensure_all_4_compromises()
        U = self.model.base_items
        # порядок стовпців
        cols = ["K_rank_add", "K_rank_min", "K_hamming_add", "K_hamming_min"]
        key_map = {
            "K_rank_add": ("rank_add","rank"),
            "K_rank_min": ("rank_min","rank"),
            "K_hamming_add": ("hamming_add","hamming"),
            "K_hamming_min": ("hamming_min","hamming"),
        }
        experts = list(self.model.experts.keys())
        dist = []
        for en in experts:
            eord = self.model.experts[en].order
            row = []
            for col in cols:
                kkey, metr = key_map[col]
                kord = self.compromise_orders[kkey]
                row.append(self._distance(kord, eord, metr, U))
            dist.append(row)
        return experts, cols, dist

    def _competence_from_distances(self, dist: List[List[int]], eps=1e-9,
                                   priors: Optional[List[float]]=None,
                                   mix_lambda: Optional[float]=None) -> List[List[float]]:
        """
        dist: shape [k_experts][4_compromises]
        Повертає список по стовпцях (для кожного K): компетентності експертів (сума = 1)
        Якщо priors задано (α_s) і mix_lambda ∈ [0,1], робимо змішування:
            базові c_s з інверсії відстаней -> якщо mix_lambda is None:
                u_s = (alpha_s if priors else 1) * 1/(eps + d_s)
                c_s = u_s / sum(u)
            якщо mix_lambda задано:
                c_s* = u_s/sum(u)  (як вище)
                c_s = λ*alpha_s + (1-λ)*c_s*
                c_s нормуємо до суми 1
        """
        k = len(dist)               # експертів
        m = len(dist[0]) if k else 0  # компромісів (4)
        pri = [1.0]*k
        if priors and len(priors)==k:
            pri = [max(0.0, float(x)) for x in priors]
        out = [[0.0]*k for _ in range(m)]  # [m][k]
        for j in range(m):
            # u_s
            u = []
            for s in range(k):
                base = 1.0 / (eps + float(dist[s][j]))
                u.append(pri[s]*base)
            ssum = sum(u) if sum(u)>0 else 1.0
            c_star = [x/ssum for x in u]  # без змішування
            if mix_lambda is None:
                out[j] = c_star
            else:
                lam = min(1.0, max(0.0, float(mix_lambda)))
                # змішування з priors (нормуємо α до суми 1 спершу)
                asum = sum(pri) if sum(pri)>0 else 1.0
                a_unit = [x/asum for x in pri]
                c = [lam*a_unit[s] + (1.0-lam)*c_star[s] for s in range(k)]
                csum = sum(c) if sum(c)>0 else 1.0
                out[j] = [x/csum for x in c]
        return out  # [m][k]

    def _export_lr4(self, experts: List[str], cols: List[str],
                    dist: List[List[int]], comp: List[List[float]]):
        out_dir = filedialog.askdirectory(title="Папка для експорту ЛР4")
        if not out_dir: return
        tag = now_tag()
        # Відстані
        p1 = os.path.join(out_dir, f"LR4_distances_{tag}.csv")
        with open(p1, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["Експерт"] + cols)
            for i, en in enumerate(experts):
                w.writerow([en] + dist[i])
        # Компетентності (по кожному K — стовпці, експерти — рядки)
        p2 = os.path.join(out_dir, f"LR4_competence_{tag}.csv")
        with open(p2, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["Експерт"] + cols)
            k = len(experts)
            m = len(cols)
            for s in range(k):
                row = [experts[s]]
                for j in range(m):
                    row.append(f"{comp[j][s]:.6f}")
                w.writerow(row)
        messagebox.showinfo("Готово", f"Експортовано:\n{p1}\n{p2}")

    def on_lr4_dialog(self):
        if not self.model.experts:
            messagebox.showinfo("Інфо", "Додай хоча б одного експерта."); return
        try:
            self._ensure_all_4_compromises()
        except Exception as e:
            messagebox.showerror("Помилка", str(e)); return

        # Побудова відстаней за замовчуванням
        experts, cols, dist = self._build_distance_matrix()
        # початкові ваги = рівні
        priors = [1.0]*len(experts)
        comp = self._competence_from_distances(dist, eps=1e-9, priors=priors, mix_lambda=None)

        # --- Вікно ЛР4
        win = tk.Toplevel(self)
        win.title("ЛР4: Матриця відстаней та компетентність")
        win.geometry("980x620")

        # Верхня панель — параметри
        p = ttk.LabelFrame(win, text="Параметри компетентності")
        p.pack(fill=tk.X, padx=8, pady=8)

        ttk.Label(p, text="λ (змішування з αₛ):").grid(row=0, column=0, sticky="w", padx=6, pady=4)
        var_lambda = tk.DoubleVar(value=0.0)
        sp_l = ttk.Spinbox(p, from_=0.0, to=1.0, increment=0.05, textvariable=var_lambda, width=6)
        sp_l.grid(row=0, column=1, sticky="w", padx=6, pady=4)

        ttk.Label(p, text="αₛ (початкові ваги, через кому):").grid(row=0, column=2, sticky="w", padx=6, pady=4)
        ent_pri = ttk.Entry(p, width=48)
        ent_pri.insert(0, ",".join("1" for _ in experts))
        ent_pri.grid(row=0, column=3, sticky="w", padx=6, pady=4)

        # Середня панель — таблиці
        mid = ttk.Frame(win); mid.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        lf1 = ttk.LabelFrame(mid, text="Матриця відстаней (Експерт × K)")
        lf1.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0,6))
        tv1 = ttk.Treeview(lf1, show="headings")
        tv1.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
        tv1_cols = ["Експерт"] + cols
        tv1.config(columns=tv1_cols)
        for c in tv1_cols:
            tv1.heading(c, text=c); tv1.column(c, anchor="center", width=120 if c!="Експерт" else 160)

        lf2 = ttk.LabelFrame(mid, text="Коефіцієнти компетентності (суми по стовпцю = 1)")
        lf2.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(6,0))
        tv2 = ttk.Treeview(lf2, show="headings")
        tv2.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
        tv2_cols = ["Експерт"] + cols
        tv2.config(columns=tv2_cols)
        for c in tv2_cols:
            tv2.heading(c, text=c); tv2.column(c, anchor="center", width=120 if c!="Експерт" else 160)

        def fill_tables():
            # dist
            tv1.delete(*tv1.get_children())
            for i, en in enumerate(experts):
                tv1.insert("", "end", values=[en]+dist[i])
            # competence
            tv2.delete(*tv2.get_children())
            # comp is [m][k]; перевернемо на [k][m]
            k = len(experts); m = len(cols)
            for s in range(k):
                row = [experts[s]] + [f"{comp[j][s]:.6f}" for j in range(m)]
                tv2.insert("", "end", values=row)

        fill_tables()

        # Кнопки
        btns = ttk.Frame(win); btns.pack(fill=tk.X, padx=8, pady=(0,8))

        def recompute():
            # читання priors та λ
            txt = ent_pri.get().strip()
            pri = []
            if txt:
                try:
                    pri = [float(x) for x in txt.replace(";",",").split(",")]
                except:
                    pri = []
            if len(pri) != len(experts):
                pri = [1.0]*len(experts)
                ent_pri.delete(0, tk.END)
                ent_pri.insert(0, ",".join("1" for _ in experts))
            lam = float(var_lambda.get())
            # перерахунок
            nonlocal comp
            comp = self._competence_from_distances(dist, eps=1e-9, priors=pri, mix_lambda=lam)
            fill_tables()

        def export_now():
            self._export_lr4(experts, cols, dist, comp)

        ttk.Button(btns, text="Перерахувати", command=recompute).pack(side=tk.LEFT)
        ttk.Button(btns, text="Експорт CSV", command=export_now).pack(side=tk.LEFT, padx=8)
        ttk.Button(btns, text="Закрити", command=win.destroy).pack(side=tk.RIGHT)

# ------------------ Запуск ------------------
if __name__ == "__main__":
    App().mainloop()
