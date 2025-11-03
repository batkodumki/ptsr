import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import csv
import time
from itertools import combinations, permutations

# ===================== УТИЛІТИ ЛР3 =====================

def read_rank_matrix_csv(path):
    """
    Формат: id,name,Expert1,Expert2,...
    Інтерпретація:
      - Порожня/некоректна/<=0 клітинка => об'єкт у цього експерта ВИДАЛЕНО (не бере участі).
      - Додатнє ціле => ранг.
    Повертає: objects, experts, ranks_by_expert
      objects: [{"id": int, "name": str}, ...]
      experts: ["Expert1", ...]
      ranks_by_expert: List[Dict[oid->rank]] (видалені просто відсутні у dict)
    """
    with open(path, "r", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    if not rows or len(rows[0]) < 3:
        raise ValueError("Очікується формат: id,name,Expert1,...")

    header = rows[0]
    experts = header[2:]
    objects = []
    ranks_by_expert = [dict() for _ in experts]

    for r in rows[1:]:
        if not r or len(r) < 2:
            continue
        try:
            oid = int(r[0])
        except Exception:
            continue
        name = r[1]
        objects.append({"id": oid, "name": name})
        for k, cell in enumerate(r[2:]):
            if k >= len(ranks_by_expert):
                break
            s = str(cell).strip()
            if not s:
                continue  # порожньо => видалено
            try:
                rnk = int(float(s))
            except Exception:
                continue  # некоректно => видалено
            if rnk <= 0:
                continue  # нуль/від’ємне => видалено
            ranks_by_expert[k][oid] = rnk
    return objects, experts, ranks_by_expert


def complete_order_from_ranks(ranks: dict, object_ids: list[int]) -> list[int]:
    """Будує повний порядок: спершу відсортовані наявні ранги, далі все, чого нема у цього експерта."""
    rated = [(oid, r) for oid, r in ranks.items() if oid in object_ids]
    rated.sort(key=lambda x: x[1])
    front = [oid for oid, _ in rated]
    tail = [oid for oid in object_ids if oid not in ranks]
    return front + tail


def l1_distance(R: dict[int,int], S: dict[int,int]) -> int:
    """L1 по спільних ключах (ранги мають бути перенормовані)."""
    common = set(R.keys()) & set(S.keys())
    return sum(abs(R[a] - S[a]) for a in common)


def order_to_rankmap(order_ids: list[int]) -> dict[int,int]:
    return {oid: i+1 for i, oid in enumerate(order_ids)}


def hamming_on_pairwise(orderA: list[int], orderB: list[int]) -> int:
    """Хемінг на парних порівняннях для повних порядків."""
    posA = {oid: i for i, oid in enumerate(orderA)}
    posB = {oid: i for i, oid in enumerate(orderB)}
    diff = 0
    for i, j in combinations(orderA, 2):
        if (posA[i] < posA[j]) != (posB[i] < posB[j]):
            diff += 1
    return diff


# ===== НОВА МОДЕЛЬ РАНЖУВАННЯ =====

def items_not_deleted_by_any(objects, ranks_by_expert):
    """Залишаємо лише ті oid, які присутні в КОЖНОГО експерта (тобто ніхто не видалив)."""
    obj_ids = [o["id"] for o in objects]
    keep = []
    for oid in obj_ids:
        ok_all = True
        for R in ranks_by_expert:
            if oid not in R:
                ok_all = False
                break
        if ok_all:
            keep.append(oid)
    return keep


def renormalize_per_expert_on_subset(ranks_by_expert, subset_ids):
    """
    Для кожного експерта будуємо перенормовані ранги 1..M лише на subset_ids,
    у порядку зростання початкових ранґів. Повертає список dict {oid->new_rank}.
    """
    renorm = []
    for R in ranks_by_expert:
        rated = [(oid, R[oid]) for oid in subset_ids if oid in R]
        rated.sort(key=lambda x: x[1])
        renorm.append({oid: i+1 for i, (oid, _) in enumerate(rated)})
    return renorm


# ===== ВІДСТАНІ ДО КОМПРОМІСУ =====

def distances_to_consensus_L1(consensus_order, renorm_rankmaps):
    cons_ranks = order_to_rankmap(consensus_order)
    d = [l1_distance(cons_ranks, R) for R in renorm_rankmaps]
    return d, sum(d), (max(d) if d else 0)


def distances_to_consensus_hamming(consensus_order, renorm_rankmaps, subset_ids):
    expert_orders = []
    for R in renorm_rankmaps:
        order = [oid for oid in subset_ids]
        order.sort(key=lambda x: R.get(x, 10**9))
        expert_orders.append(order)
    d = [hamming_on_pairwise(consensus_order, EO) for EO in expert_orders]
    return d, sum(d), (max(d) if d else 0)


# ===== ЗБЕРЕЖЕННЯ CSV =====

def save_all_rankings_and_consensus_csv(path, objects, experts, ranks_by_expert, variants):
    """
    CSV: id, name, <експерти...>, <компроміси...>
    - експерти: якщо об'єкт видалений у цього експерта -> порожнє поле.
    - компроміси: порядок -> ранги 1..N.
    """
    obj_ids = [o["id"] for o in objects]
    name_by_id = {o["id"]: o["name"] for o in objects}
    cons_cols = []
    for title, order in variants:
        cons_rankmap = {oid: i + 1 for i, oid in enumerate(order)}
        cons_cols.append((title, cons_rankmap))

    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "name"] + experts + [t for t, _ in cons_cols])
        for oid in obj_ids:
            row = [oid, name_by_id.get(oid, "")]
            for R in ranks_by_expert:
                row.append(R.get(oid, ""))
            for _, CR in cons_cols:
                row.append(CR.get(oid, ""))
            w.writerow(row)


# ===================== БРУТФОРС (повний перебір) =====================

def bruteforce_consensus(objects, ranks_by_expert, metric: str, criterion: str,
                         progress_callback=None, progress_step=300000):
    """
    Працюємо лише з об'єктами, які ніхто не видалив, та з перенормованими рангами експертів.
    metric: "L1" або "H"
    criterion: "sum" (адитивний) або "max" (мінімакс)
    progress_callback(checked, best_value, best_order, best_dists, final=False)
    """
    subset_ids = items_not_deleted_by_any(objects, ranks_by_expert)
    if not subset_ids:
        return [], 0, [], 0, 0.0

    renorm_rankmaps = renormalize_per_expert_on_subset(ranks_by_expert, subset_ids)

    if metric == "L1":
        expert_maps = [dict(R) for R in renorm_rankmaps]
        def dist_to_order(order):
            cons_map = order_to_rankmap(order)
            return [l1_distance(cons_map, R) for R in expert_maps]
    else:
        expert_orders = []
        for R in renorm_rankmaps:
            order = list(subset_ids)
            order.sort(key=lambda x: R.get(x, 10**9))
            expert_orders.append(order)
        def dist_to_order(order):
            return [hamming_on_pairwise(order, EO) for EO in expert_orders]

    n = len(subset_ids)
    checked = 0
    best_order = None
    best_value = None
    best_dists = None

    t0 = time.perf_counter()
    for order in permutations(subset_ids, n):
        checked += 1
        dists = dist_to_order(order)
        value = sum(dists) if criterion == "sum" else (max(dists) if dists else 0)
        if best_value is None or value < best_value:
            best_value = value
            best_order = list(order)
            best_dists = dists
        if progress_callback is not None and (checked % progress_step == 0):
            try:
                progress_callback(checked, best_value, best_order, best_dists)
            except Exception:
                pass

    elapsed = time.perf_counter() - t0
    if progress_callback is not None:
        try:
            progress_callback(checked, best_value, best_order, best_dists, final=True)
        except Exception:
            pass
    return best_order, best_value, best_dists, checked, elapsed


# ===================== ВІКНО ЛР4 (АНАЛІЗ) =====================

class LR4Window(tk.Toplevel):
    """
    Окреме вікно для ЛР4: аналіз збереженого CSV після ЛР3.
    Дозволяє: обрати файл CSV -> обрати колонку-компроміс -> показати порядок і метрики узгодженості з експертами.
    """
    def __init__(self, parent, expert_names=None): # <--- ЗМІНА: Приймає імена експертів
        super().__init__(parent)
        self.title("ЛР4 — Аналіз результатів компромісного ранжування")
        self.geometry("920x620")
        
        # Зберігаємо список експертів, щоб відрізняти їх від компромісів
        self.expert_names = expert_names if expert_names is not None else []

        top = ttk.Frame(self, padding=6)
        top.pack(fill=tk.X)
        ttk.Button(top, text="Відкрити CSV з ЛР3…", command=self.load_csv).pack(side=tk.LEFT, padx=4)
        ttk.Label(top, text="Компромісна колонка:").pack(side=tk.LEFT, padx=(14,4))
        self.combo = ttk.Combobox(top, state="disabled", width=40)
        self.combo.pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Показати аналіз", command=self.run_analysis).pack(side=tk.LEFT, padx=10)

        self.log = tk.Text(self, height=10, wrap="word")
        self.log.pack(fill=tk.X, padx=6, pady=(6,2))

        table_frame = ttk.LabelFrame(self, text="Компромісний порядок", padding=6)
        table_frame.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
        self.table = ttk.Treeview(table_frame, columns=("rank","id","name"), show="headings")
        self.table.heading("rank", text="Ранг")
        self.table.heading("id", text="id")
        self.table.heading("name", text="Назва")
        self.table.column("rank", width=60, anchor="center")
        self.table.column("id", width=60, anchor="center")
        self.table.column("name", width=500)
        self.table.pack(fill=tk.BOTH, expand=True)

        self.csv_rows = None
        self.headers = None

    def _writelog(self, txt):
        self.log.insert(tk.END, txt + "\n")
        self.log.see(tk.END)

    def load_csv(self):
        path = filedialog.askopenfilename(filetypes=[("CSV files","*.csv")], title="Оберіть CSV, збережений у ЛР3")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                rows = list(csv.reader(f))
            if not rows:
                messagebox.showerror("Помилка", "Порожній CSV.")
                return
            self.headers = rows[0]
            self.csv_rows = rows[1:]
            self.combo["values"] = self.headers[2:]  # усі колонки після name
            if self.combo["values"]:
                self.combo.current(len(self.combo["values"]) - 1)  # зазвичай остання — новий компроміс
                self.combo.config(state="readonly")
            self._writelog(f"CSV завантажено. Колонок: {len(self.headers)}. Рядків: {len(self.csv_rows)}")
        except Exception as e:
            messagebox.showerror("Помилка читання CSV", str(e))

    def run_analysis(self):
        if not self.csv_rows or not self.headers:
            messagebox.showwarning("Немає даних", "Спочатку відкрийте CSV з ЛР3.")
            return
        target_col = self.combo.get()
        if not target_col:
            messagebox.showwarning("Немає вибору", "Оберіть колонку-компроміс.")
            return

        id_idx = self.headers.index("id")
        name_idx = self.headers.index("name")

        def parse_int(x):
            try:
                s = str(x).strip()
                if not s:
                    return None
                return int(float(s))
            except Exception:
                return None

        col_data = {h: {} for h in self.headers if h not in ("id", "name")}
        names_by_id = {}

        for r in self.csv_rows:
            try:
                oid = int(r[id_idx])
            except:
                continue
            names_by_id[oid] = r[name_idx]
            for j, h in enumerate(self.headers):
                if h in ("id", "name"):
                    continue
                val = parse_int(r[j])
                if val is not None:
                    col_data[h][oid] = val

        if target_col not in col_data:
            messagebox.showerror("Помилка", "Не знайдено вибрану колонку в CSV.")
            return

        consensus = col_data[target_col]  # {id: rank}
        order = sorted(consensus.items(), key=lambda x: x[1])

        # показ у таблиці
        for ch in self.table.get_children():
            self.table.delete(ch)
        for oid, rnk in order:
            self.table.insert("", tk.END, values=(rnk, oid, names_by_id.get(oid, "")))

        # <--- ЗМІНА: Функція тепер повертає (H_dist, agree_pct, total_pairs)
        def pair_agreement(ref_map, other_map):
            common = list(set(ref_map.keys()) & set(other_map.keys()))
            agree = 0
            total = 0
            diff = 0 # <--- H_dist
            for i in range(len(common)):
                for j in range(i + 1, len(common)):
                    a = common[i]; b = common[j]
                    total += 1
                    if (ref_map[a] < ref_map[b]) == (other_map[a] < other_map[b]):
                        agree += 1
                    else:
                        diff += 1 # <--- Рахуємо розбіжності
            # Повертаємо H_dist, відсоток згоди, і загальну к-сть пар
            return diff, (agree / total * 100.0) if total else 0.0, total

        self._writelog("=== АНАЛІЗ ВИБРАНОГО КОМПРОМІСУ (матриця відстаней) ===")
        self._writelog(f"Колонка: {target_col}; елементів: {len(consensus)}")
        
        # <--- ЗМІНА: Списки для збору відстаней *тільки* експертів
        expert_distances_l1 = []
        expert_distances_hamming = []

        for h, mp in col_data.items():
            if h == target_col:
                continue
            common = set(consensus.keys()) & set(mp.keys())
            if not common:
                continue
            
            # L1
            l1 = sum(abs(consensus[i] - mp[i]) for i in common)
            # H_dist
            h_dist, agree_pct, pairs = pair_agreement(consensus, mp)
            
            # <--- ЗМІНА: Оновлений лог, що показує обидві метрики
            self._writelog(f"- Порівняння з «{h}»: спільних={len(common)}, Σ|Δрангів|={l1}, H-відстань={h_dist}, узгодженість пар={agree_pct:.2f}% (пар: {pairs})")

            # <--- ЗМІНА: Якщо колонка - це експерт, зберігаємо відстані
            if h in self.expert_names:
                expert_distances_l1.append((h, l1))
                expert_distances_hamming.append((h, h_dist))

        # <--- ЗМІНА: Блок розрахунку коефіцієнтів компетентності
        self._writelog("\n" + "—" * 20 + " КОЕФІЦІЄНТИ КОМПЕТЕНТНОСТІ ЕКСПЕРТІВ " + "—" * 20)
        self._writelog(f"(Обраний компроміс: {target_col})")

        self._writelog("\n--- На основі відстані L1 (Σ|Δрангів|) ---")
        self.calculate_and_log_competence(expert_distances_l1)
        
        self._writelog("\n--- На основі відстані Хемінга (H-відстань) ---")
        self.calculate_and_log_competence(expert_distances_hamming)

    
    # <--- ЗМІНА: Новий метод для розрахунку компетентності
    def calculate_and_log_competence(self, dists_list):
        """
        Розраховує і виводить коефіцієнти компетентності на основі списку відстаней.
        dists_list = [(expert_name, distance), ...]
        """
        if not dists_list:
            self._writelog("Не знайдено даних експертів для розрахунку.")
            return

        # 1. Знаходимо "близькість" (зворотна до відстані) [cite: 77]
        #    Використовуємо (max_dist + 1) - dist, щоб уникнути ділення на 0,
        #    і щоб менша відстань давала більше значення.
        try:
            max_dist = max(d for _, d in dists_list)
        except ValueError:
            max_dist = 0 # Список порожній

        closeness = [(name, (max_dist + 1) - d) for name, d in dists_list]
        
        # 2. Знаходимо загальну суму "близькості"
        total_closeness = sum(c for _, c in closeness)

        # 3. Нормалізуємо, щоб сума = 1 [cite: 78, 79]
        if total_closeness == 0:
            # Випадок, коли всі експерти мають однаково найгіршу відстань
            count = len(closeness)
            competence = [(name, 1.0 / count) for name, _ in closeness]
        else:
            competence = [(name, c / total_closeness) for name, c in closeness]

        # 4. Виводимо результат
        competence.sort(key=lambda x: x[1], reverse=True) # Сортуємо для зручності
        
        for name, comp in competence:
            self._writelog(f"  {name:<20}: {comp:.4f}")
        self._writelog("-" * 30)
        self._writelog(f"  {'Сума':<20}: {sum(c for _, c in competence):.4f}")


# ===================== GUI ЛР3 =====================

class LR3App:
    def __init__(self, root):
        self.root = root
        self.root.title("ЛР3 — Колективне ранжування")
        self.root.geometry("1300x760")

        self.objects = []
        self.experts = []
        self.ranks_by_expert = []  # список dict; відсутність ключа => видалено
        self.consensus_variants = []

        self.style = ttk.Style(self.root)
        self.base_font_size = 10
        self.base_row_height = 24

        # --- Перший ряд кнопок ---
        top = tk.Frame(root, padx=8, pady=6)
        top.pack(fill=tk.X)

        ttk.Button(top, text="Зчитати файл з ЛР2 (CSV)", command=self.load_lr2_csv).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Показати індивідуальні ранжування", command=self.show_table).pack(side=tk.LEFT, padx=4)

        ttk.Separator(top, orient="vertical").pack(side=tk.LEFT, fill=tk.Y, padx=10)

        # Масштаб (зум)
        tk.Label(top, text="Масштаб:").pack(side=tk.LEFT, padx=(4, 2))
        self.zoom = tk.DoubleVar(value=1.0)
        ttk.Scale(top, from_=0.8, to=1.6, variable=self.zoom, command=lambda _=None: self.apply_zoom()).pack(
            side=tk.LEFT, padx=6, ipadx=40)
        self.zoom_lbl = tk.Label(top, text="100%")
        self.zoom_lbl.pack(side=tk.LEFT)

        ttk.Separator(top, orient="vertical").pack(side=tk.LEFT, fill=tk.Y, padx=10)

        # Метрика для брутфорсу
        tk.Label(top, text="Метрика:").pack(side=tk.LEFT)
        self.metric = tk.StringVar(value="L1")
        ttk.Radiobutton(top, text="Неспівпадання рангів (L1)", value="L1", variable=self.metric).pack(side=tk.LEFT, padx=4)
        ttk.Radiobutton(top, text="Хемінга (по парах)", value="H", variable=self.metric).pack(side=tk.LEFT, padx=4)

        # Критерій для брутфорсу
        tk.Label(top, text="Критерій:").pack(side=tk.LEFT, padx=(10, 2))
        self.crit = tk.StringVar(value="sum")
        ttk.Radiobutton(top, text="Адитивний (сума)", value="sum", variable=self.crit).pack(side=tk.LEFT)
        ttk.Radiobutton(top, text="Мінімакс (макс)", value="max", variable=self.crit).pack(side=tk.LEFT)

        ttk.Button(top, text="Повний перебір (брютфорс)", command=self.run_bruteforce).pack(side=tk.LEFT, padx=10)

        # --- Другий ряд кнопок (НОВИЙ ФРЕЙМ) ---
        top2 = tk.Frame(root, padx=8, pady=2)
        top2.pack(fill=tk.X)

        # >>> КНОПКА ЛР4 
        ttk.Button(top2, text="Відкрити ЛР4 (аналіз)", command=self.open_lr4_window).pack(side=tk.LEFT, padx=4) 

        # Редактор рангів експерта
        ttk.Button(top2, text="Редагувати ранги експерта", command=self.open_expert_editor).pack(side=tk.LEFT, padx=4) 

        ttk.Button(top2, text="Зберегти результати (CSV)", command=self.save_all_csv).pack(side=tk.LEFT, padx=6) 


        # Протокол
        proto_frame = tk.LabelFrame(root, text="Протокол")
        proto_frame.pack(fill=tk.BOTH, expand=False, padx=8, pady=6)
        self.proto = tk.Text(proto_frame, height=10, wrap="word")
        self.proto.pack(fill=tk.BOTH, expand=True)

        # Таблиця
        table_frame = tk.LabelFrame(root, text="Індивідуальні та компромісні ранжування")
        table_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=6)
        self.table = ttk.Treeview(table_frame, show="headings")
        self.table.pack(fill=tk.BOTH, expand=True)

        self.apply_zoom()

    # ---------- Масштаб ----------
    def apply_zoom(self):
        z = float(self.zoom.get())
        self.zoom_lbl.config(text=f"{int(round(z*100))}%")
        font_size = max(8, int(self.base_font_size * z))
        row_h = max(18, int(self.base_row_height * z))
        self.style.configure("Treeview", rowheight=row_h, font=("Arial", font_size))
        self.style.configure("Treeview.Heading", font=("Arial", max(9, int(font_size*1.05)), "bold"))
        self.proto.configure(font=("Courier New", font_size))

    # ---------- IO ----------
    def load_lr2_csv(self):
        path = filedialog.askopenfilename(filetypes=[("CSV files", "*.csv")], title="Виберіть CSV ЛР2")
        if not path:
            return
        try:
            self.objects, self.experts, self.ranks_by_expert = read_rank_matrix_csv(path)
            messagebox.showinfo("OK", f"Зчитано: {len(self.objects)} об'єктів, експертів: {len(self.experts)}")
            self.show_table()
        except Exception as e:
            messagebox.showerror("Помилка читання", str(e))

    # ---------- ІЛЮСТРАЦІЯ ----------
    def show_table(self):
        if not self.objects:
            messagebox.showwarning("Увага", "Спершу зчитайте файл ЛР2.")
            return
        cols = ["id", "name"] + self.experts + [t for (t, _) in self.consensus_variants]
        self.table.configure(columns=cols)
        for c in cols:
            self.table.heading(c, text=c)
            self.table.column(c, width=120 if c != "name" else 320, anchor="center")
        self.table.delete(*self.table.get_children())
        name_by_id = {o["id"]: o["name"] for o in self.objects}
        cons_maps = [(t, order_to_rankmap(order)) for (t, order) in self.consensus_variants]

        for o in self.objects:
            row = [o["id"], name_by_id[o["id"]]]
            for R in self.ranks_by_expert:
                if o["id"] in R:
                    row.append(R.get(o["id"], ""))  # фактичний ранг
                else:
                    row.append("❌")                  # видалено цим експертом
            for _, CR in cons_maps:
                row.append(CR.get(o["id"], ""))
            self.table.insert("", tk.END, values=row)

    # ---------- РЕДАКТОР РАНГІВ ЕКСПЕРТА ----------
    def open_expert_editor(self):
        if not self.experts:
            messagebox.showwarning("Увага", "Спершу зчитайте файл ЛР2.")
            return

        obj_ids = [o["id"] for o in self.objects]
        id2name = {o["id"]: o["name"] for o in self.objects}

        win = tk.Toplevel(self.root)
        win.title("Редактор індивідуальних рангів")
        win.geometry("600x520")
        win.grab_set()

        top = tk.Frame(win)
        top.pack(fill=tk.X, padx=10, pady=8)
        tk.Label(top, text="Експерт:").pack(side=tk.LEFT)
        expert_combo = ttk.Combobox(top, state="readonly", values=self.experts, width=40)
        expert_combo.current(0)
        expert_combo.pack(side=tk.LEFT, padx=8)

        mid = tk.Frame(win)
        mid.pack(fill=tk.BOTH, expand=True, padx=10, pady=8)
        tk.Label(mid, text="Відсортуйте об'єкти (верх = кращий ранг). Видалені не входять до списку:").pack(anchor="w")
        lb = tk.Listbox(mid, height=18)
        lb.pack(fill=tk.BOTH, expand=True, pady=6)

        btns = tk.Frame(win)
        btns.pack(fill=tk.X, padx=10, pady=8)
        ttk.Button(btns, text="↑ Вгору", width=12, command=lambda: self._move_up(lb)).pack(side=tk.LEFT, padx=3)
        ttk.Button(btns, text="↓ Вниз", width=12, command=lambda: self._move_down(lb)).pack(side=tk.LEFT, padx=3)
        ttk.Button(btns, text="Позначити видалення/повернути", command=lambda: toggle_delete()).pack(side=tk.LEFT, padx=6)
        ttk.Button(btns, text="Зберегти ранги", command=lambda: apply_changes()).pack(side=tk.RIGHT, padx=3)
        ttk.Button(btns, text="Закрити", command=win.destroy).pack(side=tk.RIGHT, padx=3)

        def load_expert(idx):
            lb.delete(0, tk.END)
            R = self.ranks_by_expert[idx]
            order = complete_order_from_ranks(R, obj_ids)
            order = [oid for oid in order if oid in R]
            for oid in order:
                lb.insert(tk.END, f"[{oid}] {id2name[oid]}")

        def toggle_delete():
            idx = expert_combo.current()
            if idx < 0: return
            sel = lb.curselection()
            if not sel: return
            pos = sel[0]
            text = lb.get(pos)
            oid = int(text.split("]")[0][1:])
            R = self.ranks_by_expert[idx]
            if oid in R:
                del R[oid]
                lb.delete(pos)
            else:
                new_rank = 1 + len(R)
                R[oid] = new_rank
                lb.insert(tk.END, f"[{oid}] {id2name[oid]}")

        def apply_changes():
            idx = expert_combo.current()
            if idx < 0: return
            R = {}
            for i in range(lb.size()):
                text = lb.get(i)
                oid = int(text.split("]")[0][1:])
                R[oid] = i + 1
            self.ranks_by_expert[idx] = R
            messagebox.showinfo("OK", f"Ранги для {self.experts[idx]} збережено.")
            self.show_table()

        expert_combo.bind("<<ComboboxSelected>>", lambda e: load_expert(expert_combo.current()))
        load_expert(0)

    def _move_up(self, lb: tk.Listbox):
        sel = lb.curselection()
        if not sel:
            return
        i = sel[0]
        if i == 0:
            return
        text = lb.get(i)
        lb.delete(i)
        lb.insert(i - 1, text)
        lb.selection_set(i - 1)

    def _move_down(self, lb: tk.Listbox):
        sel = lb.curselection()
        if not sel:
            return
        i = sel[0]
        if i == lb.size() - 1:
            return
        text = lb.get(i)
        lb.delete(i)
        lb.insert(i + 1, text)
        lb.selection_set(i + 1)

    # ---------- ПОВНИЙ ПЕРЕБІР ----------
    def run_bruteforce(self):
        if not self.objects:
            messagebox.showwarning("Увага", "Спершу зчитайте файл ЛР2.")
            return

        n_all = len(self.objects)
        if n_all > 9:
            ans = messagebox.askyesno(
                "Попередження",
                f"Увага: загалом об'єктів {n_all}. Повний перебір по підмножині 'не видалених усіма' може бути великим.\n"
                "Це може тривати довго. Продовжити?")
            if not ans:
                return

        metric = self.metric.get()
        criterion = self.crit.get()

        def progress_callback(checked, best_value, best_order, best_dists, final=False):
            if final:
                self.proto.insert(tk.END, f"[ПРОГРЕС] Готово. Перевірено: {checked}\n")
            else:
                self.proto.insert(tk.END, f"[ПРОГРЕС] Перевірено: {checked} перестановок\n")
            self.proto.see(tk.END)
            self.root.update_idletasks()

        order, best_value, dists, checked, elapsed = bruteforce_consensus(
            self.objects, self.ranks_by_expert, metric, criterion,
            progress_callback=progress_callback, progress_step=300000
        )

        mname = "L1" if metric == "L1" else "Хемінга"
        cname = "адитивний (сума)" if criterion == "sum" else "мінімакс (макс)"
        title = f"{mname} / {cname}"

        self.proto.insert(tk.END, f" Метрика: {mname} | Критерій: {cname}\n")
        self.proto.insert(tk.END, f"Перевірено перестановок: {checked}\n")
        self.proto.insert(tk.END, f"Найкраще значення цілі: {best_value}\n")
        self.proto.insert(tk.END, f"Відстані до експертів: {dists}\n")
        self.proto.insert(tk.END, f"Час обчислення: {elapsed:.6f} с\n")
        self.proto.insert(tk.END, "-"*60 + "\n"); self.proto.see(tk.END)

        if order:
            self.consensus_variants = [(t, o) for (t, o) in self.consensus_variants if t != title]
            self.consensus_variants.append((title, order))
            self.show_table()

    # ---------- ЗАПИС РЕЗУЛЬТАТІВ ----------
    def save_all_csv(self):
        if not self.objects:
            messagebox.showwarning("Увага", "Спершу зчитайте файл ЛР2.")
            return
        if not self.consensus_variants:
            messagebox.showwarning("Увага", "Спершу обчисліть хоча б один компроміс.")
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv",
                                                filetypes=[("CSV files","*.csv")],
                                                title="Зберегти результати")
        if not path:
            return
        try:
            save_all_rankings_and_consensus_csv(path, self.objects, self.experts,
                                                self.ranks_by_expert, self.consensus_variants)
            messagebox.showinfo("OK", f"Збережено: {path}")
        except Exception as e:
            messagebox.showerror("Помилка збереження", str(e))

    # ---------- ВІДКРИТИ ЛР4 ВІКНО ----------
    def open_lr4_window(self):
        # <--- ЗМІНА: Передаємо список імен експертів у вікно ЛР4
        LR4Window(self.root, expert_names=self.experts)


if __name__ == "__main__":
    root = tk.Tk()
    app = LR3App(root)
    root.mainloop()